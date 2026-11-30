# Neurosymbolic Verification of LLM-Generated Clinical Discharge and Treatment Plans

DATA 298A (MSDA Project I) · Team 6 · Section 22 · Topic 12

Language models now draft discharge and treatment plans, and the plans read well even when they are unsafe: a plan can discharge a patient before required labs return, or order a contraindicated medication, and still look reasonable. This project builds a **checker that verifies an LLM-generated care plan against rules written by the team (not by the model) before anyone acts on it.** The checker turns each plan into logic, tests it with an SMT solver (Z3), and, when a plan fails, names the broken rule.

> **Scope:** a single hospital-encounter setting. This is an experimental verification framework, not a clinical decision support product. "Valid" means a plan complies with our formal rules; it does not prove the plan is clinically correct.

## Quickstart 

The real data is credentialed and cannot be shared, so everything below runs on a **synthetic stand-in** with the same tables and columns (random values, nothing derived from real patients).

Verified from a fresh clone on macOS 15.7.3 (Apple Silicon), Python 3.12.2 and 3.13.7, 2026-11-04 (commit `04acfc4`): every command below exits 0 and 159 tests pass.

Use **Python 3.12 or 3.13** (CI runs 3.12). The pinned pandas 2.2.3 crashes with a segmentation fault on Python 3.14, so create the environment with `python3.12 -m venv .venv` if `python --version` shows 3.14.

```bash
git clone https://github.com/Akashkumarsenthil/Clinical-Discharge-Treatment-Plan-Verification.git
cd Clinical-Discharge-Treatment-Plan-Verification
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m pytest tests                                    # unit tests: synthetic data and toy rules only
python scripts/make_synthetic_data.py --out ~/synthetic_mimic
MIMIC_DIR=~/synthetic_mimic python scripts/data_demo.py all
MIMIC_DIR=~/synthetic_mimic python scripts/run_pipeline.py             # warehouse: raw -> staging -> mart -> data-quality checks
MIMIC_DIR=~/synthetic_mimic python scripts/run_pipeline.py --tables    # tables, rows and columns per layer
MIMIC_DIR=~/synthetic_mimic python scripts/run_pipeline.py --history   # the logged runs
python scripts/run_eval.py --plans tests/data/toy_labeled_plans.json --rules tests.toy_rules
python scripts/run_eval.py --plans tests/data/catalog_labeled_plans.json --rules clinverify.rules.catalog   # the v2.1 rule catalog (12 rules)
```

| Command | What it shows |
|---|---|
| `data_demo.py all` | the data pipeline in order: integrity check, samples, cleaning (duplicates), missing-value rules, transformations, validation checks that pass and fail on corrupted data, EDA, and patient-grouped splits with leakage tests |
| `run_pipeline.py` | the DuckDB warehouse: each layer built from the one before, data-quality checks that gate the load, and a run log; on synthetic data it uses the split file `data_demo.py` wrote, so run that first |
| `run_eval.py` | the Z3 verifier and evaluation harness: validity, escape rate, false rejects, solver time, and a logged run, first on toy rules and then on the draft rule catalog |

Runs on synthetic data write to `results/synthetic/` and never touch the real split file or EDA summary. With real PhysioNet access, point `MIMIC_DIR` at your own download instead (see Data and access).

## Where to find things

