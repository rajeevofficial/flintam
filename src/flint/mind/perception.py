"""Perception: from frames of color numbers to a game Flint can run.

Flint never sees object names or layers. It treats every color as a kind of
object, and keeps a two-layer picture of every cell: a background layer for
what lies underneath, and a solid layer for what stands on top.

Color 0 is always background. A color seen moving from cell to cell, on an
action or on its own (something falling, say), is never background. Another color
becomes background when Flint
sees it underneath something that moved away: either shown again in a cell
after being covered, or appearing in the cell a mover just left without
having moved there itself. Under a covered cell, Flint assumes what it
saw there when the cell was next uncovered (with hindsight, so a change made
under cover is dated to the moment of covering), otherwise what it saw there
last. Under a cell it has never seen uncovered, such as a wall, it assumes
nothing at all.

From this picture Flint writes its own game description in the rule
language, so the same engine and solver that run the real games can run
Flint's beliefs.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from flint.model import DIRECTIONS, Condition, GameSpec, ObjectType, Rule

N_COLORS = 16
EMPTY = -1
BG, SOLID = 0, 1


@dataclass(frozen=True)
class Transition:
    before: np.ndarray
    action: str
    after: np.ndarray


class Picture:
    def __init__(self) -> None:
        self.background: set[int] = {0}
        # Colours seen taken away: covered by a mover, and gone when it left.
        self.taken: set[int] = set()
        # Colours seen moving from cell to cell: these stand on top, never underneath.
        self.moving: set[int] = set()
        # Kinds the learner found: one name for colours that behave alike.
        self.kinds: dict[str, tuple[str, ...]] = {}
        # Every kind name ever given, so a name is never given twice: rules kept
        # from before may still name a kind that was since merged away.
        self.kind_names: set[str] = set()
        self._segments: list[dict] = []
        self._cache: dict[int, np.ndarray] = {}
        self._cache_bg: frozenset[int] = frozenset()

    # -- naming --------------------------------------------------------------

    @staticmethod
    def obj(color: int) -> str:
        return f"c{color}"

    def spec(self, rules: tuple[Rule, ...], win: tuple[Condition, ...],
             lose: tuple[Condition, ...], also_background: frozenset[int] = frozenset()) -> GameSpec:
        """Flint's beliefs as a game. `also_background` treats more colours as
        lying underneath, for a guess."""
        bg = self.background | also_background
        objects = tuple(
            ObjectType(self.obj(c), "background" if c in bg else "solid", c)
            for c in range(N_COLORS)
        )
        return GameSpec("learned", ("background", "solid"), objects, {}, tuple(rules),
                        tuple(win), tuple(lose), (), kinds=self.spec_kinds())

    def layer(self, name: str) -> str:
        """The layer a colour's object is on now."""
        return "background" if int(name[1:]) in self.background else "solid"

    def spec_kinds(self) -> dict[str, tuple[str, ...]]:
        """The kinds, each kept to the members on its first member's layer
        (a colour can turn out to be background after a kind was formed)."""
        out = {}
        for kind, members in self.kinds.items():
            first = self.layer(members[0])
            out[kind] = tuple(m for m in members if self.layer(m) == first)
        return out

    # -- seeing ---------------------------------------------------------------

    def update(self, frame: np.ndarray, action: str | None = None) -> None:
        """Add a frame. With no action, it starts a new run of frames (a try)."""
        frame = np.asarray(frame, dtype=np.int8)
        if action is None or not self._segments or self._segments[-1]["frames"][-1].shape != frame.shape:
            self._segments.append({"frames": [frame], "actions": [None], "cover": {}})
        else:
            seg = self._segments[-1]
            self._see_movement(seg, seg["frames"][-1], frame, action)
            seg["frames"].append(frame)
            seg["actions"].append(action)
        self._cache.pop(len(self._segments) - 1, None)

    def new_level(self, frame: np.ndarray) -> None:
        self.update(frame, None)

    def _see_movement(self, seg: dict, before: np.ndarray, after: np.ndarray, action: str) -> None:
        changed = before != after
        if not changed.any():
            return
        h, w = before.shape
        cover = seg["cover"]
        counts = Counter(before.ravel().tolist())
        for r, c in np.argwhere(changed):
            r, c = int(r), int(c)
            for d, (dr, dc) in DIRECTIONS.items():
                rr, cc = r + dr, c + dc
                if not (0 <= rr < h and 0 <= cc < w):
                    continue
                y = int(before[r, c])
                if not (after[rr, cc] == y and after[r, c] != y and before[rr, cc] != y):
                    continue
                x = int(before[rr, cc])
                swap = int(after[r, c]) == x
                if swap and not self._moves_forward(y, x, d, action, counts):
                    continue  # the other color is the one that moved; seen from its side
                if y in self.background:
                    continue
                self.moving.add(y)
                cover[(rr, cc)] = x
                revealed = int(after[r, c])
                under = cover.get((r, c))
                held = (under is not None and under != revealed
                        and under not in self.background)
                ask = ((held and revealed not in self.background)
                       or (revealed != y and cover.get((r, c)) != revealed))
                arrived = ask and self._moved_in(before, after, r, c, revealed)
                if arrived:
                    self.moving.add(revealed)
                if held and (revealed in self.background or not arrived):
                    self.taken.add(under)
                if revealed != y and (cover.get((r, c)) == revealed or not arrived):
                    self._add_background(revealed)
                cover.pop((r, c), None)

    def _moved_in(self, before: np.ndarray, after: np.ndarray, r: int, c: int, color: int) -> bool:
        """Did `color` arrive at (r, c) from a neighbouring cell this turn?

        A line of that colour moving along as a whole counts: the far end of
        the line is left empty, as when a stack of things drops one cell."""
        if before[r, c] == color:
            return False
        h, w = before.shape
        for dr, dc in DIRECTIONS.values():
            rr, cc = r + dr, c + dc
            while 0 <= rr < h and 0 <= cc < w and before[rr, cc] == color:
                if after[rr, cc] != color:
                    return True
                rr, cc = rr + dr, cc + dc
        return False

    def _moves_forward(self, y: int, x: int, d: str, action: str, counts: Counter) -> bool:
        """In a swap of y (moving along d) and x (moving back), is y the mover?"""
        if (y in self.background) != (x in self.background):
            return x in self.background
        if action == d:
            return True
        if DIRECTIONS.get(action) == tuple(-v for v in DIRECTIONS[d]):
            return False
        return counts[y] < counts[x] or (counts[y] == counts[x] and y > x)

    def settle_covers(self) -> None:
        """The try is over, so what movers cover now will never show again.

        A colour a mover stands on, never seen taken away, is taken to lie
        underneath it: a place to stand on, such as a goal."""
        if not self._segments:
            return
        for color in set(self._segments[-1]["cover"].values()):
            if color not in self.background and color not in self.taken:
                self._add_background(color)

    def _add_background(self, color: int) -> None:
        if color not in self.background and color not in self.moving:
            self.background.add(color)
            self._cache.clear()

    # -- states ---------------------------------------------------------------

    def _segment_states(self, k: int) -> np.ndarray:
        if self._cache_bg != self.background:
            self._cache.clear()
            self._cache_bg = frozenset(self.background)
        if k in self._cache:
            return self._cache[k]
        frames = np.stack(self._segments[k]["frames"])
        t_len, h, w = frames.shape
        is_bg = np.isin(frames, list(self.background))
        under = np.full((t_len, h, w), EMPTY, dtype=np.int16)
        # Hindsight first: the next color shown in this cell, while it stays covered.
        nxt = np.full((h, w), EMPTY, dtype=np.int16)
        for t in range(t_len - 1, -1, -1):
            nxt = np.where(is_bg[t], frames[t], nxt)
            under[t] = nxt
        # Then what was last shown there.
        prev = np.full((h, w), EMPTY, dtype=np.int16)
        for t in range(t_len):
            prev = np.where(is_bg[t], frames[t], prev)
            under[t] = np.where(under[t] == EMPTY, prev, under[t])
        states = np.full((t_len, 2, h, w), EMPTY, dtype=np.int16)
        for t in range(t_len):
            states[t, BG] = under[t]
            states[t, SOLID] = np.where(is_bg[t], EMPTY, frames[t])
        self._cache[k] = states
        return states

    def _index(self) -> list[tuple[int, int]]:
        return [(k, t) for k, seg in enumerate(self._segments) for t in range(len(seg["frames"]))]

    def state(self, i: int = -1) -> np.ndarray:
        k, t = self._index()[i]
        return self._segment_states(k)[t].copy()

    def frame(self, i: int = -1) -> np.ndarray:
        k, t = self._index()[i]
        return self._segments[k]["frames"][t]

    def count(self) -> int:
        return sum(len(seg["frames"]) for seg in self._segments)

    def states(self) -> list[np.ndarray]:
        """Every state seen, in order (same numbering as `state(i)`)."""
        out = []
        for k in range(len(self._segments)):
            out.extend(self._segment_states(k))
        return out

    def action(self, i: int) -> str | None:
        """The action that led to frame i (None at the start of a run)."""
        k, t = self._index()[i]
        return self._segments[k]["actions"][t]

    def transitions(self) -> list[Transition]:
        out = []
        for k, seg in enumerate(self._segments):
            if len(seg["frames"]) < 2:
                continue
            states = self._segment_states(k)
            for t in range(1, len(seg["frames"])):
                out.append(Transition(states[t - 1], seg["actions"][t], states[t]))
        return out
