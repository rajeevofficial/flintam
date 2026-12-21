"""Choose the rules that explain experience.

A rule set is judged by running it, with the real engine, on every stored
transition and counting the cells it gets wrong. Flint starts from the rules
it already believes, drops any that make things worse, then greedily adds
the candidate that removes the most wrong cells, preferring fewer and simpler
rules on ties. Last, it drops any rule that turned out not to be needed.

A candidate can only help where its left side matches, so each candidate is
checked only on transitions where it matches somewhere, and only candidates
that match a transition still predicted wrong are considered at all.
"""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache

import numpy as np

from flint.engine import RuleGame
from flint.mind.kinds import names_known
from flint.mind.perception import EMPTY, Picture, Transition
from flint.model import Condition, Rule

SAMPLE = 24
FINALISTS = 6
PAIR_SAMPLE = 6
PAIR_FINALISTS = 3
PAIR_CANDIDATES = 16
_FITS = {"move": ("up", "down", "left", "right")}


def _terms(rule: Rule) -> int:
    return sum(len(cell) for cell in rule.lhs)


def _fits(rule: Rule, action: str) -> bool:
    if rule.trigger == "every":
        return True
    return action in _FITS.get(rule.trigger, (rule.trigger,))


def order(rules) -> tuple[Rule, ...]:
    """Action rules first (longest pattern, then most terms); every-turn rules after, as given."""
    on = sorted((r for r in rules if r.trigger != "every"), key=lambda r: (-len(r.lhs), -_terms(r)))
    return tuple(on) + tuple(r for r in rules if r.trigger == "every")


class Work:
    """How much Flint has worked: `done` counts one unit per rule set run on
    one transition, and `states` counts the states its searches looked at.

    Flint's learning budget is counted in these units, not in seconds, so the
    same experience gives the same learning on a fast, slow or busy machine;
    the benchmark times Flint by them too."""

    done = 0
    states = 0


class _Judge:
    """Runs rule sets on transitions, with the picture's current layers."""

    def __init__(self, picture: Picture, transitions: list[Transition]):
        self.picture = picture
        seen, unique = set(), []
        for t in transitions:
            k = (t.before.tobytes(), t.before.shape, t.action, t.after.tobytes())
            if k not in seen:
                seen.add(k)
                unique.append(t)
        self.ts = unique
        self._game = lru_cache(maxsize=512)(self._make)
        self._match_cache: dict[tuple[Rule, int], bool] = {}
        self._errors: dict[tuple[tuple[Rule, ...], int], int] = {}
        self._predicted: dict[tuple[tuple[Rule, ...], int], np.ndarray] = {}

    def _make(self, rules: tuple[Rule, ...]) -> RuleGame:
        return RuleGame(self.picture.spec(rules, (), ()))

    def predict(self, rules: tuple[Rule, ...], i: int) -> np.ndarray:
        key = (rules, i)
        found = self._predicted.get(key)
        if found is None:
            t = self.ts[i]
            Work.done += 1
            found = self._predicted[key] = self._game(rules).next_state(t.before, t.action)
        return found

    def error(self, rules: tuple[Rule, ...], i: int) -> int:
        key = (rules, i)
        found = self._errors.get(key)
        if found is None:
            found = self._errors[key] = int((self.predict(rules, i) != self.ts[i].after).sum())
        return found

    def errors(self, rules: tuple[Rule, ...], idx) -> np.ndarray:
        return np.array([self.error(rules, i) for i in idx], dtype=np.int64)

    def can_fire(self, rule: Rule, i: int) -> bool:
        key = (rule, i)
        hit = self._match_cache.get(key)
        if hit is None:
            t = self.ts[i]
            hit = False
            if _fits(rule, t.action):
                Work.done += 1
                game = self._game((rule,))
                compiled = game._rules[0]
                dirs = game._directions(compiled, t.action)
                states = (t.before,) if rule.trigger != "every" else (t.before, t.after)
                hit = any(game._first_match(s, compiled, d) for s in states for d in dirs)
            self._match_cache[key] = hit
        return hit

    def fires_on(self, rule: Rule, state: np.ndarray, action: str) -> bool:
        if not _fits(rule, action):
            return False
        Work.done += 1
        game = self._game((rule,))
        compiled = game._rules[0]
        return any(game._first_match(state, compiled, d) for d in game._directions(compiled, action))

    def touches(self, rule: Rule, idx=None, exact: bool = False,
                current: tuple[Rule, ...] | None = None) -> np.ndarray:
        """Indices (among idx, default all) of transitions where the rule could fire.

        An every-turn rule may also fire on a grid other rules changed during
        the turn, which neither the before nor the after state shows. With
        `exact`, every-turn rules are taken to touch every transition.
        """
        idx = range(len(self.ts)) if idx is None else idx
        if exact and rule.trigger == "every":
            return np.array(list(idx), dtype=np.int64)
        if current is not None and rule.trigger == "every":
            # It may fire on the grid as the current rules leave it mid-turn.
            return np.array([i for i in idx if self.can_fire(rule, i) or
                             self.fires_on(rule, self.predict(current, i), self.ts[i].action)],
                            dtype=np.int64)
        return np.array([i for i in idx if self.can_fire(rule, i)], dtype=np.int64)


