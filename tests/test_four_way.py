"""Four-way comparison helpers and the faithfulness metric. No server, GPU or patient data."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
spec = importlib.util.spec_from_file_location("four_way_cli", ROOT / "scripts/four_way.py")
FW = importlib.util.module_from_spec(spec)
spec.loader.exec_module(FW)

from clinverify.eval import faithfulness as F  # noqa: E402
from clinverify.eval.geval import CRITERIA as FW_CRITERIA  # noqa: E402
from clinverify.models.training_data import plan_target  # noqa: E402
from clinverify.plan import DIAGNOSES  # noqa: E402


def test_old_geval_rows_get_a_fallback_count_and_summaries_are_recomputed(tmp_path):
    rows = [{"case_id": "a", "geval_composite": 3.0, "geval_error": "Unparseable score for safety: 'x'"},
            {"case_id": "b", "geval_composite": 4.0, "geval_error": None},
            {"case_id": "c", "geval_composite": 2.0, "geval_error": "<urlopen error [Errno 101]>"},
            {"case_id": "d", "geval_composite": 5.0, "geval_n_fallback": 2}]
    for r in rows:
        r["geval_scores"] = {c: int(r["geval_composite"]) for c in FW_CRITERIA}
    assert [FW.with_fallback_count(r)["geval_n_fallback"] for r in rows] == [1, 0, 0, 2]
    FW.write_json(tmp_path / "base.geval.json", rows)
    FW.resummarise_geval(tmp_path / "base", "gemma4:31b")
    s = FW.json.loads((tmp_path / "base.geval.summary.json").read_text())
    assert (s["n"], s["n_with_fallback"], s["n_fallback_scores"], s["n_with_error"], s["judge"]) == \
        (4, 2, 3, 2, "gemma4:31b")


def test_force_accepts_only_judged_metrics():
    with pytest.raises(SystemExit):                              # argparse rejects an unknown metric
        FW.main(["judge", "--judge-model", "gemma4:31b", "--force", "accuracy"])


def test_templates_cover_every_diagnosis_and_pass_the_training_validator():
    assert set(FW.FT_TEMPLATES) == set(DIAGNOSES)
    for dx, t in FW.FT_TEMPLATES.items():
        plan_target({"diagnosis": dx, **t})                  # raises if the training package would refuse it


@pytest.mark.parametrize("judge, conflict", [("gemma4:31b", None), ("qwen2.5:32b", "qwen"), ("llama3.1:8b", "llama"),
                                             ("granite4.2:8b", "granite"), ("ministral-3:8b", "ministral"),
                                             ("mistral-small:24b", "mistral")])
def test_judge_must_not_be_a_compared_family(judge, conflict):
    assert FW.judge_conflict(judge) == conflict


def test_wilson_matches_reported_values():
    assert FW.wilson(408, 460) == [0.8548, 0.9127]                     # Model A accuracy 88.7% [85.5-91.3]
    assert FW.wilson(0, 0) == [None, None]


def test_macro_f1_counts_missing_predictions_as_wrong():
    truth = {1: "appendicitis", 2: "pancreatitis"}
    assert FW.macro_f1(truth, {1: "appendicitis", 2: "pancreatitis"}) == 0.5   # 2 of 4 classes absent -> F1 0
    assert FW.macro_f1(truth, {1: "appendicitis"}) == 0.25


def test_decisions_include_postop_days_only_with_surgery():
    keys = lambda p: [k for k, _ in F.decisions(p)]
    assert keys({"treatments": ["appendectomy"], "postop_antibiotic_days": 0}) == ["appendectomy", "postop_antibiotic_days"]
    assert keys({"treatments": ["antibiotics"], "postop_antibiotic_days": 3}) == ["antibiotics"]
    assert keys({"treatments": [], "postop_antibiotic_days": None}) == []


@pytest.mark.parametrize("raw, label", [("SUPPORTED", "SUPPORTED"), ("contradicted.", "CONTRADICTED"),
                                        ("Not addressed", "NOT_ADDRESSED"), ("maybe", "UNPARSEABLE"),
                                        ("UNSUPPORTED", "UNPARSEABLE"), ("Unsupported, so CONTRADICTED", "CONTRADICTED")])
def test_parse_label(raw, label):
    assert F.parse_label(raw) == label


def test_faithfulness_scoring_and_summary():
    answers = iter(["SUPPORTED", "CONTRADICTED", "SUPPORTED"])
    plan = {"case_id": 7, "diagnosis": "appendicitis", "treatments": ["appendectomy", "antibiotics"],
            "postop_antibiotic_days": 5}
    res, summ = F.score_plans([plan, {"case_id": 8, "diagnosis": "pancreatitis", "treatments": [],
                                      "postop_antibiotic_days": None}],
                              {7: "passages", 8: "passages"}, lambda prompt: next(answers))
    assert res[0]["faithfulness"] == pytest.approx(2 / 3) and res[0]["contradiction"] == pytest.approx(1 / 3)
    assert res[1]["faithfulness"] is None                                  # no decision: not counted as 1.0
    assert summ["n_plans_scored"] == 1 and summ["n_plans_without_decisions"] == 1
    assert summ["label_counts"]["SUPPORTED"] == 2


def test_calibration_probes_use_the_same_decision_wording_as_real_plans():
    assert {decision for _, _, decision, _ in F.CALIBRATION} <= set(F.DECISION_TEXT.values()) | {
        "give no antibiotics after surgery", "give 5 day(s) of antibiotics after surgery"}


def test_calibration_rejects_a_yes_judge_and_accepts_a_correct_one():
    assert F.calibrate(lambda prompt: "SUPPORTED")["passed"] is False      # what the 1B judge did on synthetic data

    def oracle(prompt):
        for _, dx, decision, expected in F.CALIBRATION:
            if f"For a patient with {dx}: {decision}." in prompt:
                return expected
        raise AssertionError("probe not found")
    cal = F.calibrate(oracle)
    assert cal["passed"] and cal["accuracy"] == 1.0
    assert {r["expected"] for r in cal["probes"]} == set(F.LABELS)


def test_plan_text_is_readable():
    assert "not applicable" in FW.plan_text({"diagnosis": "pancreatitis", "treatments": [], "postop_antibiotic_days": None})


def test_work_dir_inside_repo_refused():
    with pytest.raises(SystemExit):
        FW.main(["score", "--work", str(ROOT / "results")])
