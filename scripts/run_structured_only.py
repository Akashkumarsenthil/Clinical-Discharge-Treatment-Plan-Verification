"""Structured-data-only ablation: how well do the models do when the record has NO clinical notes?

Built from MIMIC-IV v3.1 hosp tables only (no MIMIC-IV-Note, no Ext-CDM files), for the same 2,400 benchmark
admissions and the same frozen split. The validation split is scored; the 100 test cases are never read here.

Model input (per admission): age, sex, and laboratory results from 12 h before to 24 h after admission (emergency
department labs included through subject_id + time window). Left out on purpose because they give away the answer or
the treatment: ICD codes, DRG descriptions, procedures, medications given (emar), anything after the first 24 hours.

Differences from the main benchmark, to state wherever these numbers appear:
  * Reference pathology is ICD-derived (the pathology code with the lowest seq_num), not Ext-CDM's pathology_ids.json.
  * Case facts come from ICD titles only (derive_facts with no discharge text). Discharge text can only add a
    complication, so some complications known in the main benchmark are unknown here.
  * Not comparable with the full-record Model A numbers as a like-for-like result; it is an ablation (notes removed).

Steps (each resumable; patient-derived text is cached OUTSIDE the repository in --work):
    build     read hosp tables -> inputs, labels, facts
    lr        majority class and TF-IDF + logistic regression trained on the train split (Model E, structured)
    generate  Model A (Ollama) on validation, then Model C repair rounds
    score     verifier scoring of A and C rounds 0..N, summary table
Only aggregate numbers and plans (case IDs, diagnosis, treatment concepts) are written inside the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.data.case_facts import derive_facts  # noqa: E402
from clinverify.eval.model_run import verify_model_plans  # noqa: E402
from clinverify.eval.protocol import cohort_ids, load_protocol  # noqa: E402
from clinverify.models import model_a as A  # noqa: E402
from clinverify.models import model_c as C  # noqa: E402
from clinverify.plan import DIAGNOSES  # noqa: E402
from clinverify.rules.catalog import CATALOG_VERSION, COVERED_DIAGNOSES, catalog  # noqa: E402

OUT = ROOT / "results" / "model_runs" / "structured_only"      # gitignored with results/model_runs/
MAX_LABS = 60
WINDOW_BEFORE_H, WINDOW_AFTER_H = 12, 24


def pathology_of_code(code: str, version: int):
    c = str(code)
    if version == 10:
        pref = {"K35": "appendicitis", "K80": "cholecystitis", "K81": "cholecystitis", "K57": "diverticulitis", "K85": "pancreatitis"}
        return next((p for k, p in pref.items() if c.startswith(k)), None)
    pref = {"540": "appendicitis", "541": "appendicitis", "574": "cholecystitis", "575": "cholecystitis",
            "562": "diverticulitis", "5770": "pancreatitis"}
    return next((p for k, p in pref.items() if c.startswith(k)), None)


def table(hosp: Path, name: str) -> Path:
    """hosp/<name>.csv (unzipped download) or hosp/<name>.csv.gz (as published)."""
    for p in (hosp / f"{name}.csv", hosp / f"{name}.csv.gz"):
        if p.exists():
            return p
    raise SystemExit(f"{name}.csv(.gz) not found in {hosp}")


def split_ids() -> dict[str, list[int]]:
    val = cohort_ids("validation")                     # checks the split file against the frozen protocol hash
    data = json.loads((ROOT / load_protocol()["split_file"]).read_text())["splits"]
    return {"train": [int(h) for h in data["train"]], "val": [int(h) for h in val]}


# ------------------------------------------------------------------------------------------------------- build
def build(hosp: Path, work: Path) -> None:
    ids = split_ids()
    wanted = set(ids["train"]) | set(ids["val"])                       # test cases are not read
    adm = pd.read_csv(table(hosp, "admissions"), usecols=["subject_id", "hadm_id", "admittime"], parse_dates=["admittime"])
    adm = adm[adm.hadm_id.isin(wanted)]
    if set(adm.hadm_id) != wanted:
        raise SystemExit(f"{len(wanted - set(adm.hadm_id))} benchmark admissions missing from admissions.csv.gz")
    pts = pd.read_csv(table(hosp, "patients"), usecols=["subject_id", "gender", "anchor_age", "anchor_year"])
    adm = adm.merge(pts, on="subject_id", how="left")
    adm["age"] = adm.anchor_age + (adm.admittime.dt.year - adm.anchor_year)

    dx = pd.read_csv(table(hosp, "diagnoses_icd"), dtype={"icd_code": str})
    dx = dx[dx.hadm_id.isin(wanted)]
    titles = pd.read_csv(table(hosp, "d_icd_diagnoses"), dtype={"icd_code": str})
    dx = dx.merge(titles, on=["icd_code", "icd_version"], how="left")
    dx["p"] = [pathology_of_code(c, v) for c, v in zip(dx.icd_code, dx.icd_version)]
    first = dx.dropna(subset=["p"]).sort_values("seq_num").groupby("hadm_id").p.first()
    n_kinds = dx.dropna(subset=["p"]).groupby("hadm_id").p.nunique()
    if set(first.index) != wanted:
        raise SystemExit("some benchmark admissions have none of the four pathology codes")
    title_lists = dx.groupby("hadm_id").long_title.apply(lambda s: [t for t in s if isinstance(t, str)]).to_dict()
    cases = {int(h): {"pathology": first[h], "facts": derive_facts(first[h], title_lists.get(h, []), "")} for h in wanted}

    # labs: subject_id + time window, so emergency-department labs without hadm_id are included
    win = adm.set_index("subject_id")[["hadm_id", "admittime"]]
    subjects = set(win.index)
    items = pd.read_csv(table(hosp, "d_labitems"))
    parts = []
    cols = ["subject_id", "hadm_id", "itemid", "charttime", "value", "valuenum", "valueuom", "flag"]
    for i, chunk in enumerate(pd.read_csv(table(hosp, "labevents"), usecols=cols, chunksize=5_000_000,
                                          dtype={"value": str, "valueuom": str, "flag": str})):
        parts.append(chunk[chunk.subject_id.isin(subjects)])
        print(f"  labevents chunk {i + 1} scanned", flush=True)
    labs = pd.concat(parts).drop(columns="hadm_id").merge(win.reset_index(), on="subject_id")
    labs["charttime"] = pd.to_datetime(labs.charttime)
    dt = (labs.charttime - labs.admittime).dt.total_seconds() / 3600
    labs = labs[(dt >= -WINDOW_BEFORE_H) & (dt <= WINDOW_AFTER_H)].merge(items, on="itemid", how="left")
    labs = labs.sort_values("charttime").drop_duplicates(["hadm_id", "itemid"])   # first value of each test

    inputs = {}
    lab_groups = dict(tuple(labs.groupby("hadm_id")))
    for r in adm.itertuples():
        lines = []
        if r.hadm_id in lab_groups:
            g = lab_groups[r.hadm_id].assign(_abn=lambda d: d.flag.eq("abnormal")).sort_values("_abn", ascending=False, kind="stable")
            for x in g.head(MAX_LABS).itertuples():
                val = x.value if isinstance(x.value, str) and x.value.strip() else ("" if pd.isna(x.valuenum) else f"{x.valuenum:g}")
                uom = f" {x.valueuom}" if isinstance(x.valueuom, str) else ""
                fl = " [abnormal]" if x.flag == "abnormal" else ""
                lines.append(f"- {x.label} ({x.fluid}): {val}{uom}{fl}")
        sex = {"F": "female", "M": "male"}.get(r.gender, "unknown sex")
        inputs[int(r.hadm_id)] = (f"PATIENT\n{int(r.age)}-year-old {sex}. No clinical notes, history, examination or imaging "
                                  f"are available for this admission.\n\nLABORATORY RESULTS (12 h before to 24 h after admission)\n"
                                  + ("\n".join(lines) if lines else "- none recorded"))
    work.mkdir(parents=True, exist_ok=True)
    (work / "structured_inputs.json").write_text(json.dumps({str(k): v for k, v in inputs.items()}))
    (work / "structured_cases.json").write_text(json.dumps({str(k): v for k, v in cases.items()}))

    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"cases": len(wanted), "label_source": "ICD, lowest seq_num pathology code",
            "cases_with_codes_for_2plus_pathologies": int((n_kinds > 1).sum()),
            "label_counts": dict(Counter(c["pathology"] for c in cases.values())),
            "cases_without_labs_in_window": sum(v.endswith("- none recorded") for v in inputs.values()),
            "median_lab_lines": float(np.median([v.count("\n- ") for v in inputs.values()])),
            "facts_source": "ICD titles only (no discharge text)", "window_hours": [WINDOW_BEFORE_H, WINDOW_AFTER_H]}
    (OUT / "build_summary.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))


def load_work(work: Path):
    inputs = {int(k): v for k, v in json.loads((work / "structured_inputs.json").read_text()).items()}
    cases = {int(k): v for k, v in json.loads((work / "structured_cases.json").read_text()).items()}
    return inputs, cases


# ---------------------------------------------------------------------------------------------------------- lr
def lr(work: Path) -> None:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.pipeline import make_pipeline

    inputs, cases = load_work(work)
    ids = split_ids()
    ytr = [cases[h]["pathology"] for h in ids["train"]]
    yva = [cases[h]["pathology"] for h in ids["val"]]
    model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True),
                          LogisticRegression(max_iter=5000, C=4.0, class_weight="balanced", random_state=298))
    model.fit([inputs[h] for h in ids["train"]], ytr)
    pred = model.predict([inputs[h] for h in ids["val"]])
    majority = Counter(ytr).most_common(1)[0][0]
    res = {"majority_class": {"label": majority, "accuracy": float(np.mean([y == majority for y in yva]))},
           "model_e_structured": {"accuracy": float(accuracy_score(yva, pred)),
                                  "macro_f1": float(f1_score(yva, pred, average="macro")),
                                  # recall per true class, comparable with acc_<pathology> in validation_summary.json
                                  "per_class_recall": {p: float(np.mean([a == p for a, y in zip(pred, yva) if y == p]))
                                                       for p in DIAGNOSES}}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "lr_summary.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


# ---------------------------------------------------------------------------------------------------- generate
def _p(stem: Path, ext: str) -> Path:
    """stem + ext. Not Path.with_suffix: it treats '.5_32b...' in 'qwen2.5' as the suffix and truncates the name."""
    return stem.parent / (stem.name + ext)


def stems(model: str, seed: int):
    tag = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in model)
    return OUT / f"model_a_{tag}_val_seed{seed}", OUT / f"model_c_{tag}_val_seed{seed}"


def generate(work: Path, model: str, host: str, seed: int, max_rounds: int, limit) -> None:
    inputs, cases = load_work(work)
    val = split_ids()["val"][: limit or None]
    client = C.RepairOllama(model, host=A.local_ollama_host(host), timeout=900)
    a_stem, c_stem = stems(model, seed)
    OUT.mkdir(parents=True, exist_ok=True)
    meta = {"model": model, "model_digest": client.digest(), "prompt_sha256": C.prompt_sha256(), "seed": seed,
            "temperature": 0.0, "max_new_tokens": 256, "max_rounds": max_rounds, "input": "structured_only_v1",
            "catalog_version": CATALOG_VERSION}
    mpath = _p(a_stem, ".metadata.json")
    if mpath.exists() and json.loads(mpath.read_text()) != meta:
        raise SystemExit("existing run has different settings; refusing to mix generations")
    mpath.write_text(json.dumps(meta, indent=1))
    print(f"Model A ({model}) on {len(val)} validation cases", flush=True)
    log = A.generate_plans(client, inputs, val, _p(a_stem, ".jsonl"), seed=seed, temperature=0.0, top_p=1.0,
                           max_new_tokens=256, num_ctx=8192, progress_every=25)
    if len(log) and "prompt_tokens" in log and log["prompt_tokens"].notna().any():
        print(f"prompt tokens max {int(log.prompt_tokens.max())} (num_ctx 8192)")
    initial = {p["case_id"]: p for p in A.load_plans(_p(a_stem, ".jsonl"))}
    print(f"Model C repair loop (up to {max_rounds} rounds)", flush=True)
    C.generate_plans(client, inputs, val, cases, catalog, _p(c_stem, ".jsonl"), initial_plans=initial,
                     max_rounds=max_rounds, seed=seed, temperature=0.0, top_p=1.0, max_new_tokens=256, num_ctx=8192)


# ------------------------------------------------------------------------------------------------------- score
def score(work: Path, model: str, seed: int, max_rounds: int, limit) -> None:
    _, cases = load_work(work)
    val = split_ids()["val"][: limit or None]
    a_stem, c_stem = stems(model, seed)
    rows = C.load_rows(_p(c_stem, ".jsonl"))
    runs = {"Model A": A.load_plans(_p(a_stem, ".jsonl"))}
    runs.update({f"Model C round {k}": C.plans_at_round(rows, k) for k in range(max_rounds + 1)})
    keys = ["n_plans", "n_missing_outputs", "diagnosis_accuracy", "supported_checked_acceptance_rate",
            "n_supported_checked_accepted", "n_supported_cases", "joint_success_rate", "validity_rate", "status",
            "violations_by_rule"]
    table = {}
    for name, plans in runs.items():
        s = verify_model_plans(plans, cases, catalog, expected_case_ids=val, supported_diagnoses=COVERED_DIAGNOSES)
        table[name] = {k: s[k] for k in keys}
    if table["Model A"]["status"] != table["Model C round 0"]["status"]:
        raise SystemExit("Model C round 0 differs from Model A: the run is inconsistent")
    table["stopped"] = dict(Counter(r.get("stopped", "round0_failed") for r in rows))
    (OUT / f"score_{a_stem.name.removeprefix('model_a_')}.json").write_text(json.dumps(table, indent=1))
    print(f"{'run':<18}{'dx acc':>8}{'checked acc':>13}{'joint':>8}   status")
    for name, s in table.items():
        if name != "stopped":
            print(f"{name:<18}{s['diagnosis_accuracy']:>8.3f}{s['supported_checked_acceptance_rate']:>13.3f}"
                  f"{s['joint_success_rate']:>8.3f}   {dict(sorted(s['status'].items()))}")
    print("Model C stop reasons:", table["stopped"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("build", "lr", "generate", "score", "all"))
    ap.add_argument("--hosp", type=Path, default=Path("/h"), help="MIMIC-IV v3.1 hosp folder")
    ap.add_argument("--work", type=Path, default=Path("/cw"), help="cache for patient-derived text, OUTSIDE the repo")
    ap.add_argument("--model", default="qwen2.5:32b")
    ap.add_argument("--ollama-host", default="http://host.docker.internal:11434")
    ap.add_argument("--seed", type=int, default=298)
    ap.add_argument("--max-rounds", type=int, default=C.MAX_ROUNDS)
    ap.add_argument("--limit", type=int, default=None, help="only the first N validation cases (smoke test)")
    a = ap.parse_args(argv)
    if a.work.resolve().is_relative_to(ROOT):
        ap.error("--work must be outside the repository (it holds patient-derived text)")
    if a.step in ("build", "all"):
        build(a.hosp, a.work)
    if a.step in ("lr", "all"):
        lr(a.work)
    if a.step in ("generate", "all"):
        generate(a.work, a.model, a.ollama_host, a.seed, a.max_rounds, a.limit)
    if a.step in ("score", "all"):
        score(a.work, a.model, a.seed, a.max_rounds, a.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
