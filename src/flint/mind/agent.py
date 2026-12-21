"""Flint's agent loop: perceive, predict, act, compare, learn, plan.

Each action, Flint records what happened. If its rules didn't predict it,
that is a surprise, and it learns from it: new candidate rules, selected
against everything it has seen. When a level is won or lost, it learns what
winning or losing looks like. Once it knows the rules well enough to win in
its own model, it plans with them; while it can't, it explores, going for
situations it hasn't tried yet.
"""

from __future__ import annotations

import random
import time
from collections import Counter

import numpy as np

from flint.engine import RuleGame
from flint.mind.goals import _members, _stack, _truth, learn_any, learn_conditions
from flint.mind.library import detect_roles
from flint.mind.perception import BG, EMPTY, SOLID, Picture
from flint.mind.plan import plan as find_plan
from flint.mind.select import Learner, Work, _total_error
from flint.mind.trace import Trace
from flint.model import DIRECTIONS, MOVES, Condition, Rule
from flint.rules.printer import format_condition, format_rule

EXPLORE_STATES = 3000
MAX_FOCUS = 12
RECHECK = 3
PLAN_COOLDOWN = 15
# Searches cut off by their size limit double the wait, up to 2**MAX_BACKOFF times.
MAX_BACKOFF = 4
# Goals guessed from the screen: colours shown in at most this many cells.
RARE = 3
# Guessed goals tried for a plan at one decision.
GUESSES_TRIED = 3
# Plans for a guessed goal cut short by surprises before the guess is dropped.
GUESS_CUTS = 3
# Learning work Flint does in one second on the reference laptop, idle
# (rule sets run on one transition each; see select.Work).
WORK_PER_SECOND = 7000
# For timing Flint's work on the benchmark's clock: how many learning units
# and search states it gets through in a second of computing (measured on the
# practice games, 2026-12-09). The learning budget keeps its own rate above.
CLOCK_UNITS_PER_SECOND = 17_000
STATES_PER_SECOND = 6_000


def _relayer(state: np.ndarray, colors: frozenset[int]) -> np.ndarray:
    """The state with these colours moved from the solid layer to underneath."""
    if not colors:
        return state
    out = state.copy()
    mask = np.isin(out[SOLID], list(colors))
    out[BG][mask] = out[SOLID][mask]
    out[SOLID][mask] = EMPTY
    return out


def capped_wait(times: int) -> int:
    """Steps to wait before searching again for a goal whose last `times`
    searches were cut off by their size limit: doubling each time."""
    return 0 if times == 0 else PLAN_COOLDOWN * 2 ** min(times - 1, MAX_BACKOFF)


