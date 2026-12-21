"""Rerun a recorded try against a system and compare the outcomes."""

from __future__ import annotations

from flint.adapters.base import Adapter
from flint.records.schema import Call, Outcome


def same_outcome(expected: Outcome | None, got: Outcome) -> bool:
    """The code, and for a created record its type (ids may differ). A call
    with no recorded outcome never matches."""
    if expected is None or expected.code != got.code:
        return False
    if (expected.created is None) != (got.created is None):
        return False
    return expected.created is None or expected.created[0] == got.created[0]


def replay(adapter: Adapter, t) -> list[tuple[Call, Outcome | None, Outcome]]:
    """Reset, make the try's calls again; each step is (call, expected, got).
    A call with no recorded outcome has `expected` None."""
    adapter.reset()
    steps = []
    for i, c in enumerate(t.calls):
        want = t.outcomes[i] if i < len(t.outcomes) else None
        steps.append((c, want, adapter.call(c)))
    return steps


def matches(t, steps) -> bool:
    """Every call matched its recorded outcome, and no outcome is left over."""
    return len(t.outcomes) == len(t.calls) and all(same_outcome(e, g) for _, e, g in steps)


def replay_all(adapter: Adapter, tries) -> dict[int, bool]:
    """Try number -> whether every outcome matched."""
    return {t.n: matches(t, replay(adapter, t)) for t in tries}
