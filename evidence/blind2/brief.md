# The second blind test: the author's brief

The ten games of the second blind test (skate, ladder, sentry, mirror, phase, tow, storeroom, dustfall, cavern and tiler) were written by an AI coding agent, started fresh for the job, from the brief below. It could read only the five files the brief lists, and never saw Flint's learning code, the benchmark code, the tests or the other games. We used an agent because it could be given exactly this brief and nothing else, and its own report lists every file it opened. The games were frozen on 2026-12-09, before Flint played any of them; [fingerprints.txt](fingerprints.txt) holds their SHA-256 hashes so anyone can check the files in this repository are the ones that were tested.

The brief is reproduced as given, with one edit: a local folder path is replaced by "the repository". One of its rules asked the author not to mention AI in the game files, because the project keeps tooling notes out of its code.

---

You are writing small grid games for a game-playing benchmark. Players of this benchmark meet each game cold: they see only the screen (a grid of colours) and press keys, and must work out the rules by playing. Your games will be used to test such players. Write good, varied games; do not try to make them easy or hard for any particular player.

Repository: the repository (Python, run things with `uv run`).

What you may read, and only this:

- src/flint/codegame.py (the game interface and the register decorator)
- src/flint/games/code/grid.py (a helper base class for games drawn from character maps)
- src/flint/games/code/switchdoor.py (one worked example; do not open the other games in that folder)
- src/flint/model.py (the actions and directions)
- src/flint/solver.py (to prove your levels can be won)

Do not open anything else in the repository: in particular nothing under src/flint/mind/, src/flint/bench/, results/, tests/, docs/, and no .flint files. Do not search the code for how players work or what they find hard. If you think you need another file, don't open it; work from what is listed.

Write 10 games, each in its own new file under src/flint/games/code/, registered with `@register_code_game("<name>")` (a short lowercase name, not already used: walk, push, keys, paint, rocks, bridge, balloons, miner, portals, switchdoor, glide, twins, patrol, chameleon, flip, herd, vault, quarry, inklock and rockslide are taken).

Batch A, 6 games, in your own style. Variety matters more than anything: each game should rest on a different main idea. Any mechanic is fine, for example sliding on ice until blocked, gravity, things that move on their own each turn, pieces that change when touched, mirrored movement, or anything else you like. 3 levels each, getting harder.

Batch B, 4 games that combine these ideas in new ways (described in words only; do not look for them in the repository):

- crates you push, one at a time, into empty space;
- keys you pick up by walking onto them, which open a door when you walk into it while carrying a key;
- cells that change colour when you walk over them, where the goal is to colour them all;
- rocks that fall when nothing is below them;
- walls; a goal cell you reach to win.

Each Batch B game mixes at least two of these, and its levels have more objects than a beginner level would. 5 levels each, getting harder.

Rules for every game:

- Actions are those in flint.model.ACTIONS: up, down, left, right, act (and reset, which the harness handles; your game never sees it). If "act" does nothing in your game, that's fine.
- Deterministic: the same state and action always give the same next state.
- Everything that affects play is drawn on screen. No hidden counters, timers or memory: if two states play differently, they must look different.
- Colours are integers 0 to 15; 0 is empty floor. Render returns a 2-D numpy int8 array, at most 12 by 12.
- status returns "won", "lost" or "playing".
- Every level must be winnable. Prove it with `solve(game, level)` from flint.solver (default limits) and record each level's fewest moves in the module docstring. Each level's fewest moves must be at least 6.
- No level may be won, or nearly won, by pressing one direction over and over.
- The module docstring starts with one line saying what the game is, then this exact line: "Written from a short brief by an author who never saw Flint's learning code." Do not mention AI, assistants, agents or tools anywhere in the files.

You may run small Python scripts (for example `uv run python -c ...` with flint.games.load_game and flint.solver.solve) to check your games. Only create new files under src/flint/games/code/. Do not edit any existing file, do not touch tests, and do not commit.

When done, reply with a final report:

1. A table: batch, name, one-line rules, fewest moves per level.
2. Every file in the repository you opened or read, including through scripts or searches (be exact and complete).
