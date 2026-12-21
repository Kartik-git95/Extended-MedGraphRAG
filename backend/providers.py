"""LLM provider dispatch: mock | ollama | groq — one switch, no code changes.

The chat pipeline only calls `generate(prompt)`, so every provider hides
behind the same tiny interface:

  mock    — deterministic stub for the sandbox and pytest. It composes its
            reply from the prompt's relation lines, so answers stay stable
            and assertions on citations stay meaningful. NEVER calls a
            network.
  ollama  — local + offline. POST {OLLAMA_HOST}/api/generate (the same
            endpoint the baseline's ollama client uses).
  groq    — online free tier. POST {GROQ_BASE_URL}/chat/completions
            (OpenAI-compatible; same call the baseline makes through the
            openai SDK).

The ollama and groq clients are plain HTTP (requests) so unit tests can
mock the transport and no SDK is required to import the module.
"""
from __future__ import annotations

import logging
import re

import requests

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class MockProvider:
    """Deterministic provider for the sandbox / CI.

    Recognises the pipeline's two prompt kinds:
      * the relation-summary prompt ("Given the question: ...") -> a fixed
        one-paragraph summary listing what the relations show;
      * the final chat answer (contains 'AMD RESEARCH ASSISTANT') -> a fixed
        assistant-style paragraph.
    Both replies mention the mock provider so nobody mistakes it for a real
    model's output.
    """

    name = "mock"

    def generate(self, prompt: str, temperature: float = 0.1, max_tokens: int = 400) -> str:
        if "AMD RESEARCH ASSISTANT" in prompt:
            return (
                "According to the provided research context, the retrieved knowledge-graph "
                "relations support the statements in the summary below; every supporting "
                "relation is listed as a citation with its publication source. (mock provider: "
                "deterministic answer for offline testing — run with LLM_PROVIDER=ollama or "
                "groq for real generated text.)"
            )
        # Summary step: name the relations found (deterministic, no invention).
        m = re.search(r"Given the question: '(.*)'", prompt)
        question = m.group(1) if m else "the question"
        rel_lines = [ln.strip() for ln in prompt.splitlines() if re.match(r"^\d+\. ", ln.strip())]
        shown = "; ".join(r[:80] for r in rel_lines[:5])
        return (
            f"Summary of the retrieved relations for '{question}': the graph contains "
            f"{len(rel_lines)} relevant relation(s). {shown} "
            f"(mock provider summary; citations below are attached programmatically.)"
        )


class OllamaProvider:
    """Local, offline provider (Ollama REST API — same endpoint the baseline uses)."""

    name = "ollama"

    def __init__(self, host: str, model: str, timeout: float = 300.0):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout

    def generate(self, prompt: str, temperature: float = 0.1, max_tokens: int = 400) -> str:
        r = requests.post(
            f"{self.host}/api/generate",
            json={"model": self.model, "prompt": prompt, "stream": False,
                  "options": {"temperature": temperature}},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json().get("response", "").strip()


class GroqProvider:
    """Groq free tier (OpenAI-compatible /chat/completions endpoint)."""

    name = "groq"

    def __init__(self, api_key: str, model: str, base_url: str, timeout: float = 120.0):
        if not api_key:
            raise LLMError("GROQ_API_KEY is not set (see .env.example)")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def generate(self, prompt: str, temperature: float = 0.1, max_tokens: int = 400) -> str:
        r = requests.post(
            f"{self.base_url}/chat/completions",
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": "You are a medical knowledge assistant."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        # Reasoning models can emit <think>...</think>; strip it like the baseline.
        return re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()


def get_provider(provider: str, *, ollama_host: str, ollama_model: str,
                 groq_api_key: str, groq_model: str, groq_base_url: str):
    """Build the provider named by settings.llm_provider."""
    provider = (provider or "ollama").strip().lower()
    if provider == "mock":
        return MockProvider()
    if provider == "ollama":
        return OllamaProvider(host=ollama_host, model=ollama_model)
    if provider == "groq":
        return GroqProvider(api_key=groq_api_key, model=groq_model, base_url=groq_base_url)
    raise LLMError(f"Unknown LLM_PROVIDER: {provider!r} (expected mock|ollama|groq)")
