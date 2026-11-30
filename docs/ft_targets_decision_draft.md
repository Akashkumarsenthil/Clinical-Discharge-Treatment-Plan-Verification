# DRAFT for team sign-off: fine-tuning targets (diagnosis + guideline template plan)

**Status:** draft, not approved. `scripts/prepare_model_a_training.py --task treatment_plan` refuses targets without a
named approver, a `human_reviewed` (or `human_authored`) source and the SHA-256 of the target file. Nothing below is
pre-approved; a team member must review it and fill `configs/training_decision.treatment_plan.example.json` privately.

## Why templates

Professor feedback (2026-11): fine-tune each ~8B model, add RAG to each, compare. Only the reference diagnosis is
known for the 1,840 train and 460 validation cases; no clinician-written plans exist. The option chosen: the target
is the reference diagnosis plus one fixed guideline plan per diagnosis.

## Proposed templates (one per diagnosis, from the guidelines the catalog cites)

| Diagnosis | treatments | postop_antibiotic_days | Basis |
|---|---|---|---|
| appendicitis | appendectomy, preoperative_antibiotic | 0 | SWE 2025: prophylactic dose; no post-op antibiotics when uncomplicated. WSES 2025: ≤ 3 days when complicated, so 0 does not break R-APP-003 |
| cholecystitis | cholecystectomy_during_admission, antibiotics | 0 | No catalog rule (no recent guideline read). Common practice; **needs a reviewer's judgement** |
| diverticulitis | colonoscopy_after_recovery | null | ACG 2026: colonoscopy after complicated disease, suggested after uncomplicated with alarm signs or overdue screening; no routine antibiotics for low-risk uncomplicated disease |
| pancreatitis | (none) | null | ILATAM 2026: no prophylactic antibiotics, no parenteral nutrition while oral or enteral feeding is feasible, no ERCP without cholangitis or obstruction |

## What the reviewer must accept (disclose in the report)

1. **Templates ignore case facts on purpose.** Facts come from discharge codes; building targets from them would train
   the model to satisfy the verifier's own rules (circular, and forbidden by the training-package policy). The cost:
   the template is wrong for some subgroups, and FT models trained on it will be too:
   - mild **biliary** pancreatitis needs `cholecystectomy_during_admission` (R-PAN-003);
   - **infected necrotizing** pancreatitis needs `antibiotics` (R-PAN-002);
   - **complicated** appendicitis may get up to 3 post-op days (0 is allowed).
2. Agreement with these targets is **not** clinical validation. FT gains on plan metrics mostly mean "learned the
   template"; diagnosis accuracy is the cleaner FT measure.
3. RAG uses the same guidelines as the templates and the rules (see the circularity caveat in
   `four_way_ablation_table.md`).

## Sign-off

| Field | Value |
|---|---|
| Reviewer (named team member) | |
| Date | |
| Changes to the templates | |
| Decision reference (Linear issue) | |

After sign-off: generate the private target file (all train + validation IDs, no test IDs) from Ext-CDM's
`pathology_ids.json`, record its SHA-256 in the private decision JSON, and run the preparer.
