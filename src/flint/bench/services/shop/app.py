"""Shop: products with stock, coupons, and orders that are paid, shipped,
cancelled or refunded.

Run it with ``python app.py --port 8000``.
"""

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLURALS = {"user": "users", "product": "products", "coupon": "coupons", "order": "orders"}


def seed():
    return {
        "user": [
            {"id": 1, "role": "customer"},
            {"id": 2, "role": "customer"},
            {"id": 3, "role": "staff"},
        ],
        "product": [
            {"id": 1, "stock": 5, "active": True},
            {"id": 2, "stock": 2, "active": True},
            {"id": 3, "stock": 4, "active": False},
        ],
        "coupon": [
            {"id": 1, "uses_left": 2},
            {"id": 2, "uses_left": 0},
        ],
        "order": [
            {"id": 1, "status": "unpaid", "items": 1, "product_id": 1, "customer_id": 1, "coupon_id": None},
            {"id": 2, "status": "paid", "items": 1, "product_id": 2, "customer_id": 2, "coupon_id": None},
            {"id": 3, "status": "shipped", "items": 2, "product_id": 1, "customer_id": 1, "coupon_id": None},
            {"id": 4, "status": "unpaid", "items": 1, "product_id": 1, "customer_id": 2, "coupon_id": 1},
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


def bool_field(body, key):
    value = body.get(key)
    if not isinstance(value, bool):
        raise Refused(400, f"{key} must be true or false")
    return value


class Shop:
    def __init__(self, fixed=frozenset()):
        self.fixed = frozenset(fixed)
        self.lock = threading.Lock()
        self.routes = [
            ("POST", r"/orders", self.create_order),
            ("POST", r"/orders/(\d+)/coupon", self.apply_coupon),
            ("POST", r"/orders/(\d+)/pay", self.pay),
            ("POST", r"/orders/(\d+)/ship", self.ship),
            ("POST", r"/orders/(\d+)/cancel", self.cancel),
            ("POST", r"/orders/(\d+)/refund", self.refund),
            ("POST", r"/products/(\d+)/restock", self.restock),
            ("POST", r"/products/(\d+)/active", self.set_active),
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

    # calls

    def create_order(self, user, body):
        product = self.ref(body, "product_id", "product")
        qty = int_field(body, "qty")
        if qty < 1:
            raise Refused(400, "qty must be at least 1")
        if not product["active"]:
            raise Refused(409, "product is not for sale")
        if self.flag("b5"):
            in_stock = product["stock"] > 0
        else:
            in_stock = product["stock"] >= qty
        if not in_stock:
            raise Refused(409, "not enough stock")
        product["stock"] -= qty
        order = self.add(
            "order",
            status="unpaid",
            items=qty,
            product_id=product["id"],
            customer_id=user["id"],
            coupon_id=None,
        )
        return 201, order

    def apply_coupon(self, user, body, order_id):
        order = self.get("order", order_id)
        coupon = self.ref(body, "coupon_id", "coupon")
        if order["customer_id"] != user["id"]:
            raise Refused(403, "not your order")
        if order["status"] != "unpaid":
            raise Refused(409, "order is no longer open")
        if order["coupon_id"] is not None:
            raise Refused(409, "order already has a coupon")
        if self.flag("b3"):
            used_up = coupon["uses_left"] < 0
        else:
            used_up = coupon["uses_left"] <= 0
        if used_up:
            raise Refused(409, "coupon is used up")
        coupon["uses_left"] -= 1
        order["coupon_id"] = coupon["id"]
        return 200, order

    def pay(self, user, body, order_id):
        order = self.get("order", order_id)
        if order["customer_id"] != user["id"]:
            raise Refused(403, "not your order")
        if order["status"] != "unpaid":
            raise Refused(409, "order is not awaiting payment")
        product = self.get("product", order["product_id"])
        if not product["active"]:
            label = product["name"] if self.flag("b1") else f"product {product['id']}"
            raise Refused(409, f"{label} is no longer sold")
        order["status"] = "paid"
        return 200, order

    def ship(self, user, body, order_id):
        order = self.get("order", order_id)
        if user["role"] != "staff":
            raise Refused(403, "staff only")
        if self.flag("b4"):
            blocked = order["status"] in ("unpaid", "shipped")
        else:
            blocked = order["status"] != "paid"
        if blocked:
            raise Refused(409, "order cannot be shipped")
        order["status"] = "shipped"
        return 200, order

    def cancel(self, user, body, order_id):
        order = self.get("order", order_id)
        is_owner = order["customer_id"] == user["id"]
        if user["role"] == "customer" and not is_owner and not self.flag("b6"):
            raise Refused(403, "not your order")
        if order["status"] != "unpaid":
            raise Refused(409, "only unpaid orders can be cancelled")
        order["status"] = "cancelled"
        self.get("product", order["product_id"])["stock"] += order["items"]
        if order["coupon_id"] is not None:
            self.get("coupon", order["coupon_id"])["uses_left"] += 1
        return 200, order

    def refund(self, user, body, order_id):
        order = self.get("order", order_id)
        if user["role"] != "staff":
            raise Refused(403, "staff only")
        if order["status"] != "paid":
            reasons = {
                "unpaid": "order was never paid",
                "shipped": "order has already shipped",
                "refunded": "order was already refunded",
            }
            if not self.flag("b2"):
                reasons["cancelled"] = "order was cancelled"
            raise Refused(409, reasons[order["status"]])
        order["status"] = "refunded"
        self.get("product", order["product_id"])["stock"] += order["items"]
        return 200, order

    def restock(self, user, body, product_id):
        product = self.get("product", product_id)
        n = int_field(body, "n")
        if user["role"] != "staff":
            raise Refused(403, "staff only")
        if n < 1:
            raise Refused(400, "n must be at least 1")
        product["stock"] += n
        return 200, product

    def set_active(self, user, body, product_id):
        product = self.get("product", product_id)
        active = bool_field(body, "active")
        if user["role"] != "staff":
            raise Refused(403, "staff only")
        product["active"] = active
        return 200, product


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
    server.app = Shop(fixed)
    return server


def main():
    parser = argparse.ArgumentParser(description="Run the shop service.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--fix", default="", help="comma-separated ids to switch off")
    args = parser.parse_args()
    fixed = frozenset(part for part in args.fix.split(",") if part)
    server = make_server(args.port, fixed)
    print(f"shop listening on http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()


if __name__ == "__main__":
    main()
