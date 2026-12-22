# Add a game

Every new game is a new world for FlintAM to learn, and a fair test of whether it can. This guide walks through writing one in FlintAM's rule language, checking it, playing it, and seeing whether FlintAM learns it. It ends with games written in Python, and with what it takes to add a whole new kind of world.

## Write a game

A game is a short text file. Here is the one this guide uses, [examples/stepping-stones.flint](examples/stepping-stones.flint): water blocks your way, and you push a stone into the water to fill it.

```
-- Stepping stones: water blocks the way. Push a stone into the water to fill it, then cross to the goal.
game Stones
layers background solid
objects
  floor  background 0
  goal   background 3
  wall   solid 5
  water  solid 12
  stone  solid 8
  player solid 2
legend
  . = floor
  # = floor wall
  ~ = floor water
  o = floor stone
  P = floor player
  G = goal
rules
  on move >: [ player | stone | water ] -> [ | player | ]
  on move >: [ player | stone | no solid ] -> [ | player | stone ]
  on move >: [ player | no solid ] -> [ | player ]
win
  some player on goal
levels
#######
#P.o~G#
#######
```

The file declares two layers (what lies underneath, and what stands on top), the objects with their layer and colour (a number from 0 to 15, where 0 is empty floor), a legend for drawing levels, the rules, the win condition, and the levels. The real file has three levels, separated by blank lines.

Each rule says what happens when the player moves: the left side is a pattern of cells in the direction of the move, the right side is what they become. The first rule reads "when the player moves into a stone with water behind it, the player steps forward and both the stone and the water are gone". Rules are tried in order and the first one that matches is used. The [rule language](rule-language.md) page covers everything else the language can say: kinds of objects, rules that repeat until blocked, rules that fire every turn, and conditions on the whole grid.

Put your file in `src/flint/games/`, or in any folder you list in the `FLINT_GAMES_PATH` environment variable, and it is found by its file name. You can also pass the path to a file directly, as below.

## Check it

```bash
uv run flint check docs/examples/stepping-stones.flint
```

```
docs/examples/stepping-stones.flint level 1   solved      4
docs/examples/stepping-stones.flint level 2   solved      8
docs/examples/stepping-stones.flint level 3   solved      11
```

The check proves every level can be won and prints the fewest moves each one needs. A level that can't be won, or a file with a mistake in it, is reported with the line it is on. Good levels take some thought: if a level can be won by pressing one direction over and over, FlintAM and everyone else learn little from it.

## Play it

```bash
uv run flint play docs/examples/stepping-stones.flint
```

Use the arrow keys (or `w a s d`), `space` for act, `r` to restart the level and `q` to quit. Playing your own game is the fastest way to find a level that is too easy or a rule that does something you didn't mean.

## See whether FlintAM learns it

```bash
uv run flint learn docs/examples/stepping-stones.flint
```

```
level 1: won in 1 try, 4 actions (fewest 4)
level 2: won in 1 try, 15 actions (fewest 8)
level 3: won in 1 try, 11 actions (fewest 11)
docs/examples/stepping-stones.flint: learned in 3 tries, score 0.76, 1.7s
rules:
  on move >: [ c11 | c1 | c6 ] -> [  | c11 |  ]
  on move >: [ c11 | c1 | no solid ] -> [  | c11 | c1 ]
  on move >: [ c11 | no solid ] -> [  | c11 ]
win: some c11 on c4
```

FlintAM plays the game cold, the way the benchmark does: it sees only the grid, with the colours shuffled, so it names things by colour number (`c11` is the player here, `c1` the stone, `c6` the water and `c4` the goal). It prints how each level went, then the rules and win condition it believes, and saves a record of its thinking. Here it found all three rules and the win condition, and won every level on its first try. Compare its rules with yours. Where they differ, FlintAM has either found an equivalent rule or missed something, and a game it misses can go in [Who stumped FlintAM](stumped.md).

To measure it properly, over five seeds with the colours shuffled each time, and against the two simple players the benchmark compares with:

```bash
FLINT_GAMES_PATH=docs/examples uv run flint bench --games stepping-stones --seeds 5 --settings blank
```

```
game             agent     setting  learned  median tries  mean score  worst score  incomplete  median surprises
---------------  --------  -------  -------  ------------  ----------  -----------  ----------  ----------------
stepping-stones  flint     blank    5/5      3             0.69        0.63         0           3
stepping-stones  explorer  -        1/5      not learned   0.05        0.00         0           -
stepping-stones  random    -        0/5      not learned   0.02        0.00         0           -
```

The benchmark looks games up by file name, so the game must be in the games folder or in a folder on `FLINT_GAMES_PATH`, as here. This takes a few seconds. Leaving out `--settings blank` also measures FlintAM with its concept library, which first trains on five games and takes about 15 minutes.

## Games the rule language can't say

Some rules don't fit the language, such as a portal that moves the player across the board. Those games are written in Python instead, as a class with five methods (`initial_state`, `next_state`, `status`, `render` and `key`), registered with `@register_code_game("<name>")` from `flint.codegame`. Put the file in `src/flint/games/code/`, where it is found automatically. `src/flint/games/code/switchdoor.py` is a short example to copy, and `src/flint/games/code/grid.py` helps draw levels from text.

One rule matters more than any other here: everything that affects play must be visible on screen. If two moments play differently, they must look different, because FlintAM, like a person, only sees the grid.

## Add a world

A world is anything with those same five methods: start a level (`initial_state`), take an action (`next_state`), say whether it is won, lost or still playing (`status`), draw it (`render`), and give each state a key so the search can tell states apart (`key`). Grid games are one kind of world.

Today FlintAM's mind perceives a world as a grid of colours. A world that renders that way can be added now. Other kinds, such as a physics simulation, need FlintAM to perceive and model them differently, and that work is on the [roadmap](roadmap.md). If you want to help with it, open an issue to talk about it first.
