"""Guards for the public docs: no internal traces, no claims the project ruled
out, no broken local links, and no commands the command line doesn't have."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def public_docs() -> list[Path]:
    found = [ROOT / name for name in ("README.md", "CONTRIBUTING.md", "SAFETY.md")]
    found += sorted((ROOT / "docs").glob("*.md"))
    found += sorted((ROOT / "evidence").glob("**/*.md"))
    return [p for p in found if p.is_file()]


PUBLIC_DOCS = public_docs()

INTERNAL = ["/Users/", "Drive/Claude", "claude.ai", "Claude", "Anthropic", "Co-Authored",
            "superpowers", "ledger", "Causiva", "HANDOFF", "BUSINESS-PLAN"]
# The product the plugin is for, and its install command; "Claude" on its own
# is still caught.
ALLOWED = ["Claude Code", "claude plugin "]
RULED_OUT = ["llms can't", "llms cannot", "language models can't", "language models cannot",
             "is conscious", "learns any game", "trust in ai", "provenance"]
# Ruled out wherever a word starts with them: "verified", "audits", "trusted",
# "confidently" all count.
RULED_OUT_PREFIXES = ["verif", "audit", "trust", "confiden"]


def _name(path: Path) -> str:
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name


def _hits(words: list[str], paths: list[Path], allowed: list[str] = (),
          prefix: bool = False) -> list[str]:
    hits = []
    for path in paths:
        for n, line in enumerate(path.read_text().splitlines(), 1):
            low = line.lower()
            for ok in allowed:
                low = low.replace(ok.lower(), "")
            for w in words:
                found = (re.search(rf"\b{re.escape(w.lower())}", low) if prefix
                         else w.lower() in low)
                if found:
                    hits.append(f"{_name(path)}:{n}: {w}")
    return hits


def test_no_internal_traces():
    assert _hits(INTERNAL, PUBLIC_DOCS, ALLOWED) == []


def test_no_ruled_out_claims():
    assert _hits(RULED_OUT, PUBLIC_DOCS) == []
    assert _hits(RULED_OUT_PREFIXES, PUBLIC_DOCS, prefix=True) == []


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


def _anchors(path: Path) -> set[str]:
    heads = [line.lstrip("#").strip() for line in path.read_text().splitlines()
             if line.startswith("#")]
    return {slug(h) for h in heads}


LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def _without_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`]*`", "", text)


def broken_links(paths: list[Path]) -> list[str]:
    bad = []
    for path in paths:
        for target in LINK.findall(_without_code(path.read_text())):
            if re.match(r"(https?|mailto):", target):
                continue
            file, _, anchor = target.partition("#")
            dest = (path.parent / file).resolve() if file else path
            if not dest.exists():
                bad.append(f"{_name(path)}: {target} (no such file)")
            elif anchor and dest.suffix == ".md" and anchor not in _anchors(dest):
                bad.append(f"{_name(path)}: {target} (no such heading)")
    return bad


def test_local_links_resolve():
    assert broken_links(PUBLIC_DOCS) == []


def subcommands() -> set[str]:
    src = (ROOT / "src" / "flint" / "cli.py").read_text()
    return set(re.findall(r'add_parser\("([\w-]+)"', src))


COMMAND = re.compile(r"^\s*(?:[A-Z_][A-Z0-9_]*=\S*\s+)*(?:uv run )?flint ([\w-]+)")


def unknown_commands(paths: list[Path]) -> list[str]:
    known, bad = subcommands(), []
    for path in paths:
        for block in re.findall(r"```[^\n]*\n(.*?)```", path.read_text(), flags=re.S):
            for line in block.splitlines():
                m = COMMAND.match(line)
                if m and m.group(1) not in known:
                    bad.append(f"{_name(path)}: {line.strip()}")
    return bad


def test_the_readme_works_on_pypi():
    """PyPI shows the README on its own page, where a link into the repository leads nowhere."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)", text) + re.findall(r'(?:src|href)="([^"]+)"', text)
    assert links
    assert [u for u in links if not u.startswith(("https://", "#"))] == []


def test_commands_exist():
    assert unknown_commands(PUBLIC_DOCS) == []


def test_the_checks_catch_problems(tmp_path):
    page = tmp_path / "page.md"
    page.write_text("Built with Claude.\n\nSee [missing](nowhere.md) and [x](#no-heading).\n\n"
                    "```\nuv run flint fly walk\n```\n")
    env_page = tmp_path / "env.md"
    env_page.write_text("```\nGEMINI_API_KEY=x uv run flint fly walk\n```\n")
    assert _hits(INTERNAL, [page])
    product = tmp_path / "product.md"
    product.write_text("A plugin for Claude Code.\n")
    assert _hits(INTERNAL, [product], ALLOWED) == []
    product.write_text("A plugin for Claude Code, made with Claude.\n")
    assert _hits(INTERNAL, [product], ALLOWED)
    words = tmp_path / "words.md"
    words.write_text("Flint verifies it.\nWe trusted it.\nAuditing.\nConfidently.\n")
    assert len(_hits(RULED_OUT_PREFIXES, [words], prefix=True)) == 4
    words.write_text("Entrust, distrust: the prefix starts a word.\n")
    assert _hits(RULED_OUT_PREFIXES, [words], prefix=True) == []
    assert len(broken_links([page])) == 2
    assert unknown_commands([page])
    assert unknown_commands([env_page])
    hyphen = tmp_path / "hyphen.md"
    hyphen.write_text("```\nuv run flint what-if x\nuv run flint what-not x\n```\n")
    assert len(unknown_commands([hyphen])) == 1
    assert slug("How Flint learns, plays & invents") == "how-flint-learns-plays--invents"
