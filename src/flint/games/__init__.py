"""Find and load games.

Add a game by dropping a `.flint` file into this folder, or into any folder
listed in the FLINT_GAMES_PATH environment variable. Hidden-code games live
in `flint/games/code/` and register themselves with `register_code_game`.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
from importlib.resources import files
from pathlib import Path

from flint.codegame import CODE_GAMES
from flint.engine import GameModel, RuleGame
from flint.rules import ParseError, parse_game


def _load_code_games() -> None:
    from flint.games import code

    for info in pkgutil.iter_modules(code.__path__):
        importlib.import_module(f"flint.games.code.{info.name}")


def _game_files() -> dict[str, Path]:
    found: dict[str, Path] = {}
    dirs = [Path(str(files("flint.games")))]
    extra = os.environ.get("FLINT_GAMES_PATH", "")
    dirs += [Path(p) for p in extra.split(os.pathsep) if p]
    for d in dirs:
        if d.is_dir():
            for f in sorted(d.glob("*.flint")):
                found.setdefault(f.stem, f)
    return found


def list_games() -> list[str]:
    _load_code_games()
    return sorted(set(_game_files()) | set(CODE_GAMES))


def load_game(name: str) -> GameModel:
    """A game by name, or from a path to a `.flint` file."""
    game_files = _game_files()
    if name.endswith(".flint") and Path(name).is_file():
        game_files = {name: Path(name)}
    if name in game_files:
        path = game_files[name]
        try:
            return RuleGame(parse_game(path.read_text()))
        except ParseError as e:
            raise ParseError(e.line, f"{path.name}: {e.message}") from None
    _load_code_games()
    if name in CODE_GAMES:
        return CODE_GAMES[name]()
    raise KeyError(f"no game named '{name}'")
