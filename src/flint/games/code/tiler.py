"""Tiler: colour every marked cell in rooms cluttered with crates and locked doors.
Written from a short brief by an author who never saw Flint's learning code.

Rules: Walking onto a blank cell (colour 1) colours it (colour 11). Crates (colour 6) are pushed one
at a time, only into empty floor, never onto blank or coloured cells. Walking onto a key
(colour 14) picks it up and turns you colour 12; you can hold one key, and while you hold one
other keys block you. Walking into a door (colour 9) while holding a key opens it and uses
the key. You win when every blank cell is coloured. "act" does nothing.

Fewest moves (by the solver): level 1: 12, level 2: 18, level 3: 24, level 4: 30, level 5: 38.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.blockworld import BlockWorld


@register_code_game("tiler")
class Tiler(BlockWorld):
    name = "Tiler"
    LEVELS = [
        [
            "########",
            "###P####",
            "##Ko#K##",
            "#...#o##",
            "#.C#DoC#",
            "#..o.###",
            "########",
        ],
        [
            "#########",
            "#....o###",
            "#o#C#D###",
            "#..##...#",
            "#.##oPo##",
            "####o#.##",
            "###.CCK##",
            "#########",
        ],
        [
            "##########",
            "#.#K#DC###",
            "#C.o###.##",
            "#o.C#o..##",
            "##o.#.#..#",
            "##PoD..#.#",
            "##.##K.#.#",
            "###.##C#o#",
            "##########",
        ],
        [
            "###########",
            "##o#o#..oC#",
            "#oP#.D....#",
            "##C.o####.#",
            "##.K#CK##.#",
            "#.o.###..o#",
            "#D#C.#oC###",
            "###.#.#..##",
            "#.#.###.#D#",
            "###########",
        ],
        [
            "############",
            "####.#..K#.#",
            "####C.###D##",
            "#oK##.##oC##",
            "#.C#o.#..#C#",
            "#.P##..#.###",
            "#.#...#D...#",
            "#.o##.K.#o.#",
            "##.#C#..#.K#",
            "##oD..o###.#",
            "############",
        ],
    ]
