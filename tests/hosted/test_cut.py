"""The scheduled learner's cut: held crashes, numbering, notes, no cut without change."""
import json
from pathlib import Path
from collections import Counter

import pytest

from flint.bench.software.services import _true_text, true_world
from flint.hosted import cut
from flint.hosted.client import HostedError
from flint.records.shapes import library

SHOP = true_world("shop")


def _system(name="shop", held=()):
    return cut.System(name, "the sample shop", _true_text("shop"), cut.case_count(SHOP), "",
                      None, cut.crash_calls(SHOP), list(held))


def test_crash_calls_are_the_calls_with_a_5xx_case():
    assert all(any(c.code >= 500 for c in SHOP.rules(n).cases) for n in cut.crash_calls(SHOP))
    assert not any(c.code >= 500 for r in SHOP.calls if r.sig.name not in cut.crash_calls(SHOP)
                   for c in r.cases)


def test_worlds_need_every_field(tmp_path):
    (tmp_path / "w.toml").write_text('[[world]]\nname = "a"\nsource = "A"\nfolder = "a"\n')
    try:
        cut.read_worlds(tmp_path / "w.toml")
        raise AssertionError("a world without an address was read")
    except ValueError as e:
        assert "address" in str(e)


def test_numbers_count_up_by_a_tenth():
    assert cut.next_number(None) == "0.1"
    assert cut.next_number("0.1") == "0.2" and cut.next_number("0.9") == "0.10"


def test_notes_say_what_changed_and_what_was_held():
    lib = library([SHOP])
    scores = {"shop": {"questions": 30, "best_blank": 20, "best_with_mind": 22,
                       "calls_blank": 400, "calls_with_mind": 300}}
    first = cut.notes("0.1", [_system()], [_system("gitea", ["depend"])], lib, None, scores)
    assert f"Holds {len(lib)} rule shapes from 1 public system." in first
    assert "- Learned shop (the sample shop): " in first
    assert "- Held gitea for review." in first and "depend" not in first
    assert "- shop: 22 of 30 with the mind, 20 without; calls to 95% of the blank best: 400 without, 300 with." in first
    before = {"library": cut.lib_json(lib), "systems": [{"name": "shop", "rules": "old", "cases": 3}]}
    again = cut.notes("0.2", [_system()], [], lib, before, scores)
    assert "(0 new)" in again and "- Relearned shop (the sample shop): 3 cases, now" in again


def test_no_cut_when_nothing_changed():
    lib = library([SHOP])
    before = {"library": cut.lib_json(lib), "systems": [{"name": "shop", "rules": _true_text("shop")}]}
    assert cut.unchanged(before, lib, [_system()])
    assert not cut.unchanged(None, lib, [_system()])
    assert not cut.unchanged(dict(before, systems=[]), lib, [_system()])


def test_the_sql_quotes_safely_and_merges_the_library():
    c = {"version": {"number": "0.1", "engine": "0.1.0", "notes": "it's", "scores": {},
                     "library": cut.lib_json(Counter(library([SHOP])))},
         "systems": [{"name": "shop", "source": "s", "spec_hash": None, "schema_text": "",
                      "rules": _true_text("shop"), "cases": 24}]}
    sql = cut.as_sql(c)
    assert sql.startswith("begin;") and sql.rstrip().endswith("commit;")
    assert "$flint$it's$flint$" in sql and "group by e->'shape'" in sql
    assert sql.count("insert into public.mind_systems") == 1
    c["version"]["notes"] = "$flint$"
    try:
        cut.as_sql(c)
        raise AssertionError("the quote tag got through")
    except ValueError:
        pass


def test_a_failed_app_is_named_and_keeps_its_earlier_rules():
    lib = library([SHOP])
    before = {"library": [], "systems": [{"name": "gitea", "rules": "x", "cases": 3}]}
    text = cut.notes("0.2", [_system()], [], lib, before, {}, [("gitea", "the reset failed"), ("kimai", "no answer")])
    assert "- Couldn't learn gitea this time (the reset failed); its earlier rules stay." in text
    assert "- Couldn't learn kimai this time (no answer)." in text


def _cut_dict(with_map=True):
    c = {"version": {"number": "0.2", "engine": "0.1.0", "notes": "n", "scores": {},
                     "library": cut.lib_json(Counter(library([SHOP])))},
         "systems": [{"name": "shop", "source": "the sample shop", "spec_hash": None, "schema_text": "",
                      "rules": _true_text("shop"), "cases": 24}]}
    if with_map:
        c["version"]["map"] = {"v": 1, "number": "0.2", "created": "2026-12-19T10:00:00Z",
                               "counts": {"apps": 1}, "apps": [], "shared": []}
    return c


