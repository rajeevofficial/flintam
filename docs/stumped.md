# Who stumped FlintAM

Games and APIs that FlintAM failed to learn, and who made them. Each one shows where FlintAM needs to grow.

## Couldn't learn it

| Game or API | By | Runs learned | What FlintAM missed |
|---|---|---|---|
| [Sentry](../src/flint/games/code/sentry.py) | us | 0 of 5 | Guards take a step on their own every turn, and their colour shows which way they face |
| [Portals](../src/flint/games/code/portals.py) | us | 0 of 5 | Stepping on a pad moves you across the board |

These two are from our own tests, in the [results](results.md#known-weaknesses). An AI coding agent wrote Sentry without seeing how FlintAM learns.

## Won, but got the rules wrong

Sometimes FlintAM wins every level and still writes down a rule that isn't true. Those games go here.

Nothing is listed yet.

## What counts

- **A game:** `flint check` says every level can be won, and `flint learn` ends with "not learned" on at least 3 of seeds 0 to 4. If it wins but a rule it prints is wrong on at least 3 of them, the game goes in the second list.
- **An API:** FlintAM writes a rule that is wrong, or misses one you can show with the calls that prove it.

## Stump it

[Send yours](https://github.com/spanflux/flintam/issues/new?template=stump-flintam.yml): a game, an API, or an idea in a few sentences. To write a game, copy [this small one](examples/stepping-stones.flint) and change its rules. [Add a game](add-a-game.md) explains the file.
