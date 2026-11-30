"""Model C: LLM generation with the Z3 verifier in the loop (LLM-Modulo, Kambhampati et al. 2024).

Round 0 is a Model A plan: same system prompt, record text, schema and seed (or Model A's saved plan, read from its
.jsonl, so the comparison is exact). Round 0 equals Model A only where Model A produced a plan: a case Model A failed
on is generated fresh, so report how many such cases a run has before comparing round 0 with Model A. The plan is verified against the rule catalog using the record's case facts. If it
breaks a clinical rule, the rule IDs and violation messages go back to the model as a new chat turn and it rewrites the
plan. This repeats until no clinical rule is violated or `max_rounds` repairs have been tried.

Design choices, fixed before any run:
  * The diagnosis is locked after round 0. Repair may change only the treatments and post-op antibiotic days. Without
    the lock the model could escape a rule by switching to a diagnosis no rule covers, which would inflate acceptance.
  * The scope guard (R-GEN-*) is never fed back, for the same reason: its message invites a diagnosis change.
  * Only rule IDs and violation messages go back. The model never sees the case facts or the rule logic. A message can
    imply a fact (for example "uncomplicated appendicitis"); that is the intended verifier feedback of Model C.
  * Unknown (inconclusive) rules give no feedback: no edit to the plan can settle a fact the record lacks.
  * Advisory violations are fed back as well (they are guideline findings), but they never change the verdict.
  * Every round is kept, so the same run can be scored after 0, 1, 2, ... repairs (`plans_at_round`).
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

from clinverify.data.case_loader import plan_from_model_output
from clinverify.models import model_a as A
from clinverify.verifier.z3_verifier import verify

MAX_ROUNDS = 3                 # repair attempts after round 0
REPAIR_NUM_CTX = 10240         # room for the extra chat turns on top of Model A's 8,192-token record budget

REPAIR_TEMPLATE = """A rule checker compared your plan with published clinical guidelines and found these problems:

{problems}

Revise the plan so that it fixes these problems. Keep the diagnosis {diagnosis}. Change only what is needed.
Return the JSON plan."""


def prompt_sha256() -> str:
    """Hash of everything fixed in Model C's prompts (Model A's prompt plus the repair template and settings)."""
    fixed = {"model_a": A.prompt_sha256(), "repair": REPAIR_TEMPLATE, "repair_num_ctx": REPAIR_NUM_CTX,
             "diagnosis_locked": True, "scope_guard_fed_back": False}
    return hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest()


def locked_schema(diagnosis: str) -> dict:
    """Model A's plan schema with the diagnosis fixed to one value."""
    schema = copy.deepcopy(A.PLAN_SCHEMA)
    schema["properties"]["diagnosis"]["enum"] = [diagnosis]
    return schema


def feedback_rules(result) -> list[str]:
    """Violated rules that are fed back: every violation except the scope guard."""
    return [r for r in result.violated if not r.startswith("R-GEN-")]


def repair_message(result, diagnosis: str) -> str:
    problems = "\n".join(f"- {rid}: {result.messages[rid]}" for rid in feedback_rules(result))
    return REPAIR_TEMPLATE.format(problems=problems, diagnosis=diagnosis)


def _plan_json(plan: dict) -> str:
    return json.dumps({k: plan[k] for k in ("diagnosis", "treatments", "postop_antibiotic_days")})


class RepairOllama(A.Ollama):
    """Model A's local Ollama client plus multi-turn chat for the repair rounds."""

    def chat_messages(self, messages: list[dict], *, seed: int, temperature: float, top_p: float, max_new_tokens: int,
                      num_ctx: int, schema: dict) -> dict:
        return self._post("/api/chat", {
            "model": self.model, "stream": False, "format": schema, "keep_alive": "30m", "messages": messages,
            "options": {"seed": seed, "temperature": temperature, "top_p": top_p, "num_predict": max_new_tokens,
                        "num_ctx": num_ctx},
        })


