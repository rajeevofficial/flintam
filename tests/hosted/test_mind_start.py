"""M2: every run starts from the FlintAM mind, shares its shapes by default,
and takes a public system's rules first when the OpenAPI document matches."""
import json
from types import SimpleNamespace

import pytest

from flint.bench.software.services import _true_text, true_world
from flint.hosted import mind, session
from flint.hosted.client import Hosted, HostedError
from flint.records.shapes import shapes_of
from flint.tool import commands

from test_hosted_mind import Fake

SHOP = sorted(shapes_of(true_world("shop")), key=lambda s: s.key())
SNAP = {"id": "m20261219-120000", "number": "0.1", "engine": "0.1.0",
        "library": [{"shape": json.loads(s.key()), "systems": 10} for s in SHOP]}


@pytest.fixture
def mind_at(monkeypatch):
    """Point Flint at a fake hosted mind, signed out."""
    made = []

    def start(answers):
        fake = Fake(answers)
        made.append(fake)
        monkeypatch.delenv("FLINT_HOSTED", raising=False)
        monkeypatch.setenv("FLINT_HOSTED_URL", fake.url)
        monkeypatch.setattr(session, "load", lambda h: None)
        return fake
    yield start
    for f in made:
        f.close()


def _answers(versions, systems=()):
    def answer(method, path):
        if path.startswith("/rest/v1/mind_versions"):
            rows = versions
            if "number=eq." in path:
                rows = [v for v in versions if f"number=eq.{v.get('number')}" in path]
            if "id=eq." in path:
                rows = [v for v in versions if f"id=eq.{v['id']}" in path]
            return 200, rows
        if path.startswith("/rest/v1/mind_systems"):
            return 200, list(systems)
        return 404, {"message": "no"}
    return answer


def _config(tmp_path, toml=""):
    (tmp_path / "flint.toml").write_text(toml)
    return SimpleNamespace(folder=tmp_path)


def test_a_run_starts_from_the_latest_version(mind_at, tmp_path):
    fake = mind_at(_answers([SNAP]))
    lib, line = commands._starting_mind(_config(tmp_path), SimpleNamespace())
    assert line == f"Starting from FlintAM mind v0.1: {len(SHOP)} rule shapes."
    assert set(lib) == set(SHOP)
    assert all("Authorization" not in h for _, _, h, _ in fake.seen)  # read as anyone


def test_no_version_yet_and_unreachable_never_stop_a_run(mind_at, tmp_path):
    mind_at(_answers([]))
    assert commands._starting_mind(_config(tmp_path), SimpleNamespace()) == (
        None, "FlintAM mind: no version yet; starting from what this run finds.")
    mind_at(lambda m, p: (500, {"message": "down"}))
    (tmp_path / "x").mkdir()
    lib, line = commands._starting_mind(_config(tmp_path / "x"), SimpleNamespace())
    assert lib is None and line.startswith("FlintAM mind: the hosted mind said 500") \
        and line.endswith("starting without it.")


def test_mind_names_a_version_by_number(mind_at, tmp_path):
    other = dict(SNAP, id="m20261218-120000", number="0.0.9", library=[])
    mind_at(_answers([SNAP, other]))
    lib, line = commands._starting_mind(_config(tmp_path), SimpleNamespace(mind="0.0.9"))
    assert lib is None and line == "Starting from FlintAM mind v0.0.9: 0 rule shapes."
    with pytest.raises(HostedError):
        mind.resolve(Hosted(), "latest-ish")


def test_a_pinned_version_works_offline_from_the_cache(mind_at, tmp_path, monkeypatch):
    mind_at(_answers([SNAP]))
    cfg = _config(tmp_path, '[mind]\nversion = "m20261219-120000"\n')
    commands._starting_mind(cfg, SimpleNamespace())
    monkeypatch.setenv("FLINT_HOSTED", "off")
    lib, line = commands._starting_mind(cfg, SimpleNamespace())
    assert line.startswith("Starting from FlintAM mind v0.1") and set(lib) == set(SHOP)


def test_local_and_off_leave_the_mind_out(tmp_path):
    assert commands._starting_mind(_config(tmp_path), SimpleNamespace()) == (None, "")
    assert commands._starting_mind(_config(tmp_path), SimpleNamespace(local=True)) == (
        None, "FlintAM mind: not used (--local).")


def test_a_public_systems_rules_come_first(tmp_path):
    (tmp_path / commands.PUBLIC_RULES).write_text(_true_text("shop"))
    lib, line = commands._starting_mind(_config(tmp_path), SimpleNamespace())
    assert line == f"Its rules for this API ({commands.PUBLIC_RULES}) come first."
    assert set(lib) == set(SHOP) and min(lib.values()) >= commands.PUBLIC_WEIGHT