def _total_error(rules: tuple[Rule, ...], transitions: list[Transition], picture: Picture) -> int:
    game = RuleGame(picture.spec(tuple(rules), (), ()))
    Work.done += len(transitions)
    return sum(int((game.next_state(t.before, t.action) != t.after).sum()) for t in transitions)


def predicts(rules: tuple[Rule, ...], t: Transition, picture: Picture) -> bool:
    Work.done += 1
    game = RuleGame(picture.spec(tuple(rules), (), ()))
    return bool((game.next_state(t.before, t.action) == t.after).all())


def select_rules(candidates: list[Rule], transitions: list[Transition], picture: Picture,
                 keep: tuple[Rule, ...] = (), sampled: bool = False) -> tuple[Rule, ...]:
    """Choose rules from the candidates. With `sampled`, the transitions are
    only a sample of what was seen, so a kept rule the sample can't test is
    not dropped for being useless."""
    judge = _Judge(picture, transitions)
    n = len(judge.ts)
    if n == 0:
        return order(keep)
    everything = np.arange(n)
    current = order(dict.fromkeys(keep))
    err = judge.errors(current, everything)

    # Drop kept rules that make things worse (or don't help).
    current, err = _prune(judge, current, err, sampled)
    # A kept rule that fires where it shouldn't may need a whole-grid condition.
    current, err = _refine(judge, current, err)

    pool = [c for c in dict.fromkeys(candidates) if c not in current]
    while err.any():
        wrong = np.flatnonzero(err)
        sample = wrong[np.linspace(0, len(wrong) - 1, min(len(wrong), SAMPLE)).astype(int)]
        # Stage 1: how much does each candidate fix on a sample of wrong transitions?
        scored = []
        for cand in pool:
            hit = judge.touches(cand, sample)
            if hit.size == 0 and cand.trigger == "every":
                hit = judge.touches(cand, sample, current=current)
            if hit.size == 0:
                continue
            best_gain = 0
            for trial in _insertions(current, cand):
                gain = int(err[hit].sum() - judge.errors(trial, hit).sum())
                best_gain = max(best_gain, gain)
            if best_gain > 0:
                scored.append(((best_gain, -_terms(cand), -len(cand.lhs)), cand))
        scored.sort(key=lambda x: x[0], reverse=True)
        pair = _best_pair(judge, current, err, sample,
                          _pair_candidates(scored))
        # Stage 2: the most promising few, judged on everything they touch.
        # If none of them helps overall, try the next few.
        best = None
        for start in range(0, len(scored), FINALISTS):
            for _, first in scored[start:start + FINALISTS]:
                touched = judge.touches(first, exact=True)
                for cand in [first] + _conditioned(judge, current, err, first, touched):
                    for trial in _insertions(current, cand):
                        new = judge.errors(trial, touched)
                        gain = int(err[touched].sum() - new.sum())
                        if gain <= 0:
                            continue
                        key = (gain, -_terms(cand), -len(cand.lhs))
                        if best is None or key > best[0]:
                            best = (key, trial, touched, new, cand)
            if best is not None:
                break
        if pair is not None and (best is None or pair[0] > best[0][0]):
            gain, trial, touched, new, cands = pair
            best = ((gain,), trial, touched, new, None)
            for c in cands:
                if c in pool:
                    pool.remove(c)
        if best is None:
            break
        _, current, touched, new, cand = best
        err = err.copy()
        err[touched] = new
        if cand is not None and cand in pool:
            pool.remove(cand)
        elif cand is not None:
            pool[:] = [c for c in pool if c != replace(cand, when=())]

    current, err = _prune(judge, current, err, sampled)
    return current


