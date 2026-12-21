import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from flint.bench.software.services import true_world
from flint.hosted.client import Hosted, HostedError
from flint.hosted.mind import fetch, library, pin, pinned, shape_from_json
from flint.records.shapes import shapes_of

REAL = sorted({s for n in ("shop", "booking", "workspace") for s in shapes_of(true_world(n))},
              key=lambda s: s.key())


class Fake:
    """A stand-in hosted mind: records requests and answers from a table."""

    def __init__(self, answers):
        self.answers, self.seen = answers, []
        fake = self

        class H(BaseHTTPRequestHandler):
            def _go(self):
                n = int(self.headers.get("Content-Length") or 0)
                fake.seen.append((self.command, self.path, dict(self.headers), self.rfile.read(n)))
                code, body = fake.answers(self.command, self.path)
                self.send_response(code)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            do_GET = do_POST = _go

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()


def test_every_real_shape_round_trips():
    for s in REAL:
        assert shape_from_json(json.loads(s.key())) == s


@pytest.mark.parametrize("bad", [
    [[[["arg", 1, "word"], "=", ["word", "paid"]]], 200, []],
    [[[["arg", 1, "int"], "<", ["int", 5]]], 409, []],
    [[[["order", 1, "int"], "<", ["int", 1]]], 409, []],
    [[[["arg", 1, "int"], "<", ["int", 1]]], 409, ["email me"]],
    [[[["arg", True, "int"], "<", ["int", 1]]], 409, []],
    "hello", [[], 200, []],
])
def test_anything_but_a_shape_is_refused(bad):
    with pytest.raises(HostedError):
        shape_from_json(bad)


def test_pin_writes_and_rewrites_the_mind_section(tmp_path):
    cfg = tmp_path / "flint.toml"
    cfg.write_text('[service]\nbase_url = "http://127.0.0.1:8000"\n')
    assert pinned(cfg) is None
    pin(cfg, "m20261211-120000")
    pin(cfg, "m20261212-090000")
    assert pinned(cfg) == "m20261212-090000"
    assert cfg.read_text().count("[mind]") == 1 and "base_url" in cfg.read_text()
    with pytest.raises(HostedError):
        pin(cfg, '../../etc"')


def test_fetch_caches_a_checked_snapshot_and_then_works_offline(tmp_path):
    snap = {"id": "m20261211-120000", "engine": "0.1",
            "library": [{"shape": json.loads(s.key()), "systems": 3} for s in REAL]}
    fake = Fake(lambda m, p: (200, [snap]))
    try:
        got = fetch(Hosted(fake.url, "k", "secret-access"), "m20261211-120000", tmp_path)
    finally:
        fake.close()
    assert set(library(got)) == set(REAL)
    assert fake.seen[0][2]["Authorization"] == "Bearer secret-access"
    assert set(library(fetch(None, "m20261211-120000", tmp_path))) == set(REAL)  # offline


def test_a_bad_snapshot_is_never_cached(tmp_path):
    snap = {"id": "m20261211-120000", "engine": "0.1",
            "library": {"not": "a list"}}
    fake = Fake(lambda m, p: (200, [snap]))
    try:
        with pytest.raises(HostedError):
            fetch(Hosted(fake.url, "k", "t"), "m20261211-120000", tmp_path)
    finally:
        fake.close()
    assert not list(tmp_path.iterdir())


def test_errors_never_show_the_token():
    fake = Fake(lambda m, p: (401, {"message": "JWT expired"}))
    try:
        with pytest.raises(HostedError) as e:
            Hosted(fake.url, "k", "secret-access").select("mind_versions", {})
    finally:
        fake.close()
    assert "401" in str(e.value) and "secret-access" not in str(e.value)


def test_only_https_or_this_machine():
    with pytest.raises(HostedError):
        Hosted("http://example.org", "k")


