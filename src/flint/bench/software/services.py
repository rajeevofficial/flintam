"""The sample services: start one, and read its schema, true rules and bugs.

A service is named (`shop`, `booking`, `workspace`, the frozen ones under
`flint/bench/services/`) or given as a folder holding the same files: `app.py`
with `make_server(port, fixed)`, `flint.toml`, `openapi.json`, `true.flint`
and `bugs.json`.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from flint.adapters.config import ServiceConfig, load_config, split_request
from flint.adapters.http import HttpAdapter
from flint.records.lang import parse, parse_schema, strip_cases
from flint.records.rules import World
from flint.records.schema import Schema, State

SERVICES = Path(__file__).resolve().parents[1] / "services"
NAMES = ("shop", "booking", "workspace")


def service_dir(name: str) -> Path:
    if name in NAMES:
        return SERVICES / name
    folder = Path(name)
    if not (folder / "app.py").is_file() or not (folder / "true.flint").is_file():
        raise ValueError(f"unknown service {name!r}: use {', '.join(NAMES)} or a service folder")
    return folder


def label(name: str) -> str:
    """The short name printed in tables."""
    return name if name in NAMES else Path(name).name


@lru_cache(maxsize=None)
def _app(name: str):
    if name in NAMES:
        return importlib.import_module(f"flint.bench.services.{name}.app")
    path = service_dir(name) / "app.py"
    spec = importlib.util.spec_from_file_location(f"bench_service_{Path(name).name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class RunningService:
    name: str
    fixed: frozenset[str]
    server: object
    thread: threading.Thread = field(repr=False)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self) -> RunningService:
        return self

    def __exit__(self, *exc) -> None:
        self.stop()


def start_service(name: str, fixed: frozenset[str] = frozenset()) -> RunningService:
    """Serve the service in a thread on a free port, with the bugs in `fixed` switched off."""
    server = _app(name).make_server(0, frozenset(fixed))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return RunningService(name, frozenset(fixed), server, thread)


def _true_text(name: str) -> str:
    return (service_dir(name) / "true.flint").read_text()


def schema_for(name: str) -> Schema:
    """The schema of the true rules, cases and expects left out."""
    return parse_schema(strip_cases(_true_text(name)))


def true_world(name: str) -> World:
    return parse(_true_text(name))


def bugs(name: str) -> list[dict]:
    return json.loads((service_dir(name) / "bugs.json").read_text())


def openapi(name: str) -> dict:
    return json.loads((service_dir(name) / "openapi.json").read_text())


def config_for(name: str, base: str) -> ServiceConfig:
    return load_config(service_dir(name), base=base)


def adapter_for(name: str, base: str) -> HttpAdapter:
    return HttpAdapter(config_for(name, base), schema_for(name))


def call_of(config: ServiceConfig, method: str, path: str) -> str | None:
    """The call an HTTP request makes, from the request lines of `flint.toml`."""
    path = path.split("?", 1)[0]
    for name, cc in config.calls.items():
        pattern = re.sub(r"\\\{[^{}]+\\\}", "[^/]+", re.escape(cc.path))
        if cc.method == method.upper() and re.fullmatch(pattern, path):
            return name
    return None


def read_state(base: str, config: ServiceConfig, schema: Schema, types) -> State:
    """The records of `types` as one list request each, read as the config's reader."""
    state: State = {}
    for rtype in types:
        method, path = split_request(config.records[rtype].list, f"record {rtype} list")
        req = urllib.request.Request(base + path, method=method)
        if config.identity_header:
            req.add_header(config.identity_header, str(config.reader))
        with urllib.request.urlopen(req, timeout=10) as r:
            rows = json.loads(r.read())
        fields = schema.record(rtype).fields
        state[rtype] = {
            row["id"]: {f.name: row.get(f"{f.name}_id") if f.kind == "ref" else row.get(f.name)
                        for f in fields}
            for row in rows if isinstance(row, dict) and isinstance(row.get("id"), int)}
    return state
