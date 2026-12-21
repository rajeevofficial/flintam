"""Checks for the sample services in flint/bench/services.

For each service: reset is repeatable; with every bug switched off the service
follows the rules in its true.flint (checked by a small reference interpreter
on random call sequences); and every listed bug shows on a short sequence of
calls and goes away when that bug alone is switched off.
"""

import importlib
import json
import random
import re
import threading
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SERVICES_DIR = Path(__file__).resolve().parents[1] / "src" / "flint" / "bench" / "services"
SERVICES = ("shop", "booking", "workspace")


# ---------------------------------------------------------------- running

class Running:
    def __init__(self, name, fixed=frozenset()):
        module = importlib.import_module(f"flint.bench.services.{name}.app")
        self.server = module.make_server(0, frozenset(fixed))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def call(self, method, path, user=None, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        if user is not None:
            request.add_header("X-User", str(user))
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def config(name):
    return tomllib.loads((SERVICES_DIR / name / "flint.toml").read_text())


def read_all(service, cfg):
    state = {}
    for kind, rec in cfg["records"].items():
        method, path = rec["list"].split()
        code, rows = service.call(method, path, user=1)
        assert code == 200
        state[kind] = {row["id"]: row for row in rows}
    return state


def bug_ids(name):
    return [bug["id"] for bug in json.loads((SERVICES_DIR / name / "bugs.json").read_text())]


# ---------------------------------------------------------------- true.flint

def split_top(text, sep=","):
    parts, depth, current = [], 0, ""
    for ch in text:
        if ch in "({":
            depth += 1
        elif ch in ")}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current.strip())
    return parts


TEST = re.compile(r"^(\S+)\s*(is not none|is none|!=|<=|>=|=|<|>|in\b)\s*(.*)$")


def parse_flint(text):
    records, calls, expects = {}, {}, []
    record = call = None
    for raw in text.splitlines():
        line = raw.split("--", 1)[0].strip()
        if not line or line.startswith("world "):
            continue
        if line.startswith("record "):
            record, call = line.split()[1], None
            records[record] = {}
        elif line.startswith("call "):
            match = re.fullmatch(r"call (\w+)\((.*)\) as user (\w+)", line)
            call, record = match.group(1), None
            args = [(t, a) for t, a in re.findall(r"(\{[^}]*\}|\w+)\s+(\w+)", match.group(2))]
            calls[call] = {"args": args, "user": match.group(3), "cases": []}
        elif line.startswith("expect "):
            expects.append(parse_test(line[len("expect "):]))
        elif line.startswith("case ") or line.startswith("else"):
            head, outcome = line.split("->", 1)
            cond = None if head.strip() == "else" else [parse_test(t) for t in head[5:].split(" and ")]
            calls[call]["cases"].append((cond, split_top(outcome.strip()), line))
        else:
            name, rest = line.split(None, 1)
            rest = rest.strip()
            if rest.startswith("{"):
                records[record][name] = ("word", {w.strip() for w in rest.strip("{}").split(",")})
            elif rest.startswith("->"):
                records[record][name] = ("ref", rest[2:].strip())
            else:
                records[record][name] = (rest, None)
    return records, calls, expects


def parse_test(text):
    match = TEST.match(text.strip())
    assert match, text
    return match.group(1), match.group(2), match.group(3).strip()


class Model:
    """A reference interpreter for the rule language, over a copy of the state."""

    def __init__(self, records, state):
        self.records = records
        self.state = {kind: {i: dict(row) for i, row in rows.items()} for kind, rows in state.items()}

    def value(self, token, env):
        token = token.strip()
        if re.fullmatch(r"-?\d+", token):
            return int(token)
        if token in ("true", "false"):
            return token == "true"
        if token == "none":
            return None
        if token.startswith("{"):
            return {w.strip() for w in token.strip("{}").split(",")}
        if token.split(".")[0] in env:
            return self.path(token, env)
        return token

    def path(self, token, env):
        parts = token.split(".")
        assert len(parts) <= 3, token
        value = env[parts[0]]
        for field in parts[1:]:
            if value is None:
                return None
            kind, ident = value
            spec = self.records[kind][field]
            row = self.state[kind][ident]
            if spec[0] == "ref":
                ref = row[field + "_id"]
                value = None if ref is None else (spec[1], ref)
            else:
                value = row[field]
        return value

    def test(self, test, env):
        left, op, right = test
        a = self.path(left, env)
        if op == "is none":
            return a is None
        if op == "is not none":
            return a is not None
        b = self.value(right, env)
        if op == "=":
            return a == b
        if op == "!=":
            return a != b
        if op == "in":
            return a in b
        if a is None or b is None:
            return False
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]

    def target(self, token, env):
        parts = token.split(".")
        holder = self.path(".".join(parts[:-1]), env)
        kind, ident = holder
        return self.state[kind][ident], parts[-1], self.records[kind][parts[-1]]

    def store(self, spec, value):
        if spec[0] == "ref":
            return None if value is None else value[1]
        return value

    def apply(self, effect, env):
        if effect.startswith("new "):
            match = re.fullmatch(r"new (\w+)\((.*)\)", effect)
            kind = match.group(1)
            row = {"id": max(self.state[kind], default=0) + 1}
            for field, spec in self.records[kind].items():
                row[field + "_id" if spec[0] == "ref" else field] = None
            for item in split_top(match.group(2)):
                field, token = (s.strip() for s in item.split("=", 1))
                spec = self.records[kind][field]
                row[field + "_id" if spec[0] == "ref" else field] = self.store(spec, self.value(token, env))
            self.state[kind][row["id"]] = row
            return row
        if effect.startswith("delete "):
            kind, ident = env[effect.split()[1]]
            del self.state[kind][ident]
            return None
        match = re.fullmatch(r"(\S+)\s*(\+=|-=|=)\s*(.+)", effect)
        row, field, spec = self.target(match.group(1), env)
        value = self.value(match.group(3), env)
        key = field + "_id" if spec[0] == "ref" else field
        if match.group(2) == "=":
            row[key] = self.store(spec, value)
        elif match.group(2) == "+=":
            row[key] += value
        else:
            row[key] -= value
        return None

    def run(self, call, env):
        for index, (cond, outcome, _) in enumerate(call["cases"]):
            if cond is None or all(self.test(t, env) for t in cond):
                code = int(outcome[0])
                created = None
                for effect in outcome[1:]:
                    row = self.apply(effect, env)
                    created = created or row
                return index, code, created
        raise AssertionError("no case matched")

    def holds(self, expect):
        left, op, right = expect
        kind = left.split(".")[0]
        for ident in self.state[kind]:
            if not self.test(expect, {kind: (kind, ident)}):
                return False
        return True