def _conditioned(judge: _Judge, current: tuple[Rule, ...], err: np.ndarray, cand: Rule,
                 touched: np.ndarray) -> list[Rule]:
    """The candidate with a whole-grid condition, when it helps on some
    transitions and hurts on others and one color's presence tells them apart:
    `when some X` (X is in every helped grid and in no hurt one) or `when no X`."""
    if cand.when or touched.size == 0:
        return []
    best = None
    for trial in _insertions(current, cand):
        new = judge.errors(trial, touched)
        if best is None or new.sum() < best.sum():
            best = new
    good = touched[best < err[touched]]
    bad = touched[best > err[touched]]
    if good.size == 0 or bad.size == 0:
        return []

    def present(i: int) -> set[int]:
        return set(np.unique(judge.ts[i].before).tolist()) - {EMPTY}

    in_good = set.intersection(*(present(i) for i in good))
    in_bad = set.intersection(*(present(i) for i in bad))
    any_good = set.union(*(present(i) for i in good))
    any_bad = set.union(*(present(i) for i in bad))
    out = [replace(cand, when=(Condition("some", Picture.obj(x)),)) for x in sorted(in_good - any_bad)]
    out += [replace(cand, when=(Condition("no", Picture.obj(x)),)) for x in sorted(in_bad - any_good)]
    return out[:4]


def _refine(judge: _Judge, current: tuple[Rule, ...], err: np.ndarray):
    """Swap a kept rule for its conditioned version where that lowers the error."""
    for rule in list(current):
        if rule.when or not err.any():
            continue
        without = tuple(r for r in current if r != rule)
        touched = judge.touches(rule, exact=True)
        if touched.size == 0:
            continue
        base = judge.errors(without, touched)
        for variant in _conditioned(judge, without, base_err(err, touched, base), rule, touched):
            trial = tuple(variant if r == rule else r for r in current)
            new = judge.errors(trial, touched)
            if new.sum() < err[touched].sum():
                current = trial
                err = err.copy()
                err[touched] = new
                break
    return current, err


def base_err(err: np.ndarray, touched: np.ndarray, base: np.ndarray) -> np.ndarray:
    """The error array with the touched transitions as they'd be without the rule."""
    out = err.copy()
    out[touched] = base
    return out


def _moves_something(rule: Rule) -> bool:
    """An action rule where what stood in the first cell ends up further along.

    These are the rules most likely to be one step of a turn with two effects
    (a move, then a fall), so they are the ones tried in pairs.
    """
    if rule.trigger == "every" or len(rule.lhs) < 2:
        return False
    first = {t.name for t in rule.lhs[0] if not t.negated}
    return bool(first) and any(first & set(cell) for cell in rule.rhs[1:])


def _conserves(rule: Rule) -> bool:
    """Every object the rule matches is still there after, somewhere in the line."""
    before = sorted(t.name for cell in rule.lhs for t in cell if not t.negated and t.name.startswith("c"))
    after = sorted(name for cell in rule.rhs for name in cell)
    return bool(before) and before == after


def _pair_candidates(scored) -> list[Rule]:
    """Action rules worth trying in pairs: those that conserve objects first."""
    moving = [c for _, c in scored if _moves_something(c)]
    keep = [c for c in moving if _conserves(c)] + [c for c in moving if not _conserves(c)]
    return keep[:PAIR_CANDIDATES]


def _best_pair(judge: _Judge, current, err, sample, finalists):
    """A rule plus the every-turn rule that explains what it leaves wrong.

    Some turns have two effects, such as a shove and then a fall. Neither rule
    alone may look best, so each finalist action rule is tried together with
    every-turn rules proposed from the gap between its prediction and what
    happened. Returns (gain, rules, touched, errors, (rule, rule)) or None.
    """
    from flint.mind.proposals import propose

    scored = []
    for cand in finalists:
        if cand.trigger == "every":
            continue
        first = _insertions(current, cand)[0]
        game = judge._game(first)
        props: list[Rule] = []
        hit = judge.touches(cand, sample)[:PAIR_SAMPLE]
        for i in hit:
            t = judge.ts[int(i)]
            predicted = game.next_state(t.before, t.action)
            if not (predicted == t.after).all():
                gap = Transition(predicted, t.action, t.after)
                props += [r for r in propose(gap, judge.picture) if r.trigger == "every"]
        for extra in dict.fromkeys(props):
            if extra in current:
                continue
            for trial in _insertions(first, extra):
                gain = int(err[hit].sum() - judge.errors(trial, hit).sum())
                if gain > 0:
                    scored.append((gain, -_terms(cand) - _terms(extra), trial, (cand, extra)))
    if not scored:
        return None
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    best = None
    for _, _, trial, (cand, extra) in scored[:PAIR_FINALISTS]:
        touched = np.union1d(judge.touches(cand), judge.touches(extra, exact=True))
        new = judge.errors(trial, touched)
        gain = int(err[touched].sum() - new.sum())
        if gain > 0 and (best is None or gain > best[0]):
            best = (gain, trial, touched, new, (cand, extra))
    return best


