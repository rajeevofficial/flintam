"""`flint learn <url>`: the one-line start."""

import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from flint.adapters.config import load_config
from flint.adapters.draft import draft_config
from flint.cli import main
from flint.records.lang import parse_schema
from flint.tool.start import SPEC_PATHS, find_spec, is_url, to_openapi3, wait_ready

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT / "src" / "flint" / "bench" / "services" / "shop"


def _serve(routes: dict[str, object]):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in routes:
                body = json.dumps(routes[self.path]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_is_url():
    assert is_url("http://localhost:3000") and is_url("https://staging.example.com/api")
    assert not is_url("keys") and not is_url("./shop") and not is_url("flint.toml")


def test_find_spec_tries_the_usual_paths():
    doc = {"openapi": "3.0.0", "info": {"title": "Demo"}, "paths": {}}
    server, url = _serve({"/v3/api-docs": doc, "/openapi.json": {"not": "a spec"}})
    try:
        found, got = find_spec(url)
        assert found == url + "/v3/api-docs" and got == doc
    finally:
        server.shutdown()


def test_find_spec_says_what_it_tried():
    server, url = _serve({})
    try:
        with pytest.raises(ValueError) as e:
            find_spec(url)
        assert "--spec" in str(e.value) and SPEC_PATHS[0] in str(e.value)
    finally:
        server.shutdown()


def test_swagger2_becomes_openapi3_the_drafter_reads():
    doc = {
        "swagger": "2.0", "basePath": "/api/v1", "info": {"title": "Tasks"},
        "definitions": {
            "Task": {"properties": {"id": {"type": "integer"}, "done": {"type": "boolean"},
                                    "project_id": {"type": "integer"}}},
            "Project": {"properties": {"id": {"type": "integer"}, "title": {"type": "string"}}},
            "User": {"properties": {"id": {"type": "integer"}, "admin": {"type": "boolean"}}},
        },
        "paths": {
            "/tasks": {"get": {}, "post": {"operationId": "create_task", "parameters": [
                {"in": "body", "name": "task", "schema": {"$ref": "#/definitions/Task"}}],
                "responses": {"201": {"schema": {"$ref": "#/definitions/Task"}}}}},
            "/tasks/{id}": {"get": {}},
            "/projects": {"get": {}}, "/projects/{id}": {"get": {}},
            "/users": {"get": {}}, "/users/{id}": {"get": {}},
        },
    }
    converted = to_openapi3(doc)
    assert converted["servers"] == [{"url": "/api/v1"}]
    toml, schema = draft_config(converted, "tasks")
    parsed = parse_schema(schema)
    assert parsed.record("task").field("project").target == "project"
    assert "call create_task(" in schema and 'creates = "task"' in toml


def test_learn_url_needs_a_reset_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["learn", "http://127.0.0.1:9", "--spec", str(SHOP / "openapi.json")]) == 2
    err = capsys.readouterr().err
    assert "--reset" in err and "docker compose" in err
    assert list(tmp_path.iterdir()) == []


def test_learn_url_refuses_a_production_host_before_any_request(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    called = []
    monkeypatch.setattr("flint.tool.start._fetch_json", lambda url: called.append(url))
    assert main(["learn", "https://api.example.com", "--reset", "POST /__reset"]) == 2
    assert "--allow-host" in capsys.readouterr().err
    assert called == []


def test_learn_url_end_to_end_then_again_from_last_time(tmp_path, monkeypatch, capsys):
    from flint.bench.services.shop.app import make_server
    server = make_server(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.chdir(tmp_path)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        args = ["learn", url, "--spec", str(SHOP / "openapi.json"), "--reset", "POST /__reset",
                "--max-calls", "200", "--local"]
        assert main(args) == 0
        out = capsys.readouterr().out
        folder = tmp_path / "flint-shop"
        assert (folder / "behaviour.flint").is_file()
        config = load_config(folder)
        assert config.base == url and config.reset == "POST /__reset"
        assert "Found" in out and "flint-shop" in out
        assert main(["learn", url, "--max-calls", "200", "--local"]) == 0
        assert "from last time" in capsys.readouterr().out
    finally:
        server.shutdown()


def test_reset_command_becomes_cmd_and_tokens_are_kept(tmp_path, monkeypatch):
    from flint.tool.start import write_start
    doc = json.loads((SHOP / "openapi.json").read_text())
    folder = write_start(tmp_path / "flint-shop", doc, "shop", "http://localhost:3000",
                         reset="docker compose down -v && docker compose up -d",
                         token_env="SHOP_TOKEN", scheme="token")
    config = load_config(folder)
    assert config.reset == "cmd: sh -c 'docker compose down -v && docker compose up -d'"
    assert config.tokens == {1: "SHOP_TOKEN"} and config.scheme == "token"


def test_token_scheme_in_the_header(served, monkeypatch):
    import dataclasses
    from flint.adapters.http import HttpAdapter
    from flint.records.lang import parse
    tiny = ROOT / "tests" / "adapters" / "fixtures" / "tinyshop"
    monkeypatch.setenv("TINY_TOKEN", "abc")
    config = dataclasses.replace(load_config(tiny, base=served().url), tokens={1: "TINY_TOKEN"},
                                 scheme="token")
    adapter = HttpAdapter(config, parse((tiny / "true.flint").read_text()).schema)
    assert adapter._auth(1) == {"Authorization": "token abc"}


def test_wait_ready_waits_for_a_service_that_comes_up():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"

    def start_late():
        time.sleep(0.6)
        server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)

    started = []
    threading.Thread(target=start_late, daemon=True).start()
    t = time.monotonic()
    assert wait_ready(url, timeout=10)
    assert time.monotonic() - t >= 0.5
    started[0].shutdown()
    assert not wait_ready("http://127.0.0.1:9", timeout=0.5)


def test_a_yaml_spec_needs_pyyaml_or_reads_with_it(tmp_path, monkeypatch):
    import builtins
    from flint.tool.start import load_spec
    spec = tmp_path / "api.yaml"
    spec.write_text("openapi: 3.0.0\npaths: {}\n")
    real = builtins.__import__

    def no_yaml(name, *a, **k):
        if name == "yaml":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_yaml)
    with pytest.raises(ValueError, match="pip install pyyaml"):
        load_spec(spec)
    monkeypatch.setattr(builtins, "__import__", real)
    pytest.importorskip("yaml")
    assert load_spec(spec) == {"openapi": "3.0.0", "paths": {}}
