"""The GitHub Action at the repo root (action.yml), checked as text: the engine has
no YAML parser, and the shape that matters here is simple."""
import re

from toolworlds import ROOT

ACTION = (ROOT.parent / "action.yml").read_text()
WORDS = re.compile(r"verify|audit|trust|confidence|provenance", re.I)


def _run_blocks(text):
    """The shell lines of every `run:` step."""
    blocks, inside, indent = [], False, 0
    for line in text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("run:"):
            inside, indent = True, len(line) - len(stripped)
            blocks.append(stripped[4:])
            continue
        if inside and stripped and len(line) - len(stripped) <= indent:
            inside = False
        if inside:
            blocks.append(line)
    return "\n".join(blocks)


def test_action_is_composite_and_installs_flint_from_its_own_tag():
    assert "using: composite" in ACTION
    assert 'pip install --quiet "$GITHUB_ACTION_PATH"' in ACTION


def test_action_writes_the_job_summary_and_maps_exit_codes():
    assert '--summary "$GITHUB_STEP_SUMMARY"' in ACTION
    for result in ("result=match", "result=changed", "result=stopped"):
        assert result in ACTION


def test_waiting_takes_any_http_answer_as_up():
    # A service that refuses a call without a caller (401) is still up; curl -f would wait forever.
    assert "curl -sf" not in ACTION and "curl -f" not in ACTION
    assert 'curl -s -o /dev/null --max-time 2 "$READY_URL"' in ACTION


def test_inputs_reach_the_shell_only_through_env():
    # ${{ inputs.x }} inside a run block would let an input inject shell code.
    assert "${{" not in _run_blocks(ACTION)


def test_action_needs_no_secrets_and_keeps_to_its_words():
    assert "secrets." not in ACTION and "token" not in ACTION.lower()
    assert not WORDS.search(ACTION)