def test_a_run_puts_the_map_in_the_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(cut, "learn_world", lambda w, budget, say=print: _system(w["name"]))
    monkeypatch.setattr(cut, "score", lambda lib, budget=0, say=print: {})
    worlds = tmp_path / "worlds.toml"
    worlds.write_text('[[world]]\nname = "shop"\nsource = "the sample shop"\nfolder = "."\naddress = "x"\n')
    result = cut.run(tmp_path / "out", worlds, None, None, say=lambda *_: None)
    m = result["version"]["map"]
    assert m["number"] == "0.1" and m["counts"]["apps"] == len(result["systems"]) == 1
    assert m["created"].endswith("Z") and len(m["created"]) == 20
    assert json.loads((tmp_path / "out" / "version.json").read_text())["version"]["map"] == m


def test_the_sql_sets_the_map():
    c = _cut_dict()
    sql = cut.as_sql(c)
    assert "map = " + cut._q(json.dumps(c["version"]["map"])) + "::jsonb" in sql


def test_a_reviewed_cut_without_a_map_gets_one_from_its_systems():
    c = _cut_dict(with_map=False)
    sql = cut.as_sql(c)
    assert "map = $flint$" in sql and '"apps": 1' in sql


class _Hosted:
    def __init__(self):
        self.calls = []

    def rpc(self, name, body, signed=True):
        return "vid"

    def request(self, method, path, body=None, query=None, signed=True):
        self.calls.append((method, path, body))
        return [{"library": []}] if method == "GET" else None


def _patches(h):
    return [b for m, p, b in h.calls if m == "PATCH"]


def test_write_sends_the_library_then_the_map_on_its_own():
    c = _cut_dict()
    h = _Hosted()
    cut.write(h, c, say=lambda *_: None)
    lib, mp = _patches(h)
    assert set(lib) == {"library"} and set(mp) == {"map"}
    assert mp["map"] == c["version"]["map"]
    assert sum(1 for m, p, b in h.calls if m == "POST" and p == "/rest/v1/mind_systems") == len(c["systems"])


def test_write_builds_a_missing_map():
    h = _Hosted()
    cut.write(h, _cut_dict(with_map=False), say=lambda *_: None)
    mp = _patches(h)[1]
    assert mp["map"]["counts"]["apps"] == 1 and mp["map"]["number"] == "0.2"


