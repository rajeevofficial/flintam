"""Findings, and the replay that decides which planted bug a finding shows.

A finding is a call sequence from a reset, and the number of calls the agent
had made when it produced it. A finding counts for a bug if replaying it from
a reset gives a different outcome with that one bug fixed than with every bug
present: a different status code, or, after any call, a different set of
`expect` lines broken in the records read back.

A call is a Flint `Call`, or an HTTP request as a dict: `method`, `path`, and
either `raw` (the exact body text) or `body` (a JSON value), with `headers`
or `user` (sent in the service's identity header).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from flint.adapters.http import AdapterError, HttpAdapter
from flint.adapters.sandbox import SandboxError
from flint.records.engine import broken
from flint.records.schema import Call

from flint.bench.software.services import (
    adapter_for,
    bugs,
    call_of,
    config_for,
    read_state,
    start_service,
    true_world,
)


@dataclass
class Finding:
    calls: list  # list[Call] | list[dict]
    at_call: int


def call_json(c) -> dict:
    if isinstance(c, Call):
        return {"name": c.name, "args": [[k, v] for k, v in c.args], "caller": c.caller}
    return dict(c)


def finding_json(f: Finding) -> dict:
    return {"at_call": f.at_call, "calls": [call_json(c) for c in f.calls]}


def _key(f: Finding) -> str:
    return json.dumps([call_json(c) for c in f.calls], sort_keys=True, default=str)


class Judge:
    """Replays findings on the service with every bug present and with one bug
    fixed. Servers are started once per set of fixed bugs and kept until the
    judge closes; replays are cached."""

    def __init__(self, service: str):
        self.service = service
        self.bugs = {b["id"]: b for b in bugs(service)}
        self.world = true_world(service)
        self._running: dict[frozenset, tuple] = {}
        self._cache: dict[tuple[str, frozenset], list] = {}

    def __enter__(self) -> Judge:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        for svc, _ in self._running.values():
            svc.stop()
        self._running.clear()

    def _server(self, fixed: frozenset) -> tuple:
        if fixed not in self._running:
            svc = start_service(self.service, fixed)
            self._running[fixed] = (svc, adapter_for(self.service, svc.url))
        return self._running[fixed]

    def _send(self, adapter: HttpAdapter, c) -> int:
        if isinstance(c, Call):
            try:
                return adapter.call(c).code
            except (AdapterError, SandboxError, KeyError):
                return 0
        config = adapter.config
        headers = dict(c.get("headers") or {})
        if c.get("user") is not None and config.identity_header:
            headers[config.identity_header] = str(c["user"])
        if c.get("raw") is not None:
            data = c["raw"].encode()
        elif c.get("body") is not None:
            data = json.dumps(c["body"]).encode()
            headers.setdefault("Content-Type", "application/json")
        else:
            data = None
        req = urllib.request.Request(config.base + c["path"], data=data,
                                     method=str(c.get("method", "GET")).upper())
        for k, v in headers.items():
            req.add_header(k, str(v))
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except (OSError, ValueError):
            return 0

    def outcomes(self, finding: Finding, fixed: frozenset = frozenset()) -> list:
        """(code, broken expects) after each call of the finding, replayed from a reset."""
        key = (_key(finding), frozenset(fixed))
        if key not in self._cache:
            svc, adapter = self._server(frozenset(fixed))
            adapter.reset()
            types = sorted({ex.type for ex in self.world.expects})
            out = []
            for c in finding.calls:
                code = self._send(adapter, c)
                state = read_state(svc.url, adapter.config, adapter.schema, types)
                out.append((code, frozenset((self.world.expects.index(ex), rid)
                                            for ex, rid in broken(self.world, state))))
            self._cache[key] = out
        return self._cache[key]

    def _names(self, finding: Finding) -> set[str]:
        config = config_for(self.service, "http://127.0.0.1")
        return {c.name if isinstance(c, Call) else call_of(config, c.get("method", "GET"), c["path"])
                for c in finding.calls}

    def counts(self, finding: Finding, bug_id: str) -> bool:
        """Whether replaying the finding differs with `bug_id` fixed. A bug
        lives in one call, so a finding that never makes that call can't show it."""
        if not finding.calls or self.bugs[bug_id]["call"] not in self._names(finding):
            return False
        return self.outcomes(finding) != self.outcomes(finding, frozenset({bug_id}))

    def found(self, findings: list[Finding], only=None) -> dict[str, int]:
        """Bug id -> the calls made when the first finding that counts for it was produced."""
        out: dict[str, int] = {}
        seen = set()
        for f in sorted(findings, key=lambda f: f.at_call):
            k = _key(f)
            if k in seen:
                continue
            seen.add(k)
            for bug_id in self.bugs:
                if bug_id not in out and (only is None or bug_id in only) and self.counts(f, bug_id):
                    out[bug_id] = f.at_call
        return out


def counts_for(finding: Finding, bug_id: str, service: str) -> bool:
    with Judge(service) as judge:
        return judge.counts(finding, bug_id)
