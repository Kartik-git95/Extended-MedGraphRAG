"""LLM providers: mock determinism + ollama/groq clients against mocked HTTP."""
import pytest

from providers import MockProvider, OllamaProvider, GroqProvider, get_provider, LLMError


def test_mock_is_deterministic():
    p = MockProvider()
    assert p.generate("Given the question: 'q'\n1. a cause b\n2. c treat d\n") == \
           p.generate("Given the question: 'q'\n1. a cause b\n2. c treat d\n")


def test_mock_summary_counts_relation_lines():
    out = MockProvider().generate("Given the question: 'q'\n\n1. a cause b\n2. c treat d\n3. e affect f\n")
    assert "3 relevant relation(s)" in out


def test_mock_final_answer_is_stable():
    from prompts import generate_chat_prompt
    out = MockProvider().generate(generate_chat_prompt("ctx", "q"))
    assert out.startswith("According to the provided research context")


def test_ollama_client_posts_to_generate(monkeypatch):
    import providers as prov

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"response": "  local answer  "}

    def fake_post(url, json=None, timeout=None):
        captured.update(url=url, payload=json)
        return FakeResponse()

    monkeypatch.setattr(prov.requests, "post", fake_post)
    p = OllamaProvider(host="http://localhost:11434/", model="llama3.2:3b")
    assert p.generate("prompt") == "local answer"
    assert captured["url"] == "http://localhost:11434/api/generate"
    assert captured["payload"]["model"] == "llama3.2:3b"
    assert captured["payload"]["stream"] is False


def test_groq_client_posts_openai_compatible(monkeypatch):
    import providers as prov

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "groq answer"}}]}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured.update(url=url, payload=json, headers=headers)
        return FakeResponse()

    monkeypatch.setattr(prov.requests, "post", fake_post)
    p = GroqProvider(api_key="k", model="llama-3.1-8b-instant", base_url="https://api.groq.com/openai/v1")
    out = p.generate("prompt")
    assert out == "groq answer"
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer k"
    assert captured["payload"]["model"] == "llama-3.1-8b-instant"
    assert captured["payload"]["messages"][0]["role"] == "system"


def test_groq_strips_reasoning_tags(monkeypatch):
    import providers as prov

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "<think>hidden reasoning</think>answer text"}}]}

    monkeypatch.setattr(prov.requests, "post", lambda *a, **k: FakeResponse())
    p = GroqProvider(api_key="k", model="m", base_url="https://x/v1")
    assert p.generate("prompt") == "answer text"


def test_groq_requires_key():
    with pytest.raises(LLMError):
        GroqProvider(api_key="", model="m", base_url="https://x/v1")


def test_get_provider_dispatch():
    kw = dict(ollama_host="http://l", ollama_model="m",
              groq_api_key="", groq_model="g", groq_base_url="https://g")
    assert get_provider("mock", **kw).__class__ is MockProvider
    assert get_provider("OLLAMA", **kw).__class__ is OllamaProvider
    with pytest.raises(LLMError):
        get_provider("nope", **kw)
