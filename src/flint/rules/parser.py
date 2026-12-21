"""Read a game file written in Flint's rule language.

The format, section by section, is described in docs/rule-language.md.
Every mistake is reported as a ParseError carrying the line it was found on.
"""

from __future__ import annotations

import re

from flint.model import (
    Effect,
    RULE_DIRECTIONS,
    Condition,
    GameSpec,
    ObjectType,
    Rule,
    Term,
)

SECTIONS = ("game", "layers", "objects", "kinds", "legend", "rules", "win", "lose", "levels")
MAX_SIDE = 64
MAX_PATTERN = 3

_RULE = re.compile(
    r"^(?P<trigger>on\s+\S+|every)\s*(?P<dir>[^:\s]+)?(?P<marks>(?:\s+(?:repeat|also))*)\s*:\s*"
    r"(?P<lhs>\[[^\]]*\])\s*->\s*(?P<rhs>\[[^\]]*\])(?P<tail>.*)$"
)


# Words a rule is written with; no object or kind may take one as its name.
RESERVED = ("no", "on", "all", "some", "every", "when", "then", "one", "repeat", "also", "and")


class ParseError(Exception):
    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


def _strip_comment(text: str) -> str:
    return text.split("--", 1)[0].strip()


class _Parser:
    def __init__(self, text: str):
        self.lines = text.splitlines()
        self.name: str | None = None
        self.layers: tuple[str, ...] = ()
        self.objects: dict[str, ObjectType] = {}
        self.kinds: dict[str, tuple[str, ...]] = {}
        self.legend: dict[str, tuple[str, ...]] = {}
        self.rules: list[Rule] = []
        self.win: list[Condition] = []
        self.lose: list[Condition] = []
        self.levels: list[tuple[str, ...]] = []
        self.section_line: dict[str, int] = {}

    # -- sections ---------------------------------------------------------

    def parse(self) -> GameSpec:
        section: str | None = None
        order = -1
        i = 0
        while i < len(self.lines):
            lineno = i + 1
            text = _strip_comment(self.lines[i])
            i += 1
            if not text:
                continue
            word = text.split()[0]
            is_header = word in SECTIONS and (
                word in ("game", "layers") or len(text.split()) == 1
            )
            if is_header:
                new_order = SECTIONS.index(word)
                if new_order <= order:
                    raise ParseError(lineno, f"section '{word}' is out of order or repeated")
                self._check_skipped(order, new_order, lineno)
                order, section = new_order, word
                self.section_line[word] = lineno
                if word == "game":
                    parts = text.split()
                    if len(parts) != 2:
                        raise ParseError(lineno, "expected 'game <Name>'")
                    self.name = parts[1]
                elif word == "layers":
                    self._layers(text.split()[1:], lineno)
                elif word == "levels":
                    self._levels(i)
                    break
                continue
            if len(text.split()) == 1 and section not in ("legend",) and "=" not in text:
                if section in (None, "game", "layers", "objects", "kinds"):
                    raise ParseError(lineno, f"unknown section '{word}'")
            if section in (None, "game", "layers"):
                raise ParseError(lineno, f"unexpected line '{text}'")
            getattr(self, "_" + section)(text, lineno)
        return self._finish()

    def _check_skipped(self, order: int, new_order: int, lineno: int) -> None:
        for skipped in SECTIONS[order + 1 : new_order]:
            if skipped not in ("lose", "kinds"):
                raise ParseError(lineno, f"missing section '{skipped}' before '{SECTIONS[new_order]}'")

    def _layers(self, names: list[str], lineno: int) -> None:
        if not names:
            raise ParseError(lineno, "expected at least one layer")
        if len(set(names)) != len(names):
            raise ParseError(lineno, "a layer is named twice")
        self.layers = tuple(names)

    def _objects(self, text: str, lineno: int) -> None:
        parts = text.split()
        if len(parts) != 3:
            raise ParseError(lineno, f"expected 'name layer color', got '{text}'")
        name, layer, color_text = parts
        if name in self.objects:
            raise ParseError(lineno, f"object '{name}' defined twice")
        if name in self.layers:
            raise ParseError(lineno, f"object '{name}' has the same name as a layer")
        if name in RESERVED:
            raise ParseError(lineno, f"'{name}' is a reserved word")
        if layer not in self.layers:
            raise ParseError(lineno, f"unknown layer '{layer}'")
        try:
            color = int(color_text)
        except ValueError:
            raise ParseError(lineno, f"color must be 0-15, got '{color_text}'") from None
        if not 0 <= color <= 15:
            raise ParseError(lineno, f"color must be 0-15, got {color}")
        self.objects[name] = ObjectType(name, layer, color)

    def _kinds(self, text: str, lineno: int) -> None:
        name, eq, rest = text.partition("=")
        name, members = name.strip(), tuple(rest.split())
        if not eq or not name or len(name.split()) != 1:
            raise ParseError(lineno, f"expected 'name = object object ...', got '{text}'")
        if name in self.objects or name in self.layers or name in self.kinds:
            raise ParseError(lineno, f"kind '{name}' is already a name")
        if name in RESERVED:
            raise ParseError(lineno, f"'{name}' is a reserved word")
        if not members:
            raise ParseError(lineno, f"kind '{name}' has no members")
        layers = {self._object(m, lineno).layer for m in members}
        if len(layers) != 1:
            raise ParseError(lineno, f"the members of kind '{name}' must share a layer")
        self.kinds[name] = members

    def _legend(self, text: str, lineno: int) -> None:
        raw = self.lines[lineno - 1].strip()
        # The legend character may itself be '-', so read it from the raw line.
        char = raw[0] if raw else ""
        rest = raw[1:].lstrip()
        if not rest.startswith("="):
            raise ParseError(lineno, f"expected 'c = objects', got '{text}'")
        names = _strip_comment(rest[1:]).split()
        if len(raw.split("=", 1)[0].strip()) != 1:
            raise ParseError(lineno, "a legend character must be one character")
        if char in self.legend:
            raise ParseError(lineno, f"legend character '{char}' defined twice")
        if not names:
            raise ParseError(lineno, f"legend character '{char}' maps to nothing")
        layers_used: set[str] = set()
        for n in names:
            obj = self._object(n, lineno)
            if obj.layer in layers_used:
                raise ParseError(lineno, f"two objects on layer '{obj.layer}' in one cell")
            layers_used.add(obj.layer)
        self.legend[char] = tuple(names)

    def _rules(self, text: str, lineno: int) -> None:
        m = _RULE.match(text)
        if not m:
            raise ParseError(lineno, f"cannot read rule '{text}'")
        trigger_text = m.group("trigger").split()
        if trigger_text[0] == "every":
            trigger = "every"
        else:
            trigger = trigger_text[1]
            if trigger not in ("move", "up", "down", "left", "right", "act"):
                raise ParseError(lineno, f"unknown trigger 'on {trigger}'")
        direction = m.group("dir")
        if direction is None:
            raise ParseError(lineno, "a rule needs a direction: >, up, down, left, right or any")
        if direction not in RULE_DIRECTIONS:
            raise ParseError(lineno, f"unknown direction '{direction}'")
        if direction == ">" and trigger in ("every", "act"):
            raise ParseError(lineno, f"'>' needs a move trigger, not '{trigger}'")
        lhs_cells = self._cells(m.group("lhs"), lineno)
        rhs_cells = self._cells(m.group("rhs"), lineno)
        if len(lhs_cells) != len(rhs_cells):
            raise ParseError(lineno, "left and right sides differ in length")
        if not 1 <= len(lhs_cells) <= MAX_PATTERN:
            raise ParseError(lineno, f"pattern length must be 1 to {MAX_PATTERN}")
        lhs = tuple(self._lhs_cell(c, lineno) for c in lhs_cells)
        rhs = tuple(self._rhs_cell(c, lineno) for c in rhs_cells)
        bound = {t.name for cell in lhs for t in cell if not t.negated}
        for cell in rhs:
            for name in cell:
                if name in self.kinds and name not in bound:
                    raise ParseError(lineno, f"kind '{name}' on the right side is not matched on the left")
        marks = m.group("marks").split()
        if len(set(marks)) != len(marks):
            raise ParseError(lineno, "a mark is written twice")
        if "also" in marks and trigger == "every":
            raise ParseError(lineno, "'also' is for action rules, not 'every'")
        when, then = self._tail(m.group("tail").strip(), lineno)
        self.rules.append(Rule(trigger, direction, lhs, rhs, lineno,
                               repeat="repeat" in marks, also="also" in marks,
                               when=when, then=then))

    def _tail(self, text: str, lineno: int) -> tuple[tuple[Condition, ...], tuple[Effect, ...]]:
        """`when <condition> and ...` then `then one|all X -> Y` ..., after a rule;
        Y may be left out to remove the X."""
        if not text:
            return (), ()
        words = text.split()
        if words[0] not in ("when", "then"):
            raise ParseError(lineno, f"cannot read '{text}' after the rule")
        when: list[Condition] = []
        then: list[Effect] = []
        parts = re.split(r"\s+then\s+|^then\s+", text)
        head, effects = parts[0].strip(), [p.strip() for p in parts[1:]]
        if head:
            if not head.startswith("when "):
                raise ParseError(lineno, f"cannot read '{head}'")
            for cond in re.split(r"\s+and\s+", head[5:].strip()):
                when.append(self._condition(cond, lineno))
        for eff in effects:
            m = re.fullmatch(r"(one|all)\s+(\S+)\s*->\s*(\S+)?", eff)
            if not m:
                raise ParseError(lineno, f"cannot read effect '{eff}'")
            self._layer_of(m.group(2), lineno)
            if m.group(3) is not None:
                self._object(m.group(3), lineno)
            then.append(Effect(m.group(1), m.group(2), m.group(3)))
        if not when and not then:
            raise ParseError(lineno, f"cannot read '{text}' after the rule")
        return tuple(when), tuple(then)

    def _cells(self, text: str, lineno: int) -> list[list[str]]:
        inner = text.strip()[1:-1]
        if "[" in inner or "]" in inner:
            raise ParseError(lineno, "patterns cannot be nested")
        return [cell.split() for cell in inner.split("|")]

    def _lhs_cell(self, tokens: list[str], lineno: int) -> tuple[Term, ...]:
        terms: list[Term] = []
        i = 0
        while i < len(tokens):
            negated = tokens[i] == "no"
            if negated:
                i += 1
                if i == len(tokens):
                    raise ParseError(lineno, "'no' must be followed by a name")
            name = tokens[i]
            if name not in self.objects and name not in self.layers and name not in self.kinds:
                raise ParseError(lineno, f"unknown name '{name}'")
            terms.append(Term(name, negated))
            i += 1
        return tuple(terms)

    def _rhs_cell(self, tokens: list[str], lineno: int) -> tuple[str, ...]:
        layers_used: set[str] = set()
        for name in tokens:
            if name in self.layers:
                raise ParseError(lineno, f"layer name '{name}' is not allowed on the right side")
            layer = self._layer_of(name, lineno)
            if layer in layers_used:
                raise ParseError(lineno, f"two objects on layer '{layer}' in one cell")
            layers_used.add(layer)
        return tuple(tokens)

    def _condition(self, text: str, lineno: int) -> Condition:
        parts = text.split()
        if len(parts) == 4 and parts[0] in ("all", "some") and parts[2] == "on":
            self._layer_of(parts[1], lineno)
            self._layer_of(parts[3], lineno)
            return Condition(parts[0] + "_on", parts[1], parts[3])
        if len(parts) == 2 and parts[0] in ("no", "some"):
            self._layer_of(parts[1], lineno)
            return Condition(parts[0], parts[1], None)
        raise ParseError(lineno, f"cannot read condition '{text}'")

    def _win(self, text: str, lineno: int) -> None:
        self.win.append(self._condition(text, lineno))

    def _lose(self, text: str, lineno: int) -> None:
        self.lose.append(self._condition(text, lineno))

    def _levels(self, start: int) -> None:
        block: list[str] = []
        block_line = 0
        for i in range(start, len(self.lines) + 1):
            row = self.lines[i].rstrip() if i < len(self.lines) else ""
            if row:
                if not block:
                    block_line = i + 1
                block.append(row)
                continue
            if block:
                self._level(block, block_line)
                block = []

    def _level(self, rows: list[str], lineno: int) -> None:
        width = len(rows[0])
        for k, row in enumerate(rows):
            if len(row) != width:
                raise ParseError(lineno + k, "level rows differ in width")
            for ch in row:
                if ch not in self.legend:
                    raise ParseError(lineno + k, f"character '{ch}' is not in the legend")
        if width > MAX_SIDE or len(rows) > MAX_SIDE:
            raise ParseError(lineno, f"level larger than {MAX_SIDE} cells on a side")
        self.levels.append(tuple(rows))

    # -- helpers ----------------------------------------------------------

    def _object(self, name: str, lineno: int) -> ObjectType:
        if name not in self.objects:
            raise ParseError(lineno, f"unknown name '{name}'")
        return self.objects[name]

    def _layer_of(self, name: str, lineno: int) -> str:
        """The layer of an object or of a kind's members."""
        if name in self.kinds:
            return self.objects[self.kinds[name][0]].layer
        return self._object(name, lineno).layer

    def _finish(self) -> GameSpec:
        last = len(self.lines) or 1
        if self.name is None:
            raise ParseError(1, "missing 'game <Name>' line")
        for required in ("layers", "objects", "legend", "rules", "win", "levels"):
            if required not in self.section_line:
                raise ParseError(last, f"missing section '{required}'")
        if not self.win:
            raise ParseError(self.section_line["win"], "the win section needs at least one condition")
        if not self.levels:
            raise ParseError(self.section_line["levels"], "the game has no levels")
        return GameSpec(
            name=self.name,
            layers=self.layers,
            objects=tuple(self.objects.values()),
            legend=dict(self.legend),
            rules=tuple(self.rules),
            win=tuple(self.win),
            lose=tuple(self.lose),
            levels=tuple(self.levels),
            kinds=dict(self.kinds),
        )


def parse_game(text: str) -> GameSpec:
    """Read a game file. Raises ParseError, with a line number, on any mistake."""
    return _Parser(text).parse()
