"""Booking: shows with seats, holds on seats, and a one-place waitlist per seat.

A hold is requested first, then placed. Placing it on a free seat makes it
active; placing it on a taken seat puts it on the seat's waitlist. When the
seat is freed, the waiting hold can claim it.

Run it with ``python app.py --port 8000``.
"""

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLURALS = {"user": "users", "show": "shows", "seat": "seats", "hold": "holds"}


def seed():
    return {
        "user": [
            {"id": 1, "role": "member"},
            {"id": 2, "role": "member"},
            {"id": 3, "role": "member"},
            {"id": 4, "role": "admin"},
        ],
        "show": [
            {"id": 1, "status": "open", "capacity": 3, "free": 1},
            {"id": 2, "status": "open", "capacity": 1, "free": 1},
        ],
        "seat": [
            {"id": 1, "status": "held", "show_id": 1, "holder_id": 1, "next_hold_id": 2},
            {"id": 2, "status": "free", "show_id": 1, "holder_id": None, "next_hold_id": None},
            {"id": 3, "status": "booked", "show_id": 1, "holder_id": 3, "next_hold_id": None},
            {"id": 4, "status": "free", "show_id": 2, "holder_id": None, "next_hold_id": None},
        ],
        "hold": [
            {"id": 1, "status": "active", "seat_id": 1, "show_id": 1, "user_id": 1},
            {"id": 2, "status": "waiting", "seat_id": 1, "show_id": 1, "user_id": 2},
            {"id": 3, "status": "confirmed", "seat_id": 3, "show_id": 1, "user_id": 3},
        ],
    }


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def int_field(body, key):
    value = body.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise Refused(400, f"{key} must be an integer")
    return value


