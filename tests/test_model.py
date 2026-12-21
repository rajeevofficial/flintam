from flint.model import ACTIONS, MOVES, Condition, GameSpec, ObjectType


def test_spec_lookups():
    spec = GameSpec(
        name="T",
        layers=("background", "solid"),
        objects=(ObjectType("floor", "background", 0), ObjectType("player", "solid", 2)),
        legend={".": ("floor",), "P": ("floor", "player")},
        rules=(),
        win=(Condition("some", "player", None),),
        lose=(),
        levels=((".P",),),
    )
    assert spec.object("player").color == 2
    assert spec.layer_index("solid") == 1
    assert ACTIONS[-1] == "reset" and len(MOVES) == 5
