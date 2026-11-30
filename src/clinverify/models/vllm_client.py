"""Local vLLM server client with the same interface as model_a.Ollama, so Model A, Model C and RAG run unchanged.

Used for the four-way comparison (base / +RAG / +FT / +RAG+FT): one serving engine for every variant, LoRA adapters
loaded by name, and the plan JSON schema enforced by vLLM's structured outputs. Thinking (reasoning) mode is switched
off through the chat template, so hybrid reasoning models (Qwen3.5, Granite 4.2) answer directly.

Only local servers are accepted (same rule as Ollama): MIMIC text must never reach a hosted service.
"""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from clinverify.models.model_a import local_ollama_host


# Models with a hybrid thinking mode get enable_thinking=False; the others get no template switch.
NO_THINKING_SWITCH = ("Ministral", "Llama")


def thinking_setting(model: str) -> Optional[bool]:
    return None if any(k.lower() in model.lower() for k in NO_THINKING_SWITCH) else False


def grammar_schema(schema):
    """The schema without keywords vLLM's grammar backend rejects ("Unimplemented keys: uniqueItems").
    Dropping uniqueItems is safe: model_a.parse_plan removes duplicate treatments."""
    if isinstance(schema, dict):
        return {k: grammar_schema(v) for k, v in schema.items() if k != "uniqueItems"}
    if isinstance(schema, list):
        return [grammar_schema(v) for v in schema]
    return schema


def model_dir_digest(model_dir: Path) -> str:
    """SHA-256 over the small files that identify a checkpoint (config, tokenizer, weight index or adapter config)."""
    h = hashlib.sha256()
    for name in sorted(p.name for p in Path(model_dir).iterdir() if p.is_file()):
        if name.endswith((".json", ".jinja", ".model")) or name == "merges.txt":
            h.update(name.encode())
            h.update((Path(model_dir) / name).read_bytes())
    return h.hexdigest()


class VLLM:
    """OpenAI-compatible chat client for a local `vllm serve` process.

    `model` is the served model name, or a LoRA adapter name registered with --lora-modules.
    `thinking=False` passes enable_thinking=False to the chat template (hybrid reasoning models: Qwen3.5, Granite 4.2).
    `thinking=None` sends no template switch (models without a thinking mode: Llama 3.1, Ministral 3).
    """

    def __init__(self, model: str, host: str = "http://127.0.0.1:8000", *, digest: str, timeout: int = 600,
                 thinking: Optional[bool] = False):
        self.model, self.host, self.timeout = model, local_ollama_host(host), timeout
        self._digest, self.thinking = digest, thinking

    def digest(self) -> str:
        served = {m["id"] for m in self._get("/v1/models")["data"]}
        if self.model not in served:
            raise ValueError(f"{self.model!r} is not served (served: {sorted(served)})")
        return self._digest

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(self.host + path, timeout=30) as resp:
            return json.loads(resp.read())

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.host + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as err:
            # vLLM's error text describes the request settings (not the prompt); keep it short.
            raise RuntimeError(f"vLLM HTTP {err.code}: {err.read().decode(errors='replace')[:300]}") from None

    def chat_messages(self, messages: list[dict], *, seed: int, temperature: float, top_p: float, max_new_tokens: int,
                      num_ctx: Optional[int] = None, schema: dict) -> dict:
        """num_ctx is accepted for interface compatibility; the context size is fixed when the server starts."""
        r = self._post("/v1/chat/completions", {
            "model": self.model, "messages": messages, "seed": seed, "temperature": temperature, "top_p": top_p,
            "max_tokens": max_new_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"name": "plan", "schema": grammar_schema(schema)}},
            # Mistral tokenizers reject chat-template kwargs, so the switch is sent only to hybrid reasoning models.
            **({"chat_template_kwargs": {"enable_thinking": self.thinking}} if self.thinking is not None else {}),
        })
        usage = r.get("usage") or {}
        # Same shape as an Ollama /api/chat response, so model_a.parse_plan and the generators work unchanged.
        return {"message": {"content": r["choices"][0]["message"]["content"] or ""},
                "prompt_eval_count": usage.get("prompt_tokens"), "eval_count": usage.get("completion_tokens"),
                "finish_reason": r["choices"][0].get("finish_reason")}

    def chat(self, system: str, user: str, **settings) -> dict:
        return self.chat_messages([{"role": "system", "content": system}, {"role": "user", "content": user}], **settings)
