"""Schemathesis's run: stateful testing along the API description's links,
every built-in check on, and the service's `expect` lines as an extra check
that reads the records through the API after each call that may change them.

Each failure's request sequence since the last reset, as the proxy saw it,
becomes a finding. Failures are recorded and testing goes on, with fresh
seeds, until the call budget is spent. The caller header is a parameter the
fuzzer draws from the service's users (read once through the proxy), so it
calls as real users as the other agents do.
"""

from __future__ import annotations

import copy
import urllib.request

from flint.records.engine import broken

from flint.bench.software.findings import Finding
from flint.bench.software.proxy import CountingProxy
from flint.bench.software.score import RunResult
from flint.bench.software.services import (
    config_for,
    openapi,
    read_state,
    schema_for,
    start_service,
    true_world,
)

MAX_SUITES = 200  # fresh seeds tried before giving up on spending the budget
INSTALL = "Schemathesis is not installed; install it with: uv sync --extra fuzz"


class _Spent(BaseException):
    """The call budget is spent: stop at once (not a test failure)."""


def _with_users(doc: dict, header: str, users: list[int]) -> dict:
    """The API description with the caller header as a parameter drawn from the users."""
    doc = copy.deepcopy(doc)
    doc.pop("security", None)
    doc.get("components", {}).pop("securitySchemes", None)
    param = {"name": header, "in": "header", "required": True,
             "schema": {"type": "integer", "enum": users}}
    for item in doc.get("paths", {}).values():
        for method, op in item.items():
            if isinstance(op, dict) and method.lower() in ("get", "post", "put", "patch", "delete"):
                op.pop("security", None)
                op["parameters"] = [p for p in op.get("parameters", [])
                                    if not (p.get("in") == "header" and p.get("name") == header)]
                op["parameters"].append(param)
    return doc


def check_names() -> list[str]:
    """The built-in checks the fuzzer runs (empty when it isn't installed)."""
    try:
        import schemathesis.specs.openapi.checks  # noqa: F401  (registers the OpenAPI checks)
        from schemathesis.checks import CHECKS
    except ImportError:
        return []
    return [n for n in CHECKS.get_all_names() if n != "max_response_time"]


def enable_all_checks(api) -> list[str]:
    """Switch on every built-in check (all are on by default in Schemathesis 4,
    except a response-time limit, which needs a limit and is left off).
    Returns the names of the checks that run."""
    names = check_names()
    for name in names:
        check = api.config.checks.get_by_name(name=name)
        if not check.enabled:  # setting it when already on slows every call
            check.enabled = True
    return names


def run_fuzzer(service: str, seed: int, max_calls: int) -> RunResult:
    try:
        import hypothesis
        import schemathesis
    except ImportError:
        return RunResult("fuzzer", service, seed, 0, 0, [], 0.0, True, None, note=INSTALL)

    world = true_world(service)
    schema = schema_for(service)
    types = sorted({ex.type for ex in world.expects})
    findings: list[Finding] = []
    with start_service(service) as svc:
        config = config_for(service, svc.url)
        with CountingProxy(svc.url, reset=config.reset, limit=max_calls) as proxy:
            base = proxy.url
            users = sorted(read_state(base, config, schema, ["user"])["user"])
            doc = _with_users(openapi(service), config.identity_header or "X-User", users)
            api = schemathesis.openapi.from_dict(doc)
            api.config.update(base_url=base)
            enable_all_checks(api)
            method, path = config.reset.split(None, 1)

            def found() -> None:
                findings.append(Finding(proxy.since_reset(), proxy.calls))

            class Machine(api.as_state_machine()):
                def setup(self):
                    if proxy.calls >= max_calls:
                        raise _Spent()
                    req = urllib.request.Request(base + path, data=b"{}", method=method,
                                                 headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=10).read()
                    self.broken = set()

                def before_call(self, case):
                    if proxy.calls >= max_calls:
                        raise _Spent()

                def validate_response(self, response, case, **kwargs):
                    try:
                        super().validate_response(response, case, **kwargs)
                    except Exception:
                        found()
                    if not types or case.method.upper() == "GET":
                        return
                    if proxy.calls + len(types) > max_calls:
                        raise _Spent()
                    state = read_state(base, config, schema, types)
                    now = {(world.expects.index(ex), rid) for ex, rid in broken(world, state)}
                    if now - self.broken:
                        found()
                    self.broken = now

            settings = hypothesis.settings(
                max_examples=100_000, database=None, deadline=None, derandomize=False,
                suppress_health_check=list(hypothesis.HealthCheck),
                phases=[hypothesis.Phase.generate])
            notes = []
            for k in range(MAX_SUITES):
                if proxy.calls >= max_calls:
                    break
                try:
                    hypothesis.seed(seed * 1_000 + k)(Machine).run(settings=settings)
                except _Spent:
                    break
                except Exception as e:  # a flaky suite or a broken link: go on with the next seed
                    notes.append(type(e).__name__)
            calls, resets = proxy.calls, proxy.resets
    note = f"{len(notes)} suites ended early ({', '.join(sorted(set(notes)))})" if notes else ""
    return RunResult("fuzzer", service, seed, calls, resets, findings, 0.0, False, None, note=note)
