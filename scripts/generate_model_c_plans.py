"""Generate Model C plans (Model A + Z3 repair loop) on the validation split.

Safe, data-free check (fake model, invented IDs, no Ollama or patient records):
    python scripts/generate_model_c_plans.py --dry-run

Real validation run, reusing Model A's saved plans as round 0 (exact comparison, about 1/3 less GPU time):
    python scripts/generate_model_c_plans.py --initial-plans results/model_runs/model_a_qwen2.5_14b_val_seed298.jsonl

Score the result after each number of repair rounds (0 = Model A) with the existing scorer:
    python scripts/verify_model_plans.py --cohort validation --plans results/model_runs/model_c_..._round0.json
    python scripts/verify_model_plans.py --cohort validation --plans results/model_runs/model_c_..._round3.json

Validation only: the test split stays held out until the protocol freeze, as for Model A.
Writes a resumable .jsonl (every round per case: plans and rule IDs only, no record text), .metadata.json, and one
plan list per round (_round0.json ... _roundN.json). Changing settings in the same output directory is refused.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.eval.protocol import cohort_ids  # noqa: E402
from clinverify.models import model_a as A  # noqa: E402
from clinverify.models import model_c as C  # noqa: E402
from clinverify.rules.catalog import CATALOG_VERSION, catalog  # noqa: E402

_spec = importlib.util.spec_from_file_location("generate_model_a_cli", ROOT / "scripts/generate_model_a_plans.py")
GA = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(GA)

DRY_RUN_IDS = (-1, -2, -3)
# Invented facts for the dry run: -1 uncomplicated appendicitis, -2 complicated diverticulitis, -3 cholecystitis.
DRY_RUN_FACTS = {
    -1: {"pathology": "appendicitis", "facts": {"complicated": False}},
    -2: {"pathology": "diverticulitis", "facts": {"complicated": True, "low_risk": False}},
    -3: {"pathology": "cholecystitis", "facts": {}},
}


class FakeClient:
    """Scripted synthetic answers; never contacts a server or reads case records.
    Round 0 breaks one rule on cases -1 and -2; every repair answer fixes it."""
    model = "dry-run/fake-client"
    first = {-1: {"diagnosis": "appendicitis", "treatments": ["appendectomy", "preoperative_antibiotic"], "postop_antibiotic_days": 3},
             -2: {"diagnosis": "diverticulitis", "treatments": ["antibiotics"], "postop_antibiotic_days": None},
             -3: {"diagnosis": "cholecystitis", "treatments": ["cholecystectomy_during_admission"], "postop_antibiotic_days": None}}
    fixed = {-1: {"diagnosis": "appendicitis", "treatments": ["appendectomy", "preoperative_antibiotic"], "postop_antibiotic_days": 0},
             -2: {"diagnosis": "diverticulitis", "treatments": ["antibiotics", "colonoscopy_after_recovery"], "postop_antibiotic_days": None}}

    def digest(self):
        return "synthetic-fixed-plan-v1"

    @staticmethod
    def _case(text):
        return int(re.search(r"case (-?\d+)", text).group(1))

    def chat(self, system, user, **settings):
        return {"message": {"content": json.dumps(self.first[self._case(user)])}}

    def chat_messages(self, messages, **settings):
        return {"message": {"content": json.dumps(self.fixed[self._case(messages[1]["content"])])}}


def write_json(path: Path, value) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=1) + "\n")
    temp.replace(path)


def run(args, root: Path) -> int:
    if not 0 <= args.max_rounds <= 10:
        raise GA.ConfigurationError("--max-rounds must be between 0 and 10")
    if args.dry_run:
        ids, client = list(DRY_RUN_IDS), FakeClient()
        inputs = {h: "Synthetic fixture only; no patient data." for h in ids}
        facts, initial = DRY_RUN_FACTS, None
    else:
        if args.split_file is not None:
            ids = [int(h) for h in json.loads(args.split_file.read_text())["splits"]["val"]]
        else:
            ids = cohort_ids("validation", root)
        if args.limit is not None:
            ids = ids[: args.limit]
        try:
            host = A.local_ollama_host(args.ollama_host or "http://127.0.0.1:11434")
        except ValueError as err:
            raise GA.ConfigurationError(str(err)) from err
        client = C.RepairOllama(args.ollama_model, host=host)
        # Real runs start from a saved Model A run of the same model: round 0 is then exactly Model A, and every call
        # uses REPAIR_NUM_CTX (Ollama reloads the model whenever num_ctx changes, so mixing sizes per case is slow).
        if args.initial_plans is None:
            raise GA.ConfigurationError("--initial-plans is required: run generate_model_a_plans.py with the same model first")
        initial = {p["case_id"]: p for p in A.load_plans(args.initial_plans)}
        inputs, facts = None, None

    metadata = {"model": client.model, "model_digest": client.digest(), "prompt_sha256": C.prompt_sha256(),
                "seed": args.seed, "temperature": args.temperature, "top_p": GA.TOP_P, "max_new_tokens": GA.MAX_NEW_TOKENS,
                "max_rounds": args.max_rounds, "catalog_version": CATALOG_VERSION,
                "initial_plans_sha256": GA.sha256(args.initial_plans) if args.initial_plans and not args.dry_run else None}
    out = args.out if args.out is not None else root / "results/model_runs"
    if args.dry_run:
        out = out / "dry_run"
    out.mkdir(parents=True, exist_ok=True)
    stem = f"model_c_{re.sub(r'[^A-Za-z0-9_.-]', '_', client.model)}_val_seed{args.seed}"
    plans_path = out / (stem + ".jsonl")
    metadata_path = plans_path.with_suffix(".metadata.json")
    if metadata_path.exists() and json.loads(metadata_path.read_text()) != metadata:
        raise GA.ConfigurationError("existing run settings differ; refusing to mix generations (use another --out)")
    if plans_path.exists() and not metadata_path.exists():
        raise GA.ConfigurationError("existing JSONL lacks run metadata; refusing an unverified resume")

    if inputs is None:
        from clinverify.data.case_loader import load_case_facts
        inputs = GA.warehouse_inputs(ids, args.warehouse_db) if args.from_warehouse else GA.local_inputs(ids)
        facts = load_case_facts(ids)
    write_json(metadata_path, metadata)
    C.generate_plans(client, inputs, ids, facts, catalog, plans_path, initial_plans=initial, max_rounds=args.max_rounds,
                     seed=args.seed, temperature=args.temperature, top_p=GA.TOP_P, max_new_tokens=GA.MAX_NEW_TOKENS,
                     num_ctx=GA.NUM_CTX)

    rows = C.load_rows(plans_path)
    print("DRY RUN: synthetic plumbing check only, not model performance" if args.dry_run else "Local generation complete")
    print(f"Scheduled: {len(ids)}; usable cases: {sum(bool(r.get('rounds')) for r in rows)}")
    print("Verifier status after k repair rounds (k=0 is Model A):")
    for k in range(args.max_rounds + 1):
        path = plans_path.with_name(f"{stem}_round{k}.json")
        write_json(path, C.plans_at_round(rows, k))
        counts = {}
        for r in rows:
            if r.get("rounds"):
                s = r["rounds"][min(k, len(r["rounds"]) - 1)]["status"]
                counts[s] = counts.get(s, 0) + 1
        print(f"  round {k}: {dict(sorted(counts.items()))}  -> {path.name}")
    stops = {}
    for r in rows:
        stops[r.get("stopped") or "round0_failed"] = stops.get(r.get("stopped") or "round0_failed", 0) + 1
    print("Why each case stopped:", dict(sorted(stops.items())))
    print("Resumable JSONL:", plans_path)
    return 0


def main(argv=None, *, root: Path = ROOT):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=298)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--max-rounds", type=int, default=C.MAX_ROUNDS, help=f"repair attempts after round 0 (default {C.MAX_ROUNDS})")
    parser.add_argument("--initial-plans", type=Path, help="Model A .jsonl to use as round 0 (same seed and model)")
    parser.add_argument("--out", type=Path, help="output directory (default results/model_runs/)")
    parser.add_argument("--ollama-model", default="qwen2.5:14b")
    parser.add_argument("--ollama-host", default=None, help="local Ollama base URL (default http://127.0.0.1:11434)")
    parser.add_argument("--limit", type=int, help="only the first N validation cases")
    parser.add_argument("--split-file", type=Path, help="alternate split JSON (synthetic data); skips the frozen protocol split")
    parser.add_argument("--from-warehouse", action="store_true", help="read prompts from DuckDB mart.model_inputs")
    parser.add_argument("--warehouse-db", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="fake client and invented IDs; never loads real data")
    args = parser.parse_args(argv)
    try:
        return run(args, root)
    except GA.ConfigurationError as err:
        parser.error(str(err))
    except Exception as err:
        print(f"Generation stopped: {type(err).__name__}. No record text printed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
