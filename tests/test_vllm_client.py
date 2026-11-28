"""vLLM client: request shape and safety rules, with a fake transport. No server, GPU or patient data."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.models import model_a as A, model_c as C  # noqa: E402
from clinverify.models.vllm_client import VLLM, grammar_schema, model_dir_digest, thinking_setting  # noqa: E402
from clinverify.rules.catalog import catalog  # noqa: E402


def fake(client, answers):
    sent = []

    def post(path, body):
        sent.append(body)
        return {"choices": [{"message": {"content": json.dumps(answers.pop(0))}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
    client._post = post
    return sent


def test_grammar_schema_drops_only_unique_items():
    g = grammar_schema(A.PLAN_SCHEMA)
    assert "uniqueItems" not in json.dumps(g) and "uniqueItems" in json.dumps(A.PLAN_SCHEMA)   # original untouched
    assert g["properties"]["treatments"]["items"]["enum"] == A.PLAN_SCHEMA["properties"]["treatments"]["items"]["enum"]


def test_thinking_switch_only_for_hybrid_models():
    assert thinking_setting("Qwen3.5-9B") is False and thinking_setting("granite-4.2-8b") is False
    assert thinking_setting("Ministral-3-8B-Instruct-2512-BF16") is None and thinking_setting("Llama-3.1-8B-Instruct") is None
    plan = {"diagnosis": "appendicitis", "treatments": [], "postop_antibiotic_days": None}
    for name, expect in (("Qwen3.5-9B", {"enable_thinking": False}), ("Ministral-3-8B", None)):
        c = VLLM(name, digest="d", thinking=thinking_setting(name))
        sent = fake(c, [plan])
        c.chat("s", "u", seed=298, temperature=0.0, top_p=1.0, max_new_tokens=64, schema=A.PLAN_SCHEMA)
        assert sent[0].get("chat_template_kwargs") == expect
        assert sent[0]["seed"] == 298 and sent[0]["temperature"] == 0.0 and sent[0]["model"] == name


def test_remote_host_refused():
    with pytest.raises(ValueError):
        VLLM("m", "http://example.com:8000", digest="d")


def test_model_c_runs_on_the_vllm_client():
    c = VLLM("m", digest="d")
    bad = {"diagnosis": "appendicitis", "treatments": ["appendectomy", "preoperative_antibiotic"], "postop_antibiotic_days": 3}
    sent = fake(c, [bad, {**bad, "postop_antibiotic_days": 0}])
    out = C.repair_case(c, 1, "record", {1: {"pathology": "appendicitis", "facts": {"complicated": False}}}, catalog)
    assert [r["status"] for r in out["rounds"]] == ["violated", "valid"]
    assert sent[1]["response_format"]["json_schema"]["schema"]["properties"]["diagnosis"]["enum"] == ["appendicitis"]


def test_model_dir_digest_changes_with_config(tmp_path):
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "weights.safetensors").write_text("ignored")
    d1 = model_dir_digest(tmp_path)
    (tmp_path / "config.json").write_text('{"a": 1}')
    assert model_dir_digest(tmp_path) != d1
