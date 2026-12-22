"""Draws docs/charts/blind2.svg from evidence/blind2/results.json: on each of the
ten blind-test games, how many of 5 seeds FlintAM (starting blank) and the
explorer learned. Run: uv run python docs/charts/make_blind2_chart.py"""
from pathlib import Path

from flint.bench.report import read_results
from flint.bench.sets import OUTSIDE2, TRANSFER2

ROOT = Path(__file__).parents[2]
FLINT, EXPLORER, INK, MUTED, GRID = "#1f9d6b", "#9aa4ae", "#1d2329", "#5f6b76", "#e3e7eb"


def counts():
    runs = read_results(ROOT / "evidence/blind2/results.json")
    def n(agent, setting, game):
        return sum(r.learned for r in runs if r.agent == agent and r.game == game
                   and (setting is None or r.setting == setting))
    return [(g, n("flint", "blank", g), n("explorer", None, g)) for g in OUTSIDE2 + TRANSFER2]


def svg(rows) -> str:
    left, top, bar, gap, unit = 96, 64, 9, 10, 64
    w = left + 5 * unit + 30
    h = top + len(rows) * (2 * bar + gap) + 34 + 14
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
           f'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif" role="img" '
           f'aria-label="Seeds learned out of 5 on each blind-test game, FlintAM and the explorer">',
           f'<rect width="{w}" height="{h}" rx="10" fill="#ffffff"/>',
           f'<text x="16" y="26" font-size="14" font-weight="600" fill="{INK}">Games FlintAM had never seen: seeds learned, of 5</text>',
           f'<rect x="16" y="38" width="10" height="10" rx="2" fill="{FLINT}"/><text x="31" y="47" font-size="11" fill="{INK}">FlintAM, starting blank</text>',
           f'<rect x="150" y="38" width="10" height="10" rx="2" fill="{EXPLORER}"/><text x="165" y="47" font-size="11" fill="{INK}">Explorer (trial and memory)</text>']
    bottom = top + len(rows) * (2 * bar + gap)
    for k in range(6):
        x = left + k * unit
        out.append(f'<line x1="{x}" y1="{top - 4}" x2="{x}" y2="{bottom - gap + 4}" stroke="{GRID}"/>')
        out.append(f'<text x="{x}" y="{bottom + 10}" font-size="10" fill="{MUTED}" text-anchor="middle">{k}</text>')
    for i, (game, f, e) in enumerate(rows):
        y = top + i * (2 * bar + gap)
        if i == len(OUTSIDE2):
            out.append(f'<line x1="16" y1="{y - gap / 2}" x2="{w - 16}" y2="{y - gap / 2}" stroke="{MUTED}" stroke-dasharray="3 3"/>')
        out.append(f'<text x="{left - 8}" y="{y + bar + 3}" font-size="11" fill="{INK}" text-anchor="end">{game}</text>')
        for j, (v, c) in enumerate(((f, FLINT), (e, EXPLORER))):
            yy = y + j * bar
            if v:
                out.append(f'<rect x="{left}" y="{yy}" width="{v * unit}" height="{bar - 1}" rx="2" fill="{c}"/>')
            else:
                out.append(f'<text x="{left + 4}" y="{yy + bar - 2}" font-size="8" fill="{MUTED}">0</text>')
    out.append(f'<text x="16" y="{h - 12}" font-size="10" fill="{MUTED}">Above the line: 6 games in the author\'s style. Below: 4 that mix training ideas.</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    rows = counts()
    (ROOT / "docs/charts/blind2.svg").write_text(svg(rows))
    for r in rows:
        print(*r)
