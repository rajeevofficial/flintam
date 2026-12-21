"""Cavern: a cave of falling rocks, keys and doors between you and the goal.
Written from a short brief by an author who never saw Flint's learning code.

Rules: Rocks (colour 8) fall straight down while the cell below is empty floor; anything else holds
them up, you included. You can push a rock left or right, one at a time, into empty floor.
Walking onto a key (colour 14) picks it up and turns you colour 12; you can hold one key, and
while you hold one other keys block you. Walking into a door (colour 9) while holding a key
opens it and uses the key. You win on the goal (colour 3). "act" does nothing.

Fewest moves (by the solver): level 1: 12, level 2: 17, level 3: 24, level 4: 29, level 5: 38.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.blockworld import BlockWorld


@register_code_game("cavern")
class Cavern(BlockWorld):
    name = "Cavern"
    LEVELS = [
        [
            "########",
            "#.#R.#.#",
            "#P#.#.##",
            "#.RR..##",
            "##.K..D#",
            "######G#",
            "########",
        ],
        [
            "#########",
            "#P.D..###",
            "#..#..#K#",
            "##.##R.##",
            "##K##RR##",
            "##.#....#",
            "##.RD#.G#",
            "#########",
        ],
        [
            "##########",
            "####R....#",
            "#####....#",
            "#..D..RD##",
            "#.##K.#..#",
            "#RR#.RK#.#",
            "#####..RD#",
            "###.P..#G#",
            "##########",
        ],
        [
            "###########",
            "#K..R##.#.#",
            "#.R.R..#.##",
            "##..#.##.D#",
            "##PD..#..##",
            "##.#.D..R.#",
            "#..K##.K..#",
            "###KR#RR#D#",
            "######..#G#",
            "###########",
        ],
        [
            "############",
            "#K..R.....##",
            "#.#.#.R#..##",
            "#....R..D..#",
            "#R.##R#R#.##",
            "#.###...#..#",
            "##.D..#D#R.#",
            "#.####P....#",
            "####R#..##D#",
            "##KR#..K.#G#",
            "############",
        ],
    ]