def load_rules(name):
    return parse_flint((SERVICES_DIR / name / "true.flint").read_text())


# ---------------------------------------------------------------- OpenAPI

def check_schema(schema, value, spec, where="body"):
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[1]
        return check_schema(spec["components"]["schemas"][name], value, spec, where)
    if value is None:
        assert schema.get("nullable"), f"{where}: null not allowed"
        return
    kind = schema.get("type")
    if kind == "object":
        assert isinstance(value, dict), f"{where}: not an object"
        for key in schema.get("required", []):
            assert key in value, f"{where}: missing {key}"
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(props)
            assert not extra, f"{where}: unexpected {sorted(extra)}"
        for key, sub in props.items():
            if key in value:
                check_schema(sub, value[key], spec, f"{where}.{key}")
    elif kind == "array":
        assert isinstance(value, list), f"{where}: not a list"
        for i, item in enumerate(value):
            check_schema(schema["items"], item, spec, f"{where}[{i}]")
    elif kind == "integer":
        assert isinstance(value, int) and not isinstance(value, bool), f"{where}: not an integer"
    elif kind == "boolean":
        assert isinstance(value, bool), f"{where}: not a boolean"
    elif kind == "string":
        assert isinstance(value, str), f"{where}: not a string"
    if "enum" in schema:
        assert value in schema["enum"], f"{where}: {value!r} not in enum"


def find_operation(spec, method, path):
    for template, ops in spec["paths"].items():
        pattern = re.sub(r"\{\w+\}", r"\\d+", template)
        if re.fullmatch(pattern, path) and method.lower() in ops:
            return ops[method.lower()]
    raise AssertionError(f"{method} {path} is not described")


def conforms(spec, method, path, code, body):
    operation = find_operation(spec, method, path)
    response = operation["responses"].get(str(code))
    if response is None:
        return False
    try:
        check_schema(response["content"]["application/json"]["schema"], body, spec)
    except AssertionError:
        return False
    return True


