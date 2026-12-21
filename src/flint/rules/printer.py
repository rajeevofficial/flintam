"""Write a GameSpec back out in Flint's rule language."""

from __future__ import annotations

from flint.model import Condition, GameSpec, Rule


def format_rule(rule: Rule) -> str:
    trigger = "every" if rule.trigger == "every" else f"on {rule.trigger}"
    lhs = " | ".join(
        " ".join(("no " if t.negated else "") + t.name for t in cell) for cell in rule.lhs
    )
    rhs = " | ".join(" ".join(cell) for cell in rule.rhs)
    marks = "".join(f" {m}" for m, on in (("repeat", rule.repeat), ("also", rule.also)) if on)
    tail = ""
    if rule.when:
        tail += " when " + " and ".join(format_condition(c) for c in rule.when)
    for e in rule.then:
        tail += f" then {e.kind} {e.a} ->" + (f" {e.b}" if e.b else "")
    return f"{trigger} {rule.direction}{marks}: [ {lhs} ] -> [ {rhs} ]{tail}"


def format_condition(cond: Condition) -> str:
    if cond.kind in ("all_on", "some_on"):
        return f"{cond.kind[:-3]} {cond.a} on {cond.b}"
    return f"{cond.kind} {cond.a}"


def format_game(spec: GameSpec) -> str:
    out = [f"game {spec.name}", "layers " + " ".join(spec.layers), "objects"]
    out += [f"  {o.name} {o.layer} {o.color}" for o in spec.objects]
    if spec.kinds:
        out.append("kinds")
        out += [f"  {k} = {' '.join(members)}" for k, members in spec.kinds.items()]
    out.append("legend")
    out += [f"  {c} = {' '.join(names)}" for c, names in spec.legend.items()]
    out.append("rules")
    out += ["  " + format_rule(r) for r in spec.rules]
    out.append("win")
    out += ["  " + format_condition(c) for c in spec.win]
    out.append("lose")
    out += ["  " + format_condition(c) for c in spec.lose]
    out.append("levels")
    for level in spec.levels:
        out += list(level)
        out.append("")
    return "\n".join(out)
