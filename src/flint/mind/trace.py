"""Visible thinking: a record of what Flint believed, and when it changed its mind."""

from __future__ import annotations

import json


class Trace:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def add(self, kind: str, **data) -> None:
        self.events.append({"kind": kind, **data})

    def to_json(self) -> str:
        return json.dumps(self.events, indent=1)
