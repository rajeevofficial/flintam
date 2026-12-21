"""Model connections, with fake clients: no network, no key, no cost."""

import importlib.util
from types import SimpleNamespace

import pytest

from flint.agents.connections import (
    GEMINI_CARBON, ClaudeConnection, GeminiConnection, connection_for, has_credentials,
)


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


needs_gemini = pytest.mark.skipif(not _has("google.genai"), reason="needs the gemini extra")
needs_anthropic = pytest.mark.skipif(not _has("anthropic"), reason="needs the llm extra")


class FakeGemini:
    def __init__(self, text="ACTION: up", prompt=100, cached=0, candidates=10, thoughts=0,
                 version="gemini-4-carbon-001"):
        self.calls = []
        self.text = text
        self.usage = SimpleNamespace(prompt_token_count=prompt, cached_content_token_count=cached,
                                     candidates_token_count=candidates,
                                     thoughts_token_count=thoughts)
        self.version = version
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self.text, usage_metadata=self.usage,
                               model_version=self.version, prompt_feedback=None)


class FakeClaude:
    def __init__(self):
        self.calls = []
        usage = SimpleNamespace(input_tokens=100, output_tokens=10,
                                cache_creation_input_tokens=0, cache_read_input_tokens=0)
        self.messages = SimpleNamespace(create=lambda **kw: self.calls.append(kw) or SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ACTION: up")], usage=usage,
            stop_reason="end_turn", model="claude-sonnet-5-5"))


def test_connection_for_picks_provider_by_name():
    assert isinstance(connection_for(GEMINI_CARBON, client=FakeGemini()), GeminiConnection)
    assert isinstance(connection_for("claude-sonnet-5-5", client=FakeClaude()), ClaudeConnection)
    with pytest.raises(ValueError):
        connection_for("gpt-6", client=object())


@needs_gemini
def test_gemini_cost_counts_cached_and_thinking():
    fake = FakeGemini(prompt=1_000_000, cached=500_000, candidates=100_000, thoughts=400_000)
    reply = GeminiConnection(GEMINI_CARBON, client=fake).ask("system", "prompt")
    assert reply.cost_usd == pytest.approx(0.5 * 4 + 0.5 * 0.20 + 0.5 * 20)


@needs_gemini
def test_gemini_missing_counts_are_zero():
    fake = FakeGemini(prompt=1_000_000, cached=None, candidates=0, thoughts=None)
    reply = GeminiConnection(GEMINI_CARBON, client=fake).ask("system", "prompt")
    assert reply.cost_usd == pytest.approx(4.00)


@needs_gemini
def test_gemini_reply_without_text_is_a_refusal_and_still_costs():
    fake = FakeGemini(text=None, prompt=1000, candidates=0, thoughts=500)
    reply = GeminiConnection(GEMINI_CARBON, client=fake).ask("system", "prompt")
    assert reply.refused is True
    assert reply.cost_usd > 0


@needs_gemini
def test_gemini_sends_system_prompt_and_model():
    fake = FakeGemini()
    reply = GeminiConnection(GEMINI_CARBON, client=fake).ask("the task", "the grid")
    call = fake.calls[0]
    assert call["model"] == GEMINI_CARBON
    assert call["config"].system_instruction == "the task"
    assert call["contents"] == "the grid"
    assert reply.text == "ACTION: up"
    assert reply.model_version == "gemini-4-carbon-001"


@needs_gemini
def test_gemini_thinking_level_is_a_setting():
    fake = FakeGemini()
    GeminiConnection(GEMINI_CARBON, client=fake, thinking="high").ask("s", "p")
    GeminiConnection(GEMINI_CARBON, client=fake, thinking="on").ask("s", "p")
    assert str(fake.calls[0]["config"].thinking_config.thinking_level).endswith("HIGH")
    assert fake.calls[1]["config"].thinking_config is None  # the model's own default


def test_gemini_key_only_from_environment(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert not has_credentials(GEMINI_CARBON)
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    assert has_credentials(GEMINI_CARBON)


def test_claude_connection_turns_thinking_on():
    fake = FakeClaude()
    ClaudeConnection("claude-sonnet-5-5", client=fake).ask("s", "p")
    ClaudeConnection("claude-sonnet-5-5", client=fake, thinking="off").ask("s", "p")
    assert fake.calls[0]["thinking"] == {"type": "adaptive"}
    assert "thinking" not in fake.calls[1]


# -- review fixes ----------------------------------------------------------------

def _real_response(*parts):
    from google.genai import types
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=list(parts)))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=10, candidates_token_count=5),
        model_version="v")


@needs_gemini
def test_gemini_parts_are_joined_by_lines_and_thoughts_skipped():
    from google.genai import types
    response = _real_response(types.Part(text="secret plan", thought=True),
                              types.Part(text="NOTES: a"), types.Part(text="ACTION: up"))
    fake = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: response))
    reply = GeminiConnection(GEMINI_CARBON, client=fake).ask("s", "p")
    assert reply.text == "NOTES: a\nACTION: up"


def test_gemini_network_errors_become_api_failures():
    httpx = pytest.importorskip("httpx2")  # the HTTP library google-genai 3.8 uses
    from flint.agents.connections import ApiFailure

    def boom(**kw):
        raise httpx.RemoteProtocolError("server disconnected")
    fake = SimpleNamespace(models=SimpleNamespace(generate_content=boom))
    with pytest.raises(ApiFailure, match="disconnected"):
        GeminiConnection(GEMINI_CARBON, client=fake).ask("s", "p")


@needs_gemini
def test_gemini_client_has_a_timeout_and_patient_retries(monkeypatch):
    from google import genai
    made = {}
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(genai, "Client", lambda **kw: made.update(kw) or FakeGemini())
    GeminiConnection(GEMINI_CARBON).ask("s", "p")
    options = made["http_options"]
    assert options.timeout == 600_000
    assert options.retry_options.attempts == 8


def test_claude_text_blocks_are_joined_by_lines():
    usage = SimpleNamespace(input_tokens=1, output_tokens=1,
                            cache_creation_input_tokens=0, cache_read_input_tokens=0)
    response = SimpleNamespace(content=[SimpleNamespace(type="text", text="NOTES: a"),
                                        SimpleNamespace(type="text", text="ACTION: up")],
                               usage=usage, stop_reason="end_turn", model="m")
    fake = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: response))
    assert ClaudeConnection("claude-sonnet-5-5", client=fake).ask("s", "p").text == \
        "NOTES: a\nACTION: up"
