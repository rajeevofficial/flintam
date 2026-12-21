"""The web app's only way into the engine.

Each function takes and returns plain JSON values, works in a fresh temporary
folder, and runs the same code as the matching `flint` command, so its text is
what the command line prints. `say` gets each line as it is printed."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
from argparse import Namespace
from collections.abc import Callable, Iterator
from pathlib import Path

import flint.adapters.http as http
from flint.adapters.config import ConfigError, load_config

Say = Callable[[str], None]
RULES, EVIDENCE = "behaviour.flint", "behaviour.evidence.jsonl"


class BridgeError(Exception):
    """A problem to show the person in one line."""


class _Lines(io.TextIOBase):
    """A stream that hands each finished line to `say` and keeps them all."""

    def __init__(self, say: Say | None):
        self.say, self.buf, self.lines, self.hide = say, "", [], None

    def write(self, s: str) -> int:
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if self.hide and self.hide in line:  # the temporary folder means nothing on the web
                continue
            self.lines.append(line)
            if self.say:
                self.say(line)
        return len(s)

    def text(self) -> str:
        if self.buf:
            self.write("\n")
        return "\n".join(self.lines)


@contextlib.contextmanager
def _run(say: Say | None, transport=None) -> Iterator[tuple[Path, _Lines]]:
    out = _Lines(say)
    saved = http.TRANSPORT
    if transport is not None:
        http.TRANSPORT = transport
    try:
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out):
            out.hide = d
            yield Path(d), out
    except BridgeError:
        raise
    except http.AdapterError as e:
        raise BridgeError(str(e)) from None
    except (ConfigError, ValueError, KeyError, OSError) as e:
        raise BridgeError(str(e).strip("'\"")) from None
    finally:
        http.TRANSPORT = saved


def _write(folder: Path, config: str, schema: str, memory: dict | None = None) -> None:
    (folder / "flint.toml").write_text(config)
    (folder / "schema.flint").write_text(schema)
    if memory:
        (folder / RULES).write_text(memory["rules"])
        (folder / EVIDENCE).write_text(memory["evidence"])


def _hosts(confirmed: list[str]):
    """The page asked the person to type each host; nothing to ask here."""
    from flint.tool import commands
    return contextlib.ExitStack() if False else _patch(commands, "confirm_hosts",
                                                       lambda hosts: {h.lower() for h in confirmed})


@contextlib.contextmanager
def _patch(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


def learn_service(config_text: str, schema_text: str, memory: dict | None, max_calls: int,
                  confirmed_hosts: list[str], say: Say, transport=None, seed: int = 0) -> dict:
    """Learn a system the browser can reach. `memory` is {"rules", "evidence"} from
    an earlier run, or None to start fresh."""
    from flint.tool import commands
    with _run(say, transport) as (folder, out), _hosts(confirmed_hosts):
        _write(folder, config_text, schema_text, memory)
        config, schema, expects, adapter = commands._service(str(folder), list(confirmed_hosts))
        recalled = commands._memory_of(config, schema)
        code = commands._learn_and_write(config, schema, expects, adapter, seed, max_calls,
                                         dated=False, memory=recalled)
        text = out.text()
        m = re.search(r"from (\d+) calls", text)
        if code != 0 and (m is None or m[1] == "0"):
            reason = next((x for x in text.splitlines() if "no answer from" in x or x.startswith("Stopped")),
                          "the system did not answer")
            raise BridgeError(reason.removeprefix("Stopped early: "))
        rules = (folder / RULES).read_text()
        cases = sum(len(r.cases) for r in commands.read_rules(folder / RULES).calls)
        from flint.records.memory import fingerprint
        return {"rules": rules, "evidence": (folder / EVIDENCE).read_text(), "cases": cases,
                "fingerprint": fingerprint(schema),
                "calls": int(m[1]) if m else 0, "code": code}


def learn_sample(name: str, say: Say, max_calls: int = 1000, seed: int = 0,
                 memory: dict | None = None) -> dict:
    """Learn a built-in sample; `memory` is {"rules", "evidence"} from an earlier run."""
    from flint.web.samples import sample_files, sample_transport
    config, schema = sample_files(name)
    return learn_service(config, schema, memory, max_calls, [], say, sample_transport(name), seed)


def _game_arg(folder: Path, name_or_text: str) -> str:
    """A built-in game's name, or the text of an uploaded game written to a file."""
    if "\n" not in name_or_text:
        return name_or_text
    path = folder / "uploaded.flint"
    path.write_text(name_or_text)
    from flint.games import load_game
    from flint.rules.parser import ParseError
    try:
        load_game(str(path))
    except ParseError as e:
        raise BridgeError(f"the game file doesn't load: line {e.line}: {e.message}") from None
    return str(path)


