# Four-way comparison: results (base, +RAG, +FT, +RAG+FT)

Four open ~8B models, each in four variants, on the **460-case validation split** (protocol split v2). The **test
split was not used**.

Pipeline: `scripts/four_way.py`, `scripts/run_four_way.ps1`. Everything ran locally on one RTX 4090, and no record
text left the machine. This folder holds aggregate results only, with no per-case output:

| File | Content |
|---|---|
| [`four_way_summary.json`](four_way_summary.json) | Full-record run, all 16 cells: metrics, Z3 status counts, violations by rule, G-Eval fallback counts |
| [`four_way_mcnemar.json`](four_way_mcnemar.json) | Paired exact McNemar tests with Holm-adjusted p-values (32 tests) |
| [`four_way_structured_summary.json`](four_way_structured_summary.json) | Labs-only ablation (no clinical notes), base and +RAG |
| [`judge_calibration_gemma4_31b.json`](judge_calibration_gemma4_31b.json) | Judge known-answer probes, rerun 2026-11-30 with the fixed probe wording (9/9) |
| [`four_way_run_metadata.json`](four_way_run_metadata.json) | Weights digests, prompt hashes, engine, seed, RAG index hashes, case-ID hash |
| [`ft_targets_decision_draft.md`](ft_targets_decision_draft.md) | Fine-tuning target sign-off |

## Setup

| Item | Value |
|---|---|
| Models | Qwen3.5-9B, Llama-3.1-8B-Instruct, Granite 4.2 8B, Ministral-3-8B-Instruct-2512 (BF16) |
| Serving | vLLM 0.34.0 (pinned image digest), JSON-schema constrained output, prefix caching off; FT variants load the LoRA adapter in vLLM |
| Decoding | Temperature 0, top-p 1, seed 298, max 256 new tokens, thinking off |
| RAG | nomic-embed-text, DuckDB index, top-3 guideline passages per case, identical for all models |
| Fine-tuning | QLoRA (4-bit base), r=8, all linear layers, 1 epoch = 230 steps, loss on the plan tokens only. Train 1,840 / validation 460 cases; no test cases |
| FT targets | Template plans per diagnosis (`FT_TEMPLATES`), signed off by Rajesh Paruchuri on 2026-11-30 |
| Judge | `gemma4:31b` (Ollama), not from a compared model family. 9/9 known-answer probes |
| Intervals | Wilson 95%. Paired tests: exact McNemar on the same 460 cases, Holm-adjusted within each outcome |

## Main result: full Ext-CDM records (history, exam, labs, radiology)

| Model | Variant | Diagnosis accuracy [95% CI] | Macro-F1 | Z3 checked acceptance [95% CI] | Joint success | G-Eval (1-5) | Faithfulness |
|---|---|---|---|---|---|---|---|
| Qwen3.5-9B | base | 92.2% [89.4, 94.3] | 0.892 | 6.6% [4.4, 9.7] | 5.9% | 2.80 | - |
| Qwen3.5-9B | +RAG | 93.7% [91.1, 95.6] | 0.910 | 6.6% [4.4, 9.7] | 6.1% | 2.76 | 0.0215 |
| Qwen3.5-9B | +FT | 94.8% [92.4, 96.5] | 0.925 | **19.6%** [15.8, 24.2] | **17.0%** | 3.08 | - |
| Qwen3.5-9B | +RAG+FT | **95.0%** [92.6, 96.7] | **0.929** | 18.4% [14.7, 23.0] | 16.3% | 3.08 | 0.0182 |
| Llama 3.1 8B | base | 75.0% [70.9, 78.7] | 0.725 | 5.4% [3.4, 8.3] | 6.1% | 2.22 | - |
| Llama 3.1 8B | +RAG | 79.8% [75.9, 83.2] | 0.763 | 4.8% [3.0, 7.6] | 7.0% | 2.25 | 0.0279 |
| Llama 3.1 8B | +FT | 92.6% [89.9, 94.7] | 0.896 | 19.4% [15.5, 23.9] | 16.5% | 3.08 | - |
| Llama 3.1 8B | +RAG+FT | 92.6% [89.9, 94.7] | 0.894 | 18.8% [14.9, 23.3] | 16.3% | 3.06 | 0.0149 |
| Granite 4.2 8B | base | 80.9% [77.0, 84.2] | 0.749 | 3.0% [1.6, 5.4] | 2.6% | 2.83 | - |
| Granite 4.2 8B | +RAG | 78.7% [74.7, 82.2] | 0.724 | 1.2% [0.5, 3.0] | 1.5% | 2.83 | 0.0277 |
| Granite 4.2 8B | +FT | 93.3% [90.6, 95.2] | 0.901 | 18.8% [14.9, 23.3] | 16.1% | 3.07 | - |
| Granite 4.2 8B | +RAG+FT | 93.9% [91.3, 95.8] | 0.911 | 19.1% [15.2, 23.6] | 16.5% | 3.08 | 0.0122 |
| Ministral 3 8B | base | 89.6% [86.4, 92.0] | 0.869 | 14.9% [11.5, 19.1] | 12.0% | 3.00 | - |
| Ministral 3 8B | +RAG | 88.3% [85.0, 90.9] | 0.852 | 11.9% [8.9, 15.8] | 10.0% | 2.92 | 0.0232 |
| Ministral 3 8B | +FT | 92.8% [90.1, 94.9] | 0.893 | 19.4% [15.5, 23.9] | 16.3% | **3.09** | - |
| Ministral 3 8B | +RAG+FT | 92.2% [89.4, 94.3] | 0.886 | 19.1% [15.2, 23.6] | 16.1% | 3.08 | 0.0068 |

