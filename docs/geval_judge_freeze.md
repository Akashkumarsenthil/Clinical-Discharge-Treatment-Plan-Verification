# G-Eval judge freeze

Two entries, for two different comparisons:

- **v2 (`gemma4:31b`)** judges the multi-model comparison in `scripts/four_way.py` (PR #56: four ~8B models, Llama among them).
- **v1 (`llama3.1:8b`)** stays the judge for `scripts/run_geval.py` and the Model A table in [`four_way_ablation_table.md`](four_way_ablation_table.md) (A0 / A+RAG / A+FT / A+RAG+FT). Llama is not compared there, so it does not judge itself.

## v2: four-way comparison judge

**Status:** frozen for the four-way comparison (G-Eval and faithfulness)  
**Date:** 2026-11-30  
**Owner:** Sneha

### Why v1 had to change

PR #56 compares Qwen3.5-9B, Llama-3.1-8B, Granite 4.2 8B and Ministral 3 8B. The v1 judge, `llama3.1:8b`, is now one of the compared models, so it would be grading itself. `scripts/four_way.py` therefore refuses any judge from a compared family (qwen, llama, granite, mistral, ministral). PR #56 also added `think: False` to the G-Eval call, which changes the v1 settings.

### Locked settings

| Setting | Value |
|---|---|
| Judge model | `gemma4:31b` (local Ollama only) |
| Used for | G-Eval (all 16 cells) and faithfulness (RAG cells) in `scripts/four_way.py judge` |
| Temperature | `0` |
| Thinking | off (`think: False`), so the judge returns a score or label instead of spending its token budget on reasoning |
| G-Eval prompt and criteria | unchanged from v1: `SCORE_PROMPT` + `CRITERIA` in `src/clinverify/eval/geval.py`, scores 1-5 |
| Faithfulness prompt | `CLAIM_PROMPT` in `src/clinverify/eval/faithfulness.py`, labels SUPPORTED / CONTRADICTED / NOT_ADDRESSED, seed 298 |
| Family rule | the judge must not belong to a compared model family (`judge_conflict` in `scripts/four_way.py`) |
| Calibration gate | the judge must pass the 9 known-answer probes in `CALIBRATION` (accuracy at least 8/9, and at least one CONTRADICTED caught) before anything is scored |

Pass `--judge-model gemma4:31b` (or `-JudgeModel gemma4:31b` in `scripts/run_four_way.ps1`); the scripts have no default judge.

### Evidence (no patient text)

- Calibration, as reported by Rajesh in PR #56 on an RTX 4090: `gemma4:31b` passed 9/9. `gemma3:1b` failed at 4/9 (it answered SUPPORTED to everything), so the gate works.
- That 9/9 was measured before commit `ee5a46c`, which changed the R-PAN-001 probe to the real decision wording and made `parse_label` match whole words. **Re-run the calibration with `gemma4:31b` before any four-way result is reported.**
- The calibration file `results/model_runs/four_way/judge_calibration_gemma4_31b.json` is written on the machine that runs the judge (gitignored). Re-check it there before the results are reported.

### Checked: `think: False` with a non-thinking judge

Checked on 2026-11-30 with `llama3.1:8b` (local Ollama 0.40.16) on an invented case, no patient data: the G-Eval call with `think: False` returned the bare score ("5") for all four criteria, no error and no neutral fallback. So the v1 judge still works with the new setting (PR #56 review, point 2).

### Open before results are reported

- Re-run the judge calibration after commit `ee5a46c` (see Evidence).

Do **not** change the judge model, prompts, criteria or the calibration gate without a new entry here (v3). MIMIC and clinical notes must never go to a hosted API.

---

## v1: smoke-test judge and Model A table judge (not used for the multi-model comparison)

**Status:** frozen for local smoke / four-way table work  
**Date:** 2026-11-14  
**Owner:** Sneha

### Locked settings

| Setting | Value |
|---|---|
| Judge model | `llama3.1:8b` (local Ollama only) |
| Temperature | `0` |
| Criteria | coherence, relevance, fluency, groundedness (1–5) |
| Prompt template | `SCORE_PROMPT` + `CRITERIA` in `src/clinverify/eval/geval.py` |
| CLI | `scripts/run_geval.py` (default `--judge-model llama3.1:8b`) |

Do **not** change the judge prompt, criteria text, or default model without a new freeze note and a new four-way table column version. MIMIC / clinical notes must never go to a hosted API.

Saved G-Eval JSON (`batch_score` / `run_geval.py`) keeps scores and `plan_text` / `case_id` only — **`case_context` is not written** to results files (used in memory for judging only).

### Smoke evidence (no patient text)

- Plans: warehouse smoke, 2 validation cases (`qwen2.5:14b`, seed 298)
- Command: `python scripts/run_geval.py --plans …/warehouse_smoke/…json --judge-model llama3.1:8b --limit 2`
- Result (2026-11-15 UTC): `n=2`, composite mean **4.125** (min 3.75, max 4.5)
- Per-criterion means: coherence 4, relevance 4, fluency 4, groundedness 4.5
- Artifact path (local only): `results/geval/smoke/`

Full 460-case G-Eval waits for cloud Ollama / GPU; this smoke locks the judge contract.

Four-way results shell (A0 / A+RAG / A+FT / A+RAG+FT) and RAG circularity caveat: [`four_way_ablation_table.md`](four_way_ablation_table.md).
