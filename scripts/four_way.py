"""Four-way comparison (professor feedback, 2026-11): each ~8B model as base, +RAG, +FT and +RAG+FT.

Validation split only (the 100 test cases are never read). Every variant runs on the same vLLM engine
(scripts/serve_vllm.ps1); +FT variants use the model's LoRA adapter served as "<model>-ft". All four models get the
same retrieved guideline passages for the same case, because retrieval does not depend on the model.

Steps (scripts/run_four_way.ps1 runs them in order; each is resumable):
    prep      validation records, case facts, top-k guideline passages per case       (once per run)
    targets   private fine-tuning targets from the DRAFT templates (needs team sign-off before training)
    generate  one model x one variant through the vLLM client and Model A's generator
    score     diagnosis accuracy and macro-F1, Z3 checked acceptance and joint success, 95% Wilson intervals
    judge     G-Eval (all variants) and faithfulness to the retrieved passages (RAG variants), local judge only

Patient-derived text (records) is cached in --work, which must be outside the repository. Inside the repository
(results/model_runs/four_way/, gitignored) only plans (case IDs, diagnosis, treatment concepts), metadata and
aggregate scores are written.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.eval.protocol import cohort_ids, load_protocol  # noqa: E402
from clinverify.models import model_a as A  # noqa: E402
from clinverify.plan import DIAGNOSES  # noqa: E402

OUT = ROOT / "results" / "model_runs" / "four_way"
VARIANTS = ("base", "rag", "ft", "rag_ft")
MODELS = ("Qwen3.5-9B", "Llama-3.1-8B-Instruct", "granite-4.2-8b", "Ministral-3-8B-Instruct-2512-BF16")
VLLM_IMAGE = "vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1"
SEED, MAX_NEW_TOKENS = 298, 256

# DRAFT, pending team sign-off (docs/ft_targets_decision_draft.md). Changing a template changes every FT result.
FT_TEMPLATES = {
    "appendicitis": {"treatments": ["appendectomy", "preoperative_antibiotic"], "postop_antibiotic_days": 0},
    "cholecystitis": {"treatments": ["cholecystectomy_during_admission", "antibiotics"], "postop_antibiotic_days": 0},
    "diverticulitis": {"treatments": ["colonoscopy_after_recovery"], "postop_antibiotic_days": None},
    "pancreatitis": {"treatments": [], "postop_antibiotic_days": None},
}


def _ga():
    spec = importlib.util.spec_from_file_location("generate_model_a_cli", ROOT / "scripts/generate_model_a_plans.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=1) + "\n")
    tmp.replace(path)


def sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def wilson(k: int, n: int, z: float = 1.959964) -> list:
    if not n:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 4), round(c + h, 4)]


def val_ids(split_file, limit) -> list[int]:
    ids = ([int(h) for h in json.loads(Path(split_file).read_text())["splits"]["val"]] if split_file
           else cohort_ids("validation"))
    return ids[: limit or None]


def load_work(work: Path) -> dict:
    w = {k: {int(i): v for i, v in json.loads((work / f"{k}.json").read_text()).items()}
         for k in ("inputs", "cases", "guidance")}
    w["prep"] = json.loads((OUT / "prep.json").read_text())
    return w


# --------------------------------------------------------------------------------------------------------- prep
def prep(a) -> None:
    from clinverify import rag as R
    from clinverify.data.case_loader import load_case_facts
    ids = val_ids(a.split_file, a.limit)
    if a.structured_dir:
        # Labs-only records from scripts/run_structured_only.py build (ICD-derived labels and facts; an ablation).
        load = lambda name: {int(k): v for k, v in json.loads((a.structured_dir / name).read_text()).items()}
        inputs, cases = load("structured_inputs.json"), load("structured_cases.json")
        inputs, cases = {h: inputs[h] for h in ids}, {h: cases[h] for h in ids}
    else:
        inputs = _ga().local_inputs(ids)
        cases = load_case_facts(ids)
    if set(cases) != set(ids):
        raise SystemExit("case facts missing for some validation cases")
    embedder = R.OllamaEmbedder(A.local_ollama_host(a.ollama_host), a.embed_model)
    index = R.open_index(embedder, a.rag_index)
    hits = R.retrieve(index, embedder, inputs, k=a.rag_k)
    guidance = {h: R.format_passages(hits[h]) for h in ids}
    rag = {"index_sha256": index.meta["index_sha256"], "corpus_sha256": index.meta["corpus_sha256"],
           "embed_model": index.meta["embed_model"], "embed_digest": index.meta["embed_digest"], "k": a.rag_k,
           "query_chars": R.store.QUERY_CHARS}
    for name, value in (("inputs", inputs), ("cases", cases), ("guidance", guidance)):
        write_json(a.work / f"{name}.json", {str(k): v for k, v in value.items()})
    write_json(OUT / "prep.json", {"case_ids": ids, "case_ids_sha256": sha(ids), "n_cases": len(ids), "rag": rag,
                                   "inputs": "structured_only_v1 (labs, age, sex; ICD-derived labels and facts)"
                                   if a.structured_dir else "Ext-CDM full record",
                                   "split_file": str(a.split_file) if a.split_file else "frozen protocol split",
                                   "passages_per_case": {str(h): [c.chunk_id for c, _ in hits[h]] for h in ids}})
    print(f"prep: {len(ids)} validation cases, {a.rag_k} passages each, index {rag['index_sha256'][:12]}")


# ------------------------------------------------------------------------------------------------------ targets
def targets(a) -> None:
    """Private target file for prepare_model_a_training.py --task treatment_plan (train + validation, no test)."""
    from clinverify.data import ext_cdm as E
    splits = json.loads((ROOT / load_protocol()["split_file"]).read_text())["splits"]
    pathology = {h: p for p, hs in E.load_pathology_ids().items() for h in hs}
    rows = [{"case_id": int(h), "plan": {"diagnosis": pathology[int(h)], **FT_TEMPLATES[pathology[int(h)]]}}
            for h in sorted(set(splits["train"]) | set(splits["val"]))]
    if set(splits["test"]) & {r["case_id"] for r in rows}:
        raise SystemExit("test case in targets")
    path = a.work / "ft_targets.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"targets: {len(rows)} rows -> {path}\nsha256 {digest}\n"
          "Templates are a DRAFT: record a named approver, date and this sha256 in your private decision JSON "
          "(configs/training_decision.treatment_plan.example.json) before running the preparer.")


# ----------------------------------------------------------------------------------------------------- generate
def generate(a) -> None:
    from clinverify.models.vllm_client import VLLM, model_dir_digest, thinking_setting
    w = load_work(a.work)
    ids = w["prep"]["case_ids"]
    ft = a.variant in ("ft", "rag_ft")
    rag = a.variant in ("rag", "rag_ft")
    if ft and not a.adapter_dir:
        raise SystemExit("+FT variants need --adapter-dir (the adapter served as <model>-ft)")
    digest = sha({"base": model_dir_digest(a.models_dir / a.model),
                  "adapter": model_dir_digest(a.adapter_dir) if ft else None})
    client = VLLM(a.model + ("-ft" if ft else ""), a.vllm_host, digest=digest, thinking=thinking_setting(a.model))
    meta = {"model": a.model, "variant": a.variant, "served_name": client.model, "weights_digest": client.digest(),
            "prompt_sha256": A.prompt_sha256(w["prep"]["rag"] if rag else None), "seed": SEED, "temperature": 0.0,
            "top_p": 1.0, "max_new_tokens": MAX_NEW_TOKENS, "engine": VLLM_IMAGE, "thinking": thinking_setting(a.model),
            "case_ids_sha256": w["prep"]["case_ids_sha256"]}
    out = OUT / a.model / f"{a.variant}.jsonl"
    mpath = out.parent / f"{a.variant}.metadata.json"
    if mpath.exists() and json.loads(mpath.read_text()) != meta:
        raise SystemExit(f"{a.model}/{a.variant}: existing run has different settings; refusing to mix generations")
    write_json(mpath, meta)
    log = A.generate_plans(client, w["inputs"], ids, out, seed=SEED, temperature=0.0, top_p=1.0,
                           max_new_tokens=MAX_NEW_TOKENS, num_ctx=None, progress_every=100,
                           guidance=w["guidance"] if rag else None)
    write_json(out.parent / f"{a.variant}.json", A.load_plans(out))
    failed = int((~log["ok"]).sum()) if len(log) else 0
    print(f"{a.model}/{a.variant}: {len(A.load_plans(out))}/{len(ids)} plans ({failed} failed this session)")


# -------------------------------------------------------------------------------------------------------- score
def macro_f1(truth: dict[int, str], pred: dict[int, str]) -> float:
    f1s = []
    for p in DIAGNOSES:
        tp = sum(truth[h] == p and pred.get(h) == p for h in truth)
        fp = sum(truth[h] != p and pred.get(h) == p for h in truth)
        fn = sum(truth[h] == p and pred.get(h) != p for h in truth)
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return round(sum(f1s) / len(f1s), 4)


def score(a) -> None:
    from clinverify.eval.model_run import verify_model_plans
    from clinverify.rules.catalog import catalog
    w = load_work(a.work)
    ids = w["prep"]["case_ids"]
    truth = {h: w["cases"][h]["pathology"] for h in ids}
    supported = load_protocol()["treatment_diagnoses"]
    rows = []
    for model in a.models:
        for variant in VARIANTS:
            path = OUT / model / f"{variant}.jsonl"
            if not path.exists():
                continue
            plans = A.load_plans(path)
            s = verify_model_plans(plans, w["cases"], catalog, expected_case_ids=ids, supported_diagnoses=supported)
            write_json(OUT / model / f"{variant}.scored.json", s)   # per-case results for scripts/four_way_paired.py
            pred = {p["case_id"]: p["diagnosis"] for p in plans}
            row = {"model": model, "variant": variant, "n": s["n_plans"], "missing": s["n_missing_outputs"],
                   "diagnosis_accuracy": round(s["diagnosis_accuracy"], 4),
                   "diagnosis_accuracy_ci": wilson(s["n_correct_diagnosis"], s["n_plans"]),
                   "macro_f1": macro_f1(truth, pred),
                   "checked_acceptance": round(s["supported_checked_acceptance_rate"], 4),
                   "checked_acceptance_ci": wilson(s["n_supported_checked_accepted"], s["n_supported_cases"]),
                   "joint_success": round(s["joint_success_rate"], 4), "status": s["status"],
                   "violations_by_rule": s["violations_by_rule"]}
            for metric in ("geval", "faithfulness"):
                f = OUT / model / f"{variant}.{metric}.summary.json"
                if f.exists():
                    row[metric] = json.loads(f.read_text())
            rows.append(row)
    write_json(OUT / "summary.json", {"n_cases": len(ids), "rows": rows})
    lines = ["| Model | Variant | Dx accuracy [95% CI] | Macro-F1 | Checked acceptance [95% CI] | Joint | G-Eval | Faithfulness |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        ge = r.get("geval", {}).get("mean")
        fa = r.get("faithfulness", {}).get("faithfulness_mean")
        lines.append(f"| {r['model']} | {r['variant']} | {r['diagnosis_accuracy']:.3f} {r['diagnosis_accuracy_ci']} | "
                     f"{r['macro_f1']:.3f} | {r['checked_acceptance']:.3f} {r['checked_acceptance_ci']} | "
                     f"{r['joint_success']:.3f} | {'' if ge is None else ge} | {'' if fa is None else fa} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


# -------------------------------------------------------------------------------------------------------- judge
def plan_text(p: dict) -> str:
    days = p.get("postop_antibiotic_days")
    return (f"Diagnosis: {p['diagnosis']}. Treatments: {', '.join(p['treatments']) or 'none of the listed treatments'}. "
            f"Post-operative antibiotic days: {'not applicable (no surgery planned)' if days is None else days}.")


COMPARED_FAMILIES = ("qwen", "llama", "granite", "mistral", "ministral")


def judge_conflict(judge_model: str):
    """The compared family a judge belongs to, or None (e.g. gemma4:31b is allowed, qwen2.5:32b is not)."""
    name = judge_model.lower()
    return next((f for f in COMPARED_FAMILIES if f in name), None)


def with_fallback_count(row: dict) -> dict:
    """A G-Eval row with geval_n_fallback. Rows judged before commit 3fb23b5 lack it; their only record of a neutral
    fallback is the error text, which keeps the last error, so this is a lower bound for rows that also lost a
    judge call (summaries also report n_with_error so the bound can be checked)."""
    if "geval_n_fallback" in row:
        return row
    return {**row, "geval_n_fallback": int(str(row.get("geval_error") or "").startswith("Unparseable score"))}


def resummarise_geval(stem: Path, judge_model: str) -> None:
    """Recompute a G-Eval summary from its per-plan file with the current summarise() (no re-judging)."""
    from clinverify.eval import geval as G
    rows = [with_fallback_count(r) for r in json.loads(stem.with_name(f"{stem.name}.geval.json").read_text())]
    write_json(stem.with_name(f"{stem.name}.geval.summary.json"),
               {**G.summarise(rows), "n_with_error": sum(bool(r.get("geval_error")) for r in rows),
                "judge": judge_model})


def judge(a) -> None:
    from clinverify.eval import faithfulness as F
    from clinverify.eval import geval as G
    if judge_conflict(a.judge_model):
        raise SystemExit(f"judge {a.judge_model} is from a compared model family ({judge_conflict(a.judge_model)}); "
                         "a model must not judge itself or a sibling")
    w = load_work(a.work)
    host = A.local_ollama_host(a.ollama_host)
    call = F.ollama_judge(a.judge_model, host)
    cal = {**F.calibrate(call), "judge": a.judge_model}
    write_json(OUT / f"judge_calibration_{a.judge_model.replace(':', '_').replace('/', '_')}.json", cal)
    print(f"judge calibration {a.judge_model}: accuracy {cal['accuracy']:.2f} {cal['per_label']} -> "
          f"{'PASSED' if cal['passed'] else 'FAILED'}")
    if not cal["passed"] and not a.allow_uncalibrated_judge:
        raise SystemExit("judge failed the known-answer probes; its faithfulness scores would not be meaningful. "
                         "Use a stronger judge (or --allow-uncalibrated-judge for plumbing tests only).")
    if a.calibrate_only:
        return
    for model in a.models:
        for variant in VARIANTS:
            path = OUT / model / f"{variant}.jsonl"
            if not path.exists():
                continue
            plans = A.load_plans(path)[: a.limit or None]

            def done(metric: str) -> bool:
                """Resume: skip a metric already judged by this judge on the same number of plans, unless --force
                names it (needed after a change to the judge's prompt or parsing, e.g. commit ee5a46c)."""
                f = OUT / model / f"{variant}.{metric}.summary.json"
                if metric in a.force or not f.exists():
                    return False
                s = json.loads(f.read_text())
                n = s.get("n_plans", (s.get("n") or 0) + (s.get("n_unscored") or 0))
                return s.get("judge") == a.judge_model and n == len(plans)

            if "geval" in a.metrics and done("geval"):
                resummarise_geval(OUT / model / variant, a.judge_model)   # adds the fallback count to old summaries
            elif "geval" in a.metrics:
                import os
                os.environ["OLLAMA_HOST"] = host
                res = G.batch_score([{"case_id": p["case_id"], "plan_text": plan_text(p),
                                      "case_context": w["inputs"][p["case_id"]]} for p in plans], judge_model=a.judge_model)
                write_json(OUT / model / f"{variant}.geval.json", res)              # no case_context saved
                write_json(OUT / model / f"{variant}.geval.summary.json", {**G.summarise(res), "judge": a.judge_model})
            if "faithfulness" in a.metrics and variant in ("rag", "rag_ft") and not done("faithfulness"):
                res, summ = F.score_plans(plans, w["guidance"], call)
                write_json(OUT / model / f"{variant}.faithfulness.json", res)
                write_json(OUT / model / f"{variant}.faithfulness.summary.json",
                           {**summ, "judge": a.judge_model, "judge_calibration_passed": cal["passed"],
                            "judge_calibration_accuracy": cal["accuracy"]})
            print(f"judged {model}/{variant}: {len(plans)} plans")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("prep", "targets", "generate", "score", "judge"))
    ap.add_argument("--work", type=Path, default=Path("/fw"), help="patient-derived cache, OUTSIDE the repository")
    ap.add_argument("--split-file", type=Path, help="alternate split (synthetic data only)")
    ap.add_argument("--structured-dir", type=Path, help="labs-only cache from run_structured_only.py (ablation)")
    ap.add_argument("--limit", type=int, help="first N validation cases (smoke tests)")
    ap.add_argument("--ollama-host", default="http://host.docker.internal:11434")
    ap.add_argument("--embed-model", default="nomic-embed-text")
    ap.add_argument("--rag-index", type=Path, default=ROOT / "results/rag/guidelines.duckdb")
    ap.add_argument("--rag-k", type=int, default=3)
    ap.add_argument("--model", choices=MODELS)
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--variant", choices=VARIANTS)
    ap.add_argument("--models-dir", type=Path, default=Path("/models"))
    ap.add_argument("--adapter-dir", type=Path)
    ap.add_argument("--vllm-host", default="http://host.docker.internal:8000")
    ap.add_argument("--judge-model", help="local Ollama judge; must not belong to a compared model family")
    ap.add_argument("--metrics", nargs="+", default=["geval", "faithfulness"], choices=("geval", "faithfulness"))
    ap.add_argument("--allow-uncalibrated-judge", action="store_true",
                    help="score even if the judge fails the known-answer probes (plumbing tests only)")
    ap.add_argument("--force", nargs="+", default=[], choices=("geval", "faithfulness"),
                    help="re-judge these metrics even if a summary from the same judge exists")
    ap.add_argument("--calibrate-only", action="store_true", help="run the judge's known-answer probes and stop")
    ap.add_argument("--out", type=Path, default=OUT, help="results folder (synthetic runs: results/synthetic/four_way)")
    a = ap.parse_args(argv)
    globals()["OUT"] = a.out if a.out.is_absolute() else ROOT / a.out
    if a.work.resolve().is_relative_to(ROOT):
        ap.error("--work must be outside the repository (it holds patient-derived text)")
    if a.step == "generate" and not (a.model and a.variant):
        ap.error("generate needs --model and --variant")
    if a.step == "judge" and not a.judge_model:
        ap.error("judge needs --judge-model (the team has to agree a new judge; see docs/geval_judge_freeze.md)")
    {"prep": prep, "targets": targets, "generate": generate, "score": score, "judge": judge}[a.step](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
