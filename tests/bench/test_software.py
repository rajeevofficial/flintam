"""The software benchmark harness, on the tiny `jar` fixture service (three
planted bugs: c1 crash, e1 exception, v1 broken invariant) and never on the
frozen sample services, apart from checking their fingerprints."""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import pytest

from flint.bench.software.findings import Finding, Judge, counts_for
from flint.bench.software.proxy import CountingProxy
from flint.bench.software.run_agent import run_agent
from flint.bench.software.run_flint import run_flint
from flint.bench.software.score import RunResult, score
from flint.bench.software.services import bugs, schema_for, start_service, true_world
from flint.records.schema import Call

ROOT = Path(__file__).resolve().parents[2]
JAR = str(Path(__file__).parent / "fixtures" / "jar")


def _send(url, method, path, user=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url + path, data=data, method=method)
    if user is not None:
        req.add_header("X-User", str(user))
    try:
        with urllib.request.urlopen(req) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_services_load_schema_world_and_bugs():
    assert [b["id"] for b in bugs(JAR)] == ["c1", "e1", "v1"]
    assert schema_for(JAR) == true_world(JAR).schema
    assert len(true_world(JAR).expects) == 1


def test_proxy_counts_and_forwards():
    seen = []
    with start_service(JAR) as svc, CountingProxy(svc.url, on_request=seen.append) as proxy:
        assert _send(proxy.url, "GET", "/items", user=1) == 200
        assert _send(proxy.url, "POST", "/__reset", body={}) == 200
        assert _send(proxy.url, "POST", "/items/1/take", user=1, body={"n": 1}) == 200
        assert _send(svc.url, "GET", "/items/1", user=1) == 200  # around the proxy: not counted
        assert proxy.calls == 2
        assert proxy.resets == 1
        assert proxy.log == [(1, "GET", "/items", 200), (2, "POST", "/items/1/take", 200)]
        assert seen == [1, 2]
        # the request really reached the service
        assert svc.server.app.rows["item"][1]["stock"] == 1


def test_proxy_never_stores_credentials():
    with start_service(JAR) as svc, CountingProxy(svc.url) as proxy:
        _send(proxy.url, "POST", "/__reset")
        req = urllib.request.Request(proxy.url + "/items", headers={
            "X-User": "1", "Authorization": "Bearer s3cr3t", "Cookie": "session=s3cr3t"})
        urllib.request.urlopen(req).read()
        stored = json.dumps(proxy.requests) + json.dumps(proxy.since_reset())
    assert "s3cr3t" not in stored
    assert proxy.since_reset()[0]["headers"].get("X-User") == "1"


def test_proxy_refuses_past_its_limit():
    with start_service(JAR) as svc, CountingProxy(svc.url, limit=1) as proxy:
        assert _send(proxy.url, "GET", "/items", user=1) == 200
        assert _send(proxy.url, "GET", "/items", user=1) == 429
        assert proxy.calls == 1


def test_finding_counts_only_for_its_bug():
    crash = Finding([{"method": "POST", "path": "/items/2/take", "user": 1, "body": {"n": 1}}], at_call=1)
    assert counts_for(crash, "c1", JAR)
    assert not counts_for(crash, "e1", JAR)
    assert not counts_for(crash, "v1", JAR)
    overdraw = Finding([Call("take", (("i", 1), ("n", 3)), caller=1)], at_call=1)
    assert counts_for(overdraw, "v1", JAR)
    assert not counts_for(overdraw, "c1", JAR)
    customer_closes = Finding([Call("close", (("i", 1),), caller=1)], at_call=1)
    with Judge(JAR) as judge:
        assert judge.counts(customer_closes, "e1")
        assert not judge.counts(customer_closes, "c1")


def test_flint_run_finds_planted_crash():
    result = run_flint(JAR, seed=0, max_calls=400)
    assert result.agent == "flint" and not result.incomplete
    assert 0 < result.calls <= 400
    assert result.resets > 0
    assert result.rules is not None
    with Judge(JAR) as judge:
        found = judge.found(result.findings)
    assert "c1" in found
    assert 0 < found["c1"] <= result.calls


