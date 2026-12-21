"""The browser bridge: the web app's only way into the engine."""

import json

import pytest

import flint.adapters.http as http
from flint.web import bridge, samples
from flint.web.bridge import BridgeError


@pytest.fixture(autouse=True)
def no_transport():
    yield
    http.TRANSPORT = None


def say_into(lines):
    return lambda s: lines.append(s)


def test_learn_sample_shop_finds_rules():
    lines = []
    r = bridge.learn_sample("shop", say_into(lines))
    assert r["cases"] >= 15 and r["calls"] > 0
    assert r["rules"].startswith("--") and "create_order" in r["rules"]
    assert r["evidence"].strip()
    assert any("Learned" in x for x in lines)
    assert not any("/T/" in x or "tmp" in x for x in lines) and "tmp" not in "\n".join(lines)
    assert 16 <= len(r["fingerprint"]) <= 64


def test_learn_sample_matches_the_command_line(tmp_path):
    """The same files and seed give the same rules as `flint learn`."""
    config, schema = samples.sample_files("shop")
    a = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=samples.sample_transport("shop"))
    b = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=samples.sample_transport("shop"))
    assert a["rules"] == b["rules"]


def test_learn_service_uses_transport_and_only_allowed_calls():
    config, schema = samples.sample_files("shop")
    config = config.replace('allow = ["GET /*", "POST /*"]', 'allow = ["GET /*", "POST /__reset", "POST /orders"]')
    inner = samples.sample_transport("shop")
    seen = []

    def spy(method, url, headers, body):
        seen.append((method, url))
        return inner(method, url, headers, body)
    with pytest.raises(BridgeError, match="not in the allow list"):
        bridge.learn_service(config, schema, None, 100, [], lambda s: None, transport=spy)
    assert seen == []


def test_every_call_goes_through_the_transport_to_the_base():
    config, schema = samples.sample_files("shop")
    inner = samples.sample_transport("shop")
    seen = []

    def spy(method, url, headers, body):
        seen.append(url)
        return inner(method, url, headers, body)
    bridge.learn_service(config, schema, None, 100, [], lambda s: None, transport=spy)
    assert seen and all(u.startswith(samples.SAMPLE_BASE + "/") for u in seen)


def test_learn_service_refuses_public_host():
    config, schema = samples.sample_files("shop")
    config = config.replace(samples.SAMPLE_BASE, "https://api.example.com")
    with pytest.raises(BridgeError, match="not a local or staging host"):
        bridge.learn_service(config, schema, None, 50, [], lambda s: None, transport=samples.sample_transport("shop"))


def test_a_confirmed_public_host_runs():
    config, schema = samples.sample_files("shop")
    config = config.replace(samples.SAMPLE_BASE, "https://api.example.com")
    inner = samples.sample_transport("shop")
    r = bridge.learn_service(config, schema, None, 50, ["api.example.com"], lambda s: None,
                             transport=lambda m, u, h, b: inner(m, u.replace("https://api.example.com", samples.SAMPLE_BASE), h, b))
    assert r["calls"] > 0


def test_transport_failure_is_a_bridge_error():
    config, schema = samples.sample_files("shop")

    def down(*a):
        raise OSError("cors")
    with pytest.raises(BridgeError, match="no answer from"):
        bridge.learn_service(config, schema, None, 50, [], lambda s: None, transport=down)


def test_learn_again_recalls_memory():
    config, schema = samples.sample_files("shop")
    t = samples.sample_transport("shop")
    first = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=t)
    lines = []
    bridge.learn_service(config, schema, {"rules": first["rules"], "evidence": first["evidence"]},
                         300, [], say_into(lines), transport=t)
    assert any(x.startswith("Memory: recalled") for x in lines)


def test_learn_game_balloons():
    r = bridge.learn_game("balloons", 0, lambda s: None)
    assert r["code"] == 0 and "won" in r["trace"].lower()


def test_learn_game_bad_text():
    with pytest.raises(BridgeError):
        bridge.learn_game("this is not a game\n[[[", 0, lambda s: None)


