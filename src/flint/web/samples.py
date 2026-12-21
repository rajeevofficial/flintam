"""The built-in sample services, served in-process so the browser can learn
them with no server: the frozen benchmark services with their bugs in."""

from __future__ import annotations

import json
from collections.abc import Callable
from importlib import import_module
from urllib.parse import urlsplit

from flint.bench.software.services import openapi, service_dir
from flint.records.lang import strip_cases

SAMPLES = ("shop", "booking", "workspace")
SAMPLE_BASE = "http://sample.localhost"

Transport = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]

__all__ = ["SAMPLES", "SAMPLE_BASE", "openapi", "sample_files", "sample_transport"]


def _check(name: str) -> None:
    if name not in SAMPLES:
        raise ValueError(f"no sample named {name!r}; the samples are {', '.join(SAMPLES)}")


def sample_files(name: str) -> tuple[str, str]:
    """(flint.toml text, schema.flint text) for a sample."""
    _check(name)
    folder = service_dir(name)
    config = (folder / "flint.toml").read_text().replace('"http://127.0.0.1:0"', f'"{SAMPLE_BASE}"')
    config = "\n".join(line for line in config.splitlines() if not line.startswith("spec ="))
    return config + "\n", strip_cases((folder / "true.flint").read_text())


def sample_transport(name: str) -> Transport:
    """Calls to SAMPLE_BASE answered by the sample's own code, in this process."""
    _check(name)
    module = import_module(f"flint.bench.services.{name}.app")
    cls = next(v for v in vars(module).values()
               if isinstance(v, type) and hasattr(v, "dispatch") and v.__module__ == module.__name__)
    app = [cls(frozenset())]

    def send(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, bytes]:
        path = urlsplit(url).path or "/"
        if method == "POST" and path == "/__reset":
            app[0] = cls(frozenset())
            return 200, b"{}"
        user = next((v for k, v in headers.items() if k.lower() == "x-user"), None)
        try:
            code, payload = app[0].dispatch(method, path, user, body or b"")
        except module.Refused as r:
            code, payload = r.code, {"error": r.message}
        except Exception:  # the sample's planted crashes answer 500, as its server does
            code, payload = 500, {"error": "internal server error"}
        return code, json.dumps(payload).encode()
    return send
