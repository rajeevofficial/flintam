"""docs/community.md: every listed row is complete and its name is a link."""
import re
from pathlib import Path

PAGE = (Path(__file__).parents[1] / "docs" / "community.md").read_text()


def _rows(heading):
    part = PAGE.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    table = [l for l in part.splitlines() if l.startswith("|")]
    head, rows = table[0], table[2:]
    width = head.count("|") - 1
    return width, [[c.strip() for c in r.strip("|").split("|")] for r in rows]


def test_rows_are_complete_and_linked():
    for heading in ("Games", "Adapters"):
        width, rows = _rows(heading)
        for cells in rows:
            assert len(cells) == width and all(cells), cells
            assert re.fullmatch(r"\[[^\]]+\]\(https://[^)]+\)", cells[0]), cells[0]


def test_games_say_how_many_seeds_flint_learned():
    _, rows = _rows("Games")
    for cells in rows:
        assert re.match(r"(\d/5|no)\b", cells[3]), cells[3]
