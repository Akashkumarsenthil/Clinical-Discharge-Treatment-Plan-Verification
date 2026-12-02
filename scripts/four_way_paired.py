"""Paired McNemar tests for the four-way comparison (aggregates only, no patient text).

    python scripts/four_way_paired.py --runs results/model_runs/four_way --out docs/four_way_mcnemar.json

For every model it compares, on the same 460 validation cases: base vs +RAG, base vs +FT, +FT vs +RAG+FT and
+RAG vs +RAG+FT, for diagnosis accuracy and Z3 checked acceptance (covered cases only, see eval/paired.py). Inputs are
the scored per-case files `four_way.py score` writes (<model>/<variant>.scored.json, gitignored). With many tests, some p-values fall below 0.05 by
chance, so the output also gives Holm-adjusted p-values within each outcome.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.eval.paired import OUTCOMES, paired_test  # noqa: E402
from clinverify.eval.protocol import cohort_ids  # noqa: E402

PAIRS = (("base", "rag"), ("base", "ft"), ("ft", "rag_ft"), ("rag", "rag_ft"))


def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, default=ROOT / "results/model_runs/four_way")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    ids = cohort_ids("validation")
    rows = []
    for model_dir in sorted(p for p in a.runs.iterdir() if p.is_dir()):
        for va, vb in PAIRS:
            fa, fb = model_dir / f"{va}.scored.json", model_dir / f"{vb}.scored.json"
            if not (fa.exists() and fb.exists()):
                continue
            run_a, run_b = json.loads(fa.read_text()), json.loads(fb.read_text())
            for outcome in OUTCOMES:
                rows.append({"model": model_dir.name, "a": va, "b": vb, **paired_test(run_a, run_b, outcome, ids)})
    for outcome in OUTCOMES:
        sel = [r for r in rows if r["outcome"] == outcome]
        for r, adj in zip(sel, holm([r["p_value_exact"] for r in sel])):
            r["p_holm"] = adj
    a.out.write_text(json.dumps({"cohort": "validation", "n_tests": len(rows), "tests": rows}, indent=1) + "\n")
    for r in rows:
        print(f"{r['model']:34} {r['a']:>6} vs {r['b']:<6} {r['outcome']:18} {r['rate_a']:.3f} -> {r['rate_b']:.3f} "
              f"(+{r['only_b']}/-{r['only_a']}) p={r['p_value_exact']:.4f} holm={r['p_holm']:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