class FlintAgent:
    name = "flint"

    def __init__(self, library=None, seed: int = 0, plan_states: int = 20_000,
                 learn_budget: float = 30.0):
        self.library = library
        self.seed = seed
        self.plan_states = plan_states
        self.learn_budget = learn_budget
        self.start_game(0)

    # -- what Flint believes ---------------------------------------------------

    @property
    def rules(self) -> tuple[Rule, ...]:
        return self.learner.rules

    @property
    def level_starts(self) -> list[np.ndarray]:
        """What Flint saw at the start of each level, as states in its own colors.

        Worked out from the picture as it stands now, so what Flint learned
        later (which colors are background) is used."""
        return [self.picture.state(i) for i in self._level_start_idx]

    def believe(self, rules: tuple[Rule, ...]) -> None:
        """Set Flint's current rules (used to start from a given belief)."""
        self.learner.rules = tuple(rules)

    # -- the Agent protocol ----------------------------------------------------

    def start_game(self, n_levels: int) -> None:
        self.rng = random.Random(self.seed)
        self.picture = Picture()
        self.learner = Learner(self.picture)
        self.win: tuple[Condition, ...] | None = None
        self.lose: tuple[Condition, ...] = ()
        self.won_idx: list[int] = []
        self.lost_idx: list[int] = []
        self.won_states: list[np.ndarray] = []
        self.lost_states: list[np.ndarray] = []
        self.belief: np.ndarray | None = None
        self.roles: dict[int, str] = {}
        self.known: dict = {}
        self.ruled_out: set = set()
        self.plan_goal: tuple[Condition, ...] | None = None
        self.guess_cuts: Counter = Counter()
        self.colors: set[int] = set()
        self.trace = Trace()
        self.level = 0
        self._level_start_idx: list[int] = []
        self.plan: list[str] = []
        self.failed_plans: set = set()
        self.plan_cooldown = 0
        self.runs = 0  # tries started, across levels
        self.nothing_new: set = set()
        # Per goal and level: how many searches were cut off by their size
        # limit in a row, and the step of the last one.
        self.capped: dict = {}
        self.tried: Counter = Counter()
        self.situations: Counter = Counter()
        self.moved: Counter = Counter()
        self.last: str | None = None
        self.lost = False
        self.started = False
        self.steps_without_news = 0
        self.learn_seconds = 0.0
        self.learn_work = 0
        self.relearn_work = 0
        self.surprises = 0  # steps on which a prediction was wrong
        self._learning_stopped = False
        self.step = 0
        self._work_start = (Work.done, Work.states)
        self._work_end: tuple[int, int] | None = None

    @property
    def work_seconds(self) -> float:
        """How long Flint has worked this game, counted in work, not seconds:
        learning units and search states, at their usual rates. The same play
        gives the same count however busy the machine is."""
        done, states = self._work_start
        done_now, states_now = self._work_end or (Work.done, Work.states)
        return ((done_now - done) / CLOCK_UNITS_PER_SECOND
                + (states_now - states) / STATES_PER_SECOND)

    def act(self, frame: np.ndarray) -> str:
        if not self.started:
            self._see_first(frame)
        if self.lost:
            return self._do("reset")
        cells = frame.size
        if self.steps_without_news > 3 * cells:
            return self._do("reset")
        if self.plan:
            return self._do(self.plan.pop(0))
        return self._do(self._decide(frame))

    def observe(self, frame: np.ndarray, status: str, won_frame: np.ndarray | None) -> None:
        action, self.last = self.last, None
        self.step += 1
        if action == "reset" or status in ("try_over", "level_failed"):
            self._try_ended(status)
            if status == "level_failed":
                self.level += 1
                self.failed_plans.clear()
            self._new_run(frame)
            return
        if status in ("level_won", "game_won"):
            self.picture.update(won_frame, action)
            self.picture.settle_covers()
            self.plan_goal = None
            self.won_idx.append(self.picture.count() - 1)
            prior = self.belief
            self._after_step(won_frame, action)
            self._remember(prior, action, status)
            self.won_states.append(self.belief.copy())
            self._relearn_goals(win=True)
            self._try_ended(status)
            self.level += 1
            self.failed_plans.clear()
            if status == "level_won":
                self._new_run(frame)
            return
        self.picture.update(frame, action)
        if status == "lost":
            self.picture.settle_covers()
            self.lost_idx.append(self.picture.count() - 1)
            self.lost = True
        prior = self.belief
        self._after_step(frame, action)
        self._remember(prior, action, status)
        if status == "lost":
            self.lost_states.append(self.belief.copy())
        if self.plan_goal is not None and not self.plan:
            # A plan for a guessed goal ran to its end without a win.
            self.ruled_out.add(self.plan_goal)
            self.plan_goal = None
        self._check_goals(lost=status == "lost")

    def end_game(self) -> None:
        self._work_end = (Work.done, Work.states)
        self.trace.add("end", rules=[format_rule(r) for r in self.rules],
                       win=self._conditions(self.win), lose=self._conditions(self.lose))

    # -- seeing and learning ---------------------------------------------------

    def _see_first(self, frame: np.ndarray) -> None:
        self.started = True
        self._new_run(frame)

    def _new_run(self, frame: np.ndarray) -> None:
        self.runs += 1
        self.plan_cooldown = 0
        self.picture.update(frame)
        if len(self._level_start_idx) == self.level:
            self._level_start_idx.append(self.picture.count() - 1)
        self.colors |= set(np.unique(frame).tolist())
        self.plan = []
        self.lost = False
        self.steps_without_news = 0
        self.belief = self.picture.state()

    def _do(self, action: str) -> str:
        self.last = action
        return action

    def _after_step(self, frame: np.ndarray, action: str) -> None:
        self.colors |= set(np.unique(frame).tolist())
        before = self.picture.frame(-2)
        key = (before.tobytes(), action)
        news = self.tried[key] == 0
        self.tried[key] += 1
        self._note_movement(before, frame, action)
        situation = self._situation(before, action)
        if situation is not None:
            news |= self.situations[situation] == 0
            self.situations[situation] += 1
        background = frozenset(self.picture.background)
        transitions = self.picture.transitions()
        if background != self._known_background():
            # The layers changed: re-check everything against the new picture.
            recent = transitions
        else:
            # Hindsight can still change the last few (what lay under a mover
            # shows only once it moves on), so those are checked again.
            recent = transitions[-RECHECK:]
        last = len(recent) - 1
        wrong = [self.learner.surprised(t, visible_only=i == last) for i, t in enumerate(recent)]
        focus = [t for t, w in zip(recent, wrong) if w][-MAX_FOCUS:]
        if wrong and wrong[-1]:
            # Counted only for this step's own move; older moves re-checked
            # here were counted on their own step.
            self.surprises += 1
        surprised = bool(focus)
        if surprised:
            news = True
            self.plan = []
            if self.plan_goal is not None:
                # Cut short by a surprise: the guess isn't tested, but a guess
                # whose plans keep failing this way is dropped.
                self.guess_cuts[self.plan_goal] += 1
                if self.guess_cuts[self.plan_goal] >= GUESS_CUTS:
                    self.ruled_out.add(self.plan_goal)
            self.plan_goal = None
            self.plan_cooldown = 0
            self.trace.add("surprise", step=self.step, action=action)
            if self.library is not None:
                self.roles = detect_roles(transitions, self.picture, self.win)
                self.learner.hints = self.library.rules_for(self.roles)
            spent = self.learn_work >= self.learn_budget * WORK_PER_SECOND
            if spent and not self._learning_stopped:
                # Flint keeps playing with what it believes, and says so.
                self._learning_stopped = True
                self.trace.add("learning_stopped", step=self.step, seconds=round(self.learn_seconds, 1))
            if not spent:
                started, work = time.process_time(), Work.done
                before_rules = self.rules
                self.learner.learn(transitions, focus)
                self.learn_seconds += time.process_time() - started
                self.learn_work += Work.done - work
                if self.rules != before_rules:
                    self.trace.add("rules", step=self.step, rules=[format_rule(r) for r in self.rules])
        self.steps_without_news = 0 if news else self.steps_without_news + 1
        self._update_belief(action)

    def _remember(self, before: np.ndarray | None, action: str, status: str) -> None:
        """Keep what really happened, for the planner to trust over its rules."""
        if before is not None and before.shape == self.belief.shape:
            outcome = {"level_won": "won", "game_won": "won", "lost": "lost"}.get(status, "playing")
            key = bytes(before.shape) + before.tobytes()
            self.known[(key, action)] = (self.belief.copy(), outcome)

    def _update_belief(self, action: str) -> None:
        """What Flint now thinks the level looks like, hidden parts included.

        What shows is taken as seen. What lies under a solid is what its rules
        predicted, when they predicted something and got the solid itself
        right; otherwise what was seen there.
        """
        seen = self.picture.state()
        prev = self.belief
        if prev is not None and prev.shape == seen.shape:
            predicted = RuleGame(self.picture.spec(self.rules, (), ())).next_state(prev, action)
            # Trusted only where the rules got right what stands on top.
            covered = ((seen[SOLID] != EMPTY) & (predicted[BG] != EMPTY)
                       & (predicted[SOLID] == seen[SOLID]))
            seen[BG][covered] = predicted[BG][covered]
        self.belief = seen

    def _known_background(self) -> frozenset:
        known = getattr(self, "_bg_seen", frozenset({0}))
        self._bg_seen = frozenset(self.picture.background)
        return known

    def _note_movement(self, before: np.ndarray, after: np.ndarray, action: str) -> None:
        if action not in DIRECTIONS:
            return
        dr, dc = DIRECTIONS[action]
        h, w = before.shape
        for r, c in np.argwhere(before != after):
            rr, cc = r + dr, c + dc
            if 0 <= rr < h and 0 <= cc < w and after[rr, cc] == before[r, c] != 0:
                self.moved[int(before[r, c])] += 1

    def _me(self) -> int | None:
        if not self.moved:
            return None
        return self.moved.most_common(1)[0][0]

    def _situation(self, frame: np.ndarray, action: str):
        """What an action meets: the colors just ahead of whatever moves with the arrows."""
        me = self._me()
        if me is None:
            return None
        h, w = frame.shape
        spots = [tuple(p) for p in np.argwhere(frame == me).tolist()]
        if not spots:
            return None
        seen = []
        for r, c in spots:
            if action in DIRECTIONS:
                dr, dc = DIRECTIONS[action]
                ahead = []
                for i in (1, 2):
                    rr, cc = r + i * dr, c + i * dc
                    ahead.append(int(frame[rr, cc]) if 0 <= rr < h and 0 <= cc < w else -1)
                seen.append(tuple(ahead))
            else:
                around = []
                for dr, dc in DIRECTIONS.values():
                    rr, cc = r + dr, c + dc
                    around.append(int(frame[rr, cc]) if 0 <= rr < h and 0 <= cc < w else -1)
                seen.append(tuple(sorted(around)))
        return (action, tuple(sorted(seen)))

    def _relearn_goals(self, win: bool) -> None:
        states = self.picture.states()
        lost = set(self.lost_idx)
        won = set(self.won_idx)
        if win:
            positives = self.won_states
            negatives = [s for i, s in enumerate(states) if i not in won and i not in lost]
            new = learn_conditions(positives, negatives, self.colors, self.picture)
            if new != self.win:
                self.win = new
                self.trace.add("win", step=self.step, conditions=self._conditions(new))
        else:
            positives = self.lost_states
            negatives = [s for i, s in enumerate(states) if i not in lost]
            # Any one lose condition is enough to lose.
            new = learn_any(positives, negatives, self.colors, self.picture) or ()
            if new != self.lose:
                self.lose = new
                self.trace.add("lose", step=self.step, conditions=self._conditions(new))
        self.failed_plans.clear()
        self.plan_cooldown = 0

    def _check_goals(self, lost: bool) -> None:
        """Relearn a goal when what happened contradicts it."""
        state = self.belief
        game = RuleGame(self.picture.spec(self.rules, self.win or (), self.lose))
        holds_lose = any(game._holds(state, c) for c in self.lose)
        if lost != holds_lose:
            self._relearn_goals(win=False)
        if self.win and not lost and all(game._holds(state, c) for c in self.win):
            self._relearn_goals(win=True)

    def _try_ended(self, status: str) -> None:
        self._relearn()
        self.trace.add("try_end", step=self.step, level=self.level, status=status,
                       rules=[format_rule(r) for r in self.rules],
                       win=self._conditions(self.win))

    def _relearn(self) -> None:
        """At the end of a try, learn again in hindsight if the rules now get
        anything Flint saw wrong (what lay under a mover shows only later).
        The new rules are kept only if they explain the past better. This has
        its own budget, the same size as online learning's."""
        total = self.learn_budget * WORK_PER_SECOND
        if self.relearn_work >= total:
            return
        transitions = self.picture.transitions()
        if not transitions:
            return
        start = Work.done
        try:
            before = _total_error(self.rules, transitions, self.picture)
            if before == 0:
                return
            cap = int(min(total / 4, total - self.relearn_work))
            rules, kinds = self.learner.relearn(transitions, cap)
            old = self.picture.kinds
            self.picture.kinds = kinds
            after = _total_error(rules, transitions, self.picture)
            if after < before:
                self.believe(rules)
                self.trace.add("relearned", step=self.step, error_before=before, error_after=after,
                               rules=[format_rule(r) for r in rules])
            else:
                self.picture.kinds = old
        finally:
            self.relearn_work += Work.done - start

    @staticmethod
    def _conditions(conds) -> list[str] | None:
        return None if conds is None else [format_condition(c) for c in conds]

    # -- deciding ----------------------------------------------------------------

    def _decide(self, frame: np.ndarray) -> str:
        state = self.belief
        targets = [self.win] if self.win else self._goal_guesses()[:GUESSES_TRIED]
        if targets and self.plan_cooldown <= 0:
            for target in targets:
                # A guessed place to stand on is planned as lying underneath.
                under = frozenset(m for c in target if c.kind == "some_on"
                                  for m in _members(c.b, self.picture)
                                  if m not in self.picture.background)
                game = RuleGame(self.picture.spec(self.rules, target, self.lose, under))
                start = _relayer(state, under)
                key = (self.rules, target, self.lose, state.tobytes())
                if key in self.failed_plans:
                    continue
                times, at = self.capped.get((target, self.lose, self.level), (0, 0))
                if self.step - at < capped_wait(times):
                    continue  # still waiting after a search cut off by its size limit
                report: dict = {}
                path = find_plan(game, start, self.plan_states, self.known, report=report)
                if path:
                    self.capped.pop((target, self.lose, self.level), None)
                    self.trace.add("plan", step=self.step, length=len(path))
                    self.plan = path[1:]
                    self.plan_goal = None if target == self.win else target
                    return path[0]
                self.failed_plans.add(key)
                if not report.get("exhausted"):
                    # Cut off by its size limit: costly, and likely to be cut
                    # off again. Each time (until a plan is found), wait twice
                    # as long, in steps, before searching for this goal on
                    # this level again; a surprise doesn't cut the wait short.
                    times, _ = self.capped.get((target, self.lose, self.level), (0, 0))
                    self.capped[(target, self.lose, self.level)] = (times + 1, self.step)
            # No plan from here: explore a while before searching again.
            self.plan_cooldown = PLAN_COOLDOWN
        self.plan_cooldown -= 1
        return self._explore(frame, state)

    def _goal_guesses(self) -> list[tuple[Condition, ...]]:
        """Until it has seen a win: goals from the library, then goals guessed
        from the screen, leaving out those ruled out."""
        guesses = []
        if self.library is not None and self.roles:
            guesses += self.library.goal_guesses(self.roles, self.colors)
        guesses += [g for g in self._screen_guesses() if g not in guesses]
        if not guesses:
            return []
        # Every state that didn't win, lost ones included: a goal can't hold when losing.
        negatives = _stack(self.picture.states())
        out = []
        for guess in guesses:
            if guess in self.ruled_out:
                continue
            # Ruled out once it held on a state that didn't win.
            held = np.logical_and.reduce([_truth(c, negatives, self.picture) for c in guess])
            if held.any():
                self.ruled_out.add(guess)
                continue
            out.append(guess)
        return out

    def _goal_guess(self) -> tuple[Condition, ...] | None:
        guesses = self._goal_guesses()
        return guesses[0] if guesses else None

    def _screen_guesses(self) -> list[tuple[Condition, ...]]:
        """Goals guessed from what is rare on screen: for each colour shown in
        at most RARE cells (not the mover's, not the commonest background),
        rarest first, "the mover on it" (unless it was seen taken away), then
        "every mover on it" when several move together, then "it gone"."""
        me = self._me()
        if me is None or not self.picture.count():
            return []
        counts = Counter(self.picture.frame(-1).ravel().tolist())
        backgrounds = [c for c in counts if c in self.picture.background]
        common = max(backgrounds, key=lambda c: (counts[c], -c)) if backgrounds else None
        # Others that move about as much as the main mover: moved together.
        movers = [c for c, n in self.moved.most_common() if c != me and n * 2 >= self.moved[me]]
        rare = sorted((c for c, n in counts.items()
                       if n <= RARE and c not in (me, common) and c not in movers),
                      key=lambda c: (counts[c], c))
        out: list[tuple[Condition, ...]] = []
        def name(color: int) -> str:
            # A mover that changes colour is named by its kind.
            obj = Picture.obj(color)
            return next((k for k, members in self.picture.spec_kinds().items() if obj in members), obj)

        for color in rare:
            if color in self.picture.background or color not in self.picture.taken:
                on = Picture.obj(color)
                out.append((Condition("some_on", name(me), on),))
                if movers:
                    out.append(tuple(dict.fromkeys(Condition("some_on", name(m), on)
                                                   for m in [me] + movers)))
            out.append((Condition("no", Picture.obj(color)),))
        return out

    def _explore(self, frame: np.ndarray, state: np.ndarray) -> str:
        novel = [a for a in MOVES if self._is_novel(frame, a)]
        if novel:
            return self.rng.choice(novel)
        path = self._path_to_novelty(state)
        if path:
            self.plan = path[1:]
            return path[0]
        counts = [self.tried[(frame.tobytes(), a)] for a in MOVES]
        least = min(counts)
        return self.rng.choice([a for a, n in zip(MOVES, counts) if n == least])

    def _is_novel(self, frame: np.ndarray, action: str) -> bool:
        situation = self._situation(frame, action)
        if situation is None:
            return self.tried[(frame.tobytes(), action)] == 0
        return self.situations[situation] == 0

    def _path_to_novelty(self, state: np.ndarray) -> list[str] | None:
        """Find, in the learned model, a way to the nearest place where something untried can be done."""
        if self._me() is None:
            return None
        # Novelty only wears off as things are tried, so a search that found
        # nothing new is not repeated in this try until the rules or layers change.
        # That includes a search cut off by its size: it might have found
        # something further on, but repeating 3,000-state searches costs more
        # time than it wins back (measured: two levels lost on a practice game).
        key = (self.rules, self.lose, frozenset(self.picture.background), self.runs)
        if key in self.nothing_new:
            return None
        game = RuleGame(self.picture.spec(self.rules, (), self.lose))
        start = game.key(state)
        parents = {start: None}
        try:
            return self._search_novelty(game, state, start, parents, key)
        finally:
            Work.states += len(parents)

    def _search_novelty(self, game, state, start, parents, key) -> list[str] | None:
        from collections import deque

        queue = deque([state])
        while queue and len(parents) < EXPLORE_STATES:
            s = queue.popleft()
            k = game.key(s)
            for action in MOVES:
                nxt = game.next_state(s, action)
                nk = game.key(nxt)
                if nk in parents:
                    continue
                parents[nk] = (k, action)
                if self.lose and game.status(nxt) == "lost":
                    continue
                frame = game.render(nxt)
                if any(self._is_novel(frame, a) for a in MOVES):
                    out = []
                    while parents[nk] is not None:
                        nk, a = parents[nk]
                        out.append(a)
                    return out[::-1]
                queue.append(nxt)
        self.nothing_new.add(key)
        return None