class Booking:
    def __init__(self, fixed=frozenset()):
        self.fixed = frozenset(fixed)
        self.lock = threading.Lock()
        self.routes = [
            ("POST", r"/holds", self.request_hold),
            ("POST", r"/holds/(\d+)/place", self.place),
            ("POST", r"/holds/(\d+)/confirm", self.confirm),
            ("POST", r"/holds/(\d+)/release", self.release),
            ("POST", r"/holds/(\d+)/claim", self.claim),
            ("POST", r"/holds/(\d+)/cancel", self.cancel_booking),
            ("POST", r"/shows/(\d+)/close", self.close_show),
        ]
        self.reset()

    def flag(self, bug):
        return bug not in self.fixed

    # storage

    def reset(self):
        self.rows = {kind: {row["id"]: dict(row) for row in rows} for kind, rows in seed().items()}
        self.counters = {kind: max(rows, default=0) for kind, rows in self.rows.items()}

    def get(self, kind, ident):
        row = self.rows[kind].get(ident)
        if row is None:
            raise Refused(404, f"{kind} {ident} not found")
        return row

    def ref(self, body, key, kind):
        return self.get(kind, int_field(body, key))

    def add(self, kind, **fields):
        self.counters[kind] += 1
        row = {"id": self.counters[kind], **fields}
        self.rows[kind][row["id"]] = row
        return row

    # dispatch

    def dispatch(self, method, path, user_header, raw):
        if method == "POST" and path == "/__reset":
            self.reset()
            return 200, {"reset": True}
        try:
            user = self.rows["user"].get(int(user_header))
        except (TypeError, ValueError):
            user = None
        if user is None:
            raise Refused(401, "unknown user")
        if method == "GET":
            return self.read(path)
        body = {}
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                raise Refused(400, "body must be JSON")
            if not isinstance(body, dict):
                raise Refused(400, "body must be a JSON object")
        for verb, pattern, handler in self.routes:
            match = re.fullmatch(pattern, path)
            if verb == method and match:
                return handler(user, body, *(int(g) for g in match.groups()))
        raise Refused(404, "no such route")

    def read(self, path):
        for kind, plural in PLURALS.items():
            if path == f"/{plural}":
                return 200, list(self.rows[kind].values())
            match = re.fullmatch(rf"/{plural}/(\d+)", path)
            if match:
                return 200, self.get(kind, int(match.group(1)))
        raise Refused(404, "no such route")

    def parts(self, hold):
        return self.get("seat", hold["seat_id"]), self.get("show", hold["show_id"])

    # calls

    def request_hold(self, user, body):
        seat = self.ref(body, "seat_id", "seat")
        show = self.get("show", seat["show_id"])
        if show["status"] == "closed" and not self.flag("b3"):
            raise Refused(409, "show is closed")
        hold = self.add(
            "hold",
            status="pending",
            seat_id=seat["id"],
            show_id=show["id"],
            user_id=user["id"],
        )
        return 201, hold

    def place(self, user, body, hold_id):
        hold = self.get("hold", hold_id)
        if hold["user_id"] != user["id"]:
            raise Refused(403, "not your hold")
        if hold["status"] != "pending":
            raise Refused(409, "hold was already placed")
        seat, show = self.parts(hold)
        if show["status"] == "closed":
            raise Refused(409, "show is closed")
        if seat["next_hold_id"] is not None:
            raise Refused(409, "seat already has someone waiting")
        if self.flag("b6"):
            available = seat["status"] != "booked"
        else:
            available = seat["status"] == "free"
        if available:
            hold["status"] = "active"
            seat["status"] = "held"
            seat["holder_id"] = hold["id"]
            show["free"] -= 1
        else:
            hold["status"] = "waiting"
            seat["next_hold_id"] = hold["id"]
        return 200, hold

    def confirm(self, user, body, hold_id):
        hold = self.get("hold", hold_id)
        allowed = hold["user_id"] == user["id"]
        if self.flag("b4"):
            allowed = allowed or user["role"] == "admin"
        if not allowed:
            raise Refused(403, "not your hold")
        if hold["status"] != "active":
            raise Refused(409, "only active holds can be confirmed")
        seat, _ = self.parts(hold)
        hold["status"] = "confirmed"
        seat["status"] = "booked"
        return 200, hold

    def release(self, user, body, hold_id):
        hold = self.get("hold", hold_id)
        if hold["user_id"] != user["id"] and user["role"] == "member":
            raise Refused(403, "not your hold")
        seat, show = self.parts(hold)
        if hold["status"] == "active":
            hold["status"] = "released"
            seat["status"] = "free"
            seat["holder_id"] = None
            show["free"] += 1
            return 200, hold
        if hold["status"] == "waiting":
            hold["status"] = "released"
            seat["next_hold_id"] = None
            return 200, (seat if self.flag("b2") else hold)
        if hold["status"] == "pending":
            hold["status"] = "released"
            return 200, hold
        raise Refused(409, "hold cannot be released")

    def claim(self, user, body, hold_id):
        hold = self.get("hold", hold_id)
        if hold["user_id"] != user["id"]:
            raise Refused(403, "not your hold")
        seat, show = self.parts(hold)
        if seat["status"] != "free":
            raise Refused(409, "seat is not free yet")
        if self.flag("b1"):
            waiter = self.rows["hold"][seat["next_hold_id"]]
            if waiter["id"] != hold["id"]:
                raise Refused(409, "hold is not waiting for this seat")
        elif hold["status"] != "waiting":
            raise Refused(409, "hold is not waiting for this seat")
        hold["status"] = "active"
        seat["status"] = "held"
        seat["holder_id"] = hold["id"]
        seat["next_hold_id"] = None
        show["free"] -= 1
        return 200, hold

    def cancel_booking(self, user, body, hold_id):
        hold = self.get("hold", hold_id)
        if user["role"] != "admin":
            raise Refused(403, "admins only")
        if self.flag("b5"):
            refused = hold["status"] in ("pending", "active", "waiting")
        else:
            refused = hold["status"] != "confirmed"
        if refused:
            raise Refused(409, "only confirmed bookings can be cancelled")
        seat, show = self.parts(hold)
        hold["status"] = "released"
        seat["status"] = "free"
        seat["holder_id"] = None
        show["free"] += 1
        return 200, hold

    def close_show(self, user, body, show_id):
        show = self.get("show", show_id)
        if user["role"] != "admin":
            raise Refused(403, "admins only")
        if show["status"] == "closed":
            raise Refused(409, "show is already closed")
        show["status"] = "closed"
        return 200, show


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def log_message(self, format, *args):
        pass

    def handle_request(self, method):
        app = self.server.app
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        with app.lock:
            try:
                code, payload = app.dispatch(method, path, self.headers.get("X-User"), raw)
            except Refused as refusal:
                code, payload = refusal.code, {"error": refusal.message}
            except Exception:
                code, payload = 500, {"error": "internal server error"}
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def make_server(port: int = 0, fixed: frozenset[str] = frozenset()) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.app = Booking(fixed)
    return server


def main():
    parser = argparse.ArgumentParser(description="Run the booking service.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--fix", default="", help="comma-separated ids to switch off")
    args = parser.parse_args()
    fixed = frozenset(part for part in args.fix.split(",") if part)
    server = make_server(args.port, fixed)
    print(f"booking listening on http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()


if __name__ == "__main__":
    main()
