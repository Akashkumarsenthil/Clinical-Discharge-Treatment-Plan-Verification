# Ablation: no clinical notes (labs, age and sex only)

**Run:** 2026-11-28, validation split (460 cases, frozen split v2, seed 298). The 100 test cases were not read.
**Data:** MIMIC-IV v3.1 `hosp` tables only (`298_Project(Dataset)/hosp`); no MIMIC-IV-Note, no Ext-CDM files.
**Code:** `scripts/run_structured_only.py` (steps `build`, `lr`, `generate`, `score`). Patient-derived text is cached
outside the repository; only aggregates and plans (IDs, diagnosis, treatment concepts) are in
`results/model_runs/structured_only/` (gitignored).
**Models:** Qwen2.5-32B (Q4_K_M, Ollama 0.40.18, RTX 4090, 100% GPU), temperature 0, Model A prompt and schema
unchanged; Model C = Model A + Z3 repair loop (up to 3 rounds, diagnosis locked, scope guard not fed back).

## Question

How much of the system's performance comes from the clinical notes (history, examination, imaging)? The main
benchmark gives the models the whole Ext-CDM record. Here the record is reduced to age, sex, and laboratory results
from 12 h before to 24 h after admission. ICD codes, DRG text, procedures and administered medications are excluded
because they reveal the diagnosis or the treatment.

## Results (validation, 460 cases; 95% Wilson intervals)

| Model | Input | Diagnosis accuracy | Checked acceptance (336 covered) |
|---|---|---|---|
| Majority class | none | 40.0% [35.6–44.5] | — |
| TF-IDF + LR (Model E) | full record (earlier run) | 88.7% [85.5–91.3] | 18.8% |
| TF-IDF + LR (Model E) | **labs + age/sex** | **64.1% [59.6–68.4]** | — |
| Qwen2.5-14B Model A | full record (earlier run) | 88.7% [85.5–91.3] | 14.6% |
| **Qwen2.5-32B Model A** | **labs + age/sex** | **26.3% [22.5–30.5]** | **1.2% [0.5–3.0]** (4/336) |
| **Qwen2.5-32B Model C** | **labs + age/sex** | 26.3% (diagnosis locked) | 1.2% (4/336) |

Majority class gives the same 40.0% as in the main benchmark, which confirms the case set and split line up.

### Finding 1: without notes, the LLM is worse than guessing

The 32B model answered **pancreatitis for 417 of 460 cases** (152 of 184 appendicitis, 121 of 129 cholecystitis).
Emergency lab panels routinely include lipase and amylase; with no history, examination or imaging, the model
anchors on them. A trained classifier on the same text reaches 64.1%, so the information is there, but the
prompted LLM does not use it. **The notes carry most of the diagnostic signal, and a prompted LLM degrades much more
than a trained classifier when they are missing** (−62 points against −25 points). The −25 for TF-IDF + LR is like-for-like. The −62 for the LLM is not: the full-record run used Qwen2.5-14B and the no-notes run Qwen2.5-32B, so it mixes removing the notes with a change of model. A no-notes rerun with `qwen2.5:14b` would separate the two.

| true \ predicted | appendicitis | cholecystitis | diverticulitis | pancreatitis |
|---|---:|---:|---:|---:|
| appendicitis (184) | 21 | 0 | 11 | 152 |
| cholecystitis (129) | 2 | 1 | 5 | 121 |
| diverticulitis (49) | 2 | 0 | 1 | 46 |
| pancreatitis (98) | 0 | 0 | 0 | 98 |

### Finding 2: the repair loop fixed every plan it got feedback on (6 of 6)

| Rule fed back | Cases | Before → after |
|---|---:|---|
| R-DIV-002 colonoscopy after complicated diverticulitis (blocking) | 3 | violated → **valid**: colonoscopy added |
| R-APP-003 post-op antibiotics ≤ 3 days (advisory) | 3 | 5 days → 3 days |

Verdicts after repair: violated 4 → 1 (the remaining one is the cholecystitis scope guard, which is never fed back).
Every repair succeeded in one round and kept the diagnosis. This is the first measured **repair success rate** for
Model C (6/6), but on very few cases; the main benchmark run will give a proper denominator.

### Finding 3: the verifier refuses to guess

451 of 460 plans are "insufficient information". Most plans have the wrong diagnosis, so the rules for the predicted
disease ask for facts the record does not hold. Among the 121 correct diagnoses the unknowns are mostly pancreatitis
facts (oral/enteral feeding feasible: 98, infected necrosis: 76), which ICD titles cannot establish. The verifier
does not accept a plan it cannot check.

## Limits (state with any number above)

- **Not the main benchmark.** Labels are ICD-derived (principal pathology code), not Ext-CDM's `pathology_ids.json`.
  Appendicitis (917) and diverticulitis (246) counts match Ext-CDM exactly; the cholecystitis/pancreatitis boundary
  is uncertain for about 41–64 gallstone-pancreatitis cases (2–3% of labels).
- **Facts from ICD titles only** (no discharge text, which can only add complications), so more facts are unknown.
- One seed at temperature 0; no spread. The full-record rows come from earlier runs with the 14B model, so the
  32B-vs-14B difference and the notes-vs-no-notes difference are not separated here.
- Next: the same 32B models on the full Ext-CDM record (`scripts/run_local_gpu.ps1`), once
  MIMIC-IV-Ext-CDM v1.1 is in `MIMIC_DIR`.