def test_the_commands_exist_and_say_when_signed_out(tmp_path, monkeypatch, capsys):
    from flint import cli
    from flint.hosted import session
    monkeypatch.setattr(session, "load", lambda hosted: None)
    (tmp_path / "flint.toml").write_text('[service]\nbase_url = "http://127.0.0.1:8000"\n')
    assert cli.main(["mind", "--config", str(tmp_path)]) == 0
    assert "No mind version pinned" in capsys.readouterr().out
    assert cli.main(["mind", "--use", "latest", "--config", str(tmp_path)]) == 1
    assert "flint login" in capsys.readouterr().err


def test_share_sends_exactly_what_it_showed_and_nothing_named():
    from flint.hosted.commands import share_payload
    shop = true_world("shop")
    payload = share_payload(shop)
    text = json.dumps(payload)
    names = {r.name for r in shop.schema.records} | {c.name for c in shop.schema.calls}
    names |= {f.name for r in shop.schema.records for f in r.fields}
    names |= {w for r in shop.schema.records for f in r.fields for w in f.words}
    assert payload and all(f'"{n}"' not in text for n in names)
    assert all(shape_from_json(s) for s in payload)


def test_share_asks_first(tmp_path, monkeypatch, capsys):
    from flint.hosted import commands
    from flint.tool import commands as tool
    shop = true_world("shop")

    class Cfg:
        name, folder = "shop", tmp_path
    monkeypatch.setattr(tool, "_service", lambda *a: (Cfg, shop.schema, (), None))
    monkeypatch.setattr("flint.tool.rulesfile.read_rules", lambda p: shop)
    (tmp_path / "behaviour.flint").write_text("x")
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    monkeypatch.setattr(commands, "signed_in", lambda: pytest.fail("sent without a yes"))

    class Args:
        config, yes = None, False
    assert commands.cmd_share(Args) == 1
    out = capsys.readouterr().out
    assert "can't be taken back" in out and "Nothing shared" in out


@pytest.mark.parametrize("pasted, body", [
    ("123456", {"type": "email", "email": "a@b.c", "token": "123456"}),
    ("https://x.supabase.co/auth/v1/verify?token=abc123&type=magiclink&redirect_to=http://localhost:3000",
     {"type": "magiclink", "token_hash": "abc123"}),
    ("https://x.supabase.co/auth/v1/verify?token=def&type=signup", {"type": "signup", "token_hash": "def"}),
])
def test_login_takes_the_code_or_the_link(pasted, body):
    from flint.hosted import session
    sent = []

    class H:
        def request(self, method, path, b, signed=True):
            sent.append((path, b, signed))
            return {"access_token": "a", "refresh_token": "r", "expires_in": 3600}
    session.verify(H(), "a@b.c", pasted)
    assert sent == [("/auth/v1/verify", body, False)]


def test_login_refuses_other_links():
    from flint.hosted import session
    with pytest.raises(HostedError):
        session.verify(None, "a@b.c", "https://example.org/?type=recovery&token=x")


def test_login_never_asks_for_invite(monkeypatch, capsys):
    from flint.hosted import commands, session
    prompts, rpcs = [], []
    monkeypatch.setattr("builtins.input", lambda p: prompts.append(p) or "a@b.c")
    monkeypatch.setattr(commands.getpass, "getpass", lambda p: prompts.append(p) or "123456")
    monkeypatch.setattr(session, "send_code", lambda h, e: None)
    monkeypatch.setattr(session, "verify", lambda h, e, c: {"access": "a", "refresh": "r"})
    monkeypatch.setattr(session, "save", lambda s: None)
    monkeypatch.setattr(commands.Hosted, "select", lambda self, t, q: [])
    monkeypatch.setattr(commands.Hosted, "rpc", lambda self, n, a, signed=True: rpcs.append(n))

    class Args:
        email, invite = None, None
    assert commands.cmd_login(Args) == 0
    assert len(prompts) == 2 and not any("nvite" in p for p in prompts)
    assert rpcs == []
    assert "FlintAM Cloud" in capsys.readouterr().out
