# Four-way comparison: results (base and +RAG)

Four open ~8B models, each with and without retrieval (RAG), on the **460-case validation split** (protocol split v2).
The **test split was not used**. The +FT and +RAG+FT cells are pending: they need named approval of the fine-tuning
targets (`FT_TEMPLATES`, PR #55).

Pipeline: `scripts/four_way.py`, `scripts/run_four_way.ps1` (PR #56). Everything ran locally on one RTX 4090, and no
record text left the machine. This folder holds aggregate results only, with no per-case output:

| File | Content |
|---|---|
| [`four_way_summary.json`](four_way_summary.json) | Full-record run: all metrics, Z3 status counts, violations by rule |
| [`four_way_structured_summary.json`](four_way_structured_summary.json) | Labs-only ablation (no clinical notes) |
| [`judge_calibration_gemma4_31b.json`](judge_calibration_gemma4_31b.json) | Judge known-answer probes (9/9) |
| [`four_way_run_metadata.json`](four_way_run_metadata.json) | Weights digests, prompt hashes, engine, seed, RAG index hashes, case-ID hash |

## Setup

| Item | Value |
|---|---|
| Models | Qwen3.5-9B, Llama-3.1-8B-Instruct, Granite 4.2 8B, Ministral-3-8B-Instruct-2512 (BF16) |
| Serving | vLLM 0.34.0 (pinned image digest), JSON-schema constrained output, prefix caching off |
| Decoding | Temperature 0, top-p 1, seed 298, max 256 new tokens, thinking off |
| RAG | nomic-embed-text, DuckDB index, top-3 guideline passages per case, identical for all models |
| Judge | `gemma4:31b` (Ollama), not from a compared model family. It passed 9/9 known-answer probes before scoring |
| Intervals | Wilson 95% |

## Main result: full Ext-CDM records (history, exam, labs, radiology)

| Model | Variant | Diagnosis accuracy [95% CI] | Macro-F1 | Z3 checked acceptance [95% CI] | Joint success | G-Eval (1-5) | Faithfulness | Contradiction |
|---|---|---|---|---|---|---|---|---|
| Qwen3.5-9B | base | 92.2% [89.4, 94.3] | 0.892 | 6.6% [4.4, 9.7] | 5.9% | 2.80 | - | - |
| Qwen3.5-9B | +RAG | **93.7%** [91.1, 95.6] | **0.910** | 6.6% [4.4, 9.7] | 6.1% | 2.76 | 0.022 | 0.025 |
| Llama 3.1 8B | base | 75.0% [70.9, 78.7] | 0.725 | 5.4% [3.4, 8.3] | 6.1% | 2.22 | - | - |
| Llama 3.1 8B | +RAG | 79.8% [75.9, 83.2] | 0.763 | 4.8% [3.0, 7.6] | 7.0% | 2.25 | 0.028 | 0.044 |
| Granite 4.2 8B | base | 80.9% [77.0, 84.2] | 0.749 | 3.0% [1.6, 5.4] | 2.6% | 2.83 | - | - |
| Granite 4.2 8B | +RAG | 78.7% [74.7, 82.2] | 0.724 | 1.2% [0.5, 3.0] | 1.5% | 2.83 | 0.028 | 0.024 |
| Ministral 3 8B | base | 89.6% [86.4, 92.0] | 0.869 | **14.9%** [11.5, 19.1] | **12.0%** | **3.00** | - | - |
| Ministral 3 8B | +RAG | 88.3% [85.0, 90.9] | 0.852 | 11.9% [8.9, 15.8] | 10.0% | 2.92 | 0.023 | 0.032 |

G-Eval scored all 460 plans in every cell with 0 failed judge calls. Faithfulness had 0 unparseable labels.

### Findings

1. **Qwen3.5-9B +RAG has the best diagnosis accuracy, at 93.7%.** It beats the earlier Model A (Qwen2.5 32B,
   88.7% on the same 460 cases) and the reproduced baseline (47.4%).
2. **Ministral writes the most guideline-compliant plans.** It has the highest Z3 checked acceptance (14.9%) and the
   highest G-Eval. The gap comes mostly from rule R-APP-001 (pre-operative antibiotic for appendectomy): Ministral
   missed it in 6 plans, compared with 82 for Qwen, 128 for Llama and 161 for Granite (base variants).
3. **RAG has a mixed effect on accuracy.** It helps Llama (+4.8 points) and Qwen (+1.5). It slightly hurts Granite
   (-2.2) and Ministral (-1.3). For every model the base and +RAG intervals overlap, so none of these differences is
   established yet; a paired test on the same 460 cases is the next check. RAG does not raise Z3 acceptance for any
   model.
4. **Faithfulness is low because of retrieval, not the judge.** About 96% of plan decisions were labelled
   NOT_ADDRESSED. The judge passes the known-answer probes, so the cause is the passages. Retrieval queries with the
   patient record, so it returns diagnostic passages (differential diagnosis, imaging, reference lists) rather than
   treatment recommendations. Only 284 of 460 cases had any treatment term in their 3 passages. Next fix: query by
   predicted diagnosis plus treatment.
5. **G-Eval groundedness is the weakest criterion for every model** (1.4-2.1 out of 5). Relevance is the strongest
   (2.9-3.6).

## Ablation: labs only (no clinical notes)

The same models and variants on structured MIMIC-IV hosp data: labs, age and sex, with ICD-derived labels
(`scripts/run_structured_only.py`, PR #54).

| Model | Diagnosis accuracy, base [95% CI] | +RAG |
|---|---|---|
| Qwen3.5-9B | 60.4% [55.9, 64.8] | 58.0% |
| Granite 4.2 8B | 56.3% [51.7, 60.8] | 54.1% |
| Ministral 3 8B | 37.2% [32.9, 41.7] | 30.2% |
| Llama 3.1 8B | 27.0% [23.1, 31.2] | 25.9% |

Accuracy drops 25-52 points without notes. Most plans get `insufficient_information` from Z3 because labs alone
cannot establish facts such as complicated vs uncomplicated appendicitis. Lab-value queries retrieved only lab-test
passages, so faithfulness was 0.0 (every decision NOT_ADDRESSED). Treat this as an ablation, not a main result.

## Limits

- **Validation only.** The test split stays sealed until the Model A freeze checklist is complete
  ([`model_a_freeze_checklist.md`](model_a_freeze_checklist.md)).
- **One seed at temperature 0.** There is no seed spread. vLLM output can vary slightly across server restarts even
  at temperature 0.
- **Single LLM judge.** G-Eval and faithfulness come from one judge model, calibrated on 9 probes. That is a sanity
  check, not a human-agreement study.
- **Cholecystitis is outside the rule catalog.** R-GEN-001 flags such plans, and checked acceptance counts only the
  336 covered cases.
