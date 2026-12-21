"""An adapter that runs a world of records in memory."""

from __future__ import annotations

import copy

from flint.records.engine import step
from flint.records.rules import World
from flint.records.schema import Call, Outcome, Ref, State, Value


class MemoryAdapter:
    def __init__(self, world: World, start: State):
        self.world = world
        self.schema = world.schema
        self._start = copy.deepcopy(start)
        self.state: State = copy.deepcopy(start)
        self.calls_made = 0
        self.resets = 0

    def reset(self) -> None:
        self.state = copy.deepcopy(self._start)
        self.resets += 1

    def call(self, c: Call) -> Outcome:
        self.calls_made += 1
        outcome, self.state, _ = step(self.world, self.state, c)
        return outcome

    def read(self, ref: Ref) -> dict[str, Value] | None:
        self.calls_made += 1
        rec = self.state.get(ref[0], {}).get(ref[1])
        return None if rec is None else dict(rec)

    def list(self, type: str) -> list[int]:
        self.calls_made += 1
        return sorted(self.state.get(type, {}))
