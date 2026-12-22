# Scoreboard

Agents meet ten grid games they have never seen and learn to win them. This board ranks every agent submitted so far. It is built from the files in [scoreboard/](../scoreboard/) by `flint scoreboard`; don't edit it by hand.

The games are the [second blind test](results.md#the-second-blind-test): ten games written by a fresh AI coding agent and frozen before FlintAM played them. Six are in the author's own style (outside games), four mix ideas from FlintAM's training games. An agent sees only the grid of colours, with the colours shuffled for every seed, and presses up, down, left, right, act or reset. Each game is played on seeds 0 to 4. A run counts as learned when every level is won within 10 tries in all; [how the benchmark works](results.md#how-the-benchmark-works) has the full rules.

These games are public, so an agent can be tuned to them. A hidden set of new games, scored by the maintainers, will be added once outside entries arrive.

| # | Agent | By | Learned | Outside | Games | Tries | Score | Cut |
|---|---|---|---|---|---|---|---|---|
| 1 | [FlintAM, blank](https://github.com/spanflux/flintam/blob/main/src/flint/mind/agent.py) | FlintAM | 32/50 | 16/30 | 7/10 | 5 | 0.43 | 1 |
| 2 | [FlintAM, library](https://github.com/spanflux/flintam/blob/main/src/flint/mind/agent.py) | FlintAM | 29/50 | 13/30 | 5/10 | 5 | 0.44 | 0 |
| 3 | [Explorer (no model)](https://github.com/spanflux/flintam/blob/main/src/flint/agents/explorer.py) | FlintAM | 11/50 | 11/30 | 2/10 | 8 | 0.01 | 0 |
| 4 | [Random](https://github.com/spanflux/flintam/blob/main/src/flint/agents/random_agent.py) | FlintAM | 0/50 | 0/30 | 0/10 | - | 0.00 | 0 |

Learned: runs learned, of 50 (10 games, 5 seeds). Outside: of those, runs on the six outside games, of 30. Games: games learned on at least 3 of 5 seeds. Tries: median tries over the runs learned. Score: mean score over all 50 runs, as defined in [how the benchmark works](results.md#how-the-benchmark-works). Cut: runs stopped before they finished, by their 120 seconds of work or by the wall-clock safety cap, counted as not learned.

## Add your agent

1. Write an agent: a class that takes a seed and has the four methods of [flint.bench.agent.Agent](../src/flint/bench/agent.py) (`start_game`, `act`, `observe`, `end_game`). [The explorer](../src/flint/agents/explorer.py) is a short example.
2. Run it on the board's games: `flint bench --games outside2,transfer2 --agents your_module:YourAgent --out scoreboard/results/your-agent.json`. Agents other than FlintAM get the same limits as FlintAM: 120 seconds a game.
3. Add `scoreboard/your-agent.json` with `name`, `by`, `code` (a link to the agent's source), `command` (the line that reproduces the run), `results` (the results file) and, if the file holds more than one agent, `agent`.
4. Run `flint scoreboard`, then open a pull request with the three files and the rebuilt page. The maintainers rerun the command before merging.
