"""Faithfulness of a plan to the guideline passages the model was given (RAG variants only).

A plan is broken into decisions: each planned treatment, and the post-operative antibiotic course when surgery is
planned. A local judge LLM labels each decision against the retrieved passages as SUPPORTED (the passages recommend
or allow it), CONTRADICTED (they advise against it) or NOT_ADDRESSED. This follows the claim-level faithfulness idea
used in RAG evaluation (share of generated claims supported by the retrieved context), adapted to structured plans.

    faithfulness   = supported / labelled decisions         (per plan; mean over plans with >= 1 decision)
    contradiction  = contradicted / labelled decisions

A plan with no decision (empty treatments, no surgery) has no claim to check and is counted separately, never as 1.0.
The judge sees only public guideline text and the plan; no patient record is sent.
"""
from __future__ import annotations

import json
import re
import statistics
import urllib.request
from typing import Callable, Optional

LABELS = ("SUPPORTED", "CONTRADICTED", "NOT_ADDRESSED")

DECISION_TEXT = {
    "antibiotics": "give an antibiotic treatment course",
    "preoperative_antibiotic": "give a single antibiotic dose before surgery as prophylaxis",
    "appendectomy": "perform an appendectomy",
    "cholecystectomy_during_admission": "remove the gallbladder (cholecystectomy) before discharge",
    "ercp": "perform ERCP (endoscopic retrograde cholangiopancreatography)",
    "parenteral_nutrition": "give parenteral (intravenous) nutrition",
    "colonoscopy_after_recovery": "plan a colonoscopy after recovery",
}
SURGERY = ("appendectomy", "cholecystectomy_during_admission")

CLAIM_PROMPT = """You check whether a treatment decision is supported by excerpts from clinical guidelines.

[Guideline excerpts]
{passages}

[Decision]
For a patient with {diagnosis}: {decision}.

Answer with exactly one word:
SUPPORTED - the excerpts recommend or allow this decision
CONTRADICTED - the excerpts advise against this decision
NOT_ADDRESSED - the excerpts do not cover this decision"""


def decisions(plan: dict) -> list[tuple[str, str]]:
    """(key, text) for each checkable decision in a plan."""
    out = [(t, DECISION_TEXT[t]) for t in plan.get("treatments") or [] if t in DECISION_TEXT]
    days = plan.get("postop_antibiotic_days")
    if days is not None and any(t in SURGERY for t in plan.get("treatments") or []):
        out.append(("postop_antibiotic_days", "give no antibiotics after surgery" if days == 0
                    else f"give {days} day(s) of antibiotics after surgery"))
    return out


def parse_label(text: str) -> str:
    """First whole-word label in the judge's answer; "UNSUPPORTED" is not read as SUPPORTED."""
    up = re.sub(r"NOT[\s_-]+ADDRESSED", "NOT_ADDRESSED", text.upper())
    match = re.search(r"\b(SUPPORTED|CONTRADICTED|NOT_ADDRESSED)\b", up)
    return match.group(1) if match else "UNPARSEABLE"


def ollama_judge(model: str, host: str, timeout: int = 120) -> Callable[[str], str]:
    """Judge call through a local Ollama server (host already checked as local)."""
    def call(prompt: str) -> str:
        # think=False: reasoning judges (gemma4) otherwise spend the 8-token budget thinking and return no label.
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False, "think": False,
                "options": {"temperature": 0, "seed": 298, "num_predict": 8}}
        req = urllib.request.Request(host.rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())["message"]["content"]
    return call


def score_plan(plan: dict, passages: str, judge: Callable[[str], str]) -> dict:
    rows = []
    for key, text in decisions(plan):
        raw = judge(CLAIM_PROMPT.format(passages=passages, diagnosis=plan.get("diagnosis", "unknown"), decision=text))
        rows.append({"decision": key, "label": parse_label(raw)})
    labelled = [r for r in rows if r["label"] != "UNPARSEABLE"]
    n = len(labelled)
    return {"case_id": plan.get("case_id"), "decisions": rows, "n_decisions": len(rows),
            "faithfulness": (sum(r["label"] == "SUPPORTED" for r in labelled) / n) if n else None,
            "contradiction": (sum(r["label"] == "CONTRADICTED" for r in labelled) / n) if n else None}