FAKE_AGENT = """
import json, os, sys, urllib.request
url, out = os.environ["FLINT_BENCH_URL"], os.environ["FLINT_BENCH_FINDINGS"]
def send(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url + path, data=data, method=method, headers={"X-User": "1"})
    try:
        urllib.request.urlopen(req).read()
    except urllib.error.HTTPError:
        pass
send("GET", "/items")
send("POST", "/items/2/take", {"n": 1})
with open(out, "a") as f:
    f.write(json.dumps({"calls": [{"method": "POST", "path": "/items/2/take", "user": 1, "body": {"n": 1}}]}) + "\\n")
send("GET", "/items/2")
print(json.dumps({"type": "result", "total_cost_usd": float(sys.argv[1])}))
"""


def _fake(tmp_path, cost=0.0):
    script = tmp_path / "fake_agent.py"
    script.write_text(FAKE_AGENT)
    return [sys.executable, str(script), str(cost)]


def test_agent_runner_with_fake_command(tmp_path):
    result = run_agent(JAR, seed=0, max_calls=100, cost_left=30.0, command=_fake(tmp_path))
    assert result.agent == "agent" and not result.incomplete
    assert result.cost == 0.0
    assert result.calls == 3
    assert len(result.findings) == 1
    assert result.findings[0].at_call == 2  # stamped with the proxy's count when it appeared
    assert counts_for(result.findings[0], "c1", JAR)


def test_spending_cap_marks_incomplete(tmp_path):
    marker = tmp_path / "ran"
    never = [sys.executable, "-c", f"open({str(marker)!r}, 'w').write('x')"]
    result = run_agent(JAR, seed=0, max_calls=100, cost_left=0.0, command=never)
    assert result.incomplete and not marker.exists()
    result = run_agent(JAR, seed=0, max_calls=100, cost_left=1.0, command=_fake(tmp_path, cost=2.5))
    assert result.incomplete
    assert result.cost == 2.5


def _run(agent, seed, found, calls=100):
    r = RunResult(agent, JAR, seed, calls, 1, [], 0.0, False, None)
    r.found = found
    r.shown = {}
    return r


def test_score_stop_rule_line():
    met = score([_run("flint", 0, {"c1": 10, "e1": 40}), _run("fuzzer", 0, {"c1": 50})])
    assert "Stop rule" in met.stop_rule and "met" in met.stop_rule and "not met" not in met.stop_rule
    slower = score([_run("flint", 0, {"c1": 90}), _run("fuzzer", 0, {"c1": 50})])
    assert "not met" in slower.stop_rule
    fewer = score([_run("flint", 0, {}), _run("fuzzer", 0, {"c1": 50})])
    assert "not met" in fewer.stop_rule
    alone = score([_run("flint", 0, {"c1": 10})])
    assert "Schemathesis" in alone.stop_rule and "met" not in alone.stop_rule.replace("not met", "")
    text = str(met)
    assert "crash" in text and "exception" in text and "invariant" in text
    for word in ("verify", "audit", "trust", "confidence"):
        assert word not in text.lower()


def test_score_counts_rules_matched_for_flint():
    result = run_flint(JAR, seed=0, max_calls=400)
    table = score([result])
    assert result.matched is not None
    matched, total = result.matched
    assert total == sum(len(r.cases) for r in true_world(JAR).calls)
    assert 0 < matched <= total
    assert "rules matched" in str(table)


def test_fuzzer_runner_on_the_fixture():
    pytest.importorskip("schemathesis")
    from flint.bench.software.run_fuzzer import run_fuzzer
    result = run_fuzzer(JAR, seed=0, max_calls=300)
    assert result.agent == "fuzzer" and not result.incomplete, result.note
    assert 0 < result.calls <= 300
    with Judge(JAR) as judge:
        assert "c1" in judge.found(result.findings)


