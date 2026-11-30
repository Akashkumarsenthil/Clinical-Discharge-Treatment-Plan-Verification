"""Model C repair loop: fake clients, invented IDs and the real v2.1 catalog. No Ollama, no patient data."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.models import model_c as C  # noqa: E402
from clinverify.rules.catalog import catalog  # noqa: E402

FACTS = {1: {"pathology": "appendicitis", "facts": {"complicated": False}},
         2: {"pathology": "cholecystitis", "facts": {}}}
BAD = {"diagnosis": "appendicitis", "treatments": ["appendectomy", "preoperative_antibiotic"], "postop_antibiotic_days": 3}
GOOD = {**BAD, "postop_antibiotic_days": 0}


class Scripted:
    """Round 0 answer, then one answer per repair call; records every repair request."""
    model = "fake"

    def __init__(self, first, repairs):
        self.first, self.repairs, self.calls = first, list(repairs), []

    def chat(self, system, user, **kw):
        return {"message": {"content": json.dumps(self.first)}}

    def chat_messages(self, messages, **kw):
        self.calls.append({"messages": messages, **kw})
        return {"message": {"content": self.repairs.pop(0) if isinstance(self.repairs[0], str) else json.dumps(self.repairs.pop(0))}}


def test_one_repair_fixes_the_broken_rule():
    client = Scripted(BAD, [GOOD])
    out = C.repair_case(client, 1, "record", FACTS, catalog)
    assert [r["status"] for r in out["rounds"]] == ["violated", "valid"]
    assert out["rounds"][0]["fed_back"] == ["R-APP-002"]
    assert out["plan"]["postop_antibiotic_days"] == 0 and out["stopped"] == "no_clinical_violation"
    call = client.calls[0]
    assert call["schema"]["properties"]["diagnosis"]["enum"] == ["appendicitis"]      # diagnosis locked
    assert "R-APP-002" in call["messages"][-1]["content"] and call["messages"][-2]["role"] == "assistant"
    assert "complicated" not in json.dumps(call["messages"][:2])                       # facts never in the prompt


def test_scope_guard_is_never_fed_back():
    client = Scripted({"diagnosis": "cholecystitis", "treatments": [], "postop_antibiotic_days": None}, [])
    out = C.repair_case(client, 2, "record", FACTS, catalog)
    assert out["rounds"][0]["violated"] == ["R-GEN-001"] and out["rounds"][0]["fed_back"] == []
    assert client.calls == [] and len(out["rounds"]) == 1


def test_stops_after_max_rounds_and_keeps_every_round():
    client = Scripted(BAD, [BAD, BAD])
    out = C.repair_case(client, 1, "record", FACTS, catalog, max_rounds=2)
    assert len(out["rounds"]) == 3 and out["stopped"] == "max_rounds" and len(client.calls) == 2
    assert len(client.calls[1]["messages"]) == 6                                        # conversation grows each round


def test_unparseable_or_diagnosis_changing_repair_keeps_last_plan():
    for answer in ["not json", {**GOOD, "diagnosis": "pancreatitis"}]:
        out = C.repair_case(Scripted(BAD, [answer]), 1, "record", FACTS, catalog)
        assert out["stopped"] == "repair_unparseable" and out["plan"] == {**BAD, "case_id": 1}


def test_initial_plan_skips_round0_generation_and_rounds_are_scorable(tmp_path):
    class NoRound0(Scripted):
        def chat(self, *a, **kw):
            raise AssertionError("round 0 must come from the saved Model A plan")
    path = tmp_path / "c.jsonl"
    C.generate_plans(NoRound0(None, [GOOD]), {1: "r", 2: "r"}, [1, 2], FACTS, catalog, path,
                     initial_plans={1: {**BAD, "case_id": 1},
                                    2: {"case_id": 2, "diagnosis": "cholecystitis", "treatments": [], "postop_antibiotic_days": None}})
    rows = C.load_rows(path)
    assert [p["postop_antibiotic_days"] for p in C.plans_at_round(rows, 0) if p["case_id"] == 1] == [3]   # = Model A
    assert [p["postop_antibiotic_days"] for p in C.plans_at_round(rows, 1) if p["case_id"] == 1] == [0]
    C.generate_plans(NoRound0(None, []), {}, [1, 2], FACTS, catalog, path)            # resume: nothing left to do
    assert len(C.load_rows(path)) == 2


def test_cli_dry_run(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("generate_model_c_cli", ROOT / "scripts/generate_model_c_plans.py")
    G = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(G)
    assert G.main(["--dry-run", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "round 0: {'violated': 3}" in out and "round 1: {'valid': 2, 'violated': 1}" in out
    assert (tmp_path / "dry_run/model_c_dry-run_fake-client_val_seed298_round3.json").exists()
