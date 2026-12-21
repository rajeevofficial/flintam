import json
import re
import subprocess
import sys
from pathlib import Path

from flint.tool.agents import BEGIN, END, init_codex

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "flint"
BANNED = ("verify", "verif", "audit", "trust", "confidence", "provenance", "co-authored")


def _cli_commands() -> set[str]:
    out = subprocess.run([sys.executable, "-m", "flint.cli", "--help"], capture_output=True,
                         text=True, check=True).stdout
    return set(re.findall(r"^    ([a-z][a-z-]*)\s", out, re.M))


def test_plugin_manifests_parse():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert market["name"] == "flintam"
    assert [p["name"] for p in market["plugins"]] == ["flint"]
    assert market["plugins"][0]["source"] == "./plugins/flint"
    assert manifest["name"] == "flint"
    assert manifest["description"] and manifest["version"]
    commands = _cli_commands()
    actions = {"learn": "learn", "why": "why", "what-if": "what-if", "diff": "diff"}
    assert sorted(p.name for p in (PLUGIN / "skills").iterdir()) == sorted([*actions, "flint"])
    for name, command in actions.items():
        text = (PLUGIN / "skills" / name / "SKILL.md").read_text()
        assert text.startswith(f"---\nname: {name}\ndescription:")
        assert "disable-model-invocation: true" in text  # the person runs these; the agent uses MCP
        used = re.findall(r"`flint ([a-z-]+)", text)
        assert used and set(used) <= commands, name
        assert "$ARGUMENTS" in text and f"flint {command}" in text
        front = text.split("---\n")[1]
        for line in front.splitlines():  # plain YAML: Codex refuses a value that opens a quote
            value = line.partition(": ")[2].strip()
            assert not value[:1] in "\"'" or value.endswith(value[0]), (name, line)
    skill = (PLUGIN / "skills" / "flint" / "SKILL.md").read_text()
    assert skill.startswith("---\nname: flint\ndescription:")
    for must in ("behaviour.flint", "flint why", "flint what-if", "--allow-host", "learn"):
        assert must in skill


def test_plugin_carries_the_mcp_server_for_claude_and_codex():
    mcp = json.loads((PLUGIN / ".mcp.json").read_text())
    assert mcp == {"mcpServers": {"flint": {"type": "stdio", "command": "flint", "args": ["mcp"]}}}
    assert "mcp" in _cli_commands()
    claude = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    codex = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())
    assert codex["name"] == claude["name"] == "flint"
    assert codex["version"] == claude["version"]
    assert codex["skills"] == "./skills/" and codex["mcpServers"] == "./.mcp.json"
    market = json.loads((ROOT / ".agents" / "plugins" / "marketplace.json").read_text())
    entry = market["plugins"][0]
    assert market["name"] == "flintam" and entry["name"] == "flint"
    assert entry["source"] == {"source": "local", "path": "./plugins/flint"}
    assert entry["policy"]["installation"] == "AVAILABLE" and entry["category"]


def test_init_codex_adds_the_mcp_server_once(tmp_path):
    from flint.tool.agents import MCP_TABLE, init_codex_mcp
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "config.toml").write_text('model = "x"\n')
    path = init_codex_mcp(tmp_path)
    first = path.read_text()
    assert first.startswith('model = "x"\n') and first.count(MCP_TABLE) == 1
    import tomllib
    assert tomllib.loads(first)["mcp_servers"]["flint"] == {
        "command": "flint", "args": ["mcp"], "startup_timeout_sec": 30, "tool_timeout_sec": 900}
    assert init_codex_mcp(tmp_path).read_text() == first
    mine = f'{MCP_TABLE}\ncommand = "/opt/flint"\nargs = ["mcp"]\ntool_timeout_sec = 120\n\n[other]\nx = 1\n'
    path.write_text(mine)
    kept = init_codex_mcp(tmp_path).read_text()  # the person's own table stays, gaining what it lacks
    assert tomllib.loads(kept)["mcp_servers"]["flint"] == {
        "command": "/opt/flint", "args": ["mcp"], "tool_timeout_sec": 120, "startup_timeout_sec": 30}
    assert tomllib.loads(kept)["other"] == {"x": 1}
    assert init_codex_mcp(tmp_path).read_text() == kept
    whole = f'{MCP_TABLE}\ncommand = "/opt/flint"\nstartup_timeout_sec = 5\ntool_timeout_sec = 60'
    path.write_text(whole)
    assert init_codex_mcp(tmp_path).read_text() == whole