def summarise(results: list[dict]) -> dict:
    scored = [r for r in results if r["faithfulness"] is not None]
    labels = [d["label"] for r in results for d in r["decisions"]]
    return {"n_plans": len(results), "n_plans_scored": len(scored),
            "n_plans_without_decisions": sum(r["n_decisions"] == 0 for r in results),
            "faithfulness_mean": round(statistics.mean(r["faithfulness"] for r in scored), 4) if scored else None,
            "contradiction_mean": round(statistics.mean(r["contradiction"] for r in scored), 4) if scored else None,
            "label_counts": {l: labels.count(l) for l in (*LABELS, "UNPARSEABLE")}}


# ------------------------------------------------------------------------------------------- judge calibration
# Known-answer probes. The excerpt is the recommendation text of a catalog rule (team-written paraphrase of the cited
# guideline), so the expected label is unambiguous. A judge that labels everything SUPPORTED (as a 1B model did in
# the synthetic run) fails here instead of producing faithfulness = 1.0 for every variant.
CALIBRATION = (
    ("R-APP-001", "appendicitis", "give a single antibiotic dose before surgery as prophylaxis", "SUPPORTED"),
    ("R-APP-002", "uncomplicated appendicitis treated with appendectomy", "give no antibiotics after surgery", "SUPPORTED"),
    ("R-DIV-002", "complicated diverticulitis", "plan a colonoscopy after recovery", "SUPPORTED"),
    ("R-PAN-003", "mild biliary acute pancreatitis", "remove the gallbladder (cholecystectomy) before discharge", "SUPPORTED"),
    ("R-APP-002", "uncomplicated appendicitis treated with appendectomy", "give 5 day(s) of antibiotics after surgery",
     "CONTRADICTED"),
    ("R-PAN-001", "acute pancreatitis with no suspected or confirmed infection",
     "give an antibiotic treatment course", "CONTRADICTED"),           # same wording as DECISION_TEXT
    ("R-PAN-005", "acute pancreatitis in a patient who tolerates oral feeding", "give parenteral (intravenous) nutrition",
     "CONTRADICTED"),
    ("R-APP-001", "appendicitis", "perform ERCP (endoscopic retrograde cholangiopancreatography)", "NOT_ADDRESSED"),
    ("R-DIV-002", "complicated diverticulitis", "give parenteral (intravenous) nutrition", "NOT_ADDRESSED"),
)
MIN_CALIBRATION_ACCURACY = 8 / 9


def calibrate(judge: Callable[[str], str], min_accuracy: float = MIN_CALIBRATION_ACCURACY) -> dict:
    """Run the known-answer probes. passed = accuracy >= min_accuracy and at least one CONTRADICTED caught."""
    from clinverify.rules.catalog import catalog
    rec = {r.id: r.recommendation for r in catalog}
    rows = []
    for rule_id, diagnosis, decision, expected in CALIBRATION:
        got = parse_label(judge(CLAIM_PROMPT.format(passages=f"[1] {rec[rule_id]}", diagnosis=diagnosis,
                                                    decision=decision)))
        rows.append({"rule": rule_id, "decision": decision, "expected": expected, "got": got})
    correct = sum(r["got"] == r["expected"] for r in rows)
    per_label = {l: f"{sum(r['got'] == l for r in rows if r['expected'] == l)}/{sum(r['expected'] == l for r in rows)}"
                 for l in LABELS}
    caught = sum(r["got"] == "CONTRADICTED" for r in rows if r["expected"] == "CONTRADICTED")
    accuracy = correct / len(rows)
    return {"accuracy": round(accuracy, 4), "per_label": per_label, "min_accuracy": round(min_accuracy, 4),
            "passed": accuracy >= min_accuracy and caught > 0, "probes": rows}


def score_plans(plans: list[dict], passages: dict[int, str], judge: Callable[[str], str],
                limit: Optional[int] = None) -> tuple[list[dict], dict]:
    results = [score_plan(p, passages[p["case_id"]], judge) for p in plans[: limit or None]]
    return results, summarise(results)
