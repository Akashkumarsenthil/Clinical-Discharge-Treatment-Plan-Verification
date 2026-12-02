# Model A vs the Hager et al. (2024) baseline

Linear: T6-35. Validation split only: the formal test run has not happened yet (see
[`model_a_freeze_checklist.md`](model_a_freeze_checklist.md)). The test-split section below is a placeholder.

Sources: [`baseline_notes.md`](baseline_notes.md) and [`baseline_requirements_check.md`](baseline_requirements_check.md)
(baseline), [`validation_summary.json`](validation_summary.json) (Model A, qwen2.5:14b, seed 298). Aggregates only.

## The two runs are not the same experiment

| | Hager baseline (our reproduction) | Model A |
|---|---|---|
| Model | Llama 3.1 8B Instruct, 4-bit | qwen2.5:14b (Ollama) |
| Task | **Autonomous**: the model requests exams, labs and imaging step by step | **Full information**: the whole record in one prompt, trimmed to 8,192 tokens |
| Cases | 400 (100 per pathology, seed 298) from all of Ext-CDM 1.1 | 460 validation cases of split v2 (natural pathology mix) |
| Scoring | Hager framework's own evaluator | Exact label match on our four classes |
| Output | Diagnosis | Diagnosis plus a treatment plan checked by Z3 |

So the gap below mixes four things: model, task setting, case sample and scorer. It does **not** show that Model A is
a better model than the one Hager tested. The closest published anchor for Model A's setting is Hager's
**full-information** result: 67.8% for OASST 70B (autonomous: 54.9%).

## Diagnostic accuracy per pathology (%, 95% Wilson interval)

| Pathology | Hager paper, OASST 70B, autonomous | Our baseline (n) | Model A, validation (n) | Difference |
|---|---:|---:|---:|---:|
| Appendicitis | 82.0 | 74.7 [65.4, 82.3] (99) | 94.6 [90.3, 97.0] (184) | +19.8 |
| Cholecystitis | 48.0 | 30.0 [21.9, 39.6] (100) | 82.3 [74.6, 88.0] (124) | +52.3 |
| Diverticulitis | 45.5 | 37.0 [28.2, 46.8] (100) | 69.4 [55.5, 80.5] (49) | +32.4 |
| Pancreatitis | 44.1 | 48.0 [38.5, 57.7] (100) | 95.1 [89.1, 97.9] (103) | +47.1 |
| **Mean of the four** | **54.9** | **47.4** [42.8, 52.0] | **85.3** [81.4, 89.2] | **+37.9** [31.9, 43.9] |

The mean is the unweighted mean over pathologies, as in the paper, so it differs from Model A's overall accuracy
(88.7%, weighted by the validation mix). Its interval uses the per-pathology variances (normal approximation), as in
`baseline_requirements_check.md`. The two runs use different cases, so the difference is unpaired.

Model A is above the baseline in all four pathologies, with non-overlapping intervals. Diverticulitis is the weakest
pathology for Model A (69.4%, and its interval is wide because only 49 validation cases have it), and the second
weakest for the baseline.

## What this comparison does not measure

- **Plan validity.** Hager reports diagnosis only. Model A's treatment plans are checked by the Z3 rules: checked
  acceptance 14.6% (49/336), joint success 12.0%. There is no baseline number to compare those with.
- **The task-setting effect on its own.** Separating model from setting needs the baseline rerun in the
  full-information mode (`run_full_info.py`) on the same validation cases. That has not been run.

## Overlap with the test split

14 of the 400 baseline cases are in the 100-case test split (2 appendicitis, 9 diverticulitis, 3 pancreatitis). Only
per-pathology accuracy was computed from them, and nothing was tuned or selected on them (details in
`baseline_notes.md`). State this when reporting the test-split comparison.

## Test split (pending)

To fill after the single frozen test run: Model A (chosen variant) per pathology with Wilson intervals, against the
same baseline table. Report the test result once and keep the validation numbers above as development results.

## One-line takeaway

On diagnosis, Model A (85.3% mean over pathologies, validation) is far above our reduced-scale Hager baseline (47.4%)
and the published 54.9%. But Model A sees the whole record at once while the baseline works autonomously, and the
two runs differ in model, cases and scorer too, so this comparison cannot say how much of the gap is the model. (In
the paper, the full-information setting alone adds 12.9 points for OASST 70B.)
