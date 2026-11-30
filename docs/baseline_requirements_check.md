# Baseline: check against the course requirements

**Written:** 2026-11-25, from files in this repository only. No new model run, no patient data.
**Requirements** are those the team recorded from the 298A templates: Template 7A slide 7 ("baseline reproduction", "model
against the baseline, seeds, spread"), Template 10.1 (benchmark shape), the TA's ask (baseline vs model as %), template
§6.5 (where the system loses, quantified) and `docs/metrics.md` (seeds 298/299/300, mean and standard deviation). The
template text itself is not in the repository; check the wording against the course copy.

## 1. Status

| # | Requirement | Status | Evidence / what is missing |
|---|---|---|---|
| 1 | Reproduce the published baseline | **Done (reduced scale)** | Hager et al. 2024 autonomous task, authors' framework at commit `e1b4a52`, their evaluator. Llama 3.1 8B 4-bit, 400 cases: 47.4% vs 54.9% ([baseline_notes.md](baseline_notes.md)) |
| 2 | Every deviation from the paper stated | **Done** | model, case count, data versions, framework edits, skipped case, 14-case test overlap ([baseline_notes.md](baseline_notes.md)) |
| 3 | Baseline vs model as percentages (TA ask, Template 10.1) | **Done** | [baseline_vs_model_a.md](baseline_vs_model_a.md), `images/baseline_vs_model_a.png` |
| 4 | Uncertainty on every reported number | **Done in this check** | Section 2 below. Before, the baseline said "about ±10 points" and the benchmark had point estimates only |
| 5 | Where the system loses, quantified (§6.5) | **Done, one claim to soften** | [where_the_system_loses.md](where_the_system_loses.md). Its "−4.2 pp vs Model E" is not statistically established (Section 2.2) |
| 6 | Model against the baseline over seeds, with spread | **Not done** | One run, seed 298, temperature 0. Greedy decoding gives identical output for seeds 298/299/300, so sd = 0. Needs the temperature decision in [model_a_freeze_checklist.md](model_a_freeze_checklist.md), then two more GPU runs |
| 7 | Like-for-like comparison with the baseline | **Not done** | The baseline's 400 cases and Model A's 460 validation cases are different cohorts, and the baseline scores diagnosis only. See Section 3, step 2 |
| 8 | First *trained* model (Template 7A slide 6) | **Open, instructor decision** | Model A is prompted. Model E (TF-IDF + LR) is trained. The adapter-training package exists but has not been run on real data |
| 9 | Formal test-split benchmark | **Deliberately not run** | Waits for the eligibility manifest and freeze checklist ([metrics.md](metrics.md)) |

## 2. Uncertainty (computed for this check)

95% Wilson intervals from the recorded counts. The mean's interval uses the per-pathology variances (normal approximation).

### 2.1 Baseline reproduction

| Pathology | Paper (OASST 70B; n = 957 / 648 / 257 / 538) | Ours (Llama 3.1 8B, 4-bit) | 95% CI (ours) | Paper inside our CI? |
|---|---:|---:|---|---|
| Appendicitis | 82.0 | 74.7 (74/99) | 65.4–82.3 | yes (at the edge) |
| Cholecystitis | 48.0 | 30.0 (30/100) | 21.9–39.6 | **no** |
| Diverticulitis | 45.5 | 37.0 (37/100) | 28.2–46.8 | yes |
| Pancreatitis | 44.1 | 48.0 (48/100) | 38.5–57.7 | yes |
| **Mean** | **54.9** | **47.4** | **42.8–52.0** | **no** |

Gap to the paper: 7.5 points, 95% CI 2.4–12.6 (z = 2.87, the paper's own sampling error included, with the paper's real case counts per pathology: 957 appendicitis, 648 cholecystitis, 257 diverticulitis, 538 pancreatitis). **The gap is
real, not noise.** Most of it comes from cholecystitis. The likely cause is the 8B model instead of 70B (the paper
also reports large differences between models), but this run cannot separate model size from data version or
quantization. Say "reduced-scale reproduction, significantly below the published mean, mostly from cholecystitis",
not "reproduced".

### 2.2 First benchmark (validation, 460 cases, seed 298)

| Metric | Majority class | Model E | Model A |
|---|---|---|---|
| Diagnosis accuracy (460) | 40.0 [35.6–44.5] | 88.7 [85.5–91.3] | 88.7 [85.5–91.3] |
| Checked acceptance (336 covered) | 14.3 [10.9–18.4] | 18.8 [14.9–23.3] | 14.6 [11.2–18.8] |
| Joint success (460) | 10.4 [8.0–13.6] | 16.3 [13.2–20.0] | 12.0 [9.3–15.2] |

- **Model E vs Model A on checked acceptance:** 4.2 points, z = 1.45 (unpaired). Not significant at 0.05. A paired
  test (McNemar on the same 336 cases) needs the per-case run files on the GPU machine and may be sharper. Until then,
  write "Model A is not better than Model E", not "Model A loses by 4.2 points".
- **Model A vs majority class on checked acceptance:** 14.6 vs 14.3. The prompted LLM's plans earn no more checked
  acceptance than always answering "appendicitis". State this; it is the strongest motivation for Model C (repair loop).

## 3. What finishes the baseline work (in order)

1. **Replace the wording now** (no compute): "about ±10 points" → the intervals above, in [baseline_notes.md](baseline_notes.md)
   (done), slide 7 and the report. Soften the −4.2 pp claim in [where_the_system_loses.md](where_the_system_loses.md).
2. **Like-for-like diagnosis comparison** (GPU machine, about 15 min): the baseline's 400 case IDs are on the machine
   that ran it (`~/baseline`). Take those that are in the validation split, score Model A's saved diagnosis on exactly
   those cases, and report both models' accuracy on the same subset. Never use the 14 test-split cases for this.
3. **Seed spread** (team decision, then about 2 × 17 min on the GPU): choose a temperature > 0 (or keep 0 and report
   that the spread is zero by construction), record it in the freeze checklist, run seeds 299 and 300 on validation,
   combine with `clinverify.eval.seed_summary.summarize_seed_runs`.
4. **Paired test** Model A vs Model E (and later Model C) on the same 336 cases from the per-case run files. The tool is ready: `python scripts/paired_test.py --a <Model A run>.json --b <Model E run>.json --outcome checked_acceptance --cohort validation` (exact McNemar, `src/clinverify/eval/paired.py`). Model E's per-case results must be saved as a scorer run file first; the notebook currently keeps only the summary.
5. **Ask the instructor** whether prompted Model A meets the "first trained model" item, or run the adapter package.
