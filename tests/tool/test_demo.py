import re

from flint.cli import main

WORDS = re.compile(r"verify|audit|trust|confidence|provenance", re.I)


def test_demo_learns_imagines_and_shows_an_invention(tmp_path, capsys):
    assert main(["demo", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    # 1: learned the shop, showed its ship rule and what it found on the way
    assert "call ship(order o) as user u" in out
    assert "o.status in {cancelled, paid, refunded} -> 200" in out
    assert re.search(r"crash +refund: case u.role = staff -> 500, try \d+", out)
    # 2: the what-if, in the model only
    assert "order.status can no longer go from cancelled to shipped" in out
    assert "200 before, 409 now" in out
    # 3: the saved invention, with a level
    assert "before  on move >: [ c2 | c13 ] -> [  | c11 ]" in out
    assert "#..#.A##" in out
    assert not WORDS.search(out)
    # the folder works with the other commands afterwards
    shop = tmp_path / "shop"
    assert (shop / "behaviour.flint").is_file() and (shop / "behaviour.evidence.jsonl").is_file()
    assert main(["what-if", "--config", str(shop), "--depth", "1",
                 "cancel: case o.status = shipped -> 200, o.status = cancelled"]) == 0


def test_demo_data_ships_in_the_package():
    from importlib import resources
    data = resources.files("flint.tool.demo_data")
    assert (data / "keys-s0.flint").is_file() and (data / "keys-s0.json").is_file()
