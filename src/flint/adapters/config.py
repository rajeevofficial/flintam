"""The service configuration: `flint.toml`."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(ValueError):
    """The configuration file is missing something or says something wrong."""


@dataclass
class RecordConfig:
    read: str  # "GET /orders/{id}"
    list: str  # "GET /orders"
    key: str = "id"  # the field that names a record in read's path: "number" for a repo's issues


@dataclass
class CallConfig:
    method: str
    path: str  # placeholders are argument names: /orders/{o}/pay
    body: dict[str, str] = field(default_factory=dict)  # wire key -> argument name
    creates: str | None = None
    fixed: dict[str, object] = field(default_factory=dict)  # wire key -> value sent every time


@dataclass
class ServiceConfig:
    name: str
    base: str
    reset: str  # "METHOD /path" or "cmd: <command>"; "" when missing
    allow: list[str]
    identity_header: str | None
    tokens: dict[int, str]  # user id -> name of the environment variable holding the token
    records: dict[str, RecordConfig]
    calls: dict[str, CallConfig]
    folder: Path
    schema_file: Path
    reader: int = 1  # the user Flint reads and lists as
    scheme: str = "Bearer"  # the Authorization scheme for tokens: "Bearer", "token", ...
    token_header: str | None = None  # send tokens in this header instead, e.g. X-Api-Key
    roles: dict[int, str] = field(default_factory=dict)  # user id -> role, for users the tokens name


def split_request(text: str, where: str) -> tuple[str, str]:
    parts = text.split(None, 1)
    if len(parts) != 2 or not parts[1].startswith("/"):
        raise ConfigError(f"{where}: expected \"METHOD /path\", got {text!r}")
    return parts[0].upper(), parts[1]


def _table(data: dict, key: str, where: str) -> dict:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: [{key}] must be a table")
    return value


def load_config(path: Path, base: str | None = None) -> ServiceConfig:
    """Read a `flint.toml` (or the folder holding one). `base` replaces the file's base URL."""
    path = Path(path)
    if path.is_dir():
        path = path / "flint.toml"
    if not path.is_file():
        raise ConfigError(f"no flint.toml at {path}")
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path.name}: {e}") from e
    folder = path.parent
    service = _table(data, "service", path.name)
    name = service.get("name")
    if not isinstance(name, str) or not name:
        raise ConfigError(f"{path.name}: [service] needs a name")
    base_url = base if base is not None else service.get("base")
    if not isinstance(base_url, str) or not base_url:
        raise ConfigError(f"{path.name}: [service] needs a base URL")
    identity = _table(data, "identity", path.name)
    tokens = {}
    for user, env in _table(identity, "tokens", f"{path.name} [identity]").items():
        try:
            tokens[int(user)] = str(env)
        except ValueError:
            raise ConfigError(f"{path.name}: [identity] tokens: {user!r} is not a user id") from None
    records = {}
    for rtype, spec in _table(data, "records", path.name).items():
        if not isinstance(spec, dict) or "read" not in spec or "list" not in spec:
            raise ConfigError(f"{path.name}: record {rtype} needs read and list")
        split_request(spec["read"], f"record {rtype} read")
        split_request(spec["list"], f"record {rtype} list")
        records[rtype] = RecordConfig(read=spec["read"], list=spec["list"], key=str(spec.get("key", "id")))
    calls = {}
    for cname, spec in _table(data, "calls", path.name).items():
        if not isinstance(spec, dict) or "request" not in spec:
            raise ConfigError(f"{path.name}: call {cname} needs a request")
        method, cpath = split_request(spec["request"], f"call {cname}")
        if not isinstance(spec.get("body", {}), dict):
            raise ConfigError(f"{path.name}: call {cname} body must be a table")
        body = {str(k): str(v) for k, v in spec.get("body", {}).items()}
        if not isinstance(spec.get("fixed", {}), dict):
            raise ConfigError(f"{path.name}: call {cname} fixed must be a table")
        fixed = {str(k): v for k, v in spec.get("fixed", {}).items()}
        calls[cname] = CallConfig(method, cpath, body, spec.get("creates"), fixed)
    allow = service.get("allow", [])
    if not isinstance(allow, list):
        raise ConfigError(f"{path.name}: [service] allow must be a list")
    try:
        reader = int(identity.get("reader", min(tokens, default=1)))
    except (TypeError, ValueError):
        raise ConfigError(f"{path.name}: [identity] reader must be a user id") from None
    roles = {}
    for user, word in _table(identity, "roles", f"{path.name} [identity]").items():
        try:
            roles[int(user)] = str(word)
        except ValueError:
            raise ConfigError(f"{path.name}: [identity] roles: {user!r} is not a user id") from None
    return ServiceConfig(
        name=name, base=base_url.rstrip("/"), reset=str(service.get("reset", "")),
        allow=[str(a) for a in allow],
        identity_header=identity.get("header"), tokens=tokens,
        records=records, calls=calls, folder=folder,
        schema_file=folder / service.get("schema", "schema.flint"),
        reader=reader, scheme=str(identity.get("scheme", "Bearer")), roles=roles,
        token_header=identity.get("token_header"))