| I want to... | Go to |
|---|---|
| read the rules (what each checks, its source and strength) | [`docs/rule_catalog.md`](docs/rule_catalog.md) (generated from the code) |
| see the rule code | [`src/clinverify/rules/catalog.py`](src/clinverify/rules/catalog.py) (12 rules, v2.1) |
| check who signed off the rules | [`docs/rule_signoff.md`](docs/rule_signoff.md) (second reviewer: [`docs/rule_second_review.md`](docs/rule_second_review.md)) |
| independent plan labels / 0.85 scorer | [`docs/adjudication_labels.md`](docs/adjudication_labels.md) |
| add or change a rule | [`docs/rule_authoring.md`](docs/rule_authoring.md) |
| see how case facts (complicated, infection, biliary...) come from the record | [`docs/case_facts_mapping.md`](docs/case_facts_mapping.md) and [`src/clinverify/data/case_facts.py`](src/clinverify/data/case_facts.py) |
| see which rules the real data can actually test | [`docs/case_facts_mapping.md`](docs/case_facts_mapping.md) (section on coverage per rule) and [`docs/rule_eligibility_counts.csv`](docs/rule_eligibility_counts.csv) |
| validate the extracted case facts (manual audit) | `scripts/sample_for_audit.py`, then `scripts/summarize_audit.py` (steps in `docs/case_facts_mapping.md`) |
| see what Model A must output | [`docs/model_a_plan_format.md`](docs/model_a_plan_format.md) |
| verify a set of plans | `python scripts/verify_model_plans.py --plans <file>` |
| run Model C (Z3 names the broken rule, the model revises the plan, up to 3 rounds) | `python scripts/generate_model_c_plans.py --dry-run`; real runs: `--initial-plans <Model A .jsonl>`, then score each `_round<k>.json` with `verify_model_plans.py` (round 0 = Model A) |
| score labeled plans (validity, escape rate) | `python scripts/run_eval.py --plans tests/data/catalog_labeled_plans.json --rules clinverify.rules.catalog` |
| understand the data pipeline and splits | [`docs/data_engineering.md`](docs/data_engineering.md), [`docs/split_leakage_check.md`](docs/split_leakage_check.md) |
| see the metrics and targets | [`docs/metrics.md`](docs/metrics.md) |
| see the model proposals, the platform and architecture diagram and the model comparison (Workbook 2, section 4) | [`docs/workbook2_model_development.md`](docs/workbook2_model_development.md) |
| run everything for Workbook 2 (sections 3.1-4.5: data, stages and splits, case facts, population gaps, rule catalog check, models A and E on the GPU, warehouse demo) | [`notebooks/workbook2.ipynb`](notebooks/workbook2.ipynb); warehouse: `python scripts/run_pipeline.py` |
| run the live prototype (pick a validation case, see the plan accepted or rejected, inject a fault) | `streamlit run app/demo_app.py` (needs `MIMIC_DIR` data; live generation also needs a local Ollama server). Only validation cases are offered |
| run the Airflow pipeline (replaces Task Scheduler) | Local: [`docs/airflow_setup.md`](docs/airflow_setup.md). Cloud (one shared VM for the team): [`docs/airflow_cloud.md`](docs/airflow_cloud.md) — UI via IAP tunnel at `http://localhost:8080` (8080 is not public), login **admin** / **admin**. DAG: [`dags/clinverify_pipeline.dag.py`](dags/clinverify_pipeline.dag.py). Trigger params: `rag=on\|off`, `model=base\|ft` |
| generate Model A plans from the DuckDB warehouse | `python scripts/generate_model_a_plans.py --cohort validation --seed 298 --from-warehouse` (needs `MIMIC_DIR` warehouse after `run_pipeline.py`; CSV path remains the default without the flag) |
| score plans with G-Eval (local Ollama judge) | `python scripts/run_geval.py --plans <plans.json> --judge-model llama3.1:8b` — judge freeze: [`docs/geval_judge_freeze.md`](docs/geval_judge_freeze.md) (saved JSON omits `case_context`) |
| see the four-way ablation table (A0 / A+RAG / A+FT / A+RAG+FT) | [`docs/four_way_ablation_table.md`](docs/four_way_ablation_table.md) |
| compare four ~8B models x base/RAG/FT/RAG+FT (vLLM, judge calibration) | `scripts/four_way.py` (steps `prep`, `targets`, `generate`, `score`, `judge`); one command on a Windows GPU PC: `scripts/run_four_way.ps1`. Judge: [`docs/geval_judge_freeze.md`](docs/geval_judge_freeze.md) |
| run Model A, Model C and scoring on a Windows GPU PC with Docker | `scripts/run_local_gpu.ps1 -MimicDir <folder>` (validation split only; default model `qwen2.5:14b`) |
| run the no-notes ablation (labs, age and sex only) | `scripts/run_structured_only.py`; results: [`docs/structured_only_ablation.md`](docs/structured_only_ablation.md) |
| test whether two models differ on the same cases | `python scripts/paired_test.py --a <run A>.json --b <run B>.json --outcome checked_acceptance --cohort validation` (exact McNemar) |
| RAG prep (embed model + public guideline text, no MIMIC) | Embedder: [`docs/rag_embed_model.md`](docs/rag_embed_model.md) (`nomic-embed-text`). Corpus: [`data/guidelines/SOURCES.md`](data/guidelines/SOURCES.md) |
| follow tasks | Linear links at the end of this page |

