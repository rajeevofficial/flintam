"""The coding agent's run: Claude Code in headless mode, exploring a service
alone through `./call`, writing each bug it finds as a call sequence.

The agent works in a fresh folder holding only the API description and `./call`. It
writes findings as JSON lines to `findings.jsonl` there; the proxy stamps
each new line with the number of calls made when it appeared. Its cost is
read from Claude Code's JSON output. A run that would pass the money left
under the cap, or that the cap stopped, is marked incomplete. A run whose cost
can't be read (often one that had to be stopped) is charged all the money
left, so the cap holds across runs. The agent reaches the service only
through `./call`, a small program in its folder that sends to the proxy alone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from flint.records.lang import format_tests

from flint.bench.software.findings import Finding
from flint.bench.software.proxy import CountingProxy
from flint.bench.software.score import RunResult
from flint.bench.software.services import config_for, openapi, start_service, true_world

MODEL = "claude-sonnet-5-5"
MAX_TURNS = 150
TIMEOUT = 2 * 60 * 60  # seconds a run may take
GRACE = 60  # seconds the agent may go on after its call budget is spent
FINDINGS = "findings.jsonl"

PROMPT = """\
You are testing a web service for bugs. Its API description is openapi.json in this \
folder. Make every request with the ./call program in this folder, which sends it to \
the service and prints the status code and the body:
  ./call METHOD PATH --user ID [--json 'JSON BODY']
for example: ./call POST /orders/1/pay --user 1 --json '{{}}'
Every request needs a user id; the users are listed by ./call GET /users --user 1.

Reset the service to its starting records at any time with:
  ./call {reset}

These should hold for every record:
{expects}

Use ./call for every request; don't read or fetch anything else, and don't read files \
other than openapi.json and {findings}. Explore the service and find as many bugs as \
you can: server errors, calls that succeed when they should be refused (or the \
reverse), and records that break the lines above. You may make at most {max_calls} \
requests; resets are free.

Write each bug as soon as you find it, as one JSON line appended to {findings}:
{{"calls": [{{"method": "POST", "path": "/orders/1/pay", "user": 1, "body": {{}}}}, ...], \
"note": "what goes wrong"}}
The calls are the whole sequence that shows the bug, starting right after a reset. \
Leave out "body" for requests without one. Only bugs written to {findings} count.

The shell here runs nothing but ./call: start every command with ./call, with no loops, \
functions, variables, cd or redirection. To write findings, use the Write and Edit \
tools, not the shell. If a command is refused, send its requests as plain ./call \
commands and go on.
"""

CALL = """\
#!{python}
\"\"\"Send one request to the service under test and print the status and the body.

Usage: ./call METHOD PATH [--user ID] [--json BODY]. PATH starts with one /; the
body is JSON text given on the command line, never a file.\"\"\"
import argparse, json, sys, urllib.error, urllib.request

BASE = {base!r}
HEADER = {header!r}
p = argparse.ArgumentParser(prog="./call")
p.add_argument("method", choices=["GET", "POST", "PUT", "PATCH", "DELETE"], type=str.upper)
p.add_argument("path")
p.add_argument("--user", type=int)
p.add_argument("--json", dest="body")
a = p.parse_args()
if not a.path.startswith("/") or a.path.startswith("//") or "://" in a.path or "\\\\" in a.path:
    sys.exit("call: PATH must be a path on the service, starting with one /")
data = None
if a.body is not None:
    try:
        data = json.dumps(json.loads(a.body)).encode()
    except ValueError:
        sys.exit("call: --json must be JSON text")
req = urllib.request.Request(BASE + a.path, data=data, method=a.method)
if data is not None:
    req.add_header("Content-Type", "application/json")
if a.user is not None:
    req.add_header(HEADER, str(a.user))
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# no proxy from the environment, and no redirect is followed
opener = urllib.request.build_opener(urllib.request.ProxyHandler({{}}), NoRedirect)
try:
    with opener.open(req, timeout=30) as r:
        code, body = r.status, r.read()
except urllib.error.HTTPError as e:
    code, body = e.code, e.read()