**G-Eval** scored all 460 plans in every cell. No plan used the neutral fallback for an unparseable judge answer
(`n_with_fallback` = 0 in all 16 cells). 22 of the 7,360 plans lost one criterion to a judge network error; the mean
for those plans uses the remaining criteria (`n_with_error` in the summary).

**Faithfulness** is the share of plan decisions that the judge marks SUPPORTED by the retrieved guideline passages
(RAG variants only). The first-run labels predated the whole-word `parse_label` fix (ee5a46c), so all 8 RAG cells
were re-judged on 2026-12-01 with `four_way.py judge --metrics faithfulness --force faithfulness`, after the judge
passed calibration 9/9. The re-judge reproduced the first-run labels exactly (identical label counts in all 8
cells, 0 UNPARSEABLE), so the parser fix did not change any reported value. Plans without decisions are not scored.

| Model | +RAG: SUPPORTED / CONTRADICTED / NOT_ADDRESSED | +RAG+FT: SUPPORTED / CONTRADICTED / NOT_ADDRESSED | +RAG+FT plans without decisions |
|---|---|---|---|
| Qwen3.5-9B | 16 / 22 / 1,132 (96.8% not addressed) | 7 / 0 / 957 (99.3%) | 112 of 460 |
| Llama 3.1 8B | 39 / 58 / 1,442 (93.7%) | 6 / 0 / 962 (99.4%) | 102 of 460 |
| Granite 4.2 8B | 23 / 20 / 1,080 (96.2%) | 8 / 1 / 976 (99.1%) | 104 of 460 |
| Ministral 3 8B | 21 / 28 / 1,134 (95.9%) | 3 / 1 / 959 (99.6%) | 116 of 460 |

## Paired tests (McNemar, same 460 cases)

Only results that stay significant after Holm adjustment are listed as established. Full table:
[`four_way_mcnemar.json`](four_way_mcnemar.json). Checked acceptance uses the covered cases only (cholecystitis is
outside the rule catalog).

| Comparison | Diagnosis accuracy | Z3 checked acceptance |
|---|---|---|
| base vs +RAG | **Llama +4.8 points, p=0.004 (Holm 0.046).** Qwen +1.5 (p=0.039), Granite -2.2 (p=0.064), Ministral -1.3 (p=0.44): not significant after Holm | Ministral -3.0 (p=0.031, Holm 0.25); others p ≥ 0.11. None significant |
| base vs +FT | **Llama +17.6 and Granite +12.4 (Holm < 0.001).** Qwen +2.6 (p=0.023, Holm 0.23) and Ministral +3.2 (p=0.028, Holm 0.25): not significant after Holm | **All four models improve (Holm ≤ 0.007)** |
| +FT vs +RAG+FT | No significant change for any model | No significant change for any model |
| +RAG vs +RAG+FT | Llama and Granite significant (Holm < 0.001) | All four models improve (Holm < 0.001) |

### Findings

1. **Fine-tuning gives the largest gains.** Every model reaches 92.6-95.0% diagnosis accuracy and 18.4-19.6% Z3
   checked acceptance after FT. The gain is largest for the weakest base models (Llama, Granite).
