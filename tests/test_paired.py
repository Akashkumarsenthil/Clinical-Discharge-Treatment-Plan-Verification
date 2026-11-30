"""Paired McNemar test on synthetic per-case results (no patient data)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from clinverify.eval.paired import exact_mcnemar_p, paired_test

ACC, NOT = "accepted_with_decided_blocking_clinical_check", "insufficient_information"


def row(h, dx=True, checked=ACC):
    return {"case_id": h, "diagnosis_correct": dx, "checked_treatment_evaluation_status": checked}


def test_exact_p_values():
    assert exact_mcnemar_p(0, 0) == 1.0
    assert exact_mcnemar_p(5, 5) == 1.0
    assert exact_mcnemar_p(0, 6) == pytest.approx(2 / 64)          # 2 * 0.5**6
    assert exact_mcnemar_p(10, 0) == pytest.approx(2 / 1024)


def test_counts_discordant_pairs_on_covered_cases_only():
    a = {"per_case": [row(1), row(2), row(3, checked=NOT), row(4, checked="unsupported")]}
    b = {"per_case": [row(1), row(2, checked=NOT), row(3), row(4, checked="unsupported")]}
    out = paired_test(a, b, "checked_acceptance")
    assert out["n_cases"] == 3                                        # case 4 (cholecystitis) is not covered
    assert (out["both"], out["only_a"], out["only_b"], out["neither"]) == (1, 1, 1, 0)
    assert out["p_value_exact"] == 1.0


def test_missing_output_counts_as_failure_and_diagnosis_uses_every_case():
    a = {"per_case": [row(1), row(2), row(3, dx=False)]}
    b = {"per_case": [row(1)]}                                          # cases 2 and 3 missing in B
    out = paired_test(a, b, "diagnosis", case_ids=[1, 2, 3])
    assert out["n_cases"] == 3 and out["only_a"] == 1 and out["neither"] == 1
    assert out["rate_a"] == pytest.approx(2 / 3) and out["rate_b"] == pytest.approx(1 / 3)


def test_case_missing_from_both_runs_is_refused_for_checked_acceptance():
    with pytest.raises(ValueError, match="missing from both"):
        paired_test({"per_case": [row(1)]}, {"per_case": [row(1)]}, "checked_acceptance", case_ids=[1, 2])
