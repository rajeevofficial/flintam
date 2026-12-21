"""Jar: a tiny service with three planted bugs, for the benchmark harness tests."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def seed():
    return {
        "user": {1: {"id": 1, "role": "customer"}, 2: {"id": 2, "role": "staff"}},
        "item": {1: {"id": 1, "stock": 2, "open": True}, 2: {"id": 2, "stock": 0, "open": False}},
    }


class Jar:
    def __init__(self, fixed=frozenset()):
        self.fixed = frozenset(fixed)
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.rows = seed()

    def bug(self, name):
        return name not in self.fixed

    def dispatch(self, method, path, user_header, raw):
        if method == "POST" and path == "/__reset":
            self.reset()
            return 200, {"reset": True}
        try:
            user = self.rows["user"].get(int(user_header))
        except (TypeError, ValueError):
            user = None
        if user is None:
            return 401, {"error": "unknown user"}
        for kind, plural in (("user", "users"), ("item", "items")):
            if method == "GET" and path == f"/{plural}":
                return 200, list(self.rows[kind].values())
            m = re.fullmatch(rf"/{plural}/(\d+)", path)
            if method == "GET" and m:
                row = self.rows[kind].get(int(m.group(1)))
                return (200, row) if row else (404, {"error": "not found"})
        m = re.fullmatch(r"/items/(\d+)/(take|refill|close)", path)
        if method != "POST" or not m:
            return 404, {"error": "no such route"}
        item = self.rows["item"].get(int(m.group(1)))
        if item is None:
            return 404, {"error": "not found"}
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            return 400, {"error": "body must be JSON"}
        if not isinstance(body, dict):
            return 400, {"error": "body must be an object"}
        action = m.group(2)
        if action == "close":
            if user["role"] != "staff" and not self.bug("e1"):
                return 403, {"error": "staff only"}
            item["open"] = False
            return 200, item
        n = body.get("n")
        if not isinstance(n, int) or isinstance(n, bool):
            return 400, {"error": "n must be an integer"}
        if action == "refill":
            if user["role"] != "staff":
                return 403, {"error": "staff only"}
            if n < 1:
                return 400, {"error": "n must be at least 1"}
            item["stock"] += n
            return 200, item
        if n < 1:
            return 400, {"error": "n must be at least 1"}
        if not item["open"]:
            if self.bug("c1"):
                raise RuntimeError("closed")
            return 409, {"error": "closed"}
        enough = item["stock"] > 0 if self.bug("v1") else item["stock"] >= n
        if not enough:
            return 409, {"error": "not enough stock"}
        item["stock"] -= n
        return 200, item


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass

    def handle_any(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        app = self.server.app
        with app.lock:
            try:
                code, payload = app.dispatch(method, self.path.split("?", 1)[0],
                                             self.headers.get("X-User"), raw)
            except Exception:
                code, payload = 500, {"error": "internal server error"}
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")


def make_server(port=0, fixed=frozenset()):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.app = Jar(fixed)
    return server
