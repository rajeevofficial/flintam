"""Connections to the language models the comparison player can use.

A connection sends the task and one turn's prompt to a model and returns the
reply's text and what the call cost. Everything else about the player (its
prompt, notes and spending cap) lives in `flint.agents.llm` and is the same
for every model. The SDKs are optional dependencies, loaded only when a real
call is made: `pip install 'flint-am[llm]'` for Claude, `'flint-am[gemini]'`
for Gemini.
"""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass
from typing import Protocol

GEMINI_CARBON = "gemini-4-carbon"

# US dollars per million tokens: (input, output, cache write, cache read).
# Published prices, checked 2026-12-09. Gemini caches by itself, with no
# charge to write; its thinking tokens are billed as output.
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-fable-5-2": (8.00, 40.00, 10.00, 0.20),
    GEMINI_CARBON: (4.00, 20.00, 0.0, 0.20),
}
# A run is hours of calls: a passing server error (500, overloaded) is retried
# with backoff rather than ending the game. Only a lasting failure stops it.
MAX_RETRIES = 8
MAX_TOKENS = 16_000
TIMEOUT_MS = 600_000  # one call; a timed-out call is retried like a server error
# Exceptions from these modules are API or network failures: they end the run
# (marked incomplete), never crash it.
API_MODULES = ("anthropic", "google", "httpx", "httpx2", "httpcore", "aiohttp", "requests",
               "urllib3")
THINKING = ("on", "off", "low", "medium", "high")

CLAUDE_MISSING = ("the language-model agent needs Claude API credentials: sign in with "
                  "`ant auth login`, or set ANTHROPIC_API_KEY")
GEMINI_MISSING = "the language-model agent needs a Gemini API key: set GEMINI_API_KEY"


@dataclass(frozen=True)
class Reply:
    text: str
    cost_usd: float
    refused: bool
    model_version: str | None = None


class Connection(Protocol):
    model: str

    def ask(self, system: str, prompt: str) -> Reply: ...


class ApiFailure(Exception):
    """A model call failed for good (after the SDK's own retries)."""


def provider(model: str) -> str:
    if model.startswith("claude-"):
        return "claude"
    if model.startswith("gemini-"):
        return "gemini"
    raise ValueError(f"unknown model '{model}': names start with 'claude-' or 'gemini-'")


def connection_for(model: str, client=None, thinking: str = "on") -> Connection:
    if thinking not in THINKING:
        raise ValueError(f"unknown thinking setting '{thinking}' (choose from {', '.join(THINKING)})")
    kind = provider(model)
    if model not in PRICES:
        raise ValueError(f"no known price for model '{model}', so spending can't be capped "
                         f"(known: {', '.join(PRICES)})")
    if kind == "claude":
        return ClaudeConnection(model, client, thinking)
    return GeminiConnection(model, client, thinking)


def has_credentials(model: str = "claude-sonnet-5-5") -> bool:
    """A key in the environment, or (Claude only) a saved `ant auth login` sign-in.

    Only whether the sign-in's settings exist is checked; stored credentials
    are never opened here (the SDK reads them itself). A Gemini key is read
    only from the environment.
    """
    if provider(model) == "gemini":
        return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    if any(os.environ.get(v) for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                                       "ANTHROPIC_PROFILE")):
        return True
    root = os.environ.get("ANTHROPIC_CONFIG_DIR") or os.path.expanduser("~/.config/anthropic")
    configs = os.path.join(root, "configs")
    return os.path.isdir(configs) and any(n.endswith(".json") for n in os.listdir(configs))


def missing_credentials_message(model: str) -> str:
    return GEMINI_MISSING if provider(model) == "gemini" else CLAUDE_MISSING


def sdk_installed(model: str) -> bool:
    if provider(model) == "gemini":
        return importlib.util.find_spec("google.genai") is not None
    return importlib.util.find_spec("anthropic") is not None


def sdk_hint(model: str) -> str:
    if provider(model) == "gemini":
        return "the Google Gen AI SDK is not installed (pip install 'flint-am[gemini]')"
    return "the Anthropic SDK is not installed (pip install 'flint-am[llm]')"


