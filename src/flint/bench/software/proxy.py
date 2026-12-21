"""A local HTTP proxy that every agent's calls go through, so all are counted alike.

Each request is forwarded to the service as it came, one at a time. Calls
(reads included) are counted; resets are counted separately. Past `limit`
calls the proxy answers 429 itself and forwards nothing.
"""

from __future__ import annotations

import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

from flint.adapters.config import split_request

SKIP_HEADERS = {"host", "connection", "content-length", "accept-encoding", "keep-alive",
                "proxy-connection", "transfer-encoding", "upgrade"}
SECRET_HEADERS = {"authorization", "cookie"}  # forwarded, but never stored with the findings


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class CountingProxy:
    def __init__(self, target_url: str, on_request: Callable[[int], None] | None = None,
                 reset: str = "POST /__reset", limit: int | None = None):
        self.target = target_url.rstrip("/")
        self.on_request = on_request
        self.reset_request = split_request(reset, "reset")
        self.limit = limit
        self.calls = 0
        self.resets = 0
        self.log: list[tuple[int, str, str, int]] = []  # (n, method, path, status)
        self.requests: list[dict] = []  # every forwarded request, resets included (n = 0)
        self._lock = threading.Lock()
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def _any(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                headers = {k: v for k, v in self.headers.items() if k.lower() not in SKIP_HEADERS}
                code, ctype, data = proxy._forward(self.command, self.path, headers, raw)
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def is_reset(self, method: str, path: str) -> bool:
        return (method.upper(), path.split("?", 1)[0]) == self.reset_request

    def _forward(self, method: str, path: str, headers: dict, raw: bytes) -> tuple[int, str, bytes]:
        with self._lock:
            reset = self.is_reset(method, path)
            if not reset:
                if self.limit is not None and self.calls >= self.limit:
                    return 429, "application/json", b'{"error": "call budget spent"}'
                self.calls += 1
                if self.on_request is not None:
                    self.on_request(self.calls)
            else:
                self.resets += 1
            code, ctype, data = self._send(method, path, headers, raw)
            n = 0 if reset else self.calls
            kept = {k: v for k, v in headers.items() if k.lower() not in SECRET_HEADERS}
            self.requests.append({"n": n, "method": method, "path": path, "headers": kept,
                                  "raw": raw.decode("utf-8", "replace") if raw else None,
                                  "status": code})
            if not reset:
                self.log.append((n, method, path, code))
            return code, ctype, data

    def _send(self, method, path, headers, raw) -> tuple[int, str, bytes]:
        req = urllib.request.Request(self.target + path, data=raw if raw else None, method=method)
        for k, v in headers.items():
            req.add_header(k, v)
        try:
            with _OPENER.open(req, timeout=30) as r:
                return r.status, r.headers.get("Content-Type", "application/json"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", "application/json"), e.read()
        except OSError:
            return 502, "application/json", b'{"error": "no answer from the service"}'

    def since_reset(self) -> list[dict]:
        """The calls forwarded since the last reset, as replayable requests."""
        with self._lock:
            out = []
            for r in self.requests:
                if r["n"] == 0:
                    out = []
                else:
                    out.append({k: r[k] for k in ("method", "path", "headers", "raw")})
            return out

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self) -> CountingProxy:
        return self

    def __exit__(self, *exc) -> None:
        self.stop()