def load_spec(name):
    return json.loads((SERVICES_DIR / name / "openapi.json").read_text())


# ---------------------------------------------------------------- tests: files

@pytest.mark.parametrize("name", SERVICES)
def test_files_agree(name):
    records, calls, expects = load_rules(name)
    cfg = config(name)
    spec = load_spec(name)
    bugs = json.loads((SERVICES_DIR / name / "bugs.json").read_text())
    assert "user" in records and records["user"]["role"][0] == "word"
    assert 3 <= len(records) <= 5
    assert 6 <= len(calls) <= 10
    assert set(cfg["records"]) == set(records)
    assert set(cfg["calls"]) == set(calls)
    assert expects
    op_ids = {op["operationId"] for ops in spec["paths"].values() for op in ops.values()}
    assert set(calls) <= op_ids
    for kind in records:
        assert f"get_{kind}" in op_ids
    assert len(bugs) == 6
    assert sorted(b["type"] for b in bugs) == ["crash"] * 2 + ["exception"] * 2 + ["invariant"] * 2
    assert {b["call"] for b in bugs} <= set(calls)
    assert len({b["call"] for b in bugs}) == 6
    for kind, field in ((k, f) for k, fs in records.items() for f in fs):
        assert field not in ("id",)
    for call_name, entry in cfg["calls"].items():
        arg_names = {a for _, a in calls[call_name]["args"]}
        placeholders = set(re.findall(r"\{(\w+)\}", entry["request"]))
        assert placeholders | set(entry.get("body", {}).values()) == arg_names


# ---------------------------------------------------------------- tests: reset

@pytest.mark.parametrize("name", SERVICES)
def test_reset_is_repeatable(name):
    cfg = config(name)
    with Running(name) as service:
        assert service.call("POST", "/__reset")[0] == 200
        first = read_all(service, cfg)
        reads = {
            (kind, ident): service.call("GET", cfg["records"][kind]["read"].split()[1].replace("{id}", str(ident)), user=1)
            for kind, rows in first.items() for ident in rows
        }
        rng = random.Random(7)
        for _ in range(40):
            random_call(service, name, cfg, rng, first)
        assert read_all(service, cfg) != first
        assert service.call("POST", "/__reset")[0] == 200
        assert read_all(service, cfg) == first
        for (kind, ident), result in reads.items():
            path = cfg["records"][kind]["read"].split()[1].replace("{id}", str(ident))
            assert service.call("GET", path, user=1) == result


@pytest.mark.parametrize("name", SERVICES)
def test_unknown_user_is_refused(name):
    cfg = config(name)
    with Running(name) as service:
        kind = next(iter(cfg["records"]))
        path = cfg["records"][kind]["list"].split()[1]
        assert service.call("GET", path)[0] == 401
        assert service.call("GET", path, user=999)[0] == 401
        assert service.call("GET", path, user=1)[0] == 200


# ---------------------------------------------------------------- tests: true rules

def build_request(cfg, call_name, args):
    method, path = cfg["calls"][call_name]["request"].split()
    for name, value in args.items():
        path = path.replace("{" + name + "}", str(value[1] if isinstance(value, tuple) else value))
    body = None
    if "body" in cfg["calls"][call_name]:
        body = {}
        for key, name in cfg["calls"][call_name]["body"].items():
            value = args[name]
            body[key] = value[1] if isinstance(value, tuple) else value
    return method, path, body


def random_args(call, records, state, rng):
    args = {}
    for kind, name in call["args"]:
        if kind in records:
            args[name] = (kind, rng.choice(sorted(state[kind])))
        elif kind == "int":
            args[name] = rng.choice([-1, 0, 1, 1, 2, 3])
        elif kind == "bool":
            args[name] = rng.choice([True, False])
        else:
            args[name] = rng.choice(sorted(w.strip() for w in kind.strip("{}").split(",")))
    return args


def pick_user(args, records, state, rng):
    """Mostly a random user; often a user the arguments point to, so owner-only rules get exercised."""
    linked = []
    for value in args.values():
        if isinstance(value, tuple):
            kind, ident = value
            for field, spec in records[kind].items():
                if spec == ("ref", "user") and state[kind][ident][field + "_id"] is not None:
                    linked.append(state[kind][ident][field + "_id"])
    if linked and rng.random() < 0.5:
        return rng.choice(linked)
    return rng.choice(sorted(state["user"]))