## Human audit of case facts

The case facts the rules depend on (complicated, infection, biliary and others) are derived from ICD titles and discharge text. A stratified sample audit is recorded in [`docs/case_facts_validation.csv`](docs/case_facts_validation.csv) (116/116 rows reviewed, agreement with extraction 100%, 2026-10-27). Notes are per-row (54 distinct); all 41 AI-triage flags were reviewed and none overturned the extractor. That audit is mapping-consistency review on ICD/discharge evidence, not independent clinician sign-off. Details: [`docs/case_facts_mapping.md`](docs/case_facts_mapping.md) (Validation status). Tracked in Linear as T6-159.

To reproduce or re-review (PhysioNet access required; patient text stays local):

1. Draw the sample (same seed → same cases): `python scripts/sample_for_audit.py --per-stratum 5`  
   Writes `results/audit_sample.csv` (gitignored) and refreshes [`docs/audit_sample_ids_only.csv`](docs/audit_sample_ids_only.csv) (IDs and fact names only).
2. Fill `reviewer_agrees (yes/no/unsure)` in the local sheet. For True/False: yes if the record supports the value. For unknown: yes if the record really does not establish the fact.
3. Summarize counts only: `python scripts/summarize_audit.py` → [`docs/case_facts_validation.csv`](docs/case_facts_validation.csv).
4. Record reviewer, date, and agreement in `docs/case_facts_mapping.md` (Validation status). Never commit or share patient text.

The AI triage file (`results/audit_triage.csv`) is not validation and must not be copied into the review column.

## Approach

```mermaid
flowchart TD
    A["Clinical case<br/>MIMIC-IV / Ext-CDM"] --> B["LLM drafts a plan<br/>Models A to D"]
    B --> C["Plan parsed into<br/>a structured form"]
    C --> D{"Z3 verifier"}
    R["Team-written<br/>rule set"] --> D
    D -->|valid| E["Release for<br/>clinician review"]
    D -->|"invalid + rule ID"| F["Hold or return"]
    F -.->|"298B: repair loop"| B
```

Four models are built and compared on the same benchmark and splits:

| Model | Idea | Phase |
|---|---|---|
| **A** | LLM generates discharge/treatment plans directly | 298A |
| **B** | LLM translates goals and clinical notes into formal specifications | 298B |
| **C** | LLM generation with a solver in the loop: the solver names the broken rule and returns it for repair | 298B |
| **D** | LLM paired with a classical PDDL planner | 298B |

**Baseline (separate from the four models):** we reproduce Hager et al. (2024), Fig. 3, where the best open LLM (OASST 70B) reaches 54.9% mean diagnostic accuracy on the autonomous MIMIC-CDM task (2,400 cases). That number measures *diagnosis*, so it is **not directly comparable** with our plan-validity metric.

## Evaluation

