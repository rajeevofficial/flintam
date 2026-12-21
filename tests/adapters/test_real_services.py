"""What learning real services needed: per-user tokens and reads, wrapped records, fixed and
unique values, one-element lists, namespaced schemas, PUT creates."""

import json

import pytest

from flint.adapters import http
from flint.adapters.config import ConfigError, load_config
from flint.adapters.draft import draft_config
from flint.adapters.http import HttpAdapter
from flint.records.lang import parse_schema
from flint.records.schema import Call

SCHEMA = """world tasks

record user
  role {admin, viewer}
record project
  archived bool
  owner -> user

call create_project() as user u

call add(project p) as user u
"""

TOML = """[service]
name = "tasks"
base = "http://127.0.0.1:1"
reset = "POST /__reset"
allow = ["GET /*", "POST /*", "PUT /*"]

[identity]
scheme = "token"
tokens = { 1 = "T_ONE", 2 = "T_TWO" }
roles = { 1 = "admin", 2 = "viewer" }

[records.project]
read = "GET /projects/{id}"
list = "GET /projects"

[calls.create_project]
request = "PUT /projects"
fixed = { title = "flint", email = "flint{n}@example.test" }
creates = "project"

[calls.add]
request = "POST /bulk"
body = { ids = "[p]" }
"""


@pytest.fixture
def service(tmp_path, monkeypatch):
    """A service where each user sees only their own projects, wrapped in {"data": ...}."""
    (tmp_path / "flint.toml").write_text(TOML)
    (tmp_path / "schema.flint").write_text(SCHEMA)
    monkeypatch.setenv("T_ONE", "one-secret")
    monkeypatch.setenv("T_TWO", "two-secret")
    projects = {1: {"id": 1, "archived": False, "owner": {"id": 1}},
                2: {"id": 2, "archived": True, "owner_id": 2}}
    whose = {1: 1, 2: 2}
    sent = []

    def transport(method, url, headers, data):
        path = "/" + url.split("/", 3)[3]
        who = {"token one-secret": 1, "token two-secret": 2}.get(headers.get("Authorization"))
        sent.append((method, path, who, json.loads(data) if data else None))
        if method == "GET" and path == "/projects":
            return 200, json.dumps({"data": {"results": [p for i, p in projects.items()
                                                         if whose[i] == who]}}).encode()
        if method == "GET" and path.startswith("/projects/"):
            ident = int(path.rsplit("/", 1)[1])
            if whose.get(ident) != who:
                return 403, b""
            return 200, json.dumps({"data": projects[ident]}).encode()
        if method == "PUT" and path == "/projects":
            return 201, json.dumps({"data": {"id": 3, "archived": False, "owner_id": who}}).encode()
        return 200, b"{}"

    monkeypatch.setattr(http, "TRANSPORT", transport)
    config = load_config(tmp_path)
    return HttpAdapter(config, parse_schema(SCHEMA)), sent


def test_users_come_from_the_tokens_with_their_roles(service):
    a, sent = service
    assert a.list("user") == [1, 2]
    assert a.read(("user", 1)) == {"role": "admin"}
    assert a.read(("user", 2)) == {"role": "viewer"}
    assert a.read(("user", 3)) is None
    assert not sent  # no request: the tokens say who the users are


def test_every_users_records_are_listed_and_read(service):
    a, sent = service
    assert a.list("project") == [1, 2]
    assert a.read(("project", 2)) == {"archived": True, "owner": 2}  # hidden from user 1
    assert [who for m, p, who, _ in sent if p == "/projects/2"] == [1, 2]


def test_a_wrapped_record_is_created_and_read(service):
    a, _ = service
    out = a.call(Call("create_project", (), 2))
    assert out.code == 201 and out.created == ("project", 3)
    assert a.read(("project", 1)) == {"archived": False, "owner": 1}


def test_fixed_values_are_sent_and_n_is_new_every_call(service):
    a, sent = service
    a.call(Call("create_project", (), 1))
    a.call(Call("create_project", (), 1))
    bodies = [body for m, p, who, body in sent if m == "PUT"]
    assert [b["title"] for b in bodies] == ["flint", "flint"]
    assert bodies[0]["email"] != bodies[1]["email"]
    assert all(b["email"].startswith("flint") and b["email"].endswith("@example.test") for b in bodies)


def test_an_argument_in_brackets_is_sent_as_a_one_element_list(service):
    a, sent = service
    a.call(Call("add", (("p", 2),), 1))
    assert sent[-1][3] == {"ids": [2]}


def test_roles_must_name_every_token(tmp_path, monkeypatch):
    (tmp_path / "flint.toml").write_text(TOML.replace('roles = { 1 = "admin", 2 = "viewer" }',
                                                      'roles = { 1 = "admin" }'))
    (tmp_path / "schema.flint").write_text(SCHEMA)
    with pytest.raises(ConfigError, match="record user"):
        HttpAdapter(load_config(tmp_path), parse_schema(SCHEMA))


def test_roles_need_user_ids(tmp_path):
    (tmp_path / "flint.toml").write_text(TOML.replace('roles = { 1 = "admin"', 'roles = { x = "admin"'))
    with pytest.raises(ConfigError, match="not a user id"):
        load_config(tmp_path)