def random_call(service, name, cfg, rng, state):
    records, calls, _ = load_rules(name)
    call_name = rng.choice(sorted(calls))
    args = random_args(calls[call_name], records, state, rng)
    user = rng.choice(sorted(state["user"]))
    method, path, body = build_request(cfg, call_name, args)
    return service.call(method, path, user=user, body=body)


@pytest.mark.parametrize("name", SERVICES)
def test_fixed_service_follows_true_rules(name):
    records, calls, expects = load_rules(name)
    cfg = config(name)
    spec = load_spec(name)
    hit = set()
    with Running(name, fixed=bug_ids(name)) as service:
        for seed in range(12):
            rng = random.Random(seed)
            service.call("POST", "/__reset")
            state = read_all(service, cfg)
            for step in range(150):
                call_name = rng.choice(sorted(calls))
                call = calls[call_name]
                args = random_args(call, records, state, rng)
                user = pick_user(args, records, state, rng)
                env = dict(args)
                env[call["user"]] = ("user", user)
                model = Model(records, state)
                index, code, created = model.run(call, env)
                hit.add((call_name, index))
                method, path, body = build_request(cfg, call_name, args)
                got_code, got_body = service.call(method, path, user=user, body=body)
                where = f"seed {seed} step {step}: {call_name} {args} as user {user}"
                assert got_code == code, f"{where}: expected {code}, got {got_code} {got_body}"
                assert conforms(spec, method, path, got_code, got_body), where
                if code < 300:
                    if created is not None:
                        assert got_body == created, where
                    else:
                        first = next(a for k, a in call["args"] if k in records)
                        kind, ident = args[first]
                        assert got_body == model.state[kind][ident], where
                else:
                    assert set(got_body) == {"error"}, where
                state = read_all(service, cfg)
                assert state == model.state, where
                for expect in expects:
                    assert Model(records, state).holds(expect), f"{where}: {expect}"
    every_case = {(c, i) for c, call in calls.items() for i in range(len(call["cases"]))}
    missed = sorted(every_case - hit)
    assert not missed, f"cases never reached: {missed}"


# ---------------------------------------------------------------- tests: bugs

def run_steps(name, fixed, steps):
    cfg = config(name)
    with Running(name, fixed=fixed) as service:
        service.call("POST", "/__reset")
        results = []
        for user, method, path, body in steps:
            results.append((method, path) + service.call(method, path, user=user, body=body))
        return results, read_all(service, cfg)


def broken_expects(name, state):
    records, _, expects = load_rules(name)
    model = Model(records, state)
    return [e for e in expects if not model.holds(e)]


# Each entry: service, bug id, calls (user, method, path, body).
BUG_SEQUENCES = {
    ("shop", "b1"): [
        (3, "POST", "/products/1/active", {"active": False}),
        (1, "POST", "/orders/1/pay", None),
    ],
    ("shop", "b2"): [
        (1, "POST", "/orders/1/cancel", None),
        (3, "POST", "/orders/1/refund", None),
    ],
    ("shop", "b3"): [
        (1, "POST", "/orders/1/coupon", {"coupon_id": 2}),
    ],
    ("shop", "b4"): [
        (1, "POST", "/orders/1/cancel", None),
        (3, "POST", "/orders/1/ship", None),
    ],
    ("shop", "b5"): [
        (1, "POST", "/orders", {"product_id": 2, "qty": 3}),
    ],
    ("shop", "b6"): [
        (2, "POST", "/orders/1/cancel", None),
    ],
    ("booking", "b1"): [
        (1, "POST", "/holds", {"seat_id": 2}),
        (1, "POST", "/holds/4/claim", None),
    ],
    ("booking", "b2"): [
        (2, "POST", "/holds/2/release", None),
    ],
    ("booking", "b3"): [
        (4, "POST", "/shows/2/close", None),
        (1, "POST", "/holds", {"seat_id": 4}),
    ],
    ("booking", "b4"): [
        (4, "POST", "/holds/1/confirm", None),
    ],
    ("booking", "b5"): [
        (4, "POST", "/holds/3/cancel", None),
        (4, "POST", "/holds/3/cancel", None),
        (1, "POST", "/holds/1/release", None),
    ],
    ("booking", "b6"): [
        (1, "POST", "/holds", {"seat_id": 4}),
        (1, "POST", "/holds/4/place", None),
        (2, "POST", "/holds", {"seat_id": 4}),
        (2, "POST", "/holds/5/place", None),
    ],
    ("workspace", "b1"): [
        (4, "POST", "/invitations/4/decline", None),
    ],
    ("workspace", "b2"): [
        (1, "POST", "/memberships/1/role", {"role": "editor"}),
    ],
    ("workspace", "b3"): [
        (3, "POST", "/invitations/1/revoke", None),
    ],
    ("workspace", "b4"): [
        (2, "POST", "/projects/3/archive", None),
        (4, "POST", "/invitations/3/accept", None),
    ],
    ("workspace", "b5"): [
        (5, "POST", "/projects/2/invitations", {"user_id": 4, "role": "viewer"}),
    ],
    ("workspace", "b6"): [
        (3, "POST", "/memberships/2/remove", None),
        (3, "POST", "/memberships/2/remove", None),
    ],
}