def _insertions(current: tuple[Rule, ...], cand: Rule) -> list[tuple[Rule, ...]]:
    if cand.trigger != "every":
        return [order(current + (cand,))]
    on = tuple(r for r in current if r.trigger != "every")
    every = tuple(r for r in current if r.trigger == "every")
    options = [on + every + (cand,)]
    if every:
        options.append(on + (cand,) + every)
    return options


def _prune(judge: _Judge, current: tuple[Rule, ...], err: np.ndarray, sampled: bool = False):
    """Remove rules whose removal doesn't add wrong cells, simplest-first never lost.

    Rules can prop each other up: each one alone repairs what the others
    break, so none can go on its own. So after single rules, each group of
    rules with the same trigger and direction is tried as a whole too."""
    def attempt(group):
        nonlocal current, err
        trial = tuple(r for r in current if r not in group)
        touched = np.unique(np.concatenate([judge.touches(r, exact=True) for r in group]))
        if sampled and not touched.size:
            return False  # untested by the sample, not shown useless
        new = judge.errors(trial, touched) if touched.size else np.zeros(0, dtype=np.int64)
        if new.sum() <= err[touched].sum():
            current = trial
            err = err.copy()
            err[touched] = new
            return True
        return False

    changed = True
    while changed and current:
        changed = False
        for rule in sorted(current, key=lambda r: (-_terms(r), -len(r.lhs))):
            if attempt((rule,)):
                changed = True
                break
        if changed:
            continue
        groups: dict[tuple, list[Rule]] = {}
        for rule in current:
            groups.setdefault((rule.trigger, rule.direction, rule.also), []).append(rule)
        for group in groups.values():
            if len(group) >= 2 and attempt(tuple(group)):
                changed = True
                break
    return current, err