2. **Qwen3.5-9B +RAG+FT has the best diagnosis accuracy (95.0%),** but it is not significantly better than Qwen +FT
   (94.8%). The earlier Model A (`qwen2.5:14b`, 4-bit, 88.7% on the same 460 cases, `docs/validation_summary.json`)
   is a different model, decoding setup and run, so it is a reference point rather than a paired comparison.
3. **RAG significantly helps Llama only** (75.0% → 79.8%). For the other models the effect is small and not
   significant, and RAG adds nothing on top of FT for any model. RAG never raises Z3 acceptance significantly.
   (PR #58 said no RAG effect was significant for any model; that was based on overlapping intervals and is wrong for
   Llama.)
4. **The FT plans follow the templates.** Eval loss ended near 0.005 for all adapters, and Z3 acceptance converges
   to about 19% for all models whatever their base rate. FT teaches the plan template for each diagnosis, so FT
   acceptance mostly measures how often the template satisfies the rules for that case, plus diagnosis accuracy.
   It is not evidence of independent clinical reasoning.
5. **Ministral is the most guideline-compliant base model** (14.9% acceptance, G-Eval 3.00), mostly because it
   rarely misses R-APP-001 (pre-operative antibiotic for appendectomy).
6. **Faithfulness is low mainly because the retrieved passages rarely address the plan's decisions.** Faithfulness
   is 0.007-0.028 in all 8 RAG cells, and 94-100% of the judged decisions are NOT_ADDRESSED. The judge seldom finds
   a passage that supports or contradicts a decision, so the metric reflects how well the top-3 guideline passages
   cover the plan more than whether the plan is unfaithful to them. Contradictions are also rare (mean contradiction
   rate at most 0.044, Llama +RAG). +RAG+FT scores lower than +RAG for every model; its template plans leave
   102-116 plans per model with no decision to judge.

### Fine-tuned adapters

| Model | Train loss (final) | Eval loss | s/step | Peak GPU memory | Trainable parameters |
|---|---|---|---|---|---|
| Qwen3.5-9B | 0.0121 | 0.0046 | 10.1 | 16.1 GB | 21.6 M |
| Llama 3.1 8B | 0.0148 | 0.0055 | 8.6 | 12.0 GB | 21.0 M |
| Granite 4.2 8B | 0.0152 | 0.0047 | 10.3 | 12.4 GB | 24.7 M |
| Ministral 3 8B | 0.0129 | 0.0055 | 9.2 | 12.5 GB | 22.3 M |

All four trained on the same bundle (SHA-256 `83f92d0e…`), 230 steps each. Qwen3.5 needs flash-linear-attention
0.6.0 for its gated-delta-net layers (see `docker/train.Dockerfile`). Adapter weights are not committed.

## Ablation: labs only (no clinical notes)

The same models, base and +RAG, on structured MIMIC-IV hosp data: labs, age and sex, with ICD-derived labels
(`scripts/run_structured_only.py`, PR #54).

| Model | Diagnosis accuracy, base [95% CI] | +RAG |
|---|---|---|
| Qwen3.5-9B | 60.4% [55.9, 64.8] | 58.0% |
| Granite 4.2 8B | 56.3% [51.7, 60.8] | 54.1% |
| Ministral 3 8B | 37.2% [32.9, 41.7] | 30.2% |
| Llama 3.1 8B | 27.0% [23.1, 31.2] | 25.9% |

Accuracy drops 25-52 points without notes. Most plans get `insufficient_information` from Z3 because labs alone
cannot establish facts such as complicated vs uncomplicated appendicitis. Treat this as an ablation, not a main
result.

## Limits

- **Validation only.** The test split stays sealed until the Model A freeze checklist is complete
  ([`model_a_freeze_checklist.md`](model_a_freeze_checklist.md)).
- **One seed at temperature 0.** There is no seed spread. vLLM output can vary slightly across server restarts.
- **Template targets.** FT targets are rule templates, not clinician-written plans (see finding 4).
- **Single LLM judge.** G-Eval and faithfulness come from one judge model, calibrated on 9 probes. That is a sanity
  check, not a human-agreement study.
- **Cholecystitis is outside the rule catalog.** R-GEN-001 flags such plans, and checked acceptance counts only the
  covered cases.
- **Run interruptions.** The Docker engine stopped during the run (2026-11-29/30). Every step is resumable;
  `run_four_way.ps1` now restarts Docker and retries.
