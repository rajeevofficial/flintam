"""Rules for a world of records: cases, tests and effects."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from flint.records.schema import CallSig, Path, Schema, Value


@dataclass(frozen=True)
class Test:
    __test__: ClassVar[bool] = False  # not a pytest class
    left: Path
    op: str  # = != < <= > >= in none notnone
    right: Value | Path | frozenset = None  # a tuple right side is a path


@dataclass(frozen=True)
class Effect:
    kind: str  # set | add | sub | new | delete
    target: Path = ()
    value: Value | Path = None
    type: str | None = None
    fields: tuple[tuple[str, Value | Path], ...] = ()


@dataclass(frozen=True)
class Case:
    tests: tuple[Test, ...]  # () is the else case, always last
    code: int
    effects: tuple[Effect, ...] = ()


@dataclass(frozen=True)
class CallRules:
    sig: CallSig
    cases: tuple[Case, ...]


@dataclass(frozen=True)
class Expect:
    type: str
    tests: tuple[Test, ...]  # paths start with the type name


@dataclass(frozen=True)
class World:
    schema: Schema
    calls: tuple[CallRules, ...]
    expects: tuple[Expect, ...] = ()

    def rules(self, name: str) -> CallRules:
        for c in self.calls:
            if c.sig.name == name:
                return c
        raise KeyError(name)
