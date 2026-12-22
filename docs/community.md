# Built by others

Games, adapters and agents that people outside the project have made for FlintAM. They live in their authors' own repositories; this page lists them, so the engine stays small and anyone's work is easy to find. Agents that play the benchmark have their own page, the [scoreboard](scoreboard.md).

Nothing is listed yet. The first rows will be the first pull requests.

## Games

Games in FlintAM's [rule language](rule-language.md), or in Python. A game FlintAM can't learn is as welcome as one it can: it shows where FlintAM needs to grow.

| Game | By | What's new in it | FlintAM learns it? | Command |
|---|---|---|---|---|

## Adapters

Systems FlintAM can experiment on, built on the [adapter interface](add-an-adapter.md).

| Adapter | By | What it lets FlintAM try | Command |
|---|---|---|---|

## Add yours

1. Put your game or adapter in a repository or gist of your own, under a licence that lets others use it.
2. For a game, check that every level can be won and see whether FlintAM learns it, on 5 seeds:

   ```bash
   uv run flint check path/to/your-game.flint
   uv run flint learn path/to/your-game.flint --seed 0   # then seeds 1 to 4
   ```

   In "FlintAM learns it?", write how many of the 5 seeds it learned, such as `3/5`, or `no` and one line on what it missed.
3. Open a pull request that adds one row to the table here, linking the name to your repository. Keep "What's new" to one line. The Command column is the line that gets someone from a clone of this repository to playing or running yours.

[Add a game](add-a-game.md) and [Add an adapter](add-an-adapter.md) say how to write one. Rows are checked by a test: every cell filled, and the name a link.