def learn_game(name_or_text: str, seed: int, say: Say) -> dict:
    from flint.cli import main
    with _run(say) as (folder, out):
        game = _game_arg(folder, name_or_text)
        code = main(["learn", game, "--seed", str(seed)])
        return {"code": code, "trace": out.text()}


def invent_game(name_or_text: str, seed: int, budget: float,
                progress: Callable[[dict], None], should_stop: Callable[[], bool]) -> dict:
    import flint.mind.invent as inventing
    real_invent = inventing.invent

    def hooked(*a, **k):
        return real_invent(*a, progress=progress, should_stop=should_stop, **k)
    return _invent_cli(name_or_text, seed, budget, hooked)


class _PartDone(Exception):
    def __init__(self, inv):
        self.inv = inv


# What this worker learned of a game, so its next parts and the merge don't
# play the game again: (game, seed) -> the CLI's agent and play result and the
# arguments it passed to invent.
_LEARNED: dict[tuple[str, int], dict] = {}


@contextlib.contextmanager
def _learned(key: tuple[str, int]):
    """Replay a cached play of the game, or record a new one."""
    import flint.bench.runner as runner
    import flint.mind.agent as agents
    got = _LEARNED.get(key)
    if got is not None:
        with _patch(agents, "FlintAgent", lambda *a, **k: got["agent"]), \
                _patch(runner, "run_game", lambda *a, **k: got["result"]):
            yield got
        return
    real_run, rec = runner.run_game, {}

    def recording(agent, *a, **k):
        rec["agent"], rec["result"] = agent, real_run(agent, *a, **k)
        return rec["result"]
    with _patch(runner, "run_game", recording):
        yield rec
    if "agent" in rec:
        _LEARNED[key] = rec


def _invent_cli(name_or_text: str, seed: int, budget: float, hooked) -> dict:
    import flint.mind.invent as inventing
    from flint.cli import main
    with _run(None) as (folder, out), _patch(inventing, "invent", hooked):
        game = _game_arg(folder, name_or_text)
        code = main(["invent", game, "--seed", str(seed), "--budget", str(budget),
                     "--out", str(folder / "out")])
        games = sorted((folder / "out").glob("*.flint"))
        reports = sorted((folder / "out").glob("*.json"))
        report = json.loads(reports[0].read_text()) if reports else {}
        best = report.get("best") or None
        return {"code": code, "found": bool(games), "game": games[0].read_text() if games else None,
                "report": report, "trace": out.text(),
                "change": best.get("change") if isinstance(best, dict) else None}


def invent_part(name_or_text: str, seed: int, budget: float, k: int, n: int,
                progress: Callable[[dict], None], should_stop: Callable[[], bool]) -> dict:
    """Search part k of n of the rule changes (learning the game first, once
    per worker). The result (`part`, base64) goes to `invent_merge`."""
    import base64
    import pickle

    import flint.mind.invent as inventing
    real_invent = inventing.invent
    key = (name_or_text, seed)

    def run(a, kw):
        kw = {**kw, "budget": budget / n}  # each part gets its share
        return real_invent(*a, progress=progress, should_stop=should_stop, part=(k, n), **kw)

    # pickle is safe here: the parts go only between this page's own engine workers,
    # in one browser tab, and never come from a user, a server or another site.
    def pack(inv):
        return {"code": 0, "part": base64.b64encode(pickle.dumps(inv)).decode()}
    got = _LEARNED.get(key)
    if got is not None and "invent_args" in got:
        return pack(run(*got["invent_args"]))

    def hooked(*a, **kw):
        _LEARNED.setdefault(key, {})
        raise _PartDone((a, kw))
    with _learned(key) as rec:
        try:
            r = _invent_cli(name_or_text, seed, budget, hooked)
        except _PartDone as done:
            rec["invent_args"] = done.inv
            r = None
    if r is not None:
        return {"code": r["code"], "part": None, "trace": r["trace"]}
    return pack(run(*_LEARNED[key]["invent_args"]))


