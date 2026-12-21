import re
from pathlib import Path

import flint.mind
from flint.games import list_games


def _source():
    root = Path(flint.mind.__file__).parent
    return "\n".join(p.read_text() for p in sorted(root.glob("*.py")))


def test_mind_mentions_no_game():
    src = _source()
    found = [g for g in list_games() if re.search(rf"\b{re.escape(g)}\b", src, re.IGNORECASE)]
    assert found == []


def test_mind_depends_on_no_color_but_zero():
    src = _source()
    assert not re.search(r"\bc([1-9]|1[0-5])\b", src)
    assert not re.search(r"colou?r\w*\s*==\s*([1-9]|1[0-5])\b", src)
