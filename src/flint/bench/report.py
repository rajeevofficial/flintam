"""The results table and the results file."""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict
from pathlib import Path

from flint.bench.runner import GameResult, LevelResult
from flint.bench.sets import HONESTY

NOT_LEARNED = "not learned"


def _median_tries(group: list[GameResult]) -> str:
    # A game not learned counts as worse than any number of tries.
    keys = sorted(r.tries if r.learned else float("inf") for r in group)
    lo, hi = keys[(len(keys) - 1) // 2], keys[len(keys) // 2]
    if hi == float("inf"):
        return NOT_LEARNED
    mid = (lo + hi) / 2
    return f"{mid:g}"


def _median_surprises(group: list[GameResult]) -> str:
    counts = [r.extra["surprises"] for r in group if "surprises" in r.extra]
    return f"{statistics.median(counts):g}" if counts else "-"


def table(results: list[GameResult]) -> str:
    """One row per game and agent/setting: share learned, median tries, mean and
    worst score, how many runs stopped early (time or spending cap), and Flint's
    median count of wrong predictions."""
    groups: dict[tuple[str, str, str], list[GameResult]] = {}
    for r in results:
        groups.setdefault((r.game, r.agent, r.setting), []).append(r)
    head = ("game", "agent", "setting", "learned", "median tries", "mean score", "worst score",
            "incomplete", "median surprises")
    rows = []
    for (game, agent, setting), group in groups.items():
        scores = [r.score for r in group]
        name = f"{game} *" if game in HONESTY else game
        rows.append((name, agent, setting, f"{sum(r.learned for r in group)}/{len(group)}",
                     _median_tries(group), f"{statistics.mean(scores):.2f}", f"{min(scores):.2f}",
                     str(sum(r.incomplete for r in group)), _median_surprises(group)))
    widths = [max(len(str(x)) for x in col) for col in zip(head, *rows)]
    line = lambda cells: "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()
    out = [line(head), line(["-" * w for w in widths])] + [line(r) for r in rows]
    if any(r.cut_short for r in results):
        out.append("some runs stopped once they could no longer count as learned; "
                   "their unplayed levels score 0")
    if any(r.game in HONESTY for r in results):
        out.append("* hidden-code game: its rules can't all be written in the rule language")
    return "\n".join(out)


def write_results(results: list[GameResult], path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for r in results:
        d = asdict(r)
        d.update(learned=r.learned, tries=r.tries, score=r.score)
        rows.append(d)
    path.write_text(json.dumps({"results": rows}, indent=1))


def read_results(path) -> list[GameResult]:
    """The results a results file holds, as written by `write_results`."""
    rows = json.loads(Path(path).read_text())["results"]
    out = []
    for d in rows:
        levels = [LevelResult(**lv) for lv in d["levels"]]
        out.append(GameResult(d["game"], d["agent"], d["seed"], levels, d["seconds"],
                              d["incomplete"], d.get("setting", "-"), d.get("extra", {}),
                              d.get("cut_short", False)))
    return out