def invent_merge(name_or_text: str, seed: int, budget: float, parts: list[str]) -> dict:
    """Put the parts together and write the game, as `flint invent` would."""
    import base64
    import pickle

    import flint.mind.invent as inventing
    merged = inventing.merge([pickle.loads(base64.b64decode(p)) for p in parts])
    with _learned((name_or_text, seed)):
        return _invent_cli(name_or_text, seed, budget, lambda *a, **k: merged)


def what_if(schema_text: str, rules: str, evidence: str, change: str, depth: int = 4) -> str:
    from flint.tool.commands import cmd_what_if
    with _run(None) as (folder, out):
        (folder / "schema.flint").write_text(schema_text)
        _write(folder, "", schema_text, {"rules": rules, "evidence": evidence})
        cmd_what_if(Namespace(config=str(folder), rules=None, change=change, depth=depth))
        return out.text()


def why(config_text: str, schema_text: str, rules: str, evidence: str, n: int,
        confirmed_hosts: list[str], transport=None, max_calls: int = 200) -> str:
    """Isolate the rule behind recorded try `n`. Like `flint why`, it experiments
    on the system, through the browser."""
    from flint.tool.commands import cmd_why
    with _run(None, transport) as (folder, out), _hosts(confirmed_hosts):
        _write(folder, config_text, schema_text, {"rules": rules, "evidence": evidence})
        cmd_why(Namespace(config=str(folder), allow_host=list(confirmed_hosts), calls=None, n=n,
                          expect=None, max_calls=max_calls))
        return out.text()


def diff_versions(schema_text: str, rules_a: str, rules_b: str) -> str:
    """The cases that decide some call differently in two saved versions, in the model."""
    from flint.records.lang import parse
    from flint.tool.diff import compare_domain, compare_states, changed_cases
    try:
        a, b = parse(rules_a), parse(rules_b)
    except Exception as e:  # the parser's own error says where
        raise BridgeError(f"a saved rules file doesn't load: {e}") from None
    states = compare_states(a.schema, {})
    found = changed_cases(a, b, states, {s.name for s in a.schema.calls},
                          compare_domain(a.schema, [a, b], {}))
    if not found:
        return "No rules changed between these versions."
    lines = []
    for name, was, now in found:
        lines += [name, f"  was  {was}", f"  now  {now}"]
    return "\n".join(lines)


def draft(openapi_text: str, name: str) -> dict:
    from flint.adapters.draft import draft_config
    try:
        doc = json.loads(openapi_text)
    except ValueError as e:
        raise BridgeError(f"the OpenAPI file is not JSON: {e}") from None
    if not isinstance(doc, dict) or "paths" not in doc:
        raise BridgeError("the OpenAPI file has no paths")
    try:
        config, schema = draft_config(doc, name)
    except (KeyError, TypeError, ValueError) as e:
        raise BridgeError(f"the OpenAPI file couldn't be drafted: {e}") from None
    return {"config": config, "schema": schema}


def shapes(schema_text: str, rules: str) -> list:
    """The name-free rule shapes `flint share` would send."""
    from flint.hosted.commands import share_payload
    from flint.records.lang import parse
    return share_payload(parse(rules))


def play(name_or_text: str, moves: list, level: int = 0) -> dict:
    """Replay `moves` on a game from the start of `level` and return the frame.

    Stateless, so the page keeps only the list of moves; replaying is cheap."""
    from flint.env import Env, GameOver
    from flint.games import load_game
    from flint.model import ACTIONS
    from flint.rules.parser import ParseError
    try:
        if "\n" in name_or_text:
            from flint.rules.parser import parse_game
            from flint.engine import RuleGame
            model = RuleGame(parse_game(name_or_text))
        else:
            model = load_game(name_or_text)
    except ParseError as e:
        raise BridgeError(f"the game file doesn't load: line {e.line}: {e.message}") from None
    except KeyError:
        raise BridgeError(f"no game named '{name_or_text}'") from None
    env = Env(model, level)
    status = "playing"
    for m in moves:
        if m not in ACTIONS:
            raise BridgeError(f"unknown move '{m}'")
        try:
            _, status = env.step(m)
        except GameOver:
            break
    won = status in ("level_won", "game_won")
    return {"frame": env.frame.tolist(), "level": env.level, "levels": env.levels,
            "status": status, "actions": env.action_count, "name": model.name,
            # The board that shows the winning move; frame is already the next level's.
            "won_frame": env.won_frame.tolist() if won else None}
