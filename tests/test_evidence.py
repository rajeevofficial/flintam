"""The published evidence: frozen test games still match their fingerprints, every
invented game loads and can be won, and the result files read cleanly."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from flint.bench.report import read_results
from flint.bench.sets import OUTSIDE2, TRANSFER2
from flint.games import load_game
from flint.solver import solve

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"


def test_frozen_games_match_their_fingerprints():
    lines = (EVIDENCE / "blind2" / "fingerprints.txt").read_text().split("\n")
    entries = {}
    for line in lines:
        if line.strip() and not line.startswith("#"):
            digest, path = line.split()[:2]
            entries[path] = digest
    expected = {f"src/flint/games/code/{g}.py" for g in OUTSIDE2 + TRANSFER2}
    assert set(entries) == expected
    for path, digest in entries.items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest, path


def test_frozen_games_keep_their_line_endings_on_every_checkout():
    # a Windows checkout that turned LF into CRLF would change the bytes the
    # fingerprints were taken from
    import subprocess
    for g in OUTSIDE2 + TRANSFER2:
        out = subprocess.run(["git", "check-attr", "eol", f"src/flint/games/code/{g}.py"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
        assert out.strip().endswith("eol: lf"), out


INVENTED = sorted((EVIDENCE / "invented").glob("*.flint"))


def test_all_twenty_three_inventions_are_published():
    assert len(INVENTED) == 23
    for game in INVENTED:
        assert game.with_suffix(".json").is_file(), game.name


@pytest.mark.parametrize("game", INVENTED, ids=lambda p: p.stem)
def test_every_invented_level_can_be_won(game):
    model = load_game(str(game))
    for level in range(model.n_levels):
        assert solve(model, level).path is not None, f"{game.name} level {level + 1}"


@pytest.mark.parametrize("name, runs", [("blind2/results.json", 200),
                                        ("blind2/first-run.json", 200),
                                        ("heldout/results.json", 100),
                                        ("hardtest/now.json", 50)])
def test_launch_runs_are_all_there(name, runs):
    # a run that used up its time budget is marked incomplete and counts as
    # not learned; it is a result, not a gap, so it stays
    results = read_results(str(EVIDENCE / name))
    assert len(results) == runs
    assert len({(r.game, r.agent, r.setting, r.seed) for r in results}) == runs


def test_the_first_hard_test_is_kept_as_recorded():
    # the 2026-12-08 record, published as it was, cut-short runs included
    results = read_results(str(EVIDENCE / "hardtest" / "2026-12-08.json"))
    assert len(results) == 200
