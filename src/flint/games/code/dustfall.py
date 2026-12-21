"""Dustfall: colour every marked cell while rocks fall into the gaps you leave behind.
Written from a short brief by an author who never saw Flint's learning code.

Rules: Walking onto a blank cell (colour 1) colours it (colour 11). Rocks (colour 8) fall straight down
while the cell below is empty floor; blank or coloured cells, walls, rocks and you hold them up.
You can push a rock left or right, one at a time, into empty floor, but not up or down.
You win when every blank cell is coloured. "act" does nothing.

Fewest moves (by the solver): level 1: 12, level 2: 18, level 3: 24, level 4: 30, level 5: 38.
"""

from __future__ import annotations

from flint.codegame import register_code_game
from flint.games.code.blockworld import BlockWorld


@register_code_game("dustfall")
class Dustfall(BlockWorld):
    name = "Dustfall"
    LEVELS = [
        [
            "########",
            "#oP.####",
            "##Ro.oR#",
            "##o#..##",
            "#..R.o##",
            "#R..##.#",
            "########",
        ],
        [
            "#########",
            "###o.#.##",
            "#oRR#o.o#",
            "##...R.o#",
            "###.#oo.#",
            "#...P.###",
            "###.#..R#",
            "#########",
        ],
        [
            "##########",
            "##R..#.###",
            "#.#..R#o.#",
            "###.#R..o#",
            "##....#o.#",
            "#.#o#..###",
            "#R#..oo.##",
            "#R###oP.o#",
            "##########",
        ],
        [
            "###########",
            "#oo.#Rooo##",
            "#.#....####",
            "#o...#.#.##",
            "##RR..oR#.#",
            "#R#...P..##",
            "###...#####",
            "##.#o...#R#",
            "#.##.#.o#R#",
            "###########",
        ],
        [
            "############",
            "##.#o.oR#P##",
            "###...#.RR.#",
            "#o#.#o.#R..#",
            "#....#..R#.#",
            "#.#..o..#.R#",
            "#.o#o.#.o..#",
            "##o..o##R###",
            "##Ro#.#..###",
            "#...#..#.###",
            "############",
        ],
    ]