def test_cli_software_bench_on_the_fixture(tmp_path, capsys):
    from flint.cli import main
    out = tmp_path / "soft.json"
    assert main(["bench", "--software", "--agents", "flint", "--seeds", "1", "--services", JAR,
                 "--max-calls", "300", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "Stop rule" in text
    assert "seed 0 run again: identical rules file" in text
    saved = json.loads(out.read_text())
    assert saved[0]["agent"] == "flint" and "c1" in saved[0]["found"]


def test_cli_software_bench_rejects_unknown_service_and_agent(capsys):
    from flint.cli import main
    assert main(["bench", "--software", "--services", "nosuch", "--agents", "flint"]) == 2
    assert main(["bench", "--software", "--services", "shop", "--agents", "explorer"]) == 2


def test_frozen_fingerprints_match():
    lines = (ROOT / "evidence" / "software" / "FINGERPRINTS").read_text().split("\n")
    want = dict(reversed(line.split("  ", 1)) for line in lines if line.strip())
    folder = ROOT / "src" / "flint" / "bench" / "services"
    files = sorted(p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    have = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    assert have == {k: v for k, v in want.items() if k.startswith("src/flint/bench/services/")}


def test_score_stop_rule_needs_complete_runs():
    missing = _run("fuzzer", 0, {})
    missing.incomplete = True
    table = score([_run("flint", 0, {"c1": 10}), missing])
    assert "can't be judged: 1 runs incomplete" in table.stop_rule
    assert "met" not in table.stop_rule


def test_fuzzer_without_schemathesis_is_marked_incomplete(monkeypatch):
    from flint.bench.software.run_fuzzer import run_fuzzer
    monkeypatch.setitem(sys.modules, "schemathesis", None)
    result = run_fuzzer(JAR, seed=0, max_calls=10)
    assert result.incomplete and result.calls == 0
    assert "uv sync --extra fuzz" in result.note


def test_check_names_lists_every_check_before_a_schema_is_loaded():
    pytest.importorskip("schemathesis")
    from flint.bench.software.run_fuzzer import check_names
    names = check_names()
    assert "use_after_free" in names and len(names) >= 10


def test_fuzzer_runs_every_builtin_check():
    schemathesis = pytest.importorskip("schemathesis")
    from flint.bench.software.run_fuzzer import enable_all_checks
    api = schemathesis.openapi.from_dict(json.loads((Path(JAR) / "openapi.json").read_text()))
    names = enable_all_checks(api)
    assert "not_a_server_error" in names and "use_after_free" in names and len(names) >= 10
    assert all(api.config.checks.get_by_name(name=n).enabled for n in names)


def test_agent_that_never_ends_is_charged_the_cap(tmp_path):
    hang = [sys.executable, "-c", "import sys, time; sys.stderr.write('stuck here'); "
                                  "sys.stderr.flush(); time.sleep(600)"]
    budget = 30.0
    first = run_agent(JAR, seed=0, max_calls=100, cost_left=budget, command=hang, timeout=1)
    assert first.incomplete and first.cost == budget
    assert "cost unknown, charged the cap" in first.note and "stuck here" in first.note
    second = run_agent(JAR, seed=1, max_calls=100, cost_left=budget - first.cost, command=_fake(tmp_path))
    assert second.incomplete and second.calls == 0


def test_agent_command_is_fenced_off(tmp_path):
    from flint.bench.software.run_agent import default_command
    cmd = default_command("find bugs", 12.5)
    allowed = cmd[cmd.index("--allowedTools") + 1]
    assert "curl" not in " ".join(cmd)
    assert allowed.split(",")[0] == "Bash(./call:*)"
    assert all(t.startswith(("Read(./", "Write(./", "Edit(./")) for t in allowed.split(",")[1:])
    assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk"
    assert cmd[cmd.index("--max-budget-usd") + 1] == "12.50"
    # none of the user's own Claude Code setup: no MCP servers, settings or commands
    assert "--strict-mcp-config" in cmd
    assert json.loads(cmd[cmd.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert "--disable-slash-commands" in cmd
    where = tmp_path / "cwd.txt"
    run_agent(JAR, seed=0, max_calls=10, cost_left=1.0,
              command=[sys.executable, "-c", f"import os; open({str(where)!r}, 'w').write(os.getcwd())"])
    cwd = Path(where.read_text()).resolve()
    assert ROOT not in cwd.parents and cwd != ROOT


def test_agent_may_write_its_findings_by_full_path(tmp_path):
    """Claude Code 2.1.337 refuses a write allowed only as ./findings.jsonl; the
    full paths open nothing but the agent's own folder."""
    from flint.bench.software.run_agent import default_command
    real, link = tmp_path / "real", tmp_path / "link"
    real.mkdir()
    link.symlink_to(real)
    cmd = default_command("find bugs", 1.0, link)
    allowed = cmd[cmd.index("--allowedTools") + 1].split(",")
    for folder in (link, link.resolve()):
        for tool in ("Read", "Write", "Edit"):
            assert f"{tool}(/{folder}/findings.jsonl)" in allowed
    assert [t for t in allowed if t.startswith("Bash")] == ["Bash(./call:*)"]
    files = [t.split("(", 1)[1] for t in allowed if not t.startswith("Bash")]
    assert all(f.startswith(("./", f"/{link}/", f"/{link.resolve()}/")) for f in files)


def test_agent_is_told_how_to_write_findings():
    from flint.bench.software.run_agent import prompt_for
    text = prompt_for("shop", "http://127.0.0.1:1", Path("/x/findings.jsonl"), 1000)
    assert "Only bugs written to /x/findings.jsonl count." in text
    assert "use the Write and Edit tools, not the shell" in text
    assert "no loops" in text


def test_call_program_reaches_only_the_service(tmp_path):
    import subprocess
    from flint.bench.software.run_agent import write_call
    secret = tmp_path / "secret.txt"
    secret.write_text("planted")
    with start_service(JAR) as svc, CountingProxy(svc.url) as proxy:
        call = write_call(tmp_path, proxy.url, "X-User")

        def run(*args):
            return subprocess.run([str(call), *args], cwd=tmp_path, capture_output=True, text=True)

        ok = run("POST", "/items/1/take", "--user", "1", "--json", '{"n": 1}')
        assert ok.returncode == 0 and ok.stdout.split()[0] == "200"
        assert run("POST", "/__reset").returncode == 0
        assert proxy.calls == 1 and proxy.resets == 1
        for bad in (["GET", "http://example.com/x"], ["GET", "//example.com/x"],
                    ["GET", f"file://{secret}"], ["GET", str(secret)[1:]],
                    ["POST", "/items/1/take", "--user", "1", "--json", f"@{secret}"]):
            r = run(*bad)
            assert r.returncode != 0 and "planted" not in r.stdout, bad
        assert proxy.calls == 1


def test_call_program_is_read_only_ignores_proxies_and_redirects(tmp_path):
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from flint.bench.software.run_agent import write_call
    hits = []

    class Redirect(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        call = write_call(tmp_path, f"http://127.0.0.1:{server.server_address[1]}", "X-User")
        assert call.stat().st_mode & 0o777 == 0o555
        env = {"PATH": "/usr/bin:/bin", "HTTP_PROXY": "http://127.0.0.1:1",
               "http_proxy": "http://127.0.0.1:1", "ALL_PROXY": "http://127.0.0.1:1"}
        r = subprocess.run([str(call), "GET", "/start", "--user", "1"], cwd=tmp_path, env=env,
                           capture_output=True, text=True, check=False)
        assert r.returncode == 0 and r.stdout.split()[0] == "302", r.stderr
        assert hits == ["/start"]  # the redirect was not followed, and no proxy was used
    finally:
        server.shutdown()
        server.server_close()


def test_agent_stopped_with_a_readable_cost_keeps_it(tmp_path, monkeypatch):
    import flint.bench.software.run_agent as ra
    monkeypatch.setattr(ra, "GRACE", 0.5)
    script = tmp_path / "busy.py"
    script.write_text(
        "import json, os, signal, sys, time, urllib.request\n"
        "def stop(*_):\n"
        "    print(json.dumps({'total_cost_usd': 0.75})); sys.stdout.flush(); sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        "url = os.environ['FLINT_BENCH_URL']\n"
        "for _ in range(3):\n"
        "    try: urllib.request.urlopen(urllib.request.Request(url + '/items', headers={'X-User': '1'}))\n"
        "    except Exception: pass\n"
        "time.sleep(600)\n")
    result = run_agent(JAR, seed=0, max_calls=2, cost_left=10.0, command=[sys.executable, str(script)])
    assert result.cost == 0.75 and not result.incomplete
    assert "call budget" in result.note and "charged the cap" not in result.note


def test_cli_plans_agent_seeds_separately(tmp_path, monkeypatch):
    import flint.bench.software.run_agent as ra
    from flint.cli import main
    planned = []

    def fake(service, seed, max_calls, cost_left, command=None):
        planned.append((service, seed, cost_left))
        return RunResult("agent", service, seed, 0, 0, [], 1.0, False, None)

    monkeypatch.setattr(ra, "run_agent", fake)
    assert main(["bench", "--software", "--agents", "agent", "--services", f"{JAR},{JAR}",
                 "--seeds", "5", "--budget", "30", "--out", str(tmp_path / "a.json")]) == 0
    assert [p[1] for p in planned] == [0, 1, 2, 0, 1, 2]
    # each run may spend an even share of what is left: 30/6, 29/5, 28/4, 27/3, 26/2, 25/1
    assert [round(p[2], 2) for p in planned] == [5.0, 5.8, 7.0, 9.0, 13.0, 25.0]


def test_one_agent_run_cannot_spend_the_whole_budget(tmp_path, monkeypatch):
    import flint.bench.software.run_agent as ra
    from flint.cli import main
    planned = []

    def greedy(service, seed, max_calls, cost_left, command=None):
        planned.append(cost_left)
        return RunResult("agent", service, seed, 0, 0, [], cost_left, False, None)

    monkeypatch.setattr(ra, "run_agent", greedy)
    assert main(["bench", "--software", "--agents", "agent", "--services", JAR,
                 "--seeds", "3", "--budget", "30", "--out", str(tmp_path / "a.json")]) == 0
    assert planned == [10.0, 10.0, 10.0] and sum(planned) <= 30


def test_flint_run_stopped_by_the_service_is_incomplete(monkeypatch):
    import flint.bench.software.run_flint as rf
    from flint.adapters.http import AdapterError

    def refuse(*args, **kwargs):
        raise AdapterError("reading user 1 answered 429")

    monkeypatch.setattr(rf, "learn", refuse)
    result = rf.run_flint(JAR, seed=0, max_calls=10)
    assert result.incomplete and "429" in result.note


def test_cli_lists_the_fuzzer_checks(tmp_path, monkeypatch, capsys):
    import flint.bench.software.run_fuzzer as rf
    from flint.cli import main
    monkeypatch.setattr(rf, "run_fuzzer", lambda service, seed, max_calls:
                        RunResult("fuzzer", service, seed, 0, 0, [], 0.0, False, None))
    monkeypatch.setattr(rf, "check_names", lambda: ["not_a_server_error", "use_after_free"])
    assert main(["bench", "--software", "--agents", "fuzzer", "--services", JAR, "--seeds", "1",
                 "--out", str(tmp_path / "f.json")]) == 0
    assert capsys.readouterr().out.count("Schemathesis checks: not_a_server_error, use_after_free") == 1


def test_exception_findings_count_from_when_they_were_flagged():
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "tests" / "records"))
    from test_mind import exception_result

    from flint.bench.software.run_flint import surprise_findings
    result = exception_result()
    found = surprise_findings(result)
    for s, f in zip(result.surprises, found):
        if s.kind == "exception":
            assert f.at_call == s.found_at
