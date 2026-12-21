"""The data that describes a game: objects, rules, win and lose conditions, levels."""

from __future__ import annotations

from dataclasses import dataclass, field

MOVES: tuple[str, ...] = ("up", "down", "left", "right", "act")
ACTIONS: tuple[str, ...] = MOVES + ("reset",)
DIRECTIONS: dict[str, tuple[int, int]] = {
    "up": (-1, 0),
    "down": (1, 0),
    "left": (0, -1),
    "right": (0, 1),
}
TRIGGERS: tuple[str, ...] = ("move", "up", "down", "left", "right", "act", "every")
RULE_DIRECTIONS: tuple[str, ...] = (">", "up", "down", "left", "right", "any")
CONDITION_KINDS: tuple[str, ...] = ("all_on", "some_on", "no", "some")


@dataclass(frozen=True)
class ObjectType:
    name: str
    layer: str
    color: int


@dataclass(frozen=True)
class Term:
    """A condition on one cell, on the left side of a rule.

    `name` is an object name or a layer name. A layer name means "any object
    on that layer". `negated` turns it into "no ...".
    """

    name: str
    negated: bool = False


@dataclass(frozen=True)
class Condition:
    kind: str
    a: str
    b: str | None = None


@dataclass(frozen=True)
class Effect:
    """A change anywhere on the grid: `one` changes the first `a` in reading
    order, `all` changes every `a`; into `b`, or removed when `b` is None."""

    kind: str
    a: str
    b: str | None = None


@dataclass(frozen=True)
class Rule:
    trigger: str
    direction: str
    lhs: tuple[tuple[Term, ...], ...]
    rhs: tuple[tuple[str, ...], ...]
    line: int = 0
    # Fire again and again in the same turn while it changes the grid.
    repeat: bool = False
    # In the action phase, fire as well as (not instead of) the first match.
    also: bool = False
    # Fire only while all these whole-grid conditions hold.
    when: tuple[Condition, ...] = ()
    # Each time the rule fires (matches somewhere), make these changes anywhere
    # on the grid, once per firing however many places it matched.
    then: tuple[Effect, ...] = ()

    def _meaning(self) -> tuple:
        # The source line is bookkeeping, not part of what the rule means.
        return (self.trigger, self.direction, self.lhs, self.rhs, self.repeat, self.also,
                self.when, self.then)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Rule):
            return NotImplemented
        return self._meaning() == other._meaning()

    def __hash__(self) -> int:
        return hash(self._meaning())


@dataclass(frozen=True)
class GameSpec:
    name: str
    layers: tuple[str, ...]
    objects: tuple[ObjectType, ...]
    legend: dict[str, tuple[str, ...]]
    rules: tuple[Rule, ...]
    win: tuple[Condition, ...]
    lose: tuple[Condition, ...]
    levels: tuple[tuple[str, ...], ...]
    # A kind is one name for several objects on one layer.
    kinds: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def object(self, name: str) -> ObjectType:
        for obj in self.objects:
            if obj.name == name:
                return obj
        raise KeyError(name)

    def layer_index(self, layer: str) -> int:
        return self.layers.index(layer)