SWAGGER_LIKE = {
    "openapi": "3.0.0",
    "paths": {
        "/projects": {
            "get": {"responses": {"200": {"description": "ok"}}},
            "put": {"requestBody": {"content": {"application/json": {"schema": {
                        "$ref": "#/components/schemas/models.Project"}}}},
                    "responses": {"201": {"content": {"application/json": {"schema": {
                        "$ref": "#/components/schemas/models.Project"}}}}}},
        },
        "/projects/{id}": {
            "get": {"responses": {"200": {"description": "ok"}}},
            "post": {"requestBody": {"content": {"application/json": {"schema": {
                         "$ref": "#/components/schemas/models.Project"}}}},
                     "responses": {"200": {"content": {"application/json": {"schema": {
                         "$ref": "#/components/schemas/models.Project"}}}}}},
        },
        "/projects/{id}/tasks": {
            "put": {"responses": {"201": {"content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/models.Task"}}}}}},
        },
        "/tasks": {"get": {"responses": {"200": {"description": "ok"}}}},
        "/tasks/{id}": {"get": {"responses": {"200": {"description": "ok"}}}},
        "/user": {"get": {"responses": {"200": {"description": "ok"}}}},
    },
    "components": {"schemas": {
        "models.Project": {"properties": {"id": {"type": "integer"}, "title": {"type": "string"},
                                          "archived": {"type": "boolean"}}},
        "models.Task": {"properties": {"id": {"type": "integer"}, "done": {"type": "boolean"},
                                       "project_id": {"type": "integer"},
                                       "owner": {"$ref": "#/components/schemas/user.User"}}},
        "user.User": {"properties": {"id": {"type": "integer"}, "username": {"type": "string"}}},
    }},
}


def test_the_draft_reads_namespaced_schemas_and_creates_with_put():
    toml, schema = draft_config(SWAGGER_LIKE, "tasks")
    assert "record project" in schema and "record task" in schema and "models." not in schema
    assert "owner -> user" in schema and "project -> project" in schema
    assert '[records.project]\nread = "GET /projects/{id}"' in toml
    create = toml.split("[calls.put_projects]")[1].split("[calls.")[0]
    assert 'fixed = { title = "flint" }' in create and 'creates = "project"' in create
    assert 'request = "PUT /projects/{p}/tasks"\ncreates = "task"' in toml
    update = toml.split("[calls.post_projects_id]")[1].split("[calls.")[0]
    assert "creates" not in update  # a POST to one record changes it, it creates nothing


def test_the_draft_takes_users_from_tokens_when_none_can_be_read():
    _, schema = draft_config(SWAGGER_LIKE, "tasks")
    user = schema.split("record user\n")[1].split("record ")[0]
    assert "role {user}" in user and "username" not in user


def test_a_short_name_two_schemas_share_keeps_the_full_names():
    doc = {"openapi": "3.0.0", "paths": {}, "components": {"schemas": {
        "a.Item": {"properties": {"id": {"type": "integer"}}},
        "b.Item": {"properties": {"id": {"type": "integer"}}}}}}
    _, schema = draft_config(doc, "x")
    assert "record a.item" in schema and "record b.item" in schema


def test_a_record_can_be_named_by_another_field(tmp_path, monkeypatch):
    toml = TOML.replace('list = "GET /projects"', 'list = "GET /projects"\nkey = "number"')
    (tmp_path / "flint.toml").write_text(toml)
    (tmp_path / "schema.flint").write_text(SCHEMA)
    monkeypatch.setenv("T_ONE", "a")
    monkeypatch.setenv("T_TWO", "b")

    def transport(method, url, headers, data):
        path = "/" + url.split("/", 3)[3]
        if method == "GET" and path == "/projects":
            return 200, json.dumps([{"id": 900, "number": 1, "archived": False}]).encode()
        if method == "GET" and path == "/projects/1":
            return 200, json.dumps({"id": 900, "number": 1, "archived": True}).encode()
        return 201, json.dumps({"id": 901, "number": 2}).encode()

    monkeypatch.setattr(http, "TRANSPORT", transport)
    a = HttpAdapter(load_config(tmp_path), parse_schema(SCHEMA))
    assert a.list("project") == [1]
    assert a.read(("project", 1))["archived"] is True
    assert a.call(Call("create_project", (), 1)).created == ("project", 2)


def test_a_bool_sent_as_0_or_1_reads_as_a_bool(service, monkeypatch):
    a, _ = service
    real = http.TRANSPORT

    def transport(method, url, headers, data):
        if url.endswith("/projects/1"):
            return 200, json.dumps({"id": 1, "archived": 1, "owner": 1}).encode()
        return real(method, url, headers, data)

    monkeypatch.setattr(http, "TRANSPORT", transport)
    assert a.read(("project", 1))["archived"] is True


def test_root_keys_dotted_bodies_and_ints_sent_as_objects():
    from flint.adapters.http import _nest, _the_record
    assert _nest({"issue.subject": "x", "issue.status_id": 5, "key": 1}) == {
        "issue": {"subject": "x", "status_id": 5}, "key": 1}
    assert _nest({"a": 1}) == {"a": 1}
    assert _the_record({"issue": {"id": 3, "status": {"id": 1}}}) == {"id": 3, "status": {"id": 1}}
    assert _the_record({"settings": {"x": 1}}) == {"settings": {"x": 1}}


def test_a_token_goes_in_the_named_header(service, monkeypatch):
    a, _ = service
    monkeypatch.setattr(a.config, "token_header", "X-Api-Key")
    sent = a._auth(1)
    assert list(sent) == ["X-Api-Key"] and "Authorization" not in sent
