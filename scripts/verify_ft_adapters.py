"""Independent check of the four-way LoRA adapters (docs/ft_verification.md).

Recomputes hashes, counts and metrics from the training folder, and checks that the four-way run metadata names
these adapters. Prints aggregates only: no record text, no case IDs.

    docker run --rm -v "C:\\clinverify_git\\repo:/work:ro" -v "C:\\clinverify_training:/train:ro" `
      -v "C:\\hf_models:/models:ro" -v "<four_way results folder>:/runs:ro" -e PYTHONPATH=/work/src -w /work `
      clinverify-py python scripts/verify_ft_adapters.py
"""
import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.models.training_data import frozen_splits  # noqa: E402
from clinverify.models.vllm_client import model_dir_digest  # noqa: E402

MODELS = ["Qwen3.5-9B", "Llama-3.1-8B-Instruct", "granite-4.2-8b", "Ministral-3-8B-Instruct-2512-BF16"]
VARIANTS = ["base", "rag", "ft", "rag_ft"]


def file_sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def value_sha(value) -> str:  # same as scripts/four_way.py sha()
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--train", type=Path, default=Path("/train"), help="training folder (bundle, fourway-<model>)")
    ap.add_argument("--models", type=Path, default=Path("/models"), help="base model folders")
    ap.add_argument("--runs", type=Path, default=Path("/runs"), help="four-way results folder")
    a = ap.parse_args()

    checks, models = {}, {}
    bundle = a.train / "plan-bundle-v1"
    manifest = json.loads((bundle / "manifest.json").read_text())
    manifest_sha = file_sha(bundle / "manifest.json")
    decision = json.loads((a.train / "decision.treatment_plan.json").read_text())

    splits, split_hash = frozen_splits(ROOT)
    checks["split_hash_matches_protocol_and_manifest"] = split_hash == manifest["split_sha256"]
    ids = {}
    for name in ("train", "val"):
        path = bundle / f"{name}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        ids[name] = [r["case_id"] for r in rows]
        checks[f"{name}_file_sha_matches_manifest"] = file_sha(path) == manifest["files"][name]
        checks[f"{name}_rows"] = len(rows)
        checks[f"{name}_rows_equal_manifest_count"] = len(rows) == manifest["counts"][name]
        checks[f"{name}_ids_unique"] = len(set(ids[name])) == len(rows)
        checks[f"{name}_ids_equal_frozen_split"] = set(ids[name]) == set(splits[name])
        checks[f"{name}_row_keys_ok"] = all(set(r) == {"case_id", "system", "user", "completion"} for r in rows)
    checks["test_ids_in_bundle"] = len(set(splits["test"]) & (set(ids["train"]) | set(ids["val"])))
    checks["train_val_overlap"] = len(set(ids["train"]) & set(ids["val"]))
    checks["decision_targets_sha_matches_manifest"] = decision["targets_sha256"] == manifest["decision"]["targets_sha256"]

    settings = {}
    for m in MODELS:
        d = a.train / f"fourway-{m}"
        run = json.loads((d / "run.json").read_text())
        cfg = json.loads((d / "adapter" / "adapter_config.json").read_text())
        steps = json.loads((d / "step_seconds.json").read_text())
        losses = [h for h in json.loads((d / "loss_history.json").read_text()) if "loss" in h and "step" in h]
        weights = d / "adapter" / "adapter_model.safetensors"
        settings[m] = run["settings"]

        base_digest = model_dir_digest(a.models / m)
        expected = {
            v: value_sha({"base": base_digest,
                          "adapter": model_dir_digest(d / "adapter") if v in ("ft", "rag_ft") else None})
            for v in VARIANTS
        }
        recorded = {v: json.loads((a.runs / m / f"{v}.metadata.json").read_text())["weights_digest"] for v in VARIANTS}

        models[m] = {
            "completed_full_schedule": run["status"] == "completed" and run["global_step"] == 230
            and not run["step_limited"] and run["training_metrics"]["epoch"] == 1.0,
            "bundle_sha_matches_manifest": run["bundle_sha256"] == manifest_sha,
            "decision_matches_manifest": run["decision"] == manifest["decision"],
            "adapter_config_matches_run": cfg["r"] == run["settings"]["lora_rank"]
            and cfg["lora_alpha"] == run["settings"]["lora_alpha"],
            "weights_digest_matches": {v: recorded[v] == expected[v] for v in VARIANTS},
            "lora_r_alpha_dropout": [cfg["r"], cfg["lora_alpha"], cfg["lora_dropout"]],
            "trainable_params_M": round(run["trainable_parameters"] / 1e6, 1),
            "trainable_pct": round(100 * run["trainable_parameters"] / run["total_parameters"], 2),
            "loss_step_1": round(losses[0]["loss"], 4),
            "loss_step_230": round(losses[-1]["loss"], 4),
            "train_loss_mean": round(run["training_metrics"]["train_loss"], 4),
            "eval_loss": round(run["validation_metrics"]["eval_loss"], 4),
            "median_s_per_step": round(statistics.median(steps), 1),
            "first_step_s": round(steps[0], 1),
            "train_runtime_min": round(run["training_metrics"]["train_runtime"] / 60, 1),
            "peak_gpu_gib": round(run["peak_gpu_allocated_bytes"] / 2**30, 1),
            "adapter_sha256": file_sha(weights),
            "adapter_bytes": weights.stat().st_size,
            "packages": run["packages"],
            "git_commit": run.get("git_commit"),
        }
    checks["settings_identical_across_models"] = all(s == settings[MODELS[0]] for s in settings.values())
    checks["settings"] = settings[MODELS[0]]

    print(json.dumps({"checks": checks, "models": models}, indent=1))
    ok = (all(v for k, v in checks.items() if isinstance(v, bool))
          and checks["test_ids_in_bundle"] == 0 and checks["train_val_overlap"] == 0
          and all(all(v for k, v in r.items() if isinstance(v, bool)) and all(r["weights_digest_matches"].values())
                  for r in models.values()))
    print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