| Metric | Role |
|---|---|
| Supported checked acceptance | Primary automatic, descriptive: correct diagnosis, verifier acceptance and at least one decided non-advisory clinical check / all scheduled covered cases; not clinical completeness |
| Independently adjudicated treatment validity | Research goal ≥ 0.85 on a predeclared record-evaluable covered cohort; scorer ready ([docs/adjudication_labels.md](docs/adjudication_labels.md)); unavailable until human eligibility and plan labels exist |
| Constraint-violation escape rate | Secondary: invalid plans that the verifier lets through |
| Repair success rate, translation fidelity, solver cost | Secondary (targets set before the metrics are frozen) |

**Definitions revised (2026-10-23, commit `84c3ca5`):** [docs/metrics.md](docs/metrics.md), with [protocol v1.1](docs/evaluation_protocol.json); [v1.0](docs/evaluation_protocol_v1.0.json) is archived. A local [feasibility check](docs/evaluation_feasibility.md) found the previous 85% automatic acceptance target impossible under strict unknown handling. It inspected validation and test facts, not Model A performance. The 116-row case-fact sample audit is recorded in [`docs/case_facts_validation.csv`](docs/case_facts_validation.csv); second-human rule sign-off remains pending. A definition freeze is not clinical validation or a signed Git release.

**Population unchanged:** keep the fixed 100-case test split. Score diagnosis accuracy on all 100 and automatic treatment metrics on the **73 cases covered by catalog v2.1**, without a numerical automatic acceptance target. Report the other 27 as unsupported for treatment, not clinical treatment failures. Keep strict unknowns visible as non-acceptances, not proven clinical errors. Missing covered-case outputs remain in the denominator; wrong diagnoses and plans with no decided blocking clinical check cannot earn primary automatic credit. Report unknown/not-applicable counts and advisory findings alongside rates.

The **0.85 research goal** now concerns independent clinical adjudication, not catalog acceptance. Reviewers must freeze record eligibility for all 73 cases before generation, then assess plan adequacy/completeness and validity independently. Report eligible coverage and reasons; do not select only verifier-passing cases. The label scorer is implemented ([docs/adjudication_labels.md](docs/adjudication_labels.md)); without human files the endpoint stays **unavailable**. Escape rate ≤ 0.05 likewise needs independent plan labels. The 116-row fact audit is not generated-plan evaluation. Automatic runs never manufacture a human score. Second rule-catalog review remains open ([docs/rule_second_review.md](docs/rule_second_review.md)).

## Data and access