def _price(model: str, fresh_in: int, out: int, write: int, read: int) -> float:
    p_in, p_out, p_write, p_read = PRICES[model]
    return (fresh_in * p_in + out * p_out + write * p_write + read * p_read) / 1_000_000


class ClaudeConnection:
    def __init__(self, model: str, client=None, thinking: str = "on"):
        self.model = model
        self.client = client
        self.thinking = thinking

    def _client(self):
        if self.client is None:
            if not has_credentials(self.model):
                raise RuntimeError(CLAUDE_MISSING)
            try:
                import anthropic
            except ImportError as e:
                raise RuntimeError(sdk_hint(self.model)) from e
            self.client = anthropic.Anthropic(max_retries=MAX_RETRIES)
        return self.client

    def ask(self, system: str, prompt: str) -> Reply:
        client = self._client()
        extra = {} if self.thinking == "off" else {"thinking": {"type": "adaptive"}}
        try:
            response = client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, system=system,
                messages=[{"role": "user", "content": prompt}], **extra)
        except TypeError as e:
            if "authentication" in str(e):  # the SDK found no credential it could use
                raise RuntimeError(CLAUDE_MISSING) from e
            raise
        except Exception as e:
            if not _api_error(e):
                raise
            raise ApiFailure(f"{type(e).__name__}: {e}") from e
        u = response.usage
        cost = _price(self.model, u.input_tokens, u.output_tokens,
                      getattr(u, "cache_creation_input_tokens", 0) or 0,
                      getattr(u, "cache_read_input_tokens", 0) or 0)
        text = "\n".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        return Reply(text, cost, getattr(response, "stop_reason", None) == "refusal",
                     getattr(response, "model", None))


class GeminiConnection:
    def __init__(self, model: str, client=None, thinking: str = "on"):
        self.model = model
        self.client = client
        self.thinking = thinking

    def _client(self):
        if self.client is None:
            if not has_credentials(self.model):
                raise RuntimeError(GEMINI_MISSING)
            try:
                from google import genai
                from google.genai import types
            except ImportError as e:
                raise RuntimeError(sdk_hint(self.model)) from e
            retry = types.HttpRetryOptions(attempts=MAX_RETRIES)
            self.client = genai.Client(http_options=types.HttpOptions(timeout=TIMEOUT_MS,
                                                                      retry_options=retry))
        return self.client

    def _config(self, system: str):
        from google.genai import types
        # Carbon can't turn thinking off: "off" asks for its lowest level, and
        # "on" leaves the model's own default.
        level = {"on": None, "off": "LOW"}.get(self.thinking, self.thinking.upper())
        thinking = types.ThinkingConfig(thinking_level=level) if level else None
        return types.GenerateContentConfig(system_instruction=system, thinking_config=thinking,
                                           max_output_tokens=MAX_TOKENS)

    def ask(self, system: str, prompt: str) -> Reply:
        client = self._client()
        try:
            response = client.models.generate_content(
                model=self.model, contents=prompt, config=self._config(system))
        except Exception as e:
            if not _api_error(e):
                raise
            raise ApiFailure(f"{type(e).__name__}: {e}") from e
        u = response.usage_metadata
        prompt_tokens = (getattr(u, "prompt_token_count", 0) or 0) if u else 0
        cached = (getattr(u, "cached_content_token_count", 0) or 0) if u else 0
        out = ((getattr(u, "candidates_token_count", 0) or 0)
               + (getattr(u, "thoughts_token_count", 0) or 0)) if u else 0
        cost = _price(self.model, prompt_tokens - cached, out, 0, cached)
        text = _gemini_text(response)
        return Reply(text or "", cost, not text, getattr(response, "model_version", None))


def _api_error(e: Exception) -> bool:
    return type(e).__module__.split(".")[0] in API_MODULES


def _gemini_text(response) -> str | None:
    """The reply's text parts, one per line, leaving out thinking.

    The SDK's own `response.text` joins parts with nothing between them, which
    can glue an `ACTION:` line onto the notes.
    """
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return getattr(response, "text", None)
    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) or []
    texts = [p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False)]
    return "\n".join(texts) or None
