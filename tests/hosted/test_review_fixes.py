"""Fixes from the whole-branch review (2026-12-11)."""
import json

import pytest

from flint.hosted.client import Hosted, HostedError
from flint.hosted.mind import library, shape_from_json
from flint.hosted.sync import Copy, pull, push

EV, RU = "behaviour.evidence.jsonl", "behaviour.flint"


@pytest.mark.parametrize("url", ["http://localhost.evil.com", "http://localhost@evil.com",
                                 "http://127.0.0.1.evil.com", "ftp://x.supabase.co",
                                 "https://user@x.supabase.co"])
def test_1_lookalike_addresses_are_refused(url):
    with pytest.raises(HostedError):
        Hosted(url, "k")


@pytest.mark.parametrize("url", ["https://jxtaqxusshdijvyjxzuj.supabase.co", "http://127.0.0.1:5000",
                                 "http://localhost:8000"])
def test_1_real_addresses_still_work(url):
    Hosted(url, "k")


class Store:
    def __init__(self, copies=()):
        self.copies = list(copies)

    def latest(self):
        return self.copies[-1] if self.copies else None

    def remember(self, rules, episodes):
        self.copies.append(Copy(len(self.copies) + 1, rules, episodes))
        return len(self.copies)


def test_2_a_malformed_hosted_memory_never_replaces_the_local_one(tmp_path):
    (tmp_path / EV).write_text('{"start":{}}\n')
    (tmp_path / RU).write_text("mine")
    (tmp_path / ".flint").mkdir()
    store = Store([Copy(1, "theirs", [{"try": 1}])])  # no calls, no outcomes
    from flint.hosted.sync import _digest, _mark
    _mark(tmp_path, 0, _digest(tmp_path, EV, RU))
    with pytest.raises(HostedError):
        pull(store, tmp_path, EV, RU)
    assert (tmp_path / RU).read_text() == "mine"


def test_3_a_kept_local_copy_is_not_saved_over_a_newer_hosted_one(tmp_path):
    store = Store()
    (tmp_path / EV).write_text('{"start":{}}\n')
    (tmp_path / RU).write_text("mine")
    push(store, tmp_path, EV, RU)                    # this folder saved version 1
    store.remember("theirs", [{"start": {}}])         # another machine saved version 2
    (tmp_path / RU).write_text("mine, changed")
    assert "keeping the local memory" in pull(store, tmp_path, EV, RU)
    out = push(store, tmp_path, EV, RU)
    assert "not saved" in out and "version 2" in out
    assert store.latest().rules == "theirs" and len(store.copies) == 2


@pytest.mark.parametrize("bad", [
    [[[["arg", 1, "int"], ["="], ["int", 1]]], 200, []],
    [[[["arg", 1, "int"], "=", {"x": 1}]], 200, []],
    [[[[["arg"], 1, "int"], "=", ["int", 1]]], 200, []],
    [[{"a": 1}], 200, []],
    [[[["arg", 1, "int"], "=", ["int", 1]]], 200, [["set"]]],
])
def test_5_odd_types_are_bad_data_not_crashes(bad):
    with pytest.raises(HostedError):
        shape_from_json(bad)


@pytest.mark.parametrize("snap", [[], {"library": {"a": 1}}, "x"])
def test_5_odd_snapshots_are_bad_data(snap):
    with pytest.raises(HostedError):
        library(snap)


def test_9_a_folder_with_only_a_rules_file_keeps_it(tmp_path):
    (tmp_path / RU).write_text("hand edited")
    out = pull(Store([Copy(1, "theirs", [{"start": {}}])]), tmp_path, EV, RU)
    assert "keeping the local memory" in str(out)
    assert (tmp_path / RU).read_text() == "hand edited"


def test_10_a_corrupt_keychain_entry_means_signed_out(monkeypatch):
    from flint.hosted import session

    class KR:
        def get_password(self, *a):
            return "{not json"
    monkeypatch.setattr(session, "_keyring", lambda: KR())
    assert session.load(Hosted("https://x.supabase.co", "k")) is None


