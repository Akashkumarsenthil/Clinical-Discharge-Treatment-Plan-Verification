# Fine-tuning verification: four-way LoRA adapters (T6-247)

An independent check of the 4 LoRA adapters behind the +FT and +RAG+FT results in
[`four_way_results.md`](four_way_results.md). Fine-tuning was run by Rajesh Paruchuri on 2026-11-30 (T6-245). This
check was done by Shruthi Thirukumaran on 2026-12-01 from the files the training wrote, recomputing hashes and
metrics rather than copying them.

The adapters were trained on the agreed data and settings, finished their full schedule, and are the adapters that
produced the reported FT results. The limits of this check are listed at the end.

## What was checked

| # | Check | Result |
|---|---|---|
| 1 | The split file matches the hash in `docs/evaluation_protocol.json` and the hash in the training bundle manifest | Pass |
| 2 | `train.jsonl` and `val.jsonl` match the SHA-256 hashes in the bundle manifest | Pass |
| 3 | Train has 1,840 rows and validation 460, equal to the manifest counts; no case ID repeats | Pass |
| 4 | The bundle's train and validation case IDs are exactly the frozen train and validation splits | Pass |
| 5 | **No test case is in the bundle** (0 of 100), and train and validation do not overlap (0) | Pass |
| 6 | Bundle rows contain only `case_id`, `system`, `user`, `completion` | Pass |
| 7 | The target sign-off record (`decision.treatment_plan.json`) has the same targets hash as the manifest. Approved by Rajesh Paruchuri on 2026-11-30, `target_source: human_reviewed` | Pass |
| 8 | All 4 `run.json` files name the same bundle (SHA-256 of `manifest.json` = `83f92d0e…0d16`) and the same sign-off | Pass |
| 9 | Training settings are identical for all 4 models (table below) | Pass |
| 10 | Each `adapter_config.json` has r=8, alpha=16, dropout 0.05, matching its `run.json` | Pass |
| 11 | Each run has `status: completed`, 230 of 230 optimizer steps, 1.0 epoch, and was not step-limited | Pass |
| 12 | **The FT results used these adapters.** For all 16 cells, the `weights_digest` in the run metadata equals the digest recomputed from the base model folder and the adapter folder on disk. FT cells use base + adapter; base and +RAG cells use the base model alone | Pass (16/16) |

All 12 checks are in [`scripts/verify_ft_adapters.py`](../scripts/verify_ft_adapters.py). It uses
`clinverify.models.training_data.frozen_splits` and plain SHA-256 over the files in the training folder, and
recomputes check 12 exactly as `scripts/four_way.py` builds the digest (`model_dir_digest` from
`clinverify.models.vllm_client`). Run on 2026-12-01, it printed `ALL CHECKS PASSED`.

## Training settings (identical for all 4)

| Setting | Value |
|---|---|
| Method | QLoRA: 4-bit base, LoRA r=8, alpha=16, dropout 0.05, all linear layers of the language model |
| Data | 1,840 train / 460 validation cases (`plan-bundle-v1`), loss on the plan tokens only |
| Schedule | 1 epoch, batch 1 × gradient accumulation 8 = 230 optimizer steps, learning rate 2e-4 |
| Max length | 8,192 tokens. Longest example: 4,699 tokens (train), 3,702 (validation), so nothing is truncated |
| Seed | 298 |
| Thinking | Off (`enable_thinking: false` for Qwen and Granite; no thinking switch is passed for Llama and Ministral) |
| Software | torch 2.14.0, transformers 5.22.2, peft 0.22.0, accelerate 1.15.0 |
| Hardware | 1 × NVIDIA RTX 4090 (24 GB) |

## Per-adapter results (recomputed)

