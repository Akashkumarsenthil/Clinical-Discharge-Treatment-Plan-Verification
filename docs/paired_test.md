# Paired McNemar test

**Script:** [`scripts/paired_test.py`](../scripts/paired_test.py)  
**Module:** [`src/clinverify/eval/paired.py`](../src/clinverify/eval/paired.py)

## Purpose

Compare two model runs on the **same cases** to decide whether one is statistically better than the other. Uses the **exact two-sided McNemar test** (binomial, p = 0.5) on discordant case counts. Only cases where the two models disagree carry information.

Inputs are the per-run result files written by `scripts/verify_model_plans.py` (they contain a `per_case` list). Both runs must be on the same cohort.

## Usage

```bash
python scripts/paired_test.py \
    --a results/model_runs/run_model_a.json \
    --b results/model_runs/run_model_e.json \
    --outcome checked_acceptance \
    --cohort validation
```

Output (JSON to stdout). The numbers below are **made up** (20 invented cases) to show the shape only; they are not a result of this project:

```json
{
  "outcome": "checked_acceptance",
  "n_cases": 20,
  "rate_a": 0.3,
  "rate_b": 0.45,
  "both": 5,
  "only_a": 1,
  "only_b": 4,
  "neither": 10,
  "discordant": 5,
  "p_value_exact": 0.375
}
```

The Model A against Model E paired test has not been run: it needs Model E's per-case result file. Until it is, that gap is reported as not statistically established (`baseline_requirements_check.md`). The four-way paired tests are in `four_way_mcnemar.json`.

## Flags

| Flag | Default | Meaning |
|---|---|---|
| `--a` | required | Result file of model A (`verify_model_plans.py` output) |
| `--b` | required | Result file of model B |
| `--outcome` | `checked_acceptance` | Metric to compare: `checked_acceptance` or `diagnosis` |
| `--cohort` | (all cases in both files) | Fix to `validation` or `test` frozen split |

## Outcomes

| Outcome | Cases considered | Success definition |
|---|---|---|
| `checked_acceptance` | Covered cases only (non-cholecystitis, 336 of 460) | `checked_treatment_evaluation_status == "accepted_with_decided_blocking_clinical_check"` |
| `diagnosis` | All cases in the cohort | `diagnosis_correct == True` |

A case missing from one run's output counts as a **failure** for that run.

## Interpreting the output

| Field | Meaning |
|---|---|
| `both` | Cases where both models succeed |
| `only_a` | Cases where A succeeds, B fails |
| `only_b` | Cases where B succeeds, A fails |
| `neither` | Cases where both fail |
| `discordant` | `only_a + only_b` — the cells that drive the test |
| `p_value_exact` | Exact two-sided McNemar p-value; 1.0 when no discordant cases |

Conventional threshold: p < 0.05 for a statistically detectable difference. With a small cohort (336 covered cases), the test has limited power when the difference is small.

## How the p-value is computed

```
p = 2 * sum(C(b+c, k) for k in 0..min(b,c)) / 2^(b+c)
```

where b = `only_a`, c = `only_b`. This is the exact binomial test; no continuity correction.

## Notes

- Use `--cohort` whenever comparing against the frozen protocol split to avoid coverage-decision disagreements.
- For `checked_acceptance`, the covered/uncovered split is decided by the reference pathology: both runs agree on which cases are covered even when they disagree on the outcome.
- The test says nothing about effect size — report the rates alongside p.
