"""The concept library: what Flint carries from one game to the next.

Colors mean nothing across games (the benchmark shuffles them), so Flint
keeps its rules in terms of roles, found from behavior:

- me: moves with the arrow buttons
- blocks: stops me
- pushable: moves on when I step into it
- collectable: disappears when I step into it
- opens: sometimes stops me, sometimes gives way
- falls: moves by itself
- goal: part of what winning looked like, with no other role

In a new game, once Flint has seen which color plays which role, the
library's rules come back with those colors filled in, as cheap first
candidates. They still have to predict what Flint sees: the library makes
good guesses cheap, it never makes them true. Its win conditions come back
as goal guesses, tried until Flint has seen a real win.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from flint.mind.perception import SOLID, EMPTY, Picture, Transition
from flint.model import DIRECTIONS, Condition, Effect, Rule, Term

ROLES = ("me", "blocks", "pushable", "collectable", "opens", "falls", "goal")
ANY = "?"  # a color with no role, in a stored win condition
MAX_INSTANCES = 24


def _color(name: str) -> int | None:
    return int(name[1:]) if name.startswith("c") and name[1:].isdigit() else None


def detect_roles(transitions: list[Transition], picture: Picture,
                 win: tuple[Condition, ...] | None = None) -> dict[int, str]:
    moved: Counter = Counter()
    for t in transitions:
        if t.action not in DIRECTIONS:
            continue
        dr, dc = DIRECTIONS[t.action]
        b, a = t.before[SOLID], t.after[SOLID]
        h, w = b.shape
        for r, c in np.argwhere(b != a):
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and b[r, c] != EMPTY and a[rr, cc] == b[r, c]:
                moved[int(b[r, c])] += 1
    if not moved:
        return {}
    me = moved.most_common(1)[0][0]
    votes: dict[int, Counter] = defaultdict(Counter)
    for t in transitions:
        b, a = t.before[SOLID], t.after[SOLID]
        h, w = b.shape
        if t.action in DIRECTIONS:
            dr, dc = DIRECTIONS[t.action]
            for r, c in np.argwhere(b == me):
                rr, cc = r + dr, c + dc
                if not (0 <= rr < h and 0 <= cc < w):
                    continue
                target = int(b[rr, cc])
                if target in (EMPTY, me):
                    continue
                far_r, far_c = rr + dr, cc + dc
                if a[r, c] == me and a[rr, cc] == target:
                    votes[target]["blocks"] += 1
                elif 0 <= far_r < h and 0 <= far_c < w and a[far_r, far_c] == target and b[far_r, far_c] != target:
                    votes[target]["pushable"] += 1
                elif target not in a[max(0, rr - 1):rr + 2, max(0, cc - 1):cc + 2]:
                    votes[target]["collectable"] += 1
        # things that move without me walking into them
        for d, (dr, dc) in DIRECTIONS.items():
            for r, c in np.argwhere((b != a) & (b != EMPTY) & (b != me)):
                rr, cc = r + dr, c + dc
                back_r, back_c = r - dr, c - dc
                pushed = 0 <= back_r < h and 0 <= back_c < w and b[back_r, back_c] == me
                if (0 <= rr < h and 0 <= cc < w and a[rr, cc] == b[r, c]
                        and b[rr, cc] == EMPTY and not pushed and a[r, c] != b[r, c]):
                    votes[int(b[r, c])]["falls"] += 1
    roles = {me: "me"}
    for color, v in votes.items():
        if color == me:
            continue
        if v["blocks"] and v["collectable"] and not v["pushable"] and not v["falls"]:
            roles[color] = "opens"
        elif v["pushable"]:
            roles[color] = "pushable"
        else:
            roles[color] = v.most_common(1)[0][0]
    for cond in win or ():
        for name in (cond.a, cond.b):
            color = _color(name) if name else None
            if color is not None and color not in roles and color != 0:
                roles[color] = "goal"
    return roles


def _rename_rule(rule: Rule, names: dict[str, str]) -> Rule | None:
    def one(name: str) -> str | None:
        if name in ("background", "solid", "c0"):
            return name
        return names.get(name)

    lhs, rhs = [], []
    for cell in rule.lhs:
        terms = []
        for t in cell:
            n = one(t.name)
            if n is None:
                return None
            terms.append(Term(n, t.negated))
        lhs.append(tuple(terms))
    for cell in rule.rhs:
        out = []
        for name in cell:
            n = one(name)
            if n is None:
                return None
            out.append(n)
        rhs.append(tuple(out))
    when, then = [], []
    for c in rule.when:
        a, b = one(c.a), c.b if c.b is None else one(c.b)
        if a is None or (c.b is not None and b is None):
            return None
        when.append(Condition(c.kind, a, b))
    for e in rule.then:
        a, b = one(e.a), e.b if e.b is None else one(e.b)
        if a is None or (e.b is not None and b is None):
            return None
        then.append(Effect(e.kind, a, b))
    return Rule(rule.trigger, rule.direction, tuple(lhs), tuple(rhs),
                repeat=rule.repeat, also=rule.also, when=tuple(when), then=tuple(then))


def _rule_to_json(rule: Rule) -> dict:
    out = {"trigger": rule.trigger, "direction": rule.direction,
           "lhs": [[[t.name, t.negated] for t in cell] for cell in rule.lhs],
           "rhs": [list(cell) for cell in rule.rhs]}
    # The marks are written only when set, so plain rules keep their old form.
    if rule.repeat:
        out["repeat"] = True
    if rule.also:
        out["also"] = True
    if rule.when:
        out["when"] = [[c.kind, c.a, c.b] for c in rule.when]
    if rule.then:
        out["then"] = [[e.kind, e.a, e.b] for e in rule.then]
    return out


def _rule_from_json(d: dict) -> Rule:
    return Rule(d["trigger"], d["direction"],
                tuple(tuple(Term(n, bool(neg)) for n, neg in cell) for cell in d["lhs"]),
                tuple(tuple(cell) for cell in d["rhs"]),
                repeat=bool(d.get("repeat")), also=bool(d.get("also")),
                when=tuple(Condition(k, a, b) for k, a, b in d.get("when", ())),
                then=tuple(Effect(k, a, b) for k, a, b in d.get("then", ())))


def _key(rule: Rule) -> str:
    return json.dumps(_rule_to_json(rule), sort_keys=True)


class Library:
    def __init__(self) -> None:
        self.rules: Counter = Counter()  # rule json (in roles) -> games it was used in
        self.wins: Counter = Counter()   # win conditions (in roles) json -> games
        self.frozen = False

    # -- learning --------------------------------------------------------------

    def add_game(self, agent, roles: dict[int, str]) -> None:
        if self.frozen:
            raise RuntimeError("the library is frozen")
        names = {Picture.obj(c): role for c, role in roles.items()}
        for rule in agent.rules:
            renamed = _rename_rule(rule, names)
            if renamed is not None:
                self.rules[_key(renamed)] += 1
        if agent.win:
            conds = []
            for cond in agent.win:
                a = names.get(cond.a, ANY)
                b = None if cond.b is None else names.get(cond.b, ANY)
                conds.append([cond.kind, a, b])
            self.wins[json.dumps(conds)] += 1

    def freeze(self) -> "Library":
        self.frozen = True
        return self

    # -- using -------------------------------------------------------------------

    def rules_for(self, roles: dict[int, str]) -> list[Rule]:
        by_role: dict[str, list[str]] = defaultdict(list)
        for color, role in sorted(roles.items()):
            by_role[role].append(Picture.obj(color))
        out: list[Rule] = []
        for key, _ in self.rules.most_common():
            rule = _rule_from_json(json.loads(key))
            used = sorted({t.name for cell in rule.lhs for t in cell if t.name in ROLES}
                          | {n for cell in rule.rhs for n in cell if n in ROLES})
            if any(role not in by_role for role in used):
                continue
            for combo in itertools.islice(itertools.product(*(by_role[r] for r in used)), MAX_INSTANCES):
                renamed = _rename_rule(rule, dict(zip(used, combo)))
                if renamed is not None and renamed not in out:
                    out.append(renamed)
        return out

    def goal_guesses(self, roles: dict[int, str], colors: set[int]) -> list[tuple[Condition, ...]]:
        by_role: dict[str, list[str]] = defaultdict(list)
        for color, role in sorted(roles.items()):
            by_role[role].append(Picture.obj(color))
        free = [Picture.obj(c) for c in sorted(colors) if c not in roles and c != 0]
        out: list[tuple[Condition, ...]] = []
        for key, _ in self.wins.most_common():
            conds = json.loads(key)
            slots = []
            for kind, a, b in conds:
                for name in (a, b):
                    if name is None:
                        continue
                    if name == ANY:
                        slots.append(free)
                    elif name in by_role:
                        slots.append(by_role[name])
                    else:
                        slots.append([])
            for combo in itertools.islice(itertools.product(*slots), MAX_INSTANCES):
                it = iter(combo)
                guess = []
                for kind, a, b in conds:
                    ga = next(it)
                    gb = next(it) if b is not None else None
                    guess.append(Condition(kind, ga, gb))
                guess_t = tuple(guess)
                if all(g.a != g.b for g in guess_t) and guess_t not in out:
                    out.append(guess_t)
        return out

    # -- saving ------------------------------------------------------------------

    def to_dict(self) -> dict:
        return {"rules": dict(self.rules), "wins": dict(self.wins), "frozen": self.frozen}

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1, sort_keys=True))

    @classmethod
    def load(cls, path) -> "Library":
        d = json.loads(Path(path).read_text())
        lib = cls()
        lib.rules = Counter(d["rules"])
        lib.wins = Counter(d["wins"])
        lib.frozen = d["frozen"]
        return lib


def train_library(seed: int, games: tuple[str, ...]) -> Library:
    """Play each training game once, generously, and keep what was learned."""
    from flint.bench.runner import run_game
    from flint.mind.agent import FlintAgent

    lib = Library()
    for game in games:
        agent = FlintAgent(lib, seed)
        run_game(agent, game, seed, try_budget=20, cap_factor=20)
        roles = detect_roles(agent.picture.transitions(), agent.picture, agent.win)
        lib.add_game(agent, roles)
    return lib.freeze()
