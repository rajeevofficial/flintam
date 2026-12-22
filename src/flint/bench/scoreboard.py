"""The scoreboard: every agent's runs on the second blind test, ranked.

Each entry is a JSON file in scoreboard/: who made the agent, where its code
is, and its results file from `flint bench` (10 games, 5 seeds). `flint
scoreboard` writes docs/scoreboard.md from those files; `--check` fails when
the page is out of date. Today the games are the published blind-test games,
so anyone can rerun an entry; a hidden set of new games will follow."""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path

from flint.bench.report import read_results
from flint.bench.sets import OUTSIDE2, TRANSFER2

GAMES = OUTSIDE2 + TRANSFER2
SEEDS = (0, 1, 2, 3, 4)
FIELDS = ("name", "by", "code", "command", "results")


@dataclass
class Row:
    name: str
    by: str
    code: str
    command: str
    learned: int          # runs learned, of 50
    outside: int          # of those, on the 6 outside games (of 30)
    games: int            # games learned on at least 3 of 5 seeds
    tries: float | None   # median tries over the runs learned
    score: float          # mean score over all 50 runs
    cut: int              # runs stopped by their work limit or the wall-clock cap (counted as not learned)


def read_entry(path: Path, root: Path) -> Row:
    entry = json.loads(path.read_text())
    missing = [f for f in FIELDS if f not in entry]
    if missing:
        raise ValueError(f"{path.name}: needs {', '.join(missing)}")
    runs = read_results(root / entry["results"])
    setting = entry.get("setting")
    agent = entry.get("agent")
    runs = [r for r in runs if (agent is None or r.agent == agent)
            and (setting is None or r.setting == setting) and r.game in GAMES]
    have = {(r.game, r.seed) for r in runs}
    want = {(g, s) for g in GAMES for s in SEEDS}
    if have != want or len(runs) != len(want):
        raise ValueError(f"{path.name}: needs exactly one run of each of the {len(GAMES)} games "
                         f"on seeds 0 to 4 ({len(want - have)} missing)")
    won = [r for r in runs if r.learned and not r.incomplete]
    per_game = {g: sum(r.learned for r in runs if r.game == g) for g in GAMES}
    return Row(entry["name"], entry["by"], entry["code"], entry["command"],
               learned=len(won), outside=sum(r.game in OUTSIDE2 for r in won),
               games=sum(n >= 3 for n in per_game.values()),
               tries=statistics.median(r.tries for r in won) if won else None,
               score=statistics.fmean(r.score for r in runs),
               cut=sum(r.incomplete for r in runs))


def rows(folder: Path, root: Path) -> list[Row]:
    found = [read_entry(p, root) for p in sorted(folder.glob("*.json"))]
    return sorted(found, key=lambda r: (-r.learned, -r.score, r.name))


HEAD = """# Scoreboard

Agents meet ten grid games they have never seen and learn to win them. This board ranks every agent submitted so far. It is built from the files in [scoreboard/](../scoreboard/) by `flint scoreboard`; don't edit it by hand.

The games are the [second blind test](results.md#the-second-blind-test): ten games written by a fresh AI coding agent and frozen before FlintAM played them. Six are in the author's own style (outside games), four mix ideas from FlintAM's training games. An agent sees only the grid of colours, with the colours shuffled for every seed, and presses up, down, left, right, act or reset. Each game is played on seeds 0 to 4. A run counts as learned when every level is won within 10 tries in all; [how the benchmark works](results.md#how-the-benchmark-works) has the full rules.

These games are public, so an agent can be tuned to them. A hidden set of new games, scored by the maintainers, will be added once outside entries arrive.

"""

TAIL = """
Learned: runs learned, of 50 (10 games, 5 seeds). Outside: of those, runs on the six outside games, of 30. Games: games learned on at least 3 of 5 seeds. Tries: median tries over the runs learned. Score: mean score over all 50 runs, as defined in [how the benchmark works](results.md#how-the-benchmark-works). Cut: runs stopped before they finished, by their 120 seconds of work or by the wall-clock safety cap, counted as not learned.

## Add your agent

1. Write an agent: a class that takes a seed and has the four methods of [flint.bench.agent.Agent](../src/flint/bench/agent.py) (`start_game`, `act`, `observe`, `end_game`). [The explorer](../src/flint/agents/explorer.py) is a short example.
2. Run it on the board's games: `flint bench --games outside2,transfer2 --agents your_module:YourAgent --out scoreboard/results/your-agent.json`. Agents other than FlintAM get the same limits as FlintAM: 120 seconds a game.
3. Add `scoreboard/your-agent.json` with `name`, `by`, `code` (a link to the agent's source), `command` (the line that reproduces the run), `results` (the results file) and, if the file holds more than one agent, `agent`.
4. Run `flint scoreboard`, then open a pull request with the three files and the rebuilt page. The maintainers rerun the command before merging.
"""


def page(found: list[Row]) -> str:
    lines = ["| # | Agent | By | Learned | Outside | Games | Tries | Score | Cut |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(found, 1):
        tries = "-" if r.tries is None else f"{r.tries:g}"
        name = f"[{r.name}]({r.code})" if r.code else r.name
        lines.append(f"| {i} | {name} | {r.by} | {r.learned}/50 | {r.outside}/30 | {r.games}/10 "
                     f"| {tries} | {r.score:.2f} | {r.cut} |")
    return HEAD + "\n".join(lines) + "\n" + TAIL


def build(root: Path, check: bool = False) -> int:
    out = root / "docs" / "scoreboard.md"
    text = page(rows(root / "scoreboard", root))
    if check:
        if not out.is_file() or out.read_text() != text:
            print(f"{out} is out of date: run flint scoreboard")
            return 1
        print(f"{out} is up to date.")
        return 0
    out.write_text(text)
    print(f"Wrote {out}.")
    return 0