class Learner:
    """Keeps rules up to date as transitions arrive, learning only from surprises.

    On a surprise, candidates come from the surprising transition itself and
    from what the current rules got wrong about it (the change left over after
    running them), so a second effect in the same turn, such as something
    falling after a move, can be found too. Candidates that didn't make it
    stay in a pool and are offered again on later surprises.
    """

    POOL = 600
    ROUNDS = 3
    SAMPLE_REST = 256

    def __init__(self, picture: Picture, rules: tuple[Rule, ...] = ()):
        self.picture = picture
        self.rules: tuple[Rule, ...] = order(rules)
        self.pool: list[Rule] = []
        self.hints: list[Rule] = []
        # A far effect counts only once two separate moves proposed it, and
        # one that was kept and later dropped is not taken up again.
        self.sightings: dict[Rule, set] = {}
        self.dropped: set[Rule] = set()

    def surprised(self, t: Transition, visible_only: bool = False) -> bool:
        """Did the rules get this transition wrong?

        With `visible_only`, only what shows counts: right after a move, what
        lies under the mover is not known yet, so it can't be a surprise.
        """
        if not visible_only:
            return not predicts(self.rules, t, self.picture)
        game = RuleGame(self.picture.spec(self.rules, (), ()))
        return not (game.render(game.next_state(t.before, t.action)) == game.render(t.after)).all()

    def learn(self, transitions: list[Transition], focus: list[Transition]) -> tuple[Rule, ...]:
        from flint.mind.proposals import propose

        from flint.mind.kinds import over_kinds

        # A move is known by its place in what was seen, so a move re-checked
        # and proposed again is one sighting, and the same-looking move made
        # again later is another.
        place = {id(t): i for i, t in enumerate(transitions)}
        fresh: list[Rule] = []
        for t in focus:
            found = propose(t, self.picture)
            found += [g for c in found for g in over_kinds(c, self.picture.kinds)]
            self._sighted(found, place.get(id(t), id(t)))
            fresh += found
        judged, sampled = self._sample(transitions, focus)
        rules = self.rules
        for _ in range(self.ROUNDS):
            game = RuleGame(self.picture.spec(rules, (), ()))
            for t in focus:
                predicted = game.next_state(t.before, t.action)
                if not (predicted == t.after).all():
                    found = propose(Transition(predicted, t.action, t.after), self.picture)
                    self._sighted(found, place.get(id(t), id(t)))
                    fresh += found
            candidates = [c for c in dict.fromkeys(self.hints + fresh + self.pool)
                          if names_known(c, self.picture.kinds)
                          and (not c.then or (len(self.sightings.get(c, ())) >= 2
                                              and c not in self.dropped))]
            new = select_rules(candidates, judged, self.picture, keep=rules, sampled=sampled)
            if new == rules:
                break
            rules = new
        rules = self._generalise(rules, judged)
        self.dropped |= {r for r in self.rules if r.then and r not in rules}
        self.pool = [c for c in dict.fromkeys(fresh + self.pool) if c not in rules][: self.POOL]
        self.rules = rules
        return rules

    def _sighted(self, rules: list[Rule], move: int) -> None:
        """Note that the move at this place in the history proposed these
        far-effect rules. Sightings are counted per move, not per call."""
        for c in rules:
            if c.then:
                self.sightings.setdefault(c, set()).add(move)

    def _sample(self, transitions: list[Transition], focus: list[Transition]
                ) -> tuple[list[Transition], bool]:
        """What a learn call judges on: the surprising transitions, plus at most
        SAMPLE_REST of the others, evenly spread over the history, so the
        call's cost stops growing with what was seen."""
        rest = [t for t in transitions if not any(t is f for f in focus)]
        if len(rest) <= self.SAMPLE_REST:
            return transitions, False
        picks = np.linspace(0, len(rest) - 1, self.SAMPLE_REST).astype(int)
        return [rest[i] for i in picks] + list(focus), True

    def relearn(self, transitions: list[Transition], work_cap: int
                ) -> tuple[tuple[Rule, ...], dict[str, tuple[str, ...]]]:
        """Learn again from the start, over what was seen, as it looks now.

        What lay under a mover shows only once it moves on, so rules learned
        at the time were partly learned from guesses. A fresh learner goes
        through the stored transitions in order, learning on each surprise,
        until `work_cap` units of work are spent. Since learning one surprise
        at a time can get stuck on early guesses, it also chooses again from
        scratch among every rule proposed, and keeps whichever set explains
        what was seen better. That choice runs even when the step-by-step pass
        has spent `work_cap`, so the cap can be passed by one choice; the
        caller counts that work against its own budget. Returns its rules and
        the kinds they use; the picture's own kinds are left as they were."""
        kinds = dict(self.picture.kinds)
        start = Work.done
        fresh = Learner(self.picture)
        fresh.hints = self.hints
        fresh.dropped = set(self.dropped)
        seen: list[Transition] = []
        try:
            for t in transitions:
                seen.append(t)
                if fresh.surprised(t):
                    fresh.learn(seen, [t])
                    if Work.done - start >= work_cap:
                        break
            stepwise, stepwise_kinds = fresh.rules, dict(self.picture.kinds)
            stepwise_error = _total_error(stepwise, transitions, self.picture)
            # Learning one surprise at a time can get stuck on early guesses,
            # so also choose again from scratch among every rule proposed.
            self.picture.kinds = dict(kinds)
            candidates = [c for c in dict.fromkeys(
                fresh.rules + self.rules + tuple(fresh.pool) + tuple(self.pool))
                if names_known(c, self.picture.kinds)]
            judged, sampled = self._sample(transitions, [])
            scratch = select_rules(candidates, judged, self.picture, sampled=sampled)
            if _total_error(scratch, transitions, self.picture) < stepwise_error:
                return scratch, dict(self.picture.kinds)
            return stepwise, stepwise_kinds
        finally:
            self.picture.kinds = kinds

    def _generalise(self, rules: tuple[Rule, ...], transitions: list[Transition]) -> tuple[Rule, ...]:
        """Group colours that behave alike into kinds, one grouping at a time,
        each kept only if the rules still predict as well."""
        from flint.mind.kinds import generalise

        pic = self.picture
        old_kinds = pic.kinds
        best = [_total_error(rules, transitions, pic)]

        def accept(new, kinds) -> bool:
            pic.kinds = kinds
            err = _total_error(order(new), transitions, pic)
            pic.kinds = old_kinds
            if err <= best[0]:
                best[0] = err
                return True
            return False

        new, kinds = generalise(rules, old_kinds, pic.layer, accept, used=pic.kind_names)
        if new == rules:
            return rules
        pic.kinds = kinds
        return order(new)
