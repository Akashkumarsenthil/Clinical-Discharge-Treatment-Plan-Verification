# Model C: LLM-Modulo repair loop

**Status:** implemented. The only results in the repository are from the labs-only ablation on the validation split ([`structured_only_ablation.md`](structured_only_ablation.md), Qwen2.5-32B). No full-record Model C validation result is recorded yet.  
**Reference:** Kambhampati et al. 2024 — LLM-Modulo (LLM + external verifier in the loop).  
**Code:** [`src/clinverify/models/model_c.py`](../src/clinverify/models/model_c.py) · [`scripts/generate_model_c_plans.py`](../scripts/generate_model_c_plans.py)

## What it does

Model C wraps Model A with the Z3 verifier as a feedback oracle:

1. **Round 0** — generate a plan exactly as Model A does (or load Model A's saved plan).
2. **Verify** — run the Z3 rule checker on the plan.
3. **Repair** — if any clinical rule is violated, send the rule IDs and violation messages back to the model as a new chat turn asking it to revise the plan.
4. Repeat verify → repair up to `max_rounds` times (default **3**).

The case stops early when no clinical rule is violated (`stopped = "no_clinical_violation"`) or a repair cannot be parsed (`stopped = "repair_unparseable"`).

## Design constraints (fixed before any run)

| Constraint | Why |
|---|---|
| **Diagnosis locked after round 0** | Without the lock the model could escape a rule by switching to a diagnosis no rule covers, inflating checked acceptance |
| **Scope guard (R-GEN-\*) never fed back** | Its message invites a diagnosis change; feeding it would defeat the lock |
| **Only rule IDs and violation messages go back** | The model never sees case facts or rule logic; a message can imply a fact (e.g. "uncomplicated appendicitis") — that is the intended verifier signal |
| **Unknown (inconclusive) rules give no feedback** | No edit to the plan can settle a fact the record lacks |
| **Advisory violations fed back** | They are guideline findings, but they never change the verdict |

## Running it

**Dry run (no Ollama, no patient data — plumbing check only):**

```bash
python scripts/generate_model_c_plans.py --dry-run
```

**Real validation run, starting from Model A's saved plans (recommended):**

```bash
# Step 1 — generate Model A plans first (same model, same seed)
python scripts/generate_model_a_plans.py --cohort validation --seed 298 --from-warehouse

# Step 2 — run Model C repair loop
python scripts/generate_model_c_plans.py \
    --initial-plans results/model_runs/model_a_qwen2.5_14b_val_seed298.jsonl
```

Using `--initial-plans` makes round 0 exactly equal to the saved Model A plan (no re-generation), which saves GPU time and makes the round-0 vs. round-3 comparison exact.

**Score each repair round:**

```bash
# round 0 = Model A baseline, round 3 = after up to 3 repairs
python scripts/verify_model_plans.py --cohort validation \
    --plans results/model_runs/model_c_..._round0.json
python scripts/verify_model_plans.py --cohort validation \
    --plans results/model_runs/model_c_..._round3.json
```

## Key flags

| Flag | Default | Meaning |
|---|---|---|
| `--initial-plans` | (required for real runs) | Model A `.jsonl` to use as round 0 |
| `--max-rounds` | 3 | Repair attempts after round 0 |
| `--seed` | 298 | Generation seed |
| `--ollama-model` | `qwen2.5:14b` | Local Ollama model |
| `--from-warehouse` | off | Read prompts from DuckDB instead of local CSV |
| `--dry-run` | off | Synthetic clients; never loads real data |

## Output files

All written to `results/model_runs/` (gitignored):

| File | Contents |
|---|---|
| `model_c_<model>_val_seed<N>.jsonl` | Resumable JSONL — one line per case; every round's plan and rule IDs; **no record text** |
| `model_c_<model>_val_seed<N>.metadata.json` | Model, seed, prompt hash, catalog version — required to resume a run |
| `model_c_<model>_val_seed<N>_round<k>.json` | Flat plan list for round k (what `verify_model_plans.py` reads); k = 0 is Model A |

A run is **resumable**: re-running the same command skips already-completed cases. Changing any setting in the same output directory is refused (use `--out` to redirect).

## Why round 0 ≠ Model A for some cases

If a case is in `--initial-plans`, round 0 is the saved plan — identical to Model A. If the case is absent from that file (Model A failed to produce a plan), it is generated fresh from the full record. Report how many such cases a run has before comparing round 0 with Model A.

## Data safety

The resumable JSONL stores plan fields (diagnosis, treatments, days) and rule IDs only. No record text, no case context. The `.metadata.json` contains no patient data. Both files are gitignored.