| Model | Trainable params | Loss at step 1 | Loss at step 230 | Mean train loss | Eval loss | Median s/step | Train time | Peak GPU |
|---|---|---|---|---|---|---|---|---|
| Qwen3.5-9B | 21.6 M (0.24%) | 0.968 | 0.0039 | 0.0121 | 0.0046 | 10.1 | 43.7 min | 16.1 GiB |
| Llama 3.1 8B | 21.0 M (0.26%) | 0.946 | 0.0010 | 0.0148 | 0.0055 | 8.6 | 35.5 min | 12.0 GiB |
| Granite 4.2 8B | 24.7 M (0.28%) | 1.053 | 0.0024 | 0.0152 | 0.0047 | 10.3 | 42.8 min | 12.4 GiB |
| Ministral 3 8B | 22.3 M (0.25%) | 0.920 | 0.0027 | 0.0129 | 0.0055 | 9.2 | 38.2 min | 12.5 GiB |

These numbers agree with the adapter table in `four_way_results.md`. That table's "GB" is GiB (2^30 bytes): Qwen's
peak is 17.29 × 10^9 bytes = 16.1 GiB. Qwen's first step took 94.7 s (the other models: 9-12 s), most likely one-time
warm-up; the median is unaffected.

Adapter weights (not committed) for reference:

| Model | `adapter_model.safetensors` SHA-256 | Size |
|---|---|---|
| Qwen3.5-9B | `fd8a3b2dac21304fa8c6a5f40c068d180789ed4569355ded75650287f8d74dfd` | 86.6 MB |
| Llama 3.1 8B | `1c6e53c92f42e2527aec30269863a4d4d71d9c0860a6fd7a9a7763af2810e457` | 83.9 MB |
| Granite 4.2 8B | `6c5dcdae0df781b7b25aee3dc6f6c53e3dac15d682c385bd7021487b4f162f27` | 99.0 MB |
| Ministral 3 8B | `8cee5c46c50d19bb497cf380591c1e3daabc2ec23c6ae8850d3f606f17108a9e` | 89.2 MB |

## What the losses mean

All four adapters start near 1.0 and end at about 0.001-0.004, with validation loss about 0.005. The model and the
targets fit almost perfectly because the targets are a fixed plan template per diagnosis (`FT_TEMPLATES`, see
[`ft_targets_decision_draft.md`](ft_targets_decision_draft.md)). Once the model has the diagnosis, the plan is
nearly determined. This matches finding 4 in `four_way_results.md`: FT acceptance mostly measures how often the
template satisfies the rules for a case, not independent clinical reasoning. The low validation loss shows the
template was learned, not that the plans are clinically better.

## Limits of this check

- **The run digest covers configs, not tensors.** `weights_digest` (check 12) hashes each folder's config, tokenizer
  and adapter-config files, not the `.safetensors` weights. A weight file swapped after evaluation would not change
  it. The adapter weight hashes above are recorded now so that any later change can be detected.
- **No retraining.** This check verifies the recorded run; it does not retrain to show the result reproduces. With
  1 seed, there is no seed-to-seed spread for the FT results.
- **Code version not recorded.** `run.json` has `git_commit: unknown` for all 4 runs, so the exact training-code
  commit cannot be confirmed from the run files. The settings, package versions and data hashes are recorded.
- **Same machine, same team.** The check ran on the training machine using the team's own scripts. Shruthi also ran
  the faithfulness re-judge (T6-248) on 2026-12-01. That was a fixed command and does not touch the training being
  verified here.

## Reproduce this check

From PowerShell on the lab machine. It needs the training folder, the base models and the four-way results folder,
none of which are in git. It prints hashes, counts and metrics only, with no record text or case IDs, and exits
non-zero if any check fails.

```powershell
docker run --rm -v "C:\clinverify_git\repo:/work:ro" -v "C:\clinverify_training:/train:ro" -v "C:\hf_models:/models:ro" `
  -v "<four_way results folder>:/runs:ro" -e PYTHONPATH=/work/src -w /work clinverify-py python scripts/verify_ft_adapters.py
```