def test_a_keychain_that_refuses_means_signed_out(monkeypatch):
    from flint.hosted import session
    errors = pytest.importorskip("keyring.errors")

    class KR:
        def get_password(self, *a):
            raise errors.KeyringLocked("Can't get password from keychain: (-128, 'Keychain Access Denied')")
    monkeypatch.setattr(session, "_keyring", lambda: KR())
    assert session.load(Hosted("https://x.supabase.co", "k")) is None


def test_7_share_does_not_claim_shapes_cant_be_traced():
    import inspect
    from flint.hosted import commands
    assert "traced back" not in inspect.getsource(commands)


def test_security_a_bad_library_item_is_skipped_not_fatal():
    good = [[[["arg", 2, "int"], ">=", ["path", "arg", 1, "int"]]], 201, ["new"]]
    lib = library({"library": [{"shape": good, "systems": 3},
                               {"shape": [[[["arg", 1, "int"], "=", ["int"]]], 201.0, []], "systems": 3}]})
    assert len(lib) == 1 and list(lib.values()) == [3]


def test_security_a_malformed_hosted_rules_file_is_refused(tmp_path):
    from flint.hosted.sync import _digest, _mark
    (tmp_path / ".flint").mkdir()
    _mark(tmp_path, 0, _digest(tmp_path, EV, RU))
    real = {"try": 1, "calls": [{"name": "ping", "args": {}, "caller": 1}],
            "outcomes": [{"code": 200, "created": None}]}
    store = Store([Copy(1, "this is not a rules file {{{", [{"start": {}}, real])])
    with pytest.raises(HostedError):
        pull(store, tmp_path, EV, RU)
    assert not (tmp_path / RU).exists() and not (tmp_path / EV).exists()


def test_an_expired_sign_in_still_reads_the_public_mind(monkeypatch):
    from flint.hosted import mind, session
    from flint.hosted.client import HostedError

    def expired(h):
        raise HostedError("the hosted mind said 400: Invalid Refresh Token: Refresh Token Not Found")
    monkeypatch.delenv("FLINT_HOSTED", raising=False)
    monkeypatch.setattr(session, "load", expired)
    h = mind.reachable()
    assert h is not None and not getattr(h, "access", None)


def test_an_expired_sign_in_is_named_and_memory_stays_local(monkeypatch, capsys):
    import time
    from flint.hosted import session, sync
    from flint.hosted.client import HostedError
    from flint.tool import commands

    class KR:
        def get_password(self, *a):
            return json.dumps({"access": "a", "refresh": "r", "expires": time.time() - 10})

    class H(Hosted):
        def request(self, *a, **k):
            raise HostedError("the hosted mind said 400: Invalid Refresh Token: Refresh Token Not Found")
    monkeypatch.setattr(session, "_keyring", lambda: KR())
    with pytest.raises(session.SignInExpired):
        session.load(H("https://x.supabase.co", "k"))

    def expired(*a):
        raise session.SignInExpired("x")
    monkeypatch.setattr(sync, "connect", expired)

    class Cfg:
        name = "shop"
    monkeypatch.setattr(commands, "fingerprint", lambda s: "f")
    assert commands._hosted(Cfg(), None, type("A", (), {"local": False})()) is None
    assert capsys.readouterr().out.strip() == (
        "Your sign-in has expired: memory stays on this machine. Run flint login to sign in again.")


def test_a_python_without_certificates_uses_certifis(monkeypatch):
    import ssl
    from flint.hosted import client
    certifi = pytest.importorskip("certifi")
    monkeypatch.setattr(ssl, "get_default_verify_paths",
                        lambda: type("P", (), {"cafile": None, "capath": None})())
    seen = {}
    real = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda **k: seen.update(k) or real())
    client.tls()
    assert seen.get("cafile") == certifi.where()