def test_init_codex_idempotent(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# My project\n\nExisting notes.\n")
    path = init_codex(tmp_path)
    assert path == tmp_path / "AGENTS.md"
    first = path.read_text()
    assert first.startswith("# My project\n\nExisting notes.\n")
    assert first.count(BEGIN) == 1 and first.count(END) == 1
    assert "behaviour.flint" in first
    assert init_codex(tmp_path).read_text() == first
    fresh = tmp_path / "other"
    fresh.mkdir()
    assert init_codex(fresh).read_text().count(BEGIN) == 1


def test_init_codex_cli(tmp_path):
    out = subprocess.run([sys.executable, "-m", "flint.cli", "init", "codex", str(tmp_path)],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert str(tmp_path / "AGENTS.md") in out.stdout
    assert BEGIN in (tmp_path / "AGENTS.md").read_text()
    assert "[mcp_servers.flint]" in (tmp_path / ".codex" / "config.toml").read_text()


def test_guidance_never_allows_hosts_on_its_own():
    text = (PLUGIN / "skills" / "flint" / "SKILL.md").read_text().lower()
    assert "never pass `--allow-host`" in text
    assert "host the user has not named" in text


def test_plugin_text_has_no_banned_words():
    files = [p for p in list(PLUGIN.rglob("*")) + [ROOT / ".claude-plugin" / "marketplace.json",
                                                    ROOT / "src/flint/tool/agents.py"]
             if p.is_file() and p.suffix != ".png"]
    assert len(files) >= 7
    for f in files:
        low = f.read_text().lower()
        for word in BANNED:
            assert word not in low, (f.name, word)


def test_init_codex_replaces_block_in_place(tmp_path):
    (tmp_path / "AGENTS.md").write_text(f"before\n\n{BEGIN}\nold text\n{END}\n\nafter\n")
    text = init_codex(tmp_path).read_text()
    assert "old text" not in text and "behaviour.flint" in text
    assert text.startswith("before\n\n" + BEGIN) and text.endswith(END + "\n\nafter\n")
    assert text.count(BEGIN) == 1


def test_init_codex_refuses_unpaired_markers(tmp_path):
    import pytest
    for body in (f"mine\n{BEGIN}\nmore of mine\n", f"mine\n{END}\nthen\n{BEGIN}\nx\n"):
        (tmp_path / "AGENTS.md").write_text(body)
        with pytest.raises(ValueError, match="AGENTS.md"):
            init_codex(tmp_path)
        assert (tmp_path / "AGENTS.md").read_text() == body


def test_codex_guidance_covers_memory_and_the_hosted_mind(tmp_path):
    text = init_codex(tmp_path).read_text()
    for word in ("--fresh", "--local", "flint login", "flint share", "flint forget",
                 "same tests", "FOLDER"):
        assert word in text, word


def test_what_if_guidance_shows_a_change_in_the_rule_language(tmp_path):
    from flint.tool.agents import init_codex
    example = 'flint what-if "cancel: case o.status = shipped -> 200, o.status = cancelled"'
    root = Path(__file__).resolve().parents[2]
    for path in [root / "plugins/flint/skills/flint/SKILL.md", root / "plugins/flint/skills/what-if/SKILL.md"]:
        assert example in path.read_text(), path
    assert example in init_codex(tmp_path).read_text()


def test_registry_entry_matches_the_package():
    import json
    import tomllib
    root = Path(__file__).resolve().parents[2]
    server = json.loads((root / "server.json").read_text())
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    pkg, = server["packages"]
    assert pkg["identifier"] == project["name"] and "flint-am" in project["scripts"]
    assert server["version"] == pkg["version"] == project["version"]
    assert len(server["description"]) <= 100
    assert f"<!-- mcp-name: {server['name']} -->" in (root / "README.md").read_text()


def test_codex_shows_the_plugin_as_flintam_with_its_icon():
    face = json.loads((PLUGIN / ".codex-plugin" / "plugin.json").read_text())["interface"]
    assert face["displayName"] == "FlintAM" and face["developerName"] == "Spanflux LLC"
    assert face["websiteURL"] == "https://flintam.com" and face["shortDescription"].startswith("FlintAM ")
    assert face["logo"].startswith("./") and (PLUGIN / face["logo"]).is_file()
