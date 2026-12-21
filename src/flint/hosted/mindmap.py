"""The compact map of a mind version, which the /mind page draws.

build_map turns a version's systems (name, source, rules, cases) into one JSON
document: the apps with their calls and case codes, the shapes found in two or
more apps, and the counts. The cut tool stores it in mind_versions.map.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from flint.records.lang import parse
from flint.records.shapes import case_shape

SENTENCES = Path(__file__).with_name("shape_sentences.toml")


def load_sentences(path: Path | None = None) -> dict[str, str]:
    """Shape key -> the reviewed sentence."""
    with open(path or SENTENCES, "rb") as f:
        data = tomllib.load(f)
    return {e["key"]: e["text"] for e in data.get("sentence", [])}


def build_map(number: str, created: str, systems: list[dict], sentences: dict[str, str]) -> dict:
    apps = []
    found: dict[str, dict[str, set[str]]] = {}  # shape key -> app -> call names
    for system in sorted(systems, key=lambda s: s["name"]):
        world = parse(system["rules"])
        calls = []
        for rules in sorted(world.calls, key=lambda r: r.sig.name):
            calls.append({"name": rules.sig.name, "codes": [c.code for c in rules.cases]})
            for case in rules.cases:
                shape = case_shape(rules.sig, case, world.schema)
                if shape is not None:
                    found.setdefault(shape.key(), {}).setdefault(system["name"], set()).add(rules.sig.name)
        source = system.get("source") or ""
        # the label is the source's first word ("Gitea 28.5.0" -> "Gitea"), else the app's name
        apps.append({"name": system["name"], "label": (source.split() or [system["name"]])[0],
                     "source": source, "calls": calls})
    shared = [{"key": key, "sentence": sentences.get(key),
               "apps": {app: sorted(names) for app, names in sorted(by_app.items())}}
              for key, by_app in found.items() if len(by_app) >= 2]
    shared.sort(key=lambda s: (-len(s["apps"]), s["key"]))
    return {"v": 1, "number": number, "created": created,
            "counts": {"apps": len(apps), "calls": sum(len(a["calls"]) for a in apps),
                       "cases": sum(s["cases"] for s in systems),
                       "shapes": len(found), "shared": len(shared)},
            "apps": apps, "shared": shared}


def main(argv: list[str] | None = None) -> None:
    """Build a version's map from a folder of `<name>.flint` rule files and write
    map.json plus map.sql (one update), for versions cut before maps existed."""
    import argparse
    import json

    from flint.hosted.cut import _q, case_count

    p = argparse.ArgumentParser(prog="python -m flint.hosted.mindmap")
    p.add_argument("--systems", required=True, type=Path, help="folder of <name>.flint files")
    p.add_argument("--number", required=True)
    p.add_argument("--created", required=True, help="UTC, e.g. 2026-12-19T20:42:04Z")
    p.add_argument("--version-id", required=True)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--source", action="append", default=[], metavar="NAME=TEXT",
                   help='a system\'s source, e.g. gitea="Gitea 28.5.0" (repeat per system)')
    a = p.parse_args(argv)
    sources = dict(s.split("=", 1) for s in a.source)
    systems = []
    for path in sorted(a.systems.glob("*.flint")):
        rules = path.read_text()
        name = path.stem
        systems.append({"name": name, "source": sources.get(name, name), "rules": rules,
                        "cases": case_count(parse(rules))})
    doc = build_map(a.number, a.created, systems, load_sentences())
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "map.json").write_text(text)
    (a.out / "map.sql").write_text(
        f"update public.mind_versions set map = {_q(json.dumps(doc))}::jsonb "
        f"where id = {_q(a.version_id)};\n")


if __name__ == "__main__":
    main()