class _NoMapColumn(_Hosted):
    """A database where the mind_map migration isn't live: a PATCH naming map is refused."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    def request(self, method, path, body=None, query=None, signed=True):
        if method == "PATCH" and "map" in (body or {}):
            self.calls.append(("REFUSED", path, body))
            raise self.error
        return super().request(method, path, body, query, signed)


@pytest.mark.parametrize("error", [
    HostedError("the hosted mind said 400: Could not find the 'map' column of 'mind_versions' in the schema cache",
                status=400, code="PGRST204"),
    HostedError("the hosted mind said 400: column map does not exist", status=400),
])
def test_write_without_the_map_column_saves_the_rest_and_says_so(error):
    c = _cut_dict()
    h = _NoMapColumn(error)
    said = []
    assert cut.write(h, c, say=said.append) == "vid"
    assert _patches(h) == [{"library": _patches(h)[0]["library"]}]
    assert sum(1 for m, p, b in h.calls if m == "POST" and p == "/rest/v1/mind_systems") == len(c["systems"])
    assert said == ["map not saved: migration mind_map not live"]


def test_write_stops_on_any_other_refusal_of_the_map():
    c = _cut_dict()
    h = _NoMapColumn(HostedError("the hosted mind said 500: boom", status=500))
    with pytest.raises(HostedError):
        cut.write(h, c, say=lambda *_: None)
    assert not any(m == "POST" and p == "/rest/v1/mind_systems" for m, p, b in h.calls)


def test_a_hosted_error_carries_the_status_and_postgrest_code():
    from flint.hosted.client import _code
    assert _code(b'{"code":"PGRST204","message":"Could not find the \'map\' column"}') == "PGRST204"
    assert _code(b"not json") is None and _code(b"[1]") is None


def _held_run(tmp_path, monkeypatch):
    """A cut of shop (published) and gitea (held for a crash on a call named depend)."""
    def learn(w, budget, say=print):
        held = ["depend"] if w["name"] == "gitea" else []
        say(f"{w['name']}: 3 cases, 9 calls" + ("; held for review" if held else ""))
        return _system(w["name"], held)
    monkeypatch.setattr(cut, "learn_world", learn)
    monkeypatch.setattr(cut, "score", lambda lib, budget=0, say=print: {})
    worlds = tmp_path / "worlds.toml"
    worlds.write_text("".join(f'[[world]]\nname = "{n}"\nsource = "{n}"\nfolder = "."\naddress = "x"\n'
                              for n in ("shop", "gitea")))
    said = []
    result = cut.run(tmp_path / "out", worlds, None, None, say=said.append)
    return result, said


def _public_text(out):
    """Everything in OUT the workflow uploads: all but OUT/held."""
    return "".join(p.read_text() for p in out.rglob("*")
                   if p.is_file() and cut.HELD not in p.relative_to(out).parts)


def test_a_held_crash_is_named_only_in_the_folder_that_is_never_uploaded(tmp_path, monkeypatch):
    result, said = _held_run(tmp_path, monkeypatch)
    out = tmp_path / "out"
    assert result["held"] == [{"name": "gitea"}]
    assert "- Held gitea for review." in result["version"]["notes"]
    assert not any("depend" in line for line in said)
    public = _public_text(out)
    assert "depend" not in public and "Held gitea" in public
    assert not (out / "systems" / "gitea.flint").exists() and (out / "systems" / "shop.flint").is_file()
    assert not (out / "learned" / "gitea.json").exists() and (out / "learned" / "shop.json").is_file()
    held = out / cut.HELD
    assert "depend" in (held / "gitea.md").read_text()
    assert json.loads((held / "gitea.json").read_text())["held"] == ["depend"]
    assert (held / "gitea.flint").read_text() == _true_text("shop")


def test_a_rerun_resumes_a_held_app_from_the_held_folder(tmp_path, monkeypatch):
    _held_run(tmp_path, monkeypatch)
    monkeypatch.setattr(cut, "learn_world", lambda *a, **k: (_ for _ in ()).throw(AssertionError("relearned")))
    worlds = tmp_path / "worlds.toml"
    again = cut.run(tmp_path / "out", worlds, None, None, say=lambda *_: None)
    assert again["held"] == [{"name": "gitea"}]


def test_the_workflow_never_uploads_the_held_folder():
    text = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "mind.yml").read_text()
    assert "!cut/held/" in text


def _workflow():
    return (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "mind.yml").read_text()


def test_a_run_that_should_save_fails_without_the_key():
    text = _workflow()
    write = text.index('if [ "$WRITE" = "true" ]; then')
    check = text.index('if [ -z "$FLINT_SERVICE_KEY" ]; then', write)
    assert check < text.index("exit 1", check) < text.index("cut cut --write", check)
    assert '[ "$WRITE" = "true" ] && [ -n "$FLINT_SERVICE_KEY" ]' not in text


def test_a_held_app_fails_the_job_last_and_names_nothing():
    text = _workflow()
    held = text.index("- name: Held for review")
    assert held > text.index("actions/upload-artifact") > text.index("cut cut --write")
    step = text[held:]
    assert "if: always()" in step and "ls -A cut/held" in step and "exit 1" in step
    assert "An app was held for review; see the run locally." in step


class _FailsAt(_Hosted):
    """A database that refuses the nth POST of a system (or every DELETE, with undo=False)."""

    def __init__(self, nth=1, undo=True):
        super().__init__()
        self.nth, self.undo, self.posts = nth, undo, 0

    def request(self, method, path, body=None, query=None, signed=True):
        if method == "POST" and path == "/rest/v1/mind_systems":
            self.posts += 1
            if self.posts == self.nth:
                raise HostedError("the hosted mind said 500: boom", status=500)
        if method == "DELETE" and not self.undo:
            raise HostedError("can't reach the hosted mind (URLError)")
        self.calls.append((method, path, query))
        return [{"library": []}] if method == "GET" else None


def _deletes(h):
    return [(p, q) for m, p, q in h.calls if m == "DELETE"]


def test_a_save_that_fails_partway_deletes_the_new_version_and_its_systems():
    c = _cut_dict()
    c["systems"].append(dict(c["systems"][0], name="gitea"))
    h, said = _FailsAt(nth=2), []
    with pytest.raises(HostedError):
        cut.write(h, c, say=said.append)
    assert _deletes(h) == [("/rest/v1/mind_systems", {"version": "eq.vid"}),
                           ("/rest/v1/mind_versions", {"id": "eq.vid"})]
    assert said == ["Saving failed, so version vid was deleted again."]


def test_a_save_stopped_by_hand_deletes_the_new_version_too():
    class Stopped(_Hosted):
        def request(self, method, path, body=None, query=None, signed=True):
            if method == "PATCH":
                raise KeyboardInterrupt
            self.calls.append((method, path, query))
            return [{"library": []}] if method == "GET" else None
    h = Stopped()
    with pytest.raises(KeyboardInterrupt):
        cut.write(h, _cut_dict(), say=lambda *_: None)
    assert [p for p, q in _deletes(h)] == ["/rest/v1/mind_systems", "/rest/v1/mind_versions"]


def test_a_version_that_cant_be_deleted_is_named_for_deleting_by_hand():
    h, said = _FailsAt(nth=1, undo=False), []
    with pytest.raises(HostedError, match="boom"):
        cut.write(h, _cut_dict(), say=said.append)
    assert len(said) == 1 and "version vid couldn't be deleted" in said[0] and "by hand" in said[0]


def test_a_whole_save_deletes_nothing():
    h = _Hosted()
    cut.write(h, _cut_dict(), say=lambda *_: None)
    assert not any(m == "DELETE" for m, p, b in h.calls)
