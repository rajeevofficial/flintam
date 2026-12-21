"""A small client for the hosted mind (Supabase's REST and auth endpoints),
on the standard library only. Tokens are sent only to the hosted mind's own
address and never appear in errors or output."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request

URL = "https://jxtaqxusshdijvyjxzuj.supabase.co"
KEY = "sb_publishable_ZlC97Iw9KuieDgSjrgUp3A_U6eDDs6F"  # public by design: row-level security guards the data
TIMEOUT = 20


def tls() -> ssl.SSLContext:
    """The system's certificates, or certifi's when this Python has none (python.org's
    installer on macOS ships without them until "Install Certificates" is run)."""
    paths = ssl.get_default_verify_paths()
    if not (paths.cafile and os.path.exists(paths.cafile)) and not (paths.capath and os.path.isdir(paths.capath) and os.listdir(paths.capath)):
        try:
            import certifi
            return ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            pass
    return ssl.create_default_context()


class HostedError(Exception):
    """What went wrong; status and code (PostgREST's, e.g. PGRST204) when the server answered."""

    def __init__(self, message: str = "", status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


def _allowed(url: str) -> bool:
    """https to a named host, or plain http to this machine; never a user in the address."""
    try:
        u = urllib.parse.urlsplit(url)
        host = u.hostname
        u.port  # a malformed port raises
    except ValueError:
        return False
    if not host or u.username is not None or u.password is not None or "@" in u.netloc:
        return False
    if u.scheme == "https":
        return True
    return u.scheme == "http" and host in ("127.0.0.1", "localhost", "::1")


class Hosted:
    def __init__(self, url: str | None = None, key: str | None = None, access: str | None = None):
        self.url = (url or os.environ.get("FLINT_HOSTED_URL") or URL).rstrip("/")
        if not _allowed(self.url):
            raise HostedError("the hosted mind's address must use https "
                              "(plain http only to this machine)")
        self.key = key or os.environ.get("FLINT_HOSTED_KEY") or KEY
        self.access = access

    def request(self, method: str, path: str, body=None, query: dict | None = None,
                signed: bool = True, prefer: str | None = None):
        url = self.url + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"apikey": self.key, "Content-Type": "application/json"}
        if signed:
            if not self.access:
                raise HostedError("not signed in: run flint login")
            headers["Authorization"] = "Bearer " + self.access
        if prefer:
            headers["Prefer"] = prefer
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=tls()) as r:
                text = r.read().decode()
        except urllib.error.HTTPError as e:
            raw = e.read()
            raise HostedError(f"the hosted mind said {e.code}: {_message(raw)}", status=e.code, code=_code(raw)) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise HostedError(f"can't reach the hosted mind ({type(e).__name__})") from None
        return json.loads(text) if text else None

    def rpc(self, name: str, args: dict, signed: bool = True):
        return self.request("POST", f"/rest/v1/rpc/{name}", args, signed=signed)

    def select(self, table: str, query: dict, signed: bool = True):
        return self.request("GET", f"/rest/v1/{table}", query=query, signed=signed)

    def read(self, table: str, query: dict):
        """A public table: signed when signed in, as anyone otherwise."""
        return self.select(table, query, signed=bool(self.access))


def _message(raw: bytes) -> str:
    try:
        body = json.loads(raw)
    except ValueError:
        return "no details"
    if isinstance(body, dict):
        for k in ("message", "msg", "error_description", "error"):
            if isinstance(body.get(k), str):
                return body[k][:200]
    return "no details"


def _code(raw: bytes) -> str | None:
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None
