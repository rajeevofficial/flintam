"""The shape of a world made of records: types, fields and calls."""

from __future__ import annotations

from dataclasses import dataclass

Value = int | bool | str | None
Path = tuple[str, ...]  # ("qty",), ("o", "status"), ("o", "product", "stock")
Ref = tuple[str, int]  # (record type, id)
# type -> id -> field -> value; a reference holds the target id or None
State = dict[str, dict[int, dict[str, Value]]]


@dataclass(frozen=True)
class FieldType:
    name: str
    kind: str  # word | int | bool | ref
    words: tuple[str, ...] = ()
    target: str | None = None


@dataclass(frozen=True)
class RecordType:
    name: str
    fields: tuple[FieldType, ...]

    def field(self, name: str) -> FieldType:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(name)


@dataclass(frozen=True)
class Param:
    name: str
    kind: str  # record | int | bool | word
    type: str | None = None
    words: tuple[str, ...] = ()


@dataclass(frozen=True)
class CallSig:
    name: str
    params: tuple[Param, ...]
    caller: str | None = None  # the `as user u` name


@dataclass(frozen=True)
class Schema:
    world: str
    records: tuple[RecordType, ...]
    calls: tuple[CallSig, ...]

    def record(self, name: str) -> RecordType:
        for r in self.records:
            if r.name == name:
                return r
        raise KeyError(name)

    def call(self, name: str) -> CallSig:
        for c in self.calls:
            if c.name == name:
                return c
        raise KeyError(name)


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple[tuple[str, Value], ...]  # record args carry ids
    caller: int | None = None


@dataclass(frozen=True)
class Outcome:
    code: int
    body: Value | dict | list = None
    created: Ref | None = None
