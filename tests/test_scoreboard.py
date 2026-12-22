import json
import shutil
from pathlib import Path

import pytest

from flint.bench.scoreboard import build, read_entry, rows

ROOT = Path(__file__).parents[1]


def test_the_page_is_up_to_date():
    assert build(ROOT, check=True) == 0


def test_baselines_rank_as_published():
    found = rows(ROOT / "scoreboard", ROOT)
    assert [r.name for r in found][:2] == ["FlintAM, blank", "FlintAM, library"]
    blank = found[0]
    assert (blank.learned, blank.outside) == (32, 16)  # as in docs/results.md
    assert next(r for r in found if r.name.startswith("Explorer")).learned == 11


def test_an_entry_needs_every_game_and_seed(tmp_path):
    shutil.copy(ROOT / "evidence/blind2/results.json", tmp_path / "all.json")
    runs = json.loads((tmp_path / "all.json").read_text())["results"]
    some = [r for r in runs if r["agent"] == "explorer" and r["seed"] != 4]
    (tmp_path / "part.json").write_text(json.dumps({"results": some}))
    entry = tmp_path / "e.json"
    entry.write_text(json.dumps(dict(name="x", by="y", code="", command="c", results="part.json")))
    with pytest.raises(ValueError, match="10 missing"):
        read_entry(entry, tmp_path)
    entry.write_text(json.dumps(dict(name="x", by="y", results="part.json")))
    with pytest.raises(ValueError, match="code, command"):
        read_entry(entry, tmp_path)
