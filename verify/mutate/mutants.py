"""Small wrong changes to the Verilog, one at a time.

    for m in mutants("braavos_crc.v", text): m.apply(text)
Each is a slip that a designer could make: another operator, a number off by one, a condition the wrong
way round, a missing assignment. Declarations, parameters and comments are left alone."""

import re
from dataclasses import dataclass

SWAPS = [  # (what to find, what to put, name)
    (r"(?<![=!<>])==(?!=)", "!=", "equal"), (r"!=(?!=)", "==", "not equal"),
    (r"&&", "||", "logic and"), (r"\|\|", "&&", "logic or"),
    (r"(?<![&~])&(?![&])", "|", "bit and"), (r"(?<![|])\|(?![|])", "&", "bit or"), (r"(?<!~)\^", "|", "exclusive or"),
    (r"(?<=[\w)\]}] )\+(?= [\w({])", "-", "plus"), (r"(?<=[\w)\]}] )-(?= [\w({])", "+", "minus"),
    (r"(?<![<])<(?![<=])", "<=", "less"), (r"(?<![>])>(?![>=])", ">=", "greater"), (r">=", ">", "at least"),
    (r"[~!](?=[\w({])", "", "not"),
]


@dataclass(frozen=True)
class Mutant:
    file: str
    line: int
    start: int
    end: int
    new: str
    kind: str

    def apply(self, text):
        return text[:self.start] + self.new + text[self.end:]

    def show(self, text):
        a = text.rfind("\n", 0, self.start) + 1
        b = text.find("\n", self.end)
        changed = text[a:self.start] + self.new + text[self.end:b]
        return " ".join(text[a:b].split("//")[0].split()), " ".join(changed.split("//")[0].split())


def _closing(text, i):
    """Index of the bracket that closes the one at i."""
    depth = 0
    for j in range(i, len(text)):
        depth += (text[j] in "([{") - (text[j] in ")]}")
        if not depth:
            return j
    raise ValueError("unbalanced")


def mutants(file, text):
    # Same length, with everything that must stay blanked out
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group())
    code = re.sub(r"//[^\n]*|/\*.*?\*/|\(\*.*?\*\)|`[^\n]*", blank, text, flags=re.S)
    code = re.sub(r"\bmodule\b.*?\)\s*;", blank, code, flags=re.S)
    code = re.sub(r"\b(?:localparam|parameter|integer|genvar)\b[^;]*;|\bfor\s*\([^)]*\)", blank, code)
    code = re.sub(r"\b(?:wire|reg|input|output|function)\b\s*(?:signed\s*)?(?:\[[^\]]*\])?", blank, code)
    out = []

    def add(a, b, new, kind):
        out.append(Mutant(file, text.count("\n", 0, a) + 1, a, b, new, kind))
    for find, new, kind in SWAPS:
        for m in re.finditer(find, code):
            add(m.start(), m.end(), new, kind)
    for m in re.finditer(r"\b(\d+)'([bdh])([0-9a-fA-F_]+)\b", code):
        width, base = int(m[1]), {"b": 2, "d": 10, "h": 16}[m[2]]
        v = (int(m[3], base) + 1) % (1 << width)
        add(m.start(), m.end(), f"{width}'d{v}", "number")
    for m in re.finditer(r"\bif\s*(\()", code):
        e = _closing(code, m.start(1))
        add(m.start(1), e + 1, "(!" + text[m.start(1):e + 1] + ")", "condition")
    for m in re.finditer(r"(?:[;)\n:]|\bbegin|\belse)[ ]*((?:[\w.]+(?:\[[^\]]*\])*|\{[^}]*\})\s*<=[^;]*;)", code):
        add(m.start(1), m.end(1), ";", "missing assignment")
    return sorted(out, key=lambda m: (m.start, m.kind))
