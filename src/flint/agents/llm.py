"""The language-model comparison agent.

Each turn it sends a language model the task and a prompt with: the level and
try, a one-line record of each finished try and level, its own notes from the
last turn, its last 20 actions with what followed them, and the grid before its
last action and now, as rows of hex digits (one digit per cell, a color number
from 0 to f). The model thinks, rewrites its notes and names one action. The
call itself goes through `flint.agents.connections` (Claude or Gemini).

It runs under a spending cap, estimated from token counts and the model's
published prices; at the cap it stops and the run is marked incomplete. The
model, the thinking setting and the cap are settings. The SDKs are optional
dependencies: `pip install 'flint-am[llm]'` (Claude) or `'flint-am[gemini]'`.
"""

from __future__ import annotations

import re
import threading
from collections import deque

import numpy as np

from flint.agents.connections import (  # noqa: F401  (re-exported for existing callers)
    CLAUDE_MISSING as NO_CREDENTIALS, MAX_RETRIES, PRICES, ApiFailure, connection_for,
    has_credentials,
)
from flint.model import ACTIONS

HISTORY = 20
NOTES_CAP = 1500

TASK = f"""You are playing a puzzle game on a grid, one action at a time.

Each cell of the grid is a color, written as one hex digit (0 to f). You are
not told what the colors mean, what the rules are, or how to win: find out by
playing. Some color is probably you. A level is won when some goal is reached;
then the next level starts. You may lose, and then only reset helps.

Actions: {", ".join(ACTIONS)}. "act" is a special action that does something
in some games. "reset" restarts the current level.

How you are scored: a try ends when you reset, or when you reach the level's
move limit. Each level allows up to 10 tries, and a game counts as learned only
if all its levels are won within 10 tries in total. Every reset uses a try, so
experiment with care. Fewer actions also score better.

Keep notes for yourself: what you have worked out about the game so far, what
you are testing, and your plan. You see your previous notes each turn and
rewrite them in full; at most {NOTES_CAP} characters are kept.

Answer in exactly this form:
NOTES: <your notes, which may run over several lines>
ACTION: <one action word>"""


class Spending:
    """One spending cap for a whole run: every game's agent draws on it,
    including games played at the same time on other threads."""

    def __init__(self, limit: float) -> None:
        self.limit = limit
        self.spent = 0.0
        self._lock = threading.Lock()

    def charge(self, usd: float) -> None:
        with self._lock:
            self.spent += usd

    @property
    def exhausted(self) -> bool:
        return self.spent >= self.limit


