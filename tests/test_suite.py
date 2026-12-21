import json

from flint.bench.report import table, write_results
from flint.bench.runner import GameResult, LevelResult
from flint.bench.sets import HONESTY, TEST
from flint.bench.suite import run_suite


def test_suite_runs_small():
    results = run_suite(("flint", "explorer"), seeds=(0,), settings=("blank",))
    played = {(r.game, r.agent, r.setting) for r in results}
    assert played == ({(g, "flint", "blank") for g in TEST + HONESTY}
                      | {(g, "explorer", "-") for g in TEST + HONESTY})
    assert len(results) == 2 * len(TEST + HONESTY)


def _result(seed, won, tries, score=0.5):
    levels = [LevelResult(won, tries, 10, 5, score)]
    return GameResult("bridge", "flint", seed, levels, 1.0, False, setting="blank")


def test_table_marks_not_learned():
    results = [_result(0, False, 10), _result(1, False, 10), _result(2, True, 3)]
    out = table(results)
    row = next(line for line in out.splitlines() if line.startswith("bridge"))
    assert "1/3" in row and "not learned" in row


def test_table_shows_median_tries_when_learned():
    results = [_result(0, True, 3), _result(1, True, 5), _result(2, False, 10)]
    row = next(line for line in table(results).splitlines() if line.startswith("bridge"))
    assert "2/3" in row and " 5 " in row + " "


def test_table_shows_mean_and_worst_score():
    results = [_result(0, True, 3, score=0.2), _result(1, True, 3, score=0.6)]
    row = next(line for line in table(results).splitlines() if line.startswith("bridge"))
    assert "0.40" in row and "0.20" in row


def test_write_results_is_json(tmp_path):
    path = tmp_path / "out" / "r.json"
    write_results([_result(0, True, 3)], path)
    data = json.loads(path.read_text())
    assert data["results"][0]["game"] == "bridge" and data["results"][0]["learned"] is True


def test_table_counts_incomplete_runs():
    r = _result(0, False, 2)
    r.incomplete = True
    row = next(line for line in table([r, _result(1, True, 3)]).splitlines()
               if line.startswith("bridge"))
    assert row.split()[-2] == "1"  # incomplete runs, before median surprises


def _fake_llm_suite(monkeypatch, run):
    import flint.bench.suite as suite
    from flint.agents.llm import LLMAgent
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(suite, "_sdk_installed", lambda model=None: True)
    monkeypatch.setattr(suite, "make_agent",
                        lambda name, seed, library=None, llm=None:
                        LLMAgent(client=object(), spending=llm["spending"]))
    monkeypatch.setattr(suite, "run_game", run)
    return suite


def test_suite_plays_language_model_games_in_parallel(monkeypatch):
    import threading
    barrier = threading.Barrier(2, timeout=5)

    def run(agent, game, seed, **kw):
        barrier.wait()  # breaks (and raises) unless two games run at the same time
        return GameResult(game, "llm", seed, [LevelResult(False, 1, 1, 1, 0.0)], 0.0, False)

    suite = _fake_llm_suite(monkeypatch, run)
    results = suite.run_suite(("llm",), seeds=(0,), games=("walk", "push"))
    assert [r.game for r in results] == ["walk", "push"]


def test_suite_cuts_only_language_model_games_short(monkeypatch):
    seen = {}

    def run(agent, game, seed, **kw):
        seen[agent.name] = kw.get("stop_when_decided", False)
        return GameResult(game, agent.name, seed, [LevelResult(False, 1, 1, 1, 0.0)], 0.0, False)

    suite = _fake_llm_suite(monkeypatch, run)
    real_make = suite.make_agent
    from flint.agents.random_agent import RandomAgent
    monkeypatch.setattr(suite, "make_agent", lambda name, seed, library=None, llm=None:
                        RandomAgent(seed) if name == "random" else real_make(name, seed, library, llm))
    suite.run_suite(("random", "llm"), seeds=(0,), games=("walk",))
    assert seen == {"random": False, "llm": True}


def test_suite_skips_runs_already_done():
    results = run_suite(("random",), seeds=(0,), games=("walk", "push"),
                        skip={("walk", "random", "-", 0)})
    assert [r.game for r in results] == ["push"]


def test_flint_runs_carry_a_surprise_count():
    results = run_suite(("flint", "explorer"), seeds=(0,), settings=("blank",), games=("bridge",))
    flint = next(r for r in results if r.agent == "flint")
    other = next(r for r in results if r.agent == "explorer")
    assert flint.extra["surprises"] > 0
    assert "surprises" not in other.extra


def test_table_shows_median_surprises_and_dash_without_them():
    a = _result(0, True, 3)
    a.extra["surprises"] = 4
    b = _result(1, True, 3)
    b.extra["surprises"] = 8
    out = table([a, b])
    assert "median surprises" in out.splitlines()[0]
    row = next(line for line in out.splitlines() if line.startswith("bridge"))
    assert row.split()[-1] == "6"
    plain = next(line for line in table([_result(0, True, 3)]).splitlines()
                 if line.startswith("bridge"))
    assert plain.split()[-1] == "-"


def test_an_outside_agent_plays_by_its_import_path(tmp_path, monkeypatch):
    # Anyone's agent: a class taking a seed, with the methods of flint.bench.agent.Agent.
    (tmp_path / "my_agent.py").write_text(
        "class Stubborn:\n"
        "    name = 'stubborn'\n"
        "    def __init__(self, seed):\n        self.seed = seed\n"
        "    def start_game(self, n_levels):\n        pass\n"
        "    def act(self, frame):\n        return 'up'\n"
        "    def observe(self, frame, status, won_frame):\n        pass\n"
        "    def end_game(self):\n        pass\n")
    (tmp_path / "half_agent.py").write_text("class Half:\n    def act(self, frame):\n        return 'up'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    results = run_suite(("my_agent:Stubborn",), seeds=(0,), games=("skate",))
    assert [(r.game, r.agent, r.setting) for r in results] == [("skate", "stubborn", "-")]
    assert not results[0].learned
    import pytest
    with pytest.raises(ValueError, match="start_game"):
        run_suite(("half_agent:Half",), seeds=(0,), games=("skate",))


def test_an_unknown_outside_agent_is_a_plain_error():
    import pytest
    with pytest.raises(ValueError, match="no_such_module"):
        run_suite(("no_such_module:Agent",), seeds=(0,), games=("skate",))
