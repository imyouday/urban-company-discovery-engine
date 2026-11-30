"""LLM wrapper: JSON generation (Groq free tier by default, or Gemini) with retries, plus embeddings
(local sentence-transformers by default, free and offline)."""
from __future__ import annotations

import json
import re
import time

import requests

from .common import get_secret, load_config

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_gemini = None
_local_model = None


def key_name(provider: str | None = None) -> str:
    provider = provider or load_config()["llm"]["provider"]
    return {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}.get(provider, "")


def _key(provider: str) -> str:
    k = get_secret(key_name(provider))
    if not k:
        raise RuntimeError(f"{key_name(provider)} is not set (environment variable or .streamlit/secrets.toml)")
    return k


def _parse_json(text: str):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    return json.loads(text)


def _groq(prompt: str, system: str | None, temperature: float):
    cfg = load_config()["llm"]
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    resp = requests.post(GROQ_URL, timeout=120, headers={"Authorization": f"Bearer {_key('groq')}"}, json={
        "model": cfg["model"], "messages": messages, "temperature": temperature,
        "response_format": {"type": "json_object"},
    })
    if resp.status_code == 429:
        raise RuntimeError(f"429 rate limit: {resp.headers.get('retry-after', '')}")
    resp.raise_for_status()
    return _parse_json(resp.json()["choices"][0]["message"]["content"])


def _gemini_call(prompt: str, system: str | None, temperature: float):
    global _gemini
    from google import genai
    from google.genai import types

    if _gemini is None:
        _gemini = genai.Client(api_key=_key("gemini"))
    resp = _gemini.models.generate_content(
        model=load_config()["llm"]["gemini_model"], contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system, temperature=temperature,
                                           response_mime_type="application/json"),
    )
    return _parse_json(resp.text)


def _ollama(prompt: str, system: str | None, temperature: float):
    cfg = load_config()["llm"]
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    resp = requests.post(f"{cfg['ollama_url']}/api/chat", timeout=600, json={
        "model": cfg["ollama_model"], "messages": messages, "stream": False, "format": "json",
        "options": {"temperature": temperature, "num_ctx": load_config()["llm"].get("num_ctx", 4096)},
    })
    resp.raise_for_status()
    return _parse_json(resp.json()["message"]["content"])


def generate_json(prompt: str, system: str | None = None, retries: int = 6, temperature: float = 0.0,
                  provider: str | None = None):
    """Always returns a parsed JSON object. Prompts must ask for a JSON object (not a bare array)."""
    provider = provider or load_config()["llm"]["provider"]
    call = {"groq": _groq, "gemini": _gemini_call, "ollama": _ollama}[provider]
    for attempt in range(retries):
        try:
            return call(prompt, system, temperature)
        except Exception as e:  # rate limits, transient errors, malformed JSON
            if attempt == retries - 1:
                raise
            msg = str(e)
            limited = "429" in msg or "RESOURCE_EXHAUSTED" in msg or "rate" in msg.lower()
            time.sleep(20 * (attempt + 1) if limited else 3)


def embed(texts: list[str], batch: int = 64) -> list[list[float]]:
    cfg = load_config()["llm"]
    if cfg.get("embedding_provider", "local") == "local":
        global _local_model
        from sentence_transformers import SentenceTransformer  # pipeline-only dependency

        if _local_model is None:
            _local_model = SentenceTransformer(cfg["embedding_model"])
        return _local_model.encode(texts, batch_size=batch, normalize_embeddings=True).tolist()

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=get_secret("GEMINI_API_KEY"))
    vectors = []
    for i in range(0, len(texts), 50):
        resp = client.models.embed_content(model=cfg["embedding_model"], contents=texts[i:i + 50],
                                           config=types.EmbedContentConfig(task_type="CLUSTERING"))
        vectors.extend([e.values for e in resp.embeddings])
        time.sleep(1)
    return vectors