class LLMAgent:
    name = "llm"

    def __init__(self, model: str = "claude-sonnet-5-5", budget_usd: float = 25.0,
                 client=None, seed: int = 0, spending: Spending | None = None,
                 thinking: str = "on"):
        if model not in PRICES:
            raise ValueError(f"no known price for model '{model}', so spending can't be capped "
                             f"(known: {', '.join(PRICES)})")
        self.model = model
        self.spending = spending if spending is not None else Spending(budget_usd)
        self.connection = connection_for(model, client, thinking)
        self.model_version: str | None = None
        self.seed = seed
        self.stopped = self.spending.exhausted
        self.calls = 0
        self.cost_usd = 0.0  # this agent's own share of the shared spending
        self.error: str | None = None
        self._history: deque[str] = deque(maxlen=HISTORY)
        self._last: str | None = None
        self._level = 0
        self.notes = "(none yet)"
        self.level_log: list[str] = []
        self._prev: np.ndarray | None = None
        self._try = 1
        self._moves = 0
        self.refusals = 0  # replies with no text (refused or blocked)
        self.unreadable = 0  # replies with no readable action
        self.fallback_acts = 0  # turns played as "act" after a retry also failed

    @property
    def spent_usd(self) -> float:
        return self.spending.spent

    @property
    def budget_usd(self) -> float:
        return self.spending.limit

    # -- the agent interface ------------------------------------------------

    def start_game(self, n_levels: int) -> None:
        self._history.clear()
        self._last = None
        self._level = 0
        self._levels = n_levels
        self.notes = "(none yet)"
        self.level_log = []
        self._prev = None
        self._try = 1
        self._moves = 0

    def act(self, frame: np.ndarray) -> str:
        if self.stopped or self.spending.exhausted:
            self.stopped = True
            return "reset"
        prompt = self._prompt(frame)
        action = self._ask(prompt)
        if action is None and not self.stopped:
            action = self._ask(prompt + "\n\nYour last answer had no action. End it with a "
                                        f"line 'ACTION: <one of {', '.join(ACTIONS)}>'.")
        if self.stopped:
            return "reset"
        if action is None:
            self.fallback_acts += 1
        self._last = action or "act"
        self._prev = frame
        return self._last

    def observe(self, frame: np.ndarray, status: str, won_frame: np.ndarray | None) -> None:
        if self._last is not None:
            self._history.append(f"{self._last} -> {status}")
        n = self._level + 1
        ended = None
        if self._last == "reset":
            ended = f"reset after {self._moves} moves"
        else:
            self._moves += 1
            if status in ("try_over", "level_failed"):
                ended = f"over after {self._moves} moves"
        if status in ("level_won", "game_won"):
            self.level_log.append(f"level {n}: won on try {self._try}")
            self._level += 1
            self._new_try(first=True)
        elif ended:
            self.level_log.append(f"level {n}, try {self._try}: {ended}")
            self._new_try(first=False)
        if status == "level_failed":
            self.level_log.append(f"level {n}: not won in {self._try - 1} tries")
            self._level += 1
            self._new_try(first=True)
        self._last = None

    def _new_try(self, first: bool) -> None:
        self._try = 1 if first else self._try + 1
        self._moves = 0
        self._prev = None

    def end_game(self) -> None:
        pass

    # -- talking to the model ---------------------------------------------------

    def _prompt(self, frame: np.ndarray) -> str:
        recent = "\n".join(self._history) if self._history else "(none yet)"
        log = "\n".join(self.level_log) if self.level_log else "(nothing finished yet)"
        before = _grid(self._prev) if self._prev is not None else "none: a new try has just started"
        return (f"Level {self._level + 1} of {self._levels}, try {self._try}.\n\n"
                f"Levels and tries so far:\n{log}\n\n"
                f"Your notes:\n{self.notes}\n\n"
                f"Your last actions and what followed:\n{recent}\n\n"
                f"The grid before your last action:\n{before}\n\n"
                f"The grid now:\n{_grid(frame)}\n\nYour answer:")

    def _ask(self, prompt: str) -> str | None:
        try:
            reply = self.connection.ask(TASK, prompt)
        except ApiFailure as e:  # an API failure ends the run, which is then incomplete
            self.error = str(e)
            self.stopped = True
            return None
        self.calls += 1
        self.cost_usd += reply.cost_usd
        self.spending.charge(reply.cost_usd)
        if reply.model_version:
            self.model_version = reply.model_version
        if self.spending.exhausted:
            self.stopped = True
        if reply.refused:
            self.refusals += 1
            return None
        notes, action = parse_reply(reply.text)
        if action is None:
            self.unreadable += 1
        if notes:
            self.notes = notes[:NOTES_CAP]
        return action


def _grid(frame: np.ndarray) -> str:
    return "\n".join("".join(f"{int(v):x}" for v in row) for row in frame)


_LABEL = re.compile(r"^[\s*#_>`]*(notes|action)[\s*_`]*:[\s*_`]*(.*)$", re.IGNORECASE)


def _label(line: str) -> tuple[str | None, str]:
    """('notes' or 'action', the rest of the line), allowing markdown styling."""
    m = _LABEL.match(line)
    return (m.group(1).lower(), m.group(2)) if m else (None, line)


def parse_reply(text: str) -> tuple[str | None, str | None]:
    """The notes and the action in a reply.

    Notes follow a line starting `NOTES:`, up to the `ACTION:` line; the action
    is the single action word on the last `ACTION:` line (or the next line, if
    that one is empty). Labels may be styled (`**ACTION:**`, `## Notes:`). A
    reply that is just one action word also counts as an action. Missing parts
    are None.
    """
    lines = text.splitlines()
    labels = [_label(line) for line in lines]
    tagged = [i for i, (kind, _) in enumerate(labels) if kind == "action"]
    action = None
    if tagged:
        rest = labels[tagged[-1]][1].strip()
        if not rest:
            rest = next((line.strip() for line in lines[tagged[-1] + 1:] if line.strip()), "")
        action = parse_action(rest)
    elif text.strip():
        action = parse_action(text)
    notes = None
    starts = [i for i, (kind, _) in enumerate(labels) if kind == "notes"]
    if starts:
        end = next((i for i in tagged if i > starts[0]), len(lines))
        body = [labels[starts[0]][1]] + lines[starts[0] + 1:end]
        notes = "\n".join(body).strip() or None
    return notes, action


def parse_action(text: str) -> str | None:
    """The reply's action, if the reply is one action word (case and punctuation aside)."""
    words = re.findall(r"[a-z]+", text.lower())
    return words[0] if len(words) == 1 and words[0] in ACTIONS else None
