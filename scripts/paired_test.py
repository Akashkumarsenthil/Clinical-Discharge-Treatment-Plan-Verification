"""Paired McNemar test between two scored runs on the same cases (aggregates only, no patient text).

    python scripts/paired_test.py --a results/model_runs/run_A.json --b results/model_runs/run_E.json --outcome checked_acceptance

Inputs are the per-run result files written by scripts/verify_model_plans.py (they contain per_case). Both runs must
be on the same cohort; pass --cohort validation or test to fix it to the frozen split.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.eval.paired import OUTCOMES, paired_test  # noqa: E402
from clinverify.eval.protocol import cohort_ids  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True, type=Path, help="result file of model A")
    ap.add_argument("--b", required=True, type=Path, help="result file of model B")
    ap.add_argument("--outcome", choices=OUTCOMES, default="checked_acceptance")
    ap.add_argument("--cohort", choices=("validation", "test"), help="fix the cohort to the frozen split")
    args = ap.parse_args(argv)
    run_a, run_b = (json.loads(p.read_text()) for p in (args.a, args.b))
    ids = cohort_ids(args.cohort) if args.cohort else None
    print(json.dumps(paired_test(run_a, run_b, args.outcome, ids), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
