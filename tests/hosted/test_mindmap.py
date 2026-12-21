"""The map of a mind version: apps, calls, case codes, shared shapes, counts."""
import json
import random
from pathlib import Path

from flint.hosted.mindmap import build_map, load_sentences

FIXTURES = Path(__file__).parent / "fixtures" / "mind-v0.1"
CASES = {"gitea": 42, "vikunja": 42, "kimai": 38, "redmine": 18, "listmonk": 33, "directus": 11}
SOURCES = {"gitea": "Gitea 28.5.0", "vikunja": "Vikunja v2.9.1", "kimai": "Kimai 2.76.0",
           "redmine": "Redmine 6.1.7", "listmonk": "listmonk v6.2.0", "directus": "Directus 12.7.0"}


def _systems():
    out = []
    for name, source in SOURCES.items():
        rules = (FIXTURES / f"{name}.flint").read_text()
        out.append({"name": name, "source": source, "rules": rules, "cases": CASES[name]})
    return out


def _map(sentences=None, systems=None):
    return build_map("0.1", "2026-12-19T20:42:04Z", systems or _systems(), sentences or {})


def test_counts():
    assert _map()["counts"] == {"apps": 6, "calls": 80, "cases": 184, "shapes": 73, "shared": 5}


def test_per_app_calls_and_cases():
    by_name = {a["name"]: a for a in _map()["apps"]}
    got = {n: (len(a["calls"]), sum(len(c["codes"]) for c in a["calls"])) for n, a in by_name.items()}
    assert got == {"gitea": (15, 42), "vikunja": (20, 42), "kimai": (12, 38),
                   "redmine": (13, 18), "listmonk": (14, 33), "directus": (6, 11)}
    assert by_name["gitea"]["label"] == "Gitea" and by_name["listmonk"]["label"] == "listmonk"
    assert by_name["gitea"]["source"] == "Gitea 28.5.0"


def test_gitea_depend_crashes():
    gitea = next(a for a in _map()["apps"] if a["name"] == "gitea")
    depend = next(c for c in gitea["calls"] if c["name"] == "depend")
    assert max(depend["codes"]) >= 500


def test_shared_shapes():
    shared = _map()["shared"]
    assert len(shared) == 5
    assert shared[0]["apps"] == {"gitea": ["add_label", "edit_comment"], "kimai": ["stop"],
                                 "listmonk": ["make_default", "send_optin"], "directus": ["comment"]}
    counts = [len(s["apps"]) for s in shared]
    assert counts == sorted(counts, reverse=True)


def test_sentences_fill_shared_shapes():
    sentences = load_sentences()
    assert len(sentences) == 5
    shared = _map(sentences)["shared"]
    assert shared[0]["sentence"] == "Only one role may do this."
    assert all(s["sentence"] for s in shared)
    assert {s["key"] for s in shared} == set(sentences)


def test_a_shape_without_a_sentence_is_null():
    assert all(s["sentence"] is None for s in _map({})["shared"])


def test_an_empty_or_missing_source_labels_the_app_by_its_name():
    systems = _systems()
    systems[0] = dict(systems[0], source="")
    systems[1] = dict(systems[1], source="   ")
    systems[2] = {k: v for k, v in systems[2].items() if k != "source"}
    apps = {a["name"]: a for a in _map(systems=systems)["apps"]}
    for s in systems[:3]:
        assert apps[s["name"]]["label"] == s["name"]
    assert apps["redmine"]["label"] == "Redmine"


def test_the_map_is_small():
    assert len(json.dumps(_map(load_sentences()))) < 100_000


def test_order_of_systems_does_not_matter():
    systems = _systems()
    shuffled = systems[:]
    random.Random(3).shuffle(shuffled)
    assert _map(systems=shuffled) == _map(systems=systems)


def test_main_writes_map_json_and_sql(tmp_path):
    from flint.hosted.mindmap import main
    out = tmp_path / "out"
    argv = ["--systems", str(FIXTURES), "--number", "0.1", "--created", "2026-12-19T20:42:04Z",
            "--version-id", "m20261219-204204", "--out", str(out)]
    for name, source in SOURCES.items():
        argv += ["--source", f"{name}={source}"]
    main(argv)
    got = json.loads((out / "map.json").read_text())
    assert got == build_map("0.1", "2026-12-19T20:42:04Z", _systems(), load_sentences())
    assert got["counts"] == {"apps": 6, "calls": 80, "cases": 184, "shapes": 73, "shared": 5}
    sql = (out / "map.sql").read_text()
    assert sql.startswith("update public.mind_versions set map = $flint$")
    assert sql.rstrip().endswith("$flint$::jsonb where id = $flint$m20261219-204204$flint$;")
    assert sql.count("update ") == 1