def test_every_bug_has_a_sequence():
    listed = {(name, bug) for name in SERVICES for bug in bug_ids(name)}
    assert listed == set(BUG_SEQUENCES)
    for steps in BUG_SEQUENCES.values():
        assert 1 <= len(steps) <= 6


@pytest.mark.parametrize("name,bug", sorted(BUG_SEQUENCES))
def test_bug_shows_and_fix_removes_it(name, bug):
    steps = BUG_SEQUENCES[(name, bug)]
    kind = {b["id"]: b for b in json.loads((SERVICES_DIR / name / "bugs.json").read_text())}[bug]["type"]
    spec = load_spec(name)
    buggy, buggy_state = run_steps(name, frozenset(), steps)
    fixed, fixed_state = run_steps(name, frozenset({bug}), steps)
    assert (buggy, buggy_state) != (fixed, fixed_state)
    # With the bug fixed, every response follows the description and no expect breaks.
    for method, path, code, body in fixed:
        assert code < 500 and conforms(spec, method, path, code, body)
    assert broken_expects(name, fixed_state) == []
    if kind == "crash":
        assert any(code >= 500 or not conforms(spec, method, path, code, body)
                   for method, path, code, body in buggy)
    elif kind == "exception":
        assert all(code < 500 and conforms(spec, method, path, code, body)
                   for method, path, code, body in buggy)
        assert [r[2] for r in buggy] != [r[2] for r in fixed]
    else:
        assert all(code < 500 for _, _, code, _ in buggy)
        assert broken_expects(name, buggy_state)


@pytest.mark.parametrize("name", SERVICES)
def test_all_fixed_matches_rules_on_bug_sequences(name):
    """With every bug fixed, the bug sequences also follow the true rules."""
    records, calls, _ = load_rules(name)
    cfg = config(name)
    patterns = {}
    for call_name, entry in cfg["calls"].items():
        method, template = entry["request"].split()
        names = re.findall(r"\{(\w+)\}", template)
        patterns[call_name] = (method, re.compile(re.sub(r"\{\w+\}", r"(\\d+)", template) + "$"), names)
    with Running(name, fixed=bug_ids(name)) as service:
        for (svc, bug), steps in BUG_SEQUENCES.items():
            if svc != name:
                continue
            service.call("POST", "/__reset")
            state = read_all(service, cfg)
            for user, method, path, body in steps:
                call_name, args = None, {}
                for candidate, (verb, pattern, names) in patterns.items():
                    match = pattern.fullmatch(path)
                    if verb == method and match:
                        call_name = candidate
                        types = {a: t for t, a in calls[candidate]["args"]}
                        for arg, value in zip(names, match.groups()):
                            args[arg] = (types[arg], int(value))
                        for key, arg in cfg["calls"][candidate].get("body", {}).items():
                            value = body[key]
                            args[arg] = (types[arg], value) if types[arg] in records else value
                assert call_name, path
                env = dict(args)
                env[calls[call_name]["user"]] = ("user", user)
                model = Model(records, state)
                _, code, _ = model.run(calls[call_name], env)
                got, _ = service.call(method, path, user=user, body=body)
                assert got == code, f"{bug}: {path}"
                state = read_all(service, cfg)
                assert state == model.state, f"{bug}: {path}"