def test_the_spec_hash_leaves_the_address_out():
    doc = {"openapi": "3.0.0", "paths": {"/a": {}}, "servers": [{"url": "http://one"}]}
    assert mind.spec_hash(doc) == mind.spec_hash(dict(doc, servers=[{"url": "https://two"}]))
    assert mind.spec_hash(doc) != mind.spec_hash(dict(doc, paths={"/b": {}}))


def test_start_keeps_a_matched_public_systems_rules(mind_at, tmp_path, capsys):
    from flint.tool.start import _public_rules
    found = {"name": "listmonk", "source": "listmonk v6.2.0", "rules": _true_text("shop"),
             "cases": 33, "version": SNAP["id"]}
    fake = mind_at(_answers([SNAP], [found]))
    doc = {"openapi": "3.0.0", "paths": {}}
    _public_rules(tmp_path, doc, SimpleNamespace())
    assert (tmp_path / commands.PUBLIC_RULES).read_text() == found["rules"]
    assert "FlintAM mind knows this API: listmonk (listmonk v6.2.0), 33 cases." in capsys.readouterr().out
    assert f"spec_hash=eq.{mind.spec_hash(doc)}" in fake.seen[-1][1]


class _Remote:
    def __init__(self, token=None):
        self.token, self.system, self.sent = token, None if token else "sys-1", []
        self.hosted = SimpleNamespace(rpc=lambda name, args: self.sent.append((name, args)) or 3)


def _learned(tmp_path):
    (tmp_path / commands.RULES_NAME).write_text(_true_text("shop"))
    return _config(tmp_path)


def test_shapes_are_shared_by_default_after_a_signed_in_run(tmp_path):
    r = _Remote()
    line = commands._share(r, _learned(tmp_path), None, SimpleNamespace())
    (name, args), = r.sent
    assert name == "contribute" and args["target"] == "sys-1"
    assert sorted(json.dumps(s) for s in args["shapes"]) == sorted(s.key() for s in SHOP)
    assert line.startswith(f"Shared {len(SHOP)} rule shapes with the FlintAM mind (3 new")
    assert "--private keeps them here" in line


def test_private_and_ci_tokens_share_nothing(tmp_path):
    cfg = _learned(tmp_path)
    r = _Remote()
    assert commands._share(r, cfg, None, SimpleNamespace(private=True)) == \
        "Rule shapes kept private: nothing shared."
    (tmp_path / "flint.toml").write_text("[mind]\nprivate = true\n")
    assert commands._share(r, cfg, None, SimpleNamespace()) == "Rule shapes kept private: nothing shared."
    (tmp_path / "flint.toml").write_text("")
    ci = _Remote(token="t")
    assert commands._share(ci, cfg, None, SimpleNamespace()) is None
    assert r.sent == [] and ci.sent == []


def test_mind_use_pins_a_number_signed_out_and_names_it_as_learn_does(mind_at, tmp_path, capsys):
    from flint import cli
    fake = mind_at(_answers([SNAP]))
    (tmp_path / "flint.toml").write_text("")
    assert cli.main(["mind", "--use", "0.1", "--config", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.strip() == f"Pinned mind v0.1 (m20261219-120000): {len(SHOP)} rule shapes (was none)."
    assert mind.pinned(tmp_path / "flint.toml") == "m20261219-120000"
    assert fake.seen and all("Authorization" not in h for _, _, h, _ in fake.seen)  # read as anyone


def test_mind_shows_the_pinned_and_the_newer_version_by_label(mind_at, tmp_path, capsys):
    from flint import cli
    newer = dict(SNAP, id="m20261220-120000", number="0.2")
    mind_at(_answers([SNAP]))
    (tmp_path / "flint.toml").write_text("")
    assert cli.main(["mind", "--use", "latest", "--config", str(tmp_path)]) == 0
    capsys.readouterr()
    mind_at(_answers([newer, SNAP]))
    assert cli.main(["mind", "--config", str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"Pinned mind v0.1 (m20261219-120000): {len(SHOP)} rule shapes, engine 0.1.0."
    assert out[1].startswith("Newer: v0.2. ")


def test_mind_by_number_works_offline_from_the_cache(mind_at, tmp_path, monkeypatch):
    mind_at(_answers([SNAP]))
    cfg = _config(tmp_path)
    commands._starting_mind(cfg, SimpleNamespace(mind="0.1"))
    monkeypatch.setenv("FLINT_HOSTED", "off")
    lib, line = commands._starting_mind(cfg, SimpleNamespace(mind="v0.1"))
    assert line.startswith("Starting from FlintAM mind v0.1") and set(lib) == set(SHOP)
    lib, line = commands._starting_mind(cfg, SimpleNamespace(mind="0.1", local=True))
    assert line.startswith("Starting from FlintAM mind v0.1") and set(lib) == set(SHOP)