def repair_case(client, case_id: int, record: str, case_facts: dict[int, dict], rules, *, initial: Optional[dict] = None,
                max_rounds: int = MAX_ROUNDS, seed: int = 298, temperature: float = 0.0, top_p: float = 1.0,
                max_new_tokens: int = 256, num_ctx: int = 8192) -> dict:
    """Generate (or take `initial`), verify, and repair one case.

    Returns {"case_id", "plan" (the final plan), "rounds": [...], "stopped": reason}. Each round records the plan, the
    verifier status, the violated rule IDs and the rule IDs fed back; no record text. Raises ValueError (or
    json.JSONDecodeError / KeyError) when round 0 is not a usable plan, as Model A does.
    """
    rules = list(rules)
    user = A.USER_TEMPLATE.format(case_id=case_id, record=record)
    if initial is None:
        resp = client.chat(A.SYSTEM_PROMPT, user, seed=seed, temperature=temperature, top_p=top_p,
                           max_new_tokens=max_new_tokens, num_ctx=num_ctx, schema=A.PLAN_SCHEMA)
        plan = A.parse_plan(case_id, resp["message"]["content"])
    else:
        plan = dict(initial)
    diagnosis = plan["diagnosis"]
    schema = locked_schema(diagnosis)
    messages = [{"role": "system", "content": A.SYSTEM_PROMPT}, {"role": "user", "content": user}]
    rounds, stopped = [], "max_rounds"
    for rnd in range(max_rounds + 1):
        res = verify(plan_from_model_output(plan, case_facts), rules)
        fed = feedback_rules(res)
        rounds.append({"round": rnd, "plan": plan, "status": res.status, "violated": list(res.violated),
                       "inconclusive": list(res.inconclusive), "fed_back": fed})
        if not fed:
            stopped = "no_clinical_violation"
            break
        if rnd == max_rounds:
            break
        messages += [{"role": "assistant", "content": _plan_json(plan)},
                     {"role": "user", "content": repair_message(res, diagnosis)}]
        try:
            resp = client.chat_messages(messages, seed=seed, temperature=temperature, top_p=top_p,
                                        max_new_tokens=max_new_tokens, num_ctx=REPAIR_NUM_CTX, schema=schema)
            new = A.parse_plan(case_id, resp["message"]["content"])
            if new["diagnosis"] != diagnosis:
                raise ValueError("repair changed the locked diagnosis")
            plan_from_model_output(new, case_facts)           # reject a repair the verifier cannot read
        except (ValueError, KeyError, json.JSONDecodeError):
            stopped = "repair_unparseable"                    # keep the last verified plan
            break
        plan = new
    return {"case_id": int(case_id), "plan": rounds[-1]["plan"], "rounds": rounds, "stopped": stopped}


def generate_plans(client, inputs: dict[int, str], case_ids: Iterable[int], case_facts: dict[int, dict], rules,
                   out_jsonl: Path, *, initial_plans: Optional[dict[int, dict]] = None, max_rounds: int = MAX_ROUNDS,
                   seed: int = 298, temperature: float = 0.0, top_p: float = 1.0, max_new_tokens: int = 256,
                   num_ctx: int = 8192, progress_every: int = 25) -> pd.DataFrame:
    """Run Model C over a cohort, appending one line per case to `out_jsonl` so an interrupted run resumes.

    With `initial_plans` ({case_id: Model A plan}) round 0 is Model A's saved plan; a case Model A failed to produce
    is generated fresh. A case whose round 0 fails is written with plan None and counts as a missing output.
    Returns a log frame (case_id, ok, error, rounds, stopped, seconds); no patient text.
    """
    out_jsonl = Path(out_jsonl)
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["case_id"] for l in out_jsonl.read_text().splitlines() if l.strip()} if out_jsonl.exists() else set()
    todo = [int(h) for h in case_ids if int(h) not in done]
    rows, t_start = [], time.perf_counter()
    with out_jsonl.open("a") as fh:
        for i, h in enumerate(todo, 1):
            t0 = time.perf_counter()
            row = {"case_id": h, "ok": False, "error": None, "rounds": 0, "stopped": None}
            try:
                out = repair_case(client, h, inputs[h], case_facts, rules,
                                  initial=(initial_plans or {}).get(h), max_rounds=max_rounds, seed=seed,
                                  temperature=temperature, top_p=top_p, max_new_tokens=max_new_tokens, num_ctx=num_ctx)
                fh.write(json.dumps(out) + "\n")
                row.update(ok=True, rounds=len(out["rounds"]) - 1, stopped=out["stopped"])
            except (ValueError, KeyError, json.JSONDecodeError) as err:
                row["error"] = type(err).__name__            # message may quote model text; keep only the type
                fh.write(json.dumps({"case_id": h, "plan": None, "error": row["error"]}) + "\n")
            fh.flush()
            row["seconds"] = time.perf_counter() - t0
            rows.append(row)
            if progress_every and i % progress_every == 0:
                rate = (time.perf_counter() - t_start) / i
                print(f"{i}/{len(todo)} cases, {rate:.1f} s/case, about {rate * (len(todo) - i) / 60:.0f} min left")
    return pd.DataFrame(rows)


def load_rows(out_jsonl: Path) -> list[dict]:
    return [json.loads(l) for l in Path(out_jsonl).read_text().splitlines() if l.strip()]


def plans_at_round(rows: list[dict], k: int) -> list[dict]:
    """The plan each case had after k repair rounds (its last plan if it stopped earlier). k=0 is Model A.
    Failed cases are left out, as missing outputs. The list is what scripts/verify_model_plans.py expects."""
    out = []
    for r in rows:
        if r.get("rounds"):
            out.append(r["rounds"][min(k, len(r["rounds"]) - 1)]["plan"])
    return out
