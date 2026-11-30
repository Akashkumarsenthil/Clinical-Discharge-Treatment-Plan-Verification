"""Smoke-test a model served by scripts/serve_vllm.ps1 with an INVENTED case (no patient data).

Checks: the schema-constrained plan parses, decoding is deterministic (two identical calls), thinking is off
(finish_reason "stop", short output), and the Model C repair loop runs against the real rule catalog.

    docker run --rm -v "${PWD}:/work" -v "C:\\hf_models:/models:ro" --add-host host.docker.internal:host-gateway \
        clinverify-py python scripts/smoke_vllm_model.py granite-4.2-8b
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinverify.models import model_a as A, model_c as C  # noqa: E402
from clinverify.models.vllm_client import VLLM, model_dir_digest, thinking_setting  # noqa: E402
from clinverify.rules.catalog import catalog  # noqa: E402

RECORD = ("HISTORY OF PRESENT ILLNESS\nInvented test patient, 24 years old, 1 day of periumbilical pain moving to the right "
          "lower quadrant, nausea, low-grade fever.\n\nPHYSICAL EXAMINATION\nTender at McBurney's point, guarding.\n\n"
          "LABORATORY RESULTS\n- White blood cells: 14.2 [high]\n\nIMAGING\nCT ABDOMEN: dilated non-compressible appendix "
          "11 mm, periappendiceal fat stranding, no abscess.")
FACTS = {1: {"pathology": "appendicitis", "facts": {"complicated": False}}}


def main(name: str, host: str = "http://host.docker.internal:8000") -> int:
    c = VLLM(name, host, digest=model_dir_digest(Path("/models") / name), thinking=thinking_setting(name))
    c.digest()
    outs = []
    for i in range(5):
        t = time.perf_counter()
        r = c.chat(A.SYSTEM_PROMPT, A.USER_TEMPLATE.format(case_id=1, record=RECORD), seed=298, temperature=0.0,
                   top_p=1.0, max_new_tokens=256, schema=A.PLAN_SCHEMA)
        outs.append(r["message"]["content"])
        print(f"call {i}: {time.perf_counter() - t:.2f}s finish={r['finish_reason']} tokens={r['eval_count']}")
    plan = A.parse_plan(1, outs[0])
    print("plan:", plan)
    print(f"deterministic: {len(set(outs)) == 1} ({len(set(outs))} distinct outputs over {len(outs)} identical calls)")
    out = C.repair_case(c, 1, RECORD, FACTS, catalog, max_rounds=3)
    for x in out["rounds"]:
        print(f"  round {x['round']}: {x['status']:<10} violated={x['violated']} "
              f"treatments={x['plan']['treatments']} postop_days={x['plan']['postop_antibiotic_days']}")
    print("stopped:", out["stopped"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
