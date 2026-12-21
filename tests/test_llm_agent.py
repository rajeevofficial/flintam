"""The language-model agent, with a fake client: no network, no key, no cost."""

import importlib.util
from types import SimpleNamespace

import numpy as np

import pytest

from flint.agents.llm import LLMAgent
from flint.bench.runner import run_game


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


needs_gemini = pytest.mark.skipif(not _has("google.genai"), reason="needs the gemini extra")
needs_anthropic = pytest.mark.skipif(not _has("anthropic"), reason="needs the llm extra")


class FakeClient:
    def __init__(self, replies, input_tokens=100, output_tokens=10):
        self.replies = list(replies)
        self.calls = []
        usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                cache_creation_input_tokens=0, cache_read_input_tokens=0)
        self.usage = usage
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        text = self.replies.pop(0) if self.replies else "up"
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)],
                               usage=self.usage, stop_reason="end_turn")


FRAME = np.array([[0, 1], [2, 15]], dtype=np.int8)


def test_parses_action_from_fake_reply():
    client = FakeClient(["  Left.\n"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    assert agent.act(FRAME) == "left"
    prompt = client.calls[0]["messages"][-1]["content"]
    assert "01\n2f" in prompt  # the frame as rows of hex digits
    assert client.calls[0]["model"] == "claude-sonnet-5-5"


def test_sends_recent_actions_with_statuses():
    client = FakeClient(["up", "down"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    agent.observe(FRAME, "lost", None)
    agent.act(FRAME)
    assert "up -> lost" in client.calls[1]["messages"][-1]["content"]


def test_bad_reply_retries_then_acts():
    client = FakeClient(["I think I should go north", "maybe jump"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    assert agent.act(FRAME) == "act"
    assert len(client.calls) == 2


def test_bad_reply_then_good_reply():
    client = FakeClient(["hmm", "reset"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    assert agent.act(FRAME) == "reset"


def test_adds_cost_from_token_counts():
    client = FakeClient(["up"], input_tokens=1_000_000, output_tokens=0)
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    assert agent.spent_usd == pytest.approx(2.0)  # Sonnet 5.5 input: $2 per million


def test_stops_at_budget_and_marks_incomplete():
    client = FakeClient([], input_tokens=2_000_000, output_tokens=2_000_000)
    agent = LLMAgent(budget_usd=25.0, client=client)
    result = run_game(agent, "walk", 0)
    assert agent.stopped and agent.spent_usd >= 25.0
    assert result.incomplete and not result.learned
    calls = len(client.calls)
    assert agent.act(FRAME) == "reset" and len(client.calls) == calls


def test_unknown_model_price_is_an_error():
    with pytest.raises(ValueError, match="price"):
        LLMAgent(model="some-model", client=FakeClient([]))


def _no_credentials(monkeypatch, tmp_path):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "none"))


def test_missing_key_gives_clear_error(monkeypatch, tmp_path):
    _no_credentials(monkeypatch, tmp_path)
    agent = LLMAgent()
    agent.start_game(1)
    with pytest.raises(RuntimeError, match="ant auth login.*ANTHROPIC_API_KEY"):
        agent.act(FRAME)


def test_signed_in_profile_counts_as_credentials(monkeypatch, tmp_path):
    from flint.agents.llm import has_credentials
    _no_credentials(monkeypatch, tmp_path)
    assert not has_credentials()
    (tmp_path / "none" / "configs").mkdir(parents=True)
    (tmp_path / "none" / "configs" / "default.json").write_text("{}")
    assert has_credentials()


def test_sdk_auth_failure_becomes_clear_error():
    class NoAuth:
        messages = SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(
            TypeError("Could not resolve authentication method. Expected one of api_key")))
    agent = LLMAgent(client=NoAuth())
    agent.start_game(1)
    with pytest.raises(RuntimeError, match="ant auth login"):
        agent.act(FRAME)


def test_suite_skips_llm_without_key(monkeypatch, capsys, tmp_path):
    from flint.bench.suite import run_suite
    _no_credentials(monkeypatch, tmp_path)
    assert run_suite(("llm",), seeds=(0,)) == []
    assert "ant auth login" in capsys.readouterr().out


def test_budget_is_shared_across_games_in_a_run():
    from flint.agents.llm import Spending
    spending = Spending(25.0)
    first = LLMAgent(client=FakeClient([], input_tokens=2_000_000, output_tokens=2_000_000),
                     spending=spending)
    run_game(first, "walk", 0)
    second_client = FakeClient([])
    second = LLMAgent(client=second_client, spending=spending)
    result = run_game(second, "walk", 1)
    assert second.stopped and result.incomplete and second_client.calls == []


def test_suite_shares_one_budget_and_has_no_time_limit(monkeypatch):
    import flint.bench.suite as suite
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(suite, "_sdk_installed", lambda model=None: True)
    made, limits = [], []

    def fake_make(name, seed, library=None, llm=None):
        made.append(llm["spending"])
        return LLMAgent(client=FakeClient([]), model=llm["model"], spending=llm["spending"])

    real_run = suite.run_game
    monkeypatch.setattr(suite, "make_agent", fake_make)
    monkeypatch.setattr(suite, "run_game",
                        lambda agent, game, seed, **kw: limits.append(kw.get("time_limit"))
                        or real_run(agent, game, seed, try_budget=1, cap_factor=1, **kw))
    suite.run_suite(("llm",), seeds=(0,), games=("walk", "push"),
                    llm_model="claude-haiku-5-5", llm_budget=3.0)
    assert len(made) == 2 and made[0] is made[1] and made[0].limit == 3.0
    assert all(t == float("inf") for t in limits)


def test_suite_skips_llm_without_sdk(monkeypatch, capsys):
    import flint.bench.suite as suite
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(suite, "_sdk_installed", lambda model=None: False)
    assert suite.run_suite(("llm",), seeds=(0,)) == []
    assert "flint-am[llm]" in capsys.readouterr().out


@needs_anthropic
def test_real_client_retries_server_errors_patiently(monkeypatch):
    import anthropic
    made = {}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: made.update(kw) or FakeClient(["up"]))
    agent = LLMAgent()
    agent.start_game(1)
    assert agent.act(FRAME) == "up"
    assert made.get("max_retries", 2) >= 8


def test_spending_adds_up_across_threads():
    import threading
    from flint.agents.llm import Spending
    spending = Spending(1e9)
    threads = [threading.Thread(target=lambda: [spending.charge(0.001) for _ in range(20_000)])
               for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert spending.spent == pytest.approx(160.0)


def test_each_agent_knows_its_own_cost_when_the_cap_is_shared():
    from flint.agents.llm import Spending
    spending = Spending(25.0)
    a = LLMAgent(client=FakeClient(["up"]), spending=spending)
    b = LLMAgent(client=FakeClient(["up", "up"]), spending=spending)
    for agent, n in ((a, 1), (b, 2)):
        agent.start_game(1)
        for _ in range(n):
            agent.act(FRAME)
    assert b.cost_usd == pytest.approx(2 * a.cost_usd)
    assert spending.spent == pytest.approx(3 * a.cost_usd)


# -- the player's memory and answer format ------------------------------------

from flint.agents.llm import NOTES_CAP, TASK, parse_reply  # noqa: E402

FRAME2 = np.array([[1, 0], [2, 15]], dtype=np.int8)


def _prompt(client, n):
    return client.calls[n]["messages"][-1]["content"]


def test_parse_reply_reads_notes_and_action():
    assert parse_reply("NOTES: colour 3 is me\nwalls stop me\nACTION: Left.") == (
        "colour 3 is me\nwalls stop me", "left")


def test_action_word_in_notes_is_not_the_action():
    assert parse_reply("NOTES: try up next\n") == ("try up next", None)


def test_notes_carry_to_the_next_turn():
    client = FakeClient(["NOTES: colour 1 moves\nACTION: up", "ACTION: down"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    agent.observe(FRAME2, "playing", None)
    agent.act(FRAME2)
    assert "colour 1 moves" in _prompt(client, 1)


def test_reply_without_notes_keeps_old_notes():
    client = FakeClient(["NOTES: A-note\nACTION: up", "ACTION: down", "ACTION: up"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    for _ in range(3):
        agent.act(FRAME)
        agent.observe(FRAME, "playing", None)
    assert "A-note" in _prompt(client, 2)


def test_notes_are_capped():
    client = FakeClient(["NOTES: " + "x" * 5000 + "\nACTION: up", "ACTION: up"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    agent.observe(FRAME, "playing", None)
    agent.act(FRAME)
    assert NOTES_CAP == 1500
    assert "x" * NOTES_CAP in _prompt(client, 1)
    assert "x" * (NOTES_CAP + 1) not in _prompt(client, 1)


def test_prompt_shows_previous_and_current_grid():
    client = FakeClient(["ACTION: up", "ACTION: up"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    assert "none: a new try has just started" in _prompt(client, 0)
    agent.observe(FRAME2, "playing", None)
    agent.act(FRAME2)
    second = _prompt(client, 1)
    before = second.index("The grid before your last action")
    now = second.index("The grid now")
    assert "01\n2f" in second[before:now] and "10\n2f" in second[now:]


def test_level_log_records_wins_and_lost_tries():
    client = FakeClient(["ACTION: up"] * 5)
    agent = LLMAgent(client=client)
    agent.start_game(2)
    agent.act(FRAME)
    agent.observe(FRAME, "try_over", None)  # the move cap ended try 1
    agent.act(FRAME)
    agent.observe(FRAME, "level_won", FRAME)  # won on try 2
    agent.act(FRAME)
    agent.observe(FRAME, "playing", None)
    agent.act(FRAME)
    agent.observe(FRAME, "playing", None)
    agent.act(FRAME)
    log = _prompt(client, 4)
    assert "level 1, try 1: over after 1 moves" in log
    assert "level 1: won on try 2" in log
    assert "Level 2 of 2" in log


def test_reset_ends_a_try_in_the_log():
    client = FakeClient(["ACTION: up", "ACTION: reset", "ACTION: up"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    agent.act(FRAME)
    agent.observe(FRAME, "playing", None)
    assert agent.act(FRAME) == "reset"
    agent.observe(FRAME, "playing", None)
    agent.act(FRAME)
    third = _prompt(client, 2)
    assert "level 1, try 1: reset after 1 moves" in third
    assert "none: a new try has just started" in third


def test_task_prompt_is_game_blind():
    import re
    from flint.bench.sets import SETS
    from flint.games import list_games
    names = set(list_games()) | {g for games in SETS.values() for g in games}
    for name in names:
        assert not re.search(rf"\b{re.escape(name)}\b", TASK, re.IGNORECASE), name


# -- the benchmark with a Gemini model ------------------------------------------

from flint.agents.connections import GEMINI_CARBON  # noqa: E402
from test_connections import FakeGemini  # noqa: E402


def _gemini_ready(monkeypatch):
    import flint.bench.suite as suite
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(suite, "_sdk_installed", lambda model=None: True)
    return suite


def test_suite_skips_gemini_without_key(monkeypatch, capsys):
    from flint.bench.suite import run_suite
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert run_suite(("llm",), seeds=(0,), llm_model=GEMINI_CARBON) == []
    assert "GEMINI_API_KEY" in capsys.readouterr().out


def test_unknown_model_fails_before_any_game(monkeypatch):
    import flint.bench.suite as suite
    played = []
    monkeypatch.setattr(suite, "run_game", lambda *a, **k: played.append(a))
    with pytest.raises(ValueError):
        suite.run_suite(("llm",), (0,), ("blank",), games=("walk",), llm_model="gpt-6")
    assert played == []


def _gemini_suite(monkeypatch, fake_factory, budget, games, spent=0.0):
    suite = _gemini_ready(monkeypatch)

    def fake_make(name, seed, library=None, llm=None):
        return LLMAgent(client=fake_factory(), model=llm["model"], spending=llm["spending"],
                        thinking=llm.get("thinking", "on"))

    real_run = suite.run_game
    monkeypatch.setattr(suite, "make_agent", fake_make)
    monkeypatch.setattr(suite, "run_game", lambda agent, game, seed, **kw:
                        real_run(agent, game, seed, try_budget=1, cap_factor=1, **kw))
    return suite.run_suite(("llm",), seeds=(0,), games=games, llm_model=GEMINI_CARBON,
                           llm_budget=budget, llm_spent=spent)


@needs_gemini
def test_gemini_games_share_one_cap(monkeypatch):
    results = _gemini_suite(monkeypatch, lambda: FakeGemini(prompt=250_000, candidates=0),
                            3.0, ("walk", "push"))
    total = max(r.extra["run_spent_usd"] for r in results)
    assert 3.0 <= total <= 4.0 + 1e-9
    assert all(r.incomplete or r.extra["calls"] > 0 for r in results), [(r.game, r.incomplete, r.cut_short, r.extra) for r in results]


@needs_gemini
def test_result_records_model_version(monkeypatch):
    results = _gemini_suite(monkeypatch, lambda: FakeGemini(version="carbon-001"), 5.0,
                            ("walk",))
    assert results[0].extra["model_version"] == "carbon-001"
    assert results[0].extra["model"] == GEMINI_CARBON


@needs_gemini
def test_a_game_cut_by_the_cap_mid_turn_is_incomplete_not_failed():
    from flint.agents.llm import Spending
    agent = LLMAgent(client=FakeGemini(prompt=250_000, candidates=0), model=GEMINI_CARBON,
                     spending=Spending(1.0))  # the first call spends the whole cap
    result = run_game(agent, "walk", 0, try_budget=1, stop_when_decided=True)
    assert agent.stopped
    assert result.incomplete and not result.cut_short


# -- review fixes ----------------------------------------------------------------

@pytest.mark.parametrize("reply, expected", [
    ("**NOTES:** a\n**ACTION:** up", ("a", "up")),
    ("## NOTES: a\n## ACTION: up", ("a", "up")),
    ("NOTES: a\nACTION:\nup", ("a", "up")),
    ("notes: a\n*Action*: Up", ("a", "up")),
])
def test_parse_reply_accepts_styled_labels(reply, expected):
    assert parse_reply(reply) == expected


def test_task_prompt_explains_how_tries_are_counted():
    assert "try" in TASK and "10 tries" in TASK
    assert "reset" in TASK and "move limit" in TASK


@needs_gemini
def test_results_keep_notes_log_and_bad_answer_counts(monkeypatch):
    replies = lambda: FakeGemini(text="NOTES: colour 2 is me\nACTION: up")  # noqa: E731
    results = _gemini_suite(monkeypatch, replies, 5.0, ("walk",))
    extra = results[0].extra
    assert extra["notes"] == "colour 2 is me"
    assert isinstance(extra["level_log"], list)
    assert extra["refusals"] == 0 and extra["unreadable"] == 0 and extra["fallback_acts"] == 0


def test_bad_answers_are_counted():
    client = FakeClient(["no idea", "still no idea"])
    agent = LLMAgent(client=client)
    agent.start_game(1)
    assert agent.act(FRAME) == "act"
    assert agent.unreadable == 2 and agent.fallback_acts == 1


@needs_gemini
def test_run_starts_from_spend_already_recorded(monkeypatch):
    results = _gemini_suite(monkeypatch, lambda: FakeGemini(prompt=250_000, candidates=0),
                            3.0, ("walk",), spent=2.5)
    assert results[0].incomplete
    assert results[0].extra["calls"] == 1  # $2.50 + one $1 call passes the $3 cap


def test_resume_reads_the_spend_of_every_earlier_run(tmp_path):
    from flint.cli import llm_spend_so_far, record_llm_spend
    out = tmp_path / "main.json"
    assert llm_spend_so_far(str(out)) == 0.0
    record_llm_spend(str(out), 12.5)
    record_llm_spend(str(out), 3.0)  # never goes down
    assert llm_spend_so_far(str(out)) == 12.5
