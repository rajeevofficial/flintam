"""Storeroom: a storeroom where you push crates out of the way and carry keys to doors on the way to the goal.
Written from a short brief by an author who never saw Flint's learning code.

Rules: Crates (colour 6) are pushed one at a time, only into empty floor. Walking onto a key (colour 14)
picks it up and turns you colour 12; you can hold one key, and while you hold one other keys
block you. Walking into a door (colour 9) while holding a key opens it and uses the key.
You win on the goal (colour 3). "act" does nothing.

Fewest moves (by the solver): level 1: 12, level 2: 18, level 3: 24, level 4: 30, level 5: 37.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.blockworld import BlockWorld


@register_code_game("storeroom")
class Storeroom(BlockWorld):
    name = "Storeroom"
    LEVELS = [
        [
            "########",
            "#.##..##",
            "##.##.K#",
            "##D..CC#",
            "#GC##..#",
            "##..##P#",
            "########",
        ],
        [
            "#########",
            "#######C#",
            "#.#..K.P#",
            "###CK#.##",
            "#.#..#D##",
            "##K.DC.D#",
            "##..#C#G#",
            "#########",
        ],
        [
            "##########",
            "#K.....###",
            "#.####...#",
            "##C.K#...#",
            "##CK##D.C#",
            "###..#.CP#",
            "#.C....#D#",
            "#.##C#.#G#",
            "##########",
        ],
        [
            "###########",
            "#.D#.C....#",
            "#.#.C#..#.#",
            "##C..CK.#.#",
            "#D..#..##.#",
            "#C#.P.##KK#",
            "#.#K#C#.#.#",
            "###.##.#.D#",
            "##.#D.#C#G#",
            "###########",
        ],
        [
            "############",
            "#K.#C.K...##",
            "##.##C..#..#",
            "#.....C#DDC#",
            "#..#.C#...##",
            "#P#.#..##..#",
            "#..#..#D.#.#",
            "#.K...##.#.#",
            "##.C######D#",
            "#.#CC..#.#G#",
            "############",
        ],
    ]