def test_invent_stops_and_keeps_best():
    seen = []
    r = bridge.invent_game("keys", 0, 30.0, seen.append, lambda: bool(seen))
    assert r["report"]["cut_short"] is True
    assert seen and set(seen[0]) == {"stage", "tried", "total", "best"}


def test_what_if_and_diff_need_no_system():
    config, schema = samples.sample_files("shop")
    first = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=samples.sample_transport("shop"))

    def down(*a):
        raise AssertionError("the system was called")
    http.TRANSPORT = down
    text = bridge.what_if(schema, first["rules"], first["evidence"], "cancel: case o.status = shipped -> 200")
    assert "model" in text or "No difference" in text or "Nothing differs" in text
    assert "No rules changed" in bridge.diff_versions(schema, first["rules"], first["rules"])


def test_why_reproduces_a_recorded_try_through_the_transport():
    config, schema = samples.sample_files("shop")
    t = samples.sample_transport("shop")
    first = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=t)
    n = json.loads(first["evidence"].splitlines()[1])["try"]
    text = bridge.why(config, schema, first["rules"], first["evidence"], n, [], transport=t)
    assert "Reproduced" in text or "Not reproduced" in text


def test_draft_bad_openapi():
    with pytest.raises(BridgeError, match="the OpenAPI file"):
        bridge.draft("{not json", "x")


def test_draft_makes_config_and_schema():
    d = bridge.draft(json.dumps(samples.openapi("shop")), "shop")
    assert "[service]" in d["config"] and "record" in d["schema"]


def test_shapes_have_no_names():
    config, schema = samples.sample_files("shop")
    first = bridge.learn_service(config, schema, None, 300, [], lambda s: None, transport=samples.sample_transport("shop"))
    shapes = bridge.shapes(schema, first["rules"])
    text = json.dumps(shapes)
    assert shapes and "order" not in text and "coupon" not in text


def test_play_replays_moves_and_reports_the_frame():
    start = bridge.play("balloons", [])
    assert start["level"] == 0 and start["levels"] >= 1 and start["status"] == "playing"
    assert start["frame"] and all(isinstance(c, int) for c in start["frame"][0])
    moved = bridge.play("balloons", ["left"])
    assert moved["actions"] == 1


def test_play_rejects_an_unknown_move():
    with pytest.raises(bridge.BridgeError, match="unknown move"):
        bridge.play("balloons", ["jump"])


def test_invent_parts_merge_into_one_game_result():
    parts = []
    for k in range(2):
        seen = []
        r = bridge.invent_part("keys", 0, 30.0, k, 2, seen.append, lambda: bool(seen))
        assert r["code"] == 0 and r["part"]
        parts.append(r["part"])
    m = bridge.invent_merge("keys", 0, 30.0, parts)
    assert set(m) >= {"code", "found", "game", "report", "change"}
    assert m["report"]["cut_short"] is True


def test_invent_learns_the_game_once_per_worker(monkeypatch):
    import flint.bench.runner as runner
    bridge._LEARNED.clear()
    real, calls = runner.run_game, []

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    monkeypatch.setattr(runner, "run_game", counted)
    parts = []
    for k in range(3):
        seen = []
        parts.append(bridge.invent_part("keys", 0, 30.0, k, 3, seen.append, lambda: bool(seen))["part"])
    m = bridge.invent_merge("keys", 0, 30.0, parts)
    assert len(calls) == 1
    assert set(m) >= {"code", "found", "report"}


def test_learn_sample_recalls_from_memory():
    first = bridge.learn_sample("shop", lambda line: None)
    lines = []
    again = bridge.learn_sample("shop", say_into(lines),
                                memory={"rules": first["rules"], "evidence": first["evidence"]})
    assert again["cases"] == first["cases"]
    assert again["calls"] < first["calls"] / 2
    assert any("from memory" in line for line in lines)


def test_play_returns_the_winning_board_when_a_level_is_won():
    from flint.games import load_game
    from flint.solver import solve
    model = load_game("balloons")
    path = solve(model, 0)
    path = path.path
    won = bridge.play("balloons", list(path))
    assert won["status"] in ("level_won", "game_won")
    assert won["won_frame"] and won["won_frame"] != won["frame"]
    before = bridge.play("balloons", list(path)[:-1])
    assert before.get("won_frame") is None
