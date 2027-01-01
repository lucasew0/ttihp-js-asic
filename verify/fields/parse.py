"""The register table of docs/registers.md, read back into a list of registers, so that the chip can be held to it.

A register stands at one or more host addresses (a group like the four bit-engines, and a register that repeats within a group); it has a reset value (or none)
and a list of fields, each with its bits, its access (rw, ro, wo, rc, w1c, fifo) and the words of its description. The numbers come from the table as it stands now, so a
wrong address, reset or access in the manual makes a test fail."""

import os
import re
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))

ACCESS = {"rw", "ro", "wo", "rc", "w1c", "fifo"}


@dataclass
class Field:
    name: str
    hi: int
    lo: int
    access: str
    meaning: str

    @property
    def mask(self):
        return (2 << self.hi) - (1 << self.lo)


@dataclass
class Reg:
    group: str
    name: str
    base: int                           # first host address
    reset: int | None
    fields: list
    stride: int = 0                     # if it repeats within its group
    count: int = 1

    def addrs(self, gstride, gcount):
        for g in range(gcount):
            for i in range(self.count):
                yield self.base + g * gstride + i * self.stride

    @property
    def mask(self):
        m = 0
        for f in self.fields:
            m |= f.mask
        return m

    def access_of(self, accs):
        return {f.access for f in self.fields} == set(accs if isinstance(accs, (set, list)) else [accs])


def _num(s):
    s = s.strip()
    return int(s, 16) if s.startswith("0x") else int(s)


def registers():
    """Every register of the table, each tagged with its group's stride and count (on the register itself as gstride/gcount)."""
    docs = os.environ.get("MANUAL") or os.path.join(HERE, "../../docs")
    text = open(os.path.join(docs, "registers.md")).read()
    out, gbase, gstride, gcount, gname, reg = [], 0, 0, 1, "", None
    for line in text.splitlines():
        h = re.match(r"## (.+?): (0x[0-9A-Fa-f]+)(?: \+ (0x[0-9A-Fa-f]+) each, (\d+))?", line)
        if h:
            gname, gbase = h[1], _num(h[2])
            gstride, gcount = (_num(h[3]), int(h[4])) if h[3] else (0, 1)
            continue
        if gname.endswith("instructions") or not line.startswith("|"):
            if line.startswith("## "):
                gname = ""                      # a section that is not a register group
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 7 or cells[0] in ("Offset", "---"):
            continue
        off, name, reset, bits, fname, access, meaning = cells
        if off:                                 # a new register
            m = re.match(r"(0x[0-9A-Fa-f]+)(?: \(\+(0x[0-9A-Fa-f]+|\d+) each, (\d+)\))?", off)
            stride, count = (_num(m[2]), int(m[3])) if m[2] else (0, 1)
            reg = Reg(gname, name, gbase + _num(m[1]), _num(reset) if reset else None, [], stride, count)
            reg.gstride, reg.gcount = gstride, gcount
            out.append(reg)
        assert access in ACCESS, f"{name}.{fname}: unknown access {access!r}"
        hi, lo = (int(x) for x in (bits.split(":") if ":" in bits else (bits, bits)))
        reg.fields.append(Field(fname, hi, lo, access, meaning))
    return out


if __name__ == "__main__":
    rs = registers()
    print(len(rs), "registers,", sum(r.count * r.gcount for r in rs), "addresses")
    for r in rs:
        print(f"{r.group[:12]:12} {r.name:14} {hex(r.base)} reset {r.reset} x{r.count}/{r.gcount} {'|'.join(f.name+':'+f.access for f in r.fields)}")
