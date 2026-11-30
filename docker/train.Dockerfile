# LoRA fine-tuning environment for the four-way comparison (Qwen3.5 9B, Llama 3.1 8B, Granite 4.2 8B, Ministral 3 8B).
# Built on the pinned vLLM image so training and serving share torch 2.14.0+cu130 and transformers 5.22.2 (the team's
# requirements-training.txt pins transformers 4.57.3, which cannot load Qwen3.5). That environment is left unchanged.
#
#   docker build -f docker/train.Dockerfile -t clinverify-train .
#   docker run --rm --gpus all -v "${PWD}:/work" clinverify-train python -m pytest tests/test_training_package.py -q
FROM vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1
WORKDIR /work
RUN pip install --no-cache-dir peft accelerate bitsandbytes pandas==2.2.3 pytest==8.3.4 z3-solver==5.3.1.0 \
    && python3 -c "import peft, accelerate, bitsandbytes, transformers, torch; \
print('versions: peft', peft.__version__, 'accelerate', accelerate.__version__, 'bitsandbytes', bitsandbytes.__version__, \
'transformers', transformers.__version__, 'torch', torch.__version__)"
ENV PYTHONPATH=/work/src PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
ENTRYPOINT []
