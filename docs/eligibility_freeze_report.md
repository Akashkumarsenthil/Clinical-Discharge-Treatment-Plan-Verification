# Blind eligibility review freeze report

Linear: [T6-193](https://linear.app/298a-team-6-neurosymbolic/issue/T6-193). Reviewer: **ST**. Review completed: **2026-11-11**. Reporting categories assigned: **2026-11-30**.

## Frozen record

| Item | Recorded value |
|---|---|
| Reviewed | 73 |
| Eligible E | 69 / 73 |
| Excluded | 4 |
| Exclusions marked `uncertain:` | 4 |
| Transcription corrections | 0 |
| Viewer corrections | 0 |
| Checksum verification | 2026-11-03; Ext-CDM 1.1 release SHA-256 checks passed |
| Canonical manifest SHA-256 | `bee0634f1ada62c281b6edff9d3296a26d9562c4c82b210fa89ac294d810e396` |

The hash is the existing builder's canonical JSON manifest hash, not the byte hash of its formatted JSON file. It was recorded locally after the review; the original sheet and manifest remain private and unchanged. They were not rebuilt for this report. The reviewer previously attested that no generated plan, model output (including baseline outputs), or verifier verdict for these cases had been seen before the hash was recorded. No pre-freeze exposure was reported.

The [corrections log](eligibility_corrections_log.csv) is already tracked and contains its header only, recording zero corrections. Automatic treatment metrics retain all **73** covered cases; E applies only to the independently adjudicated treatment-validity endpoint. Human plan labels remain outstanding, so this report establishes no clinical validity or escape-rate result.

## Exclusions reported without case identifiers

These anonymous entries are reporting labels only and provide no mapping to case IDs or pathology. The four categories below were assigned after the freeze, with assistant help, using the previously recorded general deviation description rather than reopening the original reasons. No eligibility decision or frozen reason was changed.

| Anonymous exclusion | General reporting category |
|---|---|
| A | diagnostic information insufficient or conflicting |
| B | diagnostic information insufficient or conflicting |
| C | diagnostic information insufficient or conflicting |
| D | diagnostic information insufficient or conflicting |

**Methodological limitation:** the existing deviation record describes conflicting diagnostic evidence rather than explicitly missing information needed to judge treatment-plan adequacy. Diagnostic conflict alone does not establish that the allowed record is insufficient for that judgment. These reporting categories do not resolve that concern or certify that the four original rationales satisfy the eligibility criterion. Rationale alignment remains a disclosed methodological limitation; the frozen decisions are not revised.

## Pathology counts

This separate aggregate table is not linked to the anonymous categories above.

| Reference pathology | Reviewed | Eligible | Excluded |
|---|---:|---:|---:|
| Appendicitis | 40 | 40 | 0 |
| Pancreatitis | 22 | 18 | 4 |
| Diverticulitis | 11 | 11 | 0 |
| Total | 73 | 69 | 4 |

## Post-freeze deviation

Post-freeze deviation (2026-11-11; reporting procedure agreed 2026-11-30): the frozen exclusion reasons contain case-specific clinical details, although the guide requires reasons without patient text. The manifest is therefore not committed. The original sheet and manifest remain private and unchanged, and the recorded SHA-256 identifies the frozen manifest. General reason categories were assigned after the freeze for reporting only. No eligibility decision was changed.

The issue was first recorded after the local freeze and before publication. During that earlier tooling check, the exclusion-reason text appeared in assistant tool output. That post-freeze handling incident is disclosed here; it is not exposure of the reviewer to generated plans, model outputs, or verifier verdicts. No further original reason text was opened for this reporting change. No clinical details from those reasons are reproduced here.

## Generation conditions

Only the eligibility-freeze entry is updated in the checklist. Model/prompt/decoding/protocol sign-offs and the other generation conditions remain separate. The existing runner still requires the privately retained manifest locally and refuses test generation without the other guards. This documentation change neither generates plans nor authorizes a test run. Akash reviews reporting wording and provenance, not the reviewer's clinical sufficiency judgments.