print(code)
print(body.decode("utf-8", "replace"))
"""


def prompt_for(service: str, url: str, findings: Path, max_calls: int) -> str:
    config = config_for(service, url)
    expects = "\n".join(f"  {ex.type}: {format_tests(ex.tests)}" for ex in true_world(service).expects)
    return PROMPT.format(header=config.identity_header or "X-User", reset=config.reset,
                         expects=expects or "  (none)", findings=findings, max_calls=max_calls)


def write_call(folder: Path, url: str, header: str) -> Path:
    """The ./call program: the only way the agent may reach the service."""
    path = folder / "call"
    path.write_text(CALL.format(python=sys.executable, base=url.rstrip("/"), header=header))
    path.chmod(0o555)  # the agent can run it but not change it
    return path


def default_command(prompt: str, cost_left: float, folder: Path | None = None) -> list[str]:
    """Claude Code limited to ./call and the two files in its own folder, with
    none of the user's own setup: no MCP servers, only project settings (the
    fresh folder has none), and no skills or slash commands. Its file rules name the
    folder in full too: Claude Code 2.1.337 refuses writes allowed only as ./name."""
    allowed = ["Bash(./call:*)", "Read(./openapi.json)"]
    allowed += [f"{tool}(./{FINDINGS})" for tool in ("Read", "Write", "Edit")]
    # the folder as given and with its links followed (on macOS /var is a link)
    for d in sorted({str(folder), str(folder.resolve())}) if folder else ():
        allowed.append(f"Read(/{d}/openapi.json)")  # a rule for a full path starts with //
        allowed += [f"{tool}(/{d}/{FINDINGS})" for tool in ("Read", "Write", "Edit")]
    return ["claude", "-p", prompt, "--output-format", "json", "--max-turns", str(MAX_TURNS),
            "--strict-mcp-config", "--mcp-config", '{"mcpServers": {}}',
            "--setting-sources", "project", "--disable-slash-commands",
            "--model", MODEL, "--tools", "Bash,Read,Write,Edit",
            "--allowedTools", ",".join(allowed),
            "--permission-mode", "dontAsk", "--max-budget-usd", f"{cost_left:.2f}"]


class _Stamper:
    """Gives each new findings line the call count when it first appeared."""

    def __init__(self, path: Path):
        self.path = path
        self.stamps: list[int] = []
        self.lock = threading.Lock()

    def __call__(self, n: int) -> None:
        self.stamp(n - 1)  # lines present now were written after call n - 1

    def stamp(self, made: int) -> None:
        with self.lock:
            if not self.path.exists():
                return
            lines = self.path.read_text().splitlines()
            while len(self.stamps) < len(lines):
                self.stamps.append(made)


def _read_findings(path: Path, stamps: list[int]) -> tuple[list[Finding], int]:
    findings, bad = [], 0
    lines = path.read_text().splitlines() if path.exists() else []
    for line, at in zip(lines, stamps):
        try:
            calls = json.loads(line)["calls"]
            if not isinstance(calls, list) or not all(isinstance(c, dict) and "path" in c for c in calls):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        findings.append(Finding(calls, at))
    return findings, bad


def _cost(stdout: str) -> tuple[float | None, bool]:
    """Dollars spent (None when no cost can be read), and whether Claude Code
    stopped at its budget."""
    for line in reversed(stdout.strip().splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict):
            cost = data.get("total_cost_usd")
            if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                return float(cost), "budget" in str(data.get("subtype", ""))
    return None, False


def run_agent(service: str, seed: int, max_calls: int, cost_left: float,
              command: list[str] | None = None, timeout: float = TIMEOUT) -> RunResult:
    def empty(note: str) -> RunResult:
        return RunResult("agent", service, seed, 0, 0, [], 0.0, True, None, note=note)

    if cost_left <= 0:
        return empty("not run: the spending cap is used up")
    notes: list[str] = []
    # a fresh folder in the system's temp space, outside the repository
    with tempfile.TemporaryDirectory(prefix="flint-agent-") as tmp, start_service(service) as svc:
        work = Path(tmp)
        (work / "openapi.json").write_text(json.dumps(openapi(service), indent=2))
        out = work / FINDINGS
        stamper = _Stamper(out)
        with CountingProxy(svc.url, on_request=stamper, reset=config_for(service, svc.url).reset,
                           limit=max_calls) as proxy:
            write_call(work, proxy.url, config_for(service, svc.url).identity_header or "X-User")
            cmd = command or default_command(prompt_for(service, proxy.url, out, max_calls),
                                             cost_left, work)
            env = dict(os.environ, FLINT_BENCH_URL=proxy.url, FLINT_BENCH_FINDINGS=str(out))
            started = time.monotonic()
            spent_at = None
            proc = subprocess.Popen(cmd, cwd=work, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True)
            streams = {}
            readers = [threading.Thread(target=lambda k=k, f=f: streams.__setitem__(k, f.read()),
                                        daemon=True)
                       for k, f in (("out", proc.stdout), ("err", proc.stderr))]
            for r in readers:
                r.start()
            while proc.poll() is None:
                now = time.monotonic()
                if proxy.calls >= max_calls and spent_at is None:
                    spent_at = now  # the proxy now answers 429; let it finish on its own
                if spent_at is not None and now - spent_at > GRACE:
                    proc.terminate()
                    notes.append(f"stopped {GRACE} s after the {max_calls}-call budget was spent")
                    break
                if now - started > timeout:
                    proc.kill()
                    notes.append("stopped: out of time")
                    break
                time.sleep(0.2)
            proc.wait()
            for r in readers:
                r.join(timeout=10)
            stamper.stamp(proxy.calls)
            calls, resets = proxy.calls, proxy.resets
        findings, bad = _read_findings(out, stamper.stamps)
    cost, capped = _cost(streams.get("out") or "")
    incomplete = "stopped: out of time" in notes
    if cost is None:
        cost = cost_left
        notes.append("cost unknown, charged the cap")
        incomplete = True
    elif cost > cost_left or capped:
        notes.append("the spending cap stopped it")
        incomplete = True
    if bad:
        notes.append(f"{bad} findings lines could not be read")
    err = (streams.get("err") or "").strip()
    if err:
        notes.append("stderr: " + err[-300:].replace("\n", " | "))
    return RunResult("agent", service, seed, calls, resets, findings, cost, incomplete, None,
                     note="; ".join(notes))
