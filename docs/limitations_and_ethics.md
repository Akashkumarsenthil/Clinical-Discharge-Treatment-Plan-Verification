# Limitations and ethical considerations

Linear: T6-38. For the report's limitations and ethics section. Each point links to the page in this repository that
holds the detail. Status as of 2026-12-02.

## Limitations

### Status of the evaluation

- **No test-split result yet.** Every number reported so far comes from the 460-case validation split. The 100-case
  test split stays sealed until the freeze checklist is complete, and none of its 10 items are ticked yet
  ([`model_a_freeze_checklist.md`](model_a_freeze_checklist.md)). Validation numbers guided development, so they are
  optimistic estimates.
- **No clinical validation.** The 0.85 target applies only to independently human-adjudicated treatment validity,
  and that endpoint cannot be computed yet: the eligibility review sheet is still blank and no generated plans have
  been labelled ([`metrics.md`](metrics.md), [`eligibility_review_guide.md`](eligibility_review_guide.md)). Verifier
  acceptance is not clinical adequacy.
- **The rules have only had one review.** All 12 rules in catalog v2.1 are ticked by the first reviewer. The
  second-team-member and clinical-reviewer columns are empty ([`rule_signoff.md`](rule_signoff.md)), so no clinician
  has reviewed them.
- **Test facts were inspected once.** The protocol change to v1.1 looked at validation and test case facts (not
  Model A outputs) to decide what the verifier can check. The protocol says to disclose this.

### What the verifier can and cannot check

- **Narrow scope.** The catalog covers appendicitis, pancreatitis and diverticulitis. Cholecystitis has no treatment
  rules, so its plans fail the scope guard (R-GEN-001): 106 of Model A's 123 "violated" plans on validation are this
  scope check, not clinical errors ([`where_the_system_loses.md`](where_the_system_loses.md)).
- **Most plans cannot be decided.** 280 of 460 Model A plans (60.9%) end as insufficient information, because a
  blocking rule needs a fact the record does not give. Unknown is not counted as negative.
- **Checks are bounds, not completeness.** For example, R-APP-003 checks only an upper limit on post-op antibiotic
  days, so zero days passes, and leaving out surgery skips both post-op appendicitis checks
  ([`evaluation_feasibility.md`](evaluation_feasibility.md)). A plan can pass every rule and still be incomplete.
- **Facts come from discharge codes.** Case facts used by the rules are derived from codes and structured fields, so
  their errors and gaps carry into the verdicts ([`case_facts_mapping.md`](case_facts_mapping.md)).

### Circularity

- **RAG** retrieves passages from the same guidelines the Z3 rules were written from. A+RAG measures whether a model
  follows guideline text it is shown, not whether it brings in outside clinical knowledge ([`rag.md`](rag.md)).
- **Fine-tuning targets** are one fixed guideline template plan per diagnosis, signed off by Rajesh on 2026-11-30
  ([`ft_targets_decision_draft.md`](ft_targets_decision_draft.md)). The templates ignore case facts on purpose, so
  they are wrong for some subgroups (mild biliary or infected necrotizing pancreatitis, complicated appendicitis).
  FT gains on plan metrics largely mean the model learned the template; diagnosis accuracy is the cleaner FT measure.

### Data

- **One hospital, four conditions.** MIMIC-IV comes from a single academic medical centre in Boston, and Ext-CDM
  covers four abdominal pathologies (2,400 cases). Results may not hold for other hospitals, populations or
  conditions.
- **Retrospective records.** The models read finished records, trimmed to 8,192 tokens. They are not tested on the
  incomplete, changing information of real admissions.
- **No subgroup analysis.** We have not measured performance by age, sex, race or insurance, so we cannot say
  whether errors fall unevenly on any group.

### Models and metrics

- **Small open models.** All models are about 8–14B parameters and run locally (required by the data use agreement,
  see below). Larger hosted models could not be tested.
- **The baseline is not like for like.** Our Hager reproduction used Llama 3.1 8B (4-bit) on 400 cases in the
  autonomous setting; Model A runs in the full-information setting on different cases
  ([`model_a_vs_hager_baseline.md`](model_a_vs_hager_baseline.md), [`baseline_notes.md`](baseline_notes.md)).
- **LLM judge.** G-Eval uses one local judge (`gemma4:31b`, from a family not being compared) that passed 9/9
  known-answer probes. It is not checked against human ratings, and its scores are relative, not clinical grades
  ([`geval_judge_freeze.md`](geval_judge_freeze.md)). Faithfulness scores are pending a re-judge
  ([`four_way_results.md`](four_way_results.md)).
- **Single seed at temperature 0.** Runs use seed 298 and greedy decoding, so seed variance is not measured.
  Differences between variants should be read with the paired McNemar tests, not overlapping intervals.

## Ethical considerations

### Patient data

- MIMIC-IV and Ext-CDM are credentialed PhysioNet data (Credentialed Health Data License 1.5.0). Access requires each
  person's own credentialing, CITI training and signed data use agreement; data is not shared between people
  ([`data_collection.md`](data_collection.md)).
- No patient data, record text or per-case output is committed. The repository holds aggregate numbers and case IDs
  only, and per-case files are gitignored.
- Following PhysioNet's guidance on LLMs, no MIMIC text is sent to hosted LLM APIs. All generation, retrieval,
  fine-tuning and judging run on local models.
- Re-identification is prohibited by the licence and was not attempted.

### Intended use

- This is a research prototype, not a medical device. It must not be used for real patient care. Verifier
  acceptance means a plan did not break the encoded rules, not that it is safe or correct.
- **Automation bias.** A "valid" label could make a clinician trust a plan too much, especially because most plans
  are only partly checked (insufficient information, rules that check bounds only). Any interface should show which
  rules were checked, which were unknown and which were out of scope.
- **Accountability.** The rules are our reading of published guidelines, reviewed only by students. Their sources are
  listed in the catalog so each verdict can be traced to a guideline.

### Fairness

- We did not evaluate fairness across patient groups (see Data above). Guidelines and training records may reflect
  existing differences in care. Any further work should report results by subgroup before making claims about who the
  system works for.

## What would address these

| Limitation | Next step |
|---|---|
| No test result | Complete the freeze checklist and run the test split once |
| No clinical validation | Clinician review of rules and of a labelled sample of plans |
| Narrow, partial rules | Cholecystitis rules; richer record-derived facts instead of unknowns |
| Circular RAG and FT targets | Guidelines not used for the rules; clinician-written target plans |
| No subgroup analysis | Report metrics by age, sex and race on the test split |
| Judge not validated | Compare G-Eval with human ratings on a sample |
