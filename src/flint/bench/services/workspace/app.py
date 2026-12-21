"""Workspace: projects with a seat limit, invitations and memberships.

A pending invitation holds one of the project's seats. Declining or revoking
it gives the seat back; accepting it turns it into a membership. Removing a
member frees the seat again.

Run it with ``python app.py --port 8000``.
"""

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLURALS = {
    "user": "users",
    "project": "projects",
    "invitation": "invitations",
    "membership": "memberships",
}
ROLES = ("viewer", "editor")
RANK = {"viewer": 1, "editor": 2}
VERBS = {1: "promoted", -1: "demoted"}


def seed():
    return {
        "user": [
            {"id": 1, "role": "member"},
            {"id": 2, "role": "member"},
            {"id": 3, "role": "member"},
            {"id": 4, "role": "member"},
            {"id": 5, "role": "admin"},
        ],
        "project": [
            {"id": 1, "status": "active", "limit": 3, "seats": 1, "owner_id": 1},
            {"id": 2, "status": "active", "limit": 1, "seats": 0, "owner_id": 1},
            {"id": 3, "status": "active", "limit": 2, "seats": 1, "owner_id": 2},
        ],
        "invitation": [
            {"id": 1, "status": "pending", "role": "viewer", "project_id": 1, "user_id": 3},
            {"id": 2, "status": "accepted", "role": "viewer", "project_id": 2, "user_id": 3},
            {"id": 3, "status": "pending", "role": "editor", "project_id": 3, "user_id": 4},
            {"id": 4, "status": "revoked", "role": "editor", "project_id": 1, "user_id": 4},
        ],
        "membership": [
            {"id": 1, "status": "active", "role": "editor", "project_id": 1, "user_id": 2},
            {"id": 2, "status": "active", "role": "viewer", "project_id": 2, "user_id": 3},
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


def word_field(body, key, words):
    value = body.get(key)
    if value not in words:
        raise Refused(400, f"{key} must be one of {', '.join(words)}")
    return value


class Workspace:
    def __init__(self, fixed=frozenset()):
        self.fixed = frozenset(fixed)
        self.lock = threading.Lock()
        self.routes = [
            ("POST", r"/projects", self.create_project),
            ("POST", r"/projects/(\d+)/invitations", self.invite),
            ("POST", r"/projects/(\d+)/archive", self.archive),
            ("POST", r"/invitations/(\d+)/accept", self.accept),
            ("POST", r"/invitations/(\d+)/decline", self.decline),
            ("POST", r"/invitations/(\d+)/revoke", self.revoke),
            ("POST", r"/memberships/(\d+)/role", self.change_role),
            ("POST", r"/memberships/(\d+)/remove", self.remove_member),
        ]
        self.reset()

    def flag(self, bug):
        return bug not in self.fixed

    # storage

    def reset(self):
        self.rows = {kind: {row["id"]: dict(row) for row in rows} for kind, rows in seed().items()}
        self.counters = {kind: max(rows, default=0) for kind, rows in self.rows.items()}
        self.activity = []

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

    def manages(self, user, project):
        return project["owner_id"] == user["id"] or user["role"] == "admin"

    # calls

    def create_project(self, user, body):
        limit = int_field(body, "limit")
        if limit < 1:
            raise Refused(400, "limit must be at least 1")
        project = self.add("project", status="active", limit=limit, seats=limit, owner_id=user["id"])
        return 201, project

    def invite(self, user, body, project_id):
        project = self.get("project", project_id)
        invitee = self.ref(body, "user_id", "user")
        role = word_field(body, "role", ROLES)
        if not self.manages(user, project):
            raise Refused(403, "only the owner can invite")
        if project["status"] == "archived":
            raise Refused(409, "project is archived")
        if invitee["id"] == project["owner_id"]:
            raise Refused(409, "the owner is already in the project")
        if user["role"] != "admin" or not self.flag("b5"):
            if project["seats"] < 1:
                raise Refused(409, "no seats left")
        project["seats"] -= 1
        invitation = self.add(
            "invitation",
            status="pending",
            role=role,
            project_id=project["id"],
            user_id=invitee["id"],
        )
        return 201, invitation

    def accept(self, user, body, invitation_id):
        invitation = self.get("invitation", invitation_id)
        if invitation["user_id"] != user["id"]:
            raise Refused(403, "not your invitation")
        if invitation["status"] != "pending":
            raise Refused(409, "invitation is not pending")
        project = self.get("project", invitation["project_id"])
        if project["status"] == "archived" and not self.flag("b4"):
            raise Refused(409, "project is archived")
        invitation["status"] = "accepted"
        membership = self.add(
            "membership",
            status="active",
            role=invitation["role"],
            project_id=project["id"],
            user_id=user["id"],
        )
        return 201, membership

    def decline(self, user, body, invitation_id):
        invitation = self.get("invitation", invitation_id)
        if invitation["user_id"] != user["id"]:
            raise Refused(403, "not your invitation")
        if invitation["status"] != "pending":
            reasons = {
                "accepted": "invitation was already accepted",
                "declined": "invitation was already declined",
            }
            if not self.flag("b1"):
                reasons["revoked"] = "invitation was revoked"
            raise Refused(409, reasons[invitation["status"]])
        invitation["status"] = "declined"
        self.get("project", invitation["project_id"])["seats"] += 1
        return 200, invitation

    def revoke(self, user, body, invitation_id):
        invitation = self.get("invitation", invitation_id)
        project = self.get("project", invitation["project_id"])
        allowed = self.manages(user, project)
        if self.flag("b3"):
            allowed = allowed or invitation["user_id"] == user["id"]
        if not allowed:
            raise Refused(403, "only the owner can revoke")
        if invitation["status"] != "pending":
            raise Refused(409, "invitation is not pending")
        invitation["status"] = "revoked"
        project["seats"] += 1
        return 200, invitation

    def change_role(self, user, body, membership_id):
        membership = self.get("membership", membership_id)
        role = word_field(body, "role", ROLES)
        project = self.get("project", membership["project_id"])
        if not self.manages(user, project):
            raise Refused(403, "only the owner can change roles")
        if membership["status"] != "active":
            raise Refused(409, "membership was removed")
        step = RANK[role] - RANK[membership["role"]]
        if step or self.flag("b2"):
            self.activity.append(f"user {user['id']} {VERBS[step]} membership {membership['id']}")
        membership["role"] = role
        return 200, membership

    def remove_member(self, user, body, membership_id):
        membership = self.get("membership", membership_id)
        project = self.get("project", membership["project_id"])
        leaving = membership["user_id"] == user["id"]
        if not leaving and not self.manages(user, project):
            raise Refused(403, "only the owner can remove members")
        if leaving and self.flag("b6"):
            membership["status"] = "removed"
            project["seats"] += 1
            return 200, membership
        if membership["status"] != "active":
            raise Refused(409, "membership was already removed")
        membership["status"] = "removed"
        project["seats"] += 1
        return 200, membership

    def archive(self, user, body, project_id):
        project = self.get("project", project_id)
        if not self.manages(user, project):
            raise Refused(403, "only the owner can archive")
        if project["status"] == "archived":
            raise Refused(409, "project is already archived")
        project["status"] = "archived"
        return 200, project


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
    server.app = Workspace(fixed)
    return server


def main():
    parser = argparse.ArgumentParser(description="Run the workspace service.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--fix", default="", help="comma-separated ids to switch off")
    args = parser.parse_args()
    fixed = frozenset(part for part in args.fix.split(",") if part)
    server = make_server(args.port, fixed)
    print(f"workspace listening on http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()


if __name__ == "__main__":
    main()