| Dataset | Version | Role |
|---|---|---|
| [MIMIC-IV](https://physionet.org/content/mimiciv/3.1/) | v3.1 | admissions, diagnoses, labs, medications, source records |
| [MIMIC-IV-Ext-CDM](https://physionet.org/content/mimic-iv-ext-cdm/) | v1.1 | 2,400 curated cases across four abdominal pathologies (Hager et al.) |

Both are **credentialed PhysioNet data** (PhysioNet Credentialed Health Data License 1.5.0). **No patient data is stored in this repository.**

- Each person needs their own PhysioNet credentialing and signed data use agreement; data is never shared between people.
- Data lives outside the repo (default `~/data/mimic`, override with the `MIMIC_DIR` environment variable). `.gitignore` blocks data files.
- MIMIC text must not be sent to hosted LLM APIs (see PhysioNet's [LLM guidance](https://physionet.org/news/post/llm-responsible-use/)); use local models or synthetic examples.
- The repo contains only code, configuration, dataset manifests, case-ID split lists, synthetic examples and aggregate results.

## Data pipeline (implemented)

![Data pipeline: seven steps from download to fixed splits](docs/images/data_pipeline.png)

Every step is a function in `scripts/data_demo.py` (`manifest`, `samples`, `clean`, `missing`, `transform`, `validate`, `eda`, `splits`) and in the notebook `notebooks/data_pipeline_demo.ipynb`. Aggregate output of the exploratory analysis (counts only, no patient text):

![Exploratory data analysis overview](docs/images/eda_overview.png)

Main findings: classes are imbalanced (appendicitis 957 vs diverticulitis 257, 3.7x), about 29% of lab rows have no reference range (kept as `unknown`, never imputed), and 28.2% of flaggable lab results are abnormal.

## Project status

**DATA 298A (this semester):** verifier, team-written rule set, evaluation harness, benchmark, Model A, and the reproduced Hager et al. baseline.
**DATA 298B (next semester):** Models B and D (Model C's repair loop is already implemented and run on validation only), the full four-model comparison, expanded ablation and failure study, and a secondary case study on software deployment pipelines (which rules transfer, which do not).

| Workstream | State |
|---|---|
| Data access, manifests, integrity checks (SHA256) | done |
| Data cleaning, validation checks, EDA, fixed stratified splits grouped by patient (1,840 / 460 / 100, seed 298; split v2) | done (`src/clinverify/data`, `scripts/data_demo.py`) |
| Patient-level split leakage check (`scripts/patient_overlap_check.py`) | done: v1 had 5 of 2,383 patients crossing splits; fixed in v2 (0), see `docs/split_leakage_check.md` |
| Rule catalog and synthetic valid/invalid cases | **v2.1 for team sign-off**: 12 rules from 2025-2026 guidelines (sources within the course's 3-4 year limit), each with source location, strength, violation message and examples; 29 labeled synthetic plans; see `docs/rule_catalog.md` |
| Verifier (Z3), rule interface, evaluation harness | implemented and tested on the v2.1 catalog and 29 labeled synthetic plans (`scripts/run_eval.py`); advisory findings are non-blocking; protocol v1.1 retains fixed-cohort scoring, adds checked acceptance, and removes the infeasible automatic 85% target |
| Case facts from the record (`complicated`, `infection`, `biliary` and others) | first version done: derived from ICD titles, counts in `docs/case_facts_counts.csv`; 3 facts cannot be derived, see `docs/case_facts_mapping.md` |
| Model A plan format and verification script | done: `docs/model_a_plan_format.md`, `scripts/verify_model_plans.py` |
| Model A (local Ollama, qwen2.5:14b, schema-constrained output) | implemented in `src/clinverify/models/model_a.py`; run on the validation split only. The formal test runs (seeds 298, 299, 300) wait for frozen settings and the human eligibility review |
| Baseline reproduction (Hager et al. 2024) | reduced-scale run done: Llama 3.1 8B 4-bit, 400 cases, mean diagnostic accuracy 47.4% against 54.9% in the paper; not like-for-like (the 70B models do not fit on the team GPU), see `docs/baseline_notes.md` |

### Schedule

```mermaid
gantt
    title DATA 298A - proposed plan
    dateFormat YYYY-MM-DD
    axisFormat %b %d
    section Build
    Data pipeline                :done, 2026-09-10, 2026-10-08
    Rule catalog + CI            :active, 2026-09-25, 2026-10-22
    Verifier + harness + Model A :2026-10-09, 2026-11-05
    Baseline reproduction        :2026-10-23, 2026-11-26
    Benchmark runs               :2026-11-06, 2026-12-01
    section Milestones
    Team Meeting 1               :milestone, 2026-10-08, 0d
    Progress Report 2            :milestone, 2026-10-22, 0d
    Workbook 2                   :milestone, 2026-11-11, 0d
    Team Meeting 2               :milestone, 2026-11-12, 0d
    Final report                 :milestone, 2026-12-07, 0d
    Final presentation           :milestone, 2026-12-08, 0d
```

## Repository layout

```
README.md
abstract/           the submitted project abstract (PDF), with a note on two out-of-date statements
papers/             31 PDFs: the 13 Workbook 1 papers, 10 later additions, and a medical LLM literature review set, with an index (papers/README.md)
report/             written report: Workbook 2 and final report (see report/README.md)
workbook/           Workbook 1 (report sections 1 and 2), submitted
presentation/       slides and demo material for the checkpoints
notebooks/          data pipeline demo (extraction, cleaning, EDA, splits, stage table, case facts, population gaps, rule checks)
scripts/            data_demo.py (data pipeline, one step at a time), make_synthetic_data.py, run_eval.py (score labeled plans), verify_model_plans.py (verify Model A plans on real cases), case_facts_counts.py, sample_for_audit.py and summarize_audit.py (audit of the derived facts), patient_overlap_check.py, build_rule_catalog_doc.py
src/clinverify/
    data/           loading, cleaning, validation, splits and leakage checks; case_facts.py (facts from ICD titles); case_loader.py (attach facts to Model A plans); synthetic data generator
    plan.py         starter schema for a structured plan
    rules/          rule interface (done) and the rule catalog (v2.1, 12 rules from 2025-2026 sources, pending team sign-off)
    verifier/       plan -> Z3 check, names every violated rule (done, tested on the v2.1 catalog)
    models/         Model A (298A, implemented); Model C repair loop (model_c.py, implemented); vLLM client and LoRA fine-tuning
                    (vllm_client.py, finetune.py, training_data.py); Models B and D (298B) (planned)
    eval/           evaluation harness (validity, escape rate, false rejects, solver time, bootstrap intervals); model_run.py (verify a batch of Model A plans);
                    geval.py and faithfulness.py (local LLM judges); seed_summary.py (seeds 298-300); paired.py (McNemar); adjudication.py (human labels)
tests/              unit tests on synthetic data and toy rules
.github/workflows/  CI: runs the tests on every push
data/               data/README.md; data/splits holds case IDs only (all patient data is gitignored)
docs/               data engineering (report section 3), data collection, data dictionary, metrics (draft), baseline notes, split leakage check, rule catalog and sign-off, case-fact mapping and counts, Model A plan format, Workbook 2 model development (4.1 to 4.4), figures
results/            aggregate EDA summary (no patient data); run outputs stay local
requirements.txt    pinned Python packages for the data pipeline
```

## Reproducibility

- Python 3.10+; install the pinned packages with `pip install -r requirements.txt`.
- Fixed, versioned splits; every reported run records its configuration and random seed.
- The data pipeline runs end to end with `python scripts/data_demo.py all`, on synthetic data (see Quickstart) or on the real data once it is downloaded to `MIMIC_DIR` (steps: `manifest`, `samples`, `clean`, `missing`, `transform`, `validate`, `eda`, `splits`). Tests: `python -m pytest tests`.
- Goal: another person can clone the repo and reproduce each reported result without help.

## Work areas

| Area | What it covers |
|---|---|
| Data access and pipeline | credentialed data, manifests, integrity checks, ingestion |
| Model A | plan generation and its output format |
| Metrics, splits and baseline | evaluation protocol, fixed splits, baseline reproduction |
| Rules and verifier | rule catalog, case facts, Z3 verifier |
| Environment and CI | reproducible setup, tests, compute |

Task tracking in Linear (cycles, one assignee per issue, linked artifacts on closed issues):

- [All issues](https://linear.app/298a-team-6-neurosymbolic/team/T6/all)
- [Current cycle by assignee](https://linear.app/298a-team-6-neurosymbolic/view/team-6-board-current-cycle-by-assignee-be2c75252684) (dashboard view)
- [Project page](https://linear.app/298a-team-6-neurosymbolic/project/sec22-team6-topic12-neurosymbolic-verification-of-llm-plans-9c8482aa0d9c/overview) (milestones, status updates)

## References

The 13 papers used in the project plan (numbering matches Workbook 1). The full reading list, including later additions and the medical LLM literature review, is in [papers/README.md](papers/README.md).

1. Guan, L., Valmeekam, K., Sreedharan, S., & Kambhampati, S. (2023). Leveraging pre-trained large language models to construct and utilize world models for model-based task planning. *NeurIPS 36*. https://arxiv.org/abs/2305.14909
2. Hager, P., Jungmann, F., Holland, R., Bhagat, K., Hubrecht, I., Knauer, M., Vielhauer, J., Makowski, M., Braren, R., Kaissis, G., & Rueckert, D. (2024). Evaluation and mitigation of the limitations of large language models in clinical decision-making. *Nature Medicine*, 30, 2613-2622. https://doi.org/10.1038/s41591-024-03097-1 (**baseline to reproduce**)
3. Hekmatnejad, M., Simms, A. M., & Fainekos, G. (2019). Model checking clinical decision support systems using SMT. *arXiv:1901.04545*. https://arxiv.org/abs/1901.04545
4. Huang, J., Chen, X., Mishra, S., Zheng, H. S., Yu, A. W., Song, X., & Zhou, D. (2024). Large language models cannot self-correct reasoning yet. *ICLR*. https://arxiv.org/abs/2310.01798
5. Kambhampati, S., Valmeekam, K., Guan, L., Verma, M., Stechly, K., Bhambri, S., Saldyt, L. P., & Murthy, A. B. (2024). Position: LLMs can't plan, but can help planning in LLM-Modulo frameworks. *ICML*, PMLR 235, 22895-22907. https://proceedings.mlr.press/v235/kambhampati24a.html
6. Liu, B., Jiang, Y., Zhang, X., Liu, Q., Zhang, S., Biswas, J., & Stone, P. (2023). LLM+P: Empowering large language models with optimal planning proficiency. *arXiv:2304.11477*. https://arxiv.org/abs/2304.11477
7. Olausson, T. X., Inala, J. P., Wang, C., Gao, J., & Solar-Lezama, A. (2024). Is self-repair a silver bullet for code generation? *ICLR*. https://arxiv.org/abs/2306.09896
8. Pan, L., Albalak, A., Wang, X., & Wang, W. Y. (2023). Logic-LM: Empowering large language models with symbolic solvers for faithful logical reasoning. *Findings of EMNLP 2023*, 3806-3824. https://doi.org/10.18653/v1/2023.findings-emnlp.248
9. Shinn, N., Cassano, F., Berman, E., Gopinath, A., Narasimhan, K., & Yao, S. (2023). Reflexion: Language agents with verbal reinforcement learning. *NeurIPS 36*. https://arxiv.org/abs/2303.11366
10. Singhal, K., Azizi, S., Tu, T., Mahdavi, S. S., et al. (2023). Large language models encode clinical knowledge. *Nature*, 620, 172-180. https://doi.org/10.1038/s41586-023-06291-2
11. Valmeekam, K., Marquez, M., & Kambhampati, S. (2023a). Can large language models really improve by self-critiquing their own plans? *arXiv:2310.08118*. https://arxiv.org/abs/2310.08118
12. Valmeekam, K., Marquez, M., Olmo, A., Sreedharan, S., & Kambhampati, S. (2023b). PlanBench: An extensible benchmark for evaluating large language models on planning and reasoning about change. *NeurIPS 36 (Datasets and Benchmarks)*. https://arxiv.org/abs/2206.10498
13. Ye, X., Chen, Q., Dillig, I., & Durrett, G. (2023). SatLM: Satisfiability-aided language models using declarative prompting. *NeurIPS 36*. https://arxiv.org/abs/2305.09656

Tools and data: de Moura, L., & Bjørner, N. (2008). [Z3: An efficient SMT solver](https://doi.org/10.1007/978-3-540-78800-3_24). Johnson, A. E. W., et al. (2023). [MIMIC-IV, a freely accessible electronic health record dataset](https://doi.org/10.1038/s41597-022-01899-x). *Scientific Data*, 10, 1.
