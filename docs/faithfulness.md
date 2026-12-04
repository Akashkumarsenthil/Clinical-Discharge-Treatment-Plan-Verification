# Claim-level faithfulness (RAG variants only)

**Module:** [`src/clinverify/eval/faithfulness.py`](../src/clinverify/eval/faithfulness.py)  
**Applies to:** the +RAG and +RAG+FT variants, that is, plans generated with guideline retrieval.

## What it measures

A plan is broken into **decisions**: each planned treatment (appendectomy, antibiotics, ERCP, …) and the post-operative antibiotic course when surgery is planned. A local judge LLM labels each decision against the guideline passages that were retrieved for that case:

| Label | Meaning |
|---|---|
| `SUPPORTED` | The passages recommend or allow this decision |
| `CONTRADICTED` | The passages advise against this decision |
| `NOT_ADDRESSED` | The passages do not cover this decision |

Two metrics per plan (and as means over plans):

```
faithfulness   = SUPPORTED / labelled decisions
contradiction  = CONTRADICTED / labelled decisions
```

A plan with no checkable decision is counted separately (never as 1.0 faithfulness).

This follows the claim-level faithfulness idea from RAG evaluation, adapted to structured clinical plans. The judge sees **only public guideline text and the plan** — no patient record is sent.

## Usage

```python
from clinverify.eval.faithfulness import ollama_judge, score_plans, calibrate

judge = ollama_judge("gemma4:31b", host="http://127.0.0.1:11434")

# Calibrate before scoring (required)
cal = calibrate(judge)
assert cal["passed"], f"Judge failed calibration: {cal}"

results, summary = score_plans(plans, passages, judge)
print(summary)
```

Where:
- `plans` — list of plan dicts (`case_id`, `diagnosis`, `treatments`, `postop_antibiotic_days`)
- `passages` — `{case_id: str}` of retrieved guideline text per case

## Judge calibration

Before scoring any variant, run the 9 known-answer probes. A judge passes if:
- Accuracy ≥ 8/9 on the probes, **and**
- At least one `CONTRADICTED` case is correctly caught

This catches judges that label everything `SUPPORTED` (a 1B model did this in a synthetic run, producing faithfulness = 1.0 for every variant).

```bash
PYTHONPATH=src python - <<'EOF'
from clinverify.eval.faithfulness import ollama_judge, calibrate
import json
j = ollama_judge("gemma4:31b", host="http://127.0.0.1:11434")
print(json.dumps(calibrate(j), indent=1))
EOF
```

The probes use the team-written recommendation text from the rule catalog as the guideline excerpt, so expected labels are unambiguous.

## Decisions checked

| Treatment key | Decision text sent to judge |
|---|---|
| `antibiotics` | give an antibiotic treatment course |
| `preoperative_antibiotic` | give a single antibiotic dose before surgery as prophylaxis |
| `appendectomy` | perform an appendectomy |
| `cholecystectomy_during_admission` | remove the gallbladder (cholecystectomy) before discharge |
| `ercp` | perform ERCP (endoscopic retrograde cholangiopancreatography) |
| `parenteral_nutrition` | give parenteral (intravenous) nutrition |
| `colonoscopy_after_recovery` | plan a colonoscopy after recovery |
| `postop_antibiotic_days` (surgery cases) | give N day(s) of antibiotics after surgery |

## Circularity caveat

The RAG corpus is public guideline text that the rule catalog already cites (WSES, ACG, ILATAM, etc.). Faithfulness against retrieved passages therefore measures alignment with the **same source family** as the verifier rules. A plan can be both faithful to the passages and Z3-valid for the same underlying reason. Do not interpret high faithfulness as evidence of generalization beyond this guideline set.

## Results

**Status: pending.** The four-way comparison ([`four_way_results.md`](four_way_results.md)) lists faithfulness for the +RAG and +RAG+FT rows as pending a re-judge. Report values from that file once they are in; none are copied here.

Record the judge model and calibration result alongside any reported faithfulness score.
