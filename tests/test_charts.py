import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_the_readme_chart_matches_the_evidence():
    spec = importlib.util.spec_from_file_location("chart", ROOT / "docs/charts/make_blind2_chart.py")
    chart = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(chart)
    assert (ROOT / "docs/charts/blind2.svg").read_text() == chart.svg(chart.counts())
