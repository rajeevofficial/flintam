"""Flint's run: `flint learn` on a service through the counting proxy, with
its invented tests and the service's `expect` lines. Its findings are its
surprises: crashes, exceptions it flagged, and broken expects."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Callable

from flint.adapters.http import AdapterError
from flint.records.engine import step
from flint.records.mind import LearnResult, learn
from flint.tool.replay import same_outcome
from flint.tool.rulesfile import write_rules

from flint.bench.software.findings import Finding
from flint.bench.software.proxy import CountingProxy
from flint.bench.software.score import RunResult
from flint.bench.software.services import adapter_for, label, start_service, true_world


def _done_at(result: LearnResult, at: int) -> int:
    """The calls made once the call at `at` and its read-back were done."""
    return min((t.at_call for t in result.transitions if t.at_call > at), default=result.calls)


def surprise_findings(result: LearnResult) -> list[Finding]:
    """Each surprise as the calls of its try up to the surprising call."""
    out = []
    for s in result.surprises:
        if s.try_n == 0:
            out.append(Finding([], s.at_call))
            continue
        tr = result.tries[s.try_n - 1]
        ats = [t.at_call for t in result.transitions if t.try_n == s.try_n]
        k = ats.index(s.at_call) if s.at_call in ats else len(tr.calls) - 1
        done = _done_at(result, s.at_call)
        # an exception counts from when Flint flagged it, not from the call that showed it
        out.append(Finding(list(tr.calls[:k + 1]),
                           max(done, s.found_at) if s.kind == "exception" else done))
    return out


def supporting_tries(result: LearnResult) -> list[Finding]:
    """The tries whose every outcome the learned rules predict from the start:
    the experiments the rules file shows behind its rules."""
    out = []
    for tr in result.tries:
        state = result.start
        ok = len(tr.outcomes) == len(tr.calls) and bool(tr.calls)
        for c, got in zip(tr.calls, tr.outcomes):
            if not ok:
                break
            want, state, _ = step(result.world, state, c)
            ok = same_outcome(want, got)
        if ok:
            out.append(Finding(list(tr.calls), tr.start_call + len(tr.calls)))
    return out


def run_flint(service: str, seed: int, max_calls: int,
              say: Callable[[str], None] = lambda s: None) -> RunResult:
    with start_service(service) as svc, CountingProxy(svc.url, limit=max_calls) as proxy:
        adapter = adapter_for(service, proxy.url)
        try:
            result = learn(adapter, adapter.schema, true_world(service).expects, seed=seed,
                           max_calls=max_calls, say=say)
        except AdapterError as e:
            return RunResult("flint", service, seed, proxy.calls, proxy.resets, [], 0.0, True, None,
                             note=f"stopped: {e}")
        calls, resets = proxy.calls, proxy.resets
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "behaviour.flint"
        write_rules(result, path, source=label(service), seed=seed)
        text = path.read_text()
    return RunResult("flint", service, seed, calls, resets, surprise_findings(result), 0.0,
                     result.stopped is not None, result.world, rules_text=text, start=result.start,
                     supporting=supporting_tries(result),
                     note=f"stopped: {result.stopped}" if result.stopped else "")
