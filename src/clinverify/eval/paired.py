"""Paired comparison of two models on the same cases: exact McNemar test from the scorer's per-case results.

Both inputs are result files written by scripts/verify_model_plans.py (or the `verify_model_plans` summary dict) for
the SAME cohort. Only the cases where the two models disagree carry information: b = A succeeds and B fails,
c = A fails and B succeeds. The exact two-sided p-value is the binomial test of b against b + c at 0.5.

Outcomes:
  diagnosis           diagnosis_correct, over every case in the cohort
  checked_acceptance  accepted with a decided blocking clinical check, over covered (non-cholecystitis) cases only;
                      this is the primary automatic metric (docs/metrics.md)
A case one run lacks (missing output) counts as a failure for that run, as in the scorer.
"""
from __future__ import annotations

from math import comb

ACCEPTED = "accepted_with_decided_blocking_clinical_check"
OUTCOMES = ("diagnosis", "checked_acceptance")


def _success(row: dict, outcome: str) -> bool:
    if outcome == "diagnosis":
        return bool(row.get("diagnosis_correct"))
    return row.get("checked_treatment_evaluation_status") == ACCEPTED


def exact_mcnemar_p(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value (binomial, p = 0.5). 1.0 when there are no discordant cases."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def paired_test(run_a: dict, run_b: dict, outcome: str, case_ids=None) -> dict:
    """Compare two scored runs case by case. `case_ids` (optional) fixes the cohort; otherwise both runs' cases."""
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of {OUTCOMES}")
    a = {r["case_id"]: r for r in run_a["per_case"]}
    b_rows = {r["case_id"]: r for r in run_b["per_case"]}
    ids = set(case_ids) if case_ids is not None else set(a) | set(b_rows)
    if outcome == "checked_acceptance":
        # covered cases only; the reference pathology decides coverage, so both runs agree on it
        covered = {h for h in ids
                   if (a.get(h) or b_rows.get(h) or {}).get("checked_treatment_evaluation_status", "unsupported") != "unsupported"}
        unknown = {h for h in ids if h not in a and h not in b_rows}
        if unknown:
            raise ValueError(f"{len(unknown)} cohort cases are missing from both runs; coverage cannot be decided")
        ids = covered
    both = only_a = only_b = neither = 0
    for h in ids:
        sa = h in a and _success(a[h], outcome)
        sb = h in b_rows and _success(b_rows[h], outcome)
        both += sa and sb
        only_a += sa and not sb
        only_b += sb and not sa
        neither += not sa and not sb
    n = len(ids)
    return {"outcome": outcome, "n_cases": n, "rate_a": (both + only_a) / n if n else None,
            "rate_b": (both + only_b) / n if n else None, "both": both, "only_a": only_a, "only_b": only_b,
            "neither": neither, "discordant": only_a + only_b, "p_value_exact": exact_mcnemar_p(only_a, only_b)}
