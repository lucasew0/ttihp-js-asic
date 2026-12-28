"""The chip's registers and instructions as data (spec.toml), a disassembler, and generated files.

    python -m braavos.spec            write docs/registers.md and sw/c/braavos_regs.h
    python -m braavos.spec --check    only say whether they are up to date"""

import os
import sys
import tomllib
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
Register = namedtuple("Register", "block name index port reset fields")     # port: address within the 256 registers
Field = namedtuple("Field", "name hi lo access doc")

with open(os.path.join(HERE, "spec.toml"), "rb") as _f:
    SPEC = tomllib.load(_f)


def registers():
    """Every register of the chip, engine by engine."""
    for block, b in SPEC["blocks"].items():
        for i in range(b["count"]):
            for r in b["regs"]:
                for k in range(r.get("count", 1)):
                    yield Register(block, r["name"], (i, k), b["base"] + i * b["stride"] + r["at"] + k * r.get("stride", 0),
                                   r.get("reset"), [Field(*f) for f in r["fields"]])


def fields(op, word):
    """Operands of `word` if it is this kind of instruction, else None."""
    out = {}
    for i, c in enumerate(op["bits"]):
        bit = word >> (15 - i) & 1
        if c in "01":
            if bit != int(c):
                return None
        elif c != "x":
            out[c] = out.get(c, 0) << 1 | bit
    return out


def disassemble_bit(word):
    """A bit-engine instruction as the assembler takes it; None for a word that means nothing."""
    t = SPEC["bit_engine"]
    for op in t["ops"]:
        f = fields(op, word)
        if f is None:
            continue
        n = op["name"]
        if n == "jmp":
            if f["c"] >= len(t["cond"]):
                return None
            lane = f" l{f['l']}" if t["cond"][f["c"]] == "pin" else ""
            return f"jmp {'!' * f['n']}{t['cond'][f['c']]}{lane} {f['a']}"
        if n == "wait" and "q" in f:
            s = f"wait {(('low', 'high'), ('fall', 'rise'))[f['q']][f['p']]} l{f['l']}" + " resync" * f["r"]
        elif n == "wait":
            if f["e"] not in (2, 3, 4):
                return None
            s = f"wait {'!' * (not f['p'])}{('txavail', 'doorbell', 'reflex')[f['e'] - 2]}"
        elif n == "out":
            s = f"out l{f['l']} {('tsr', '0', '1', 'reflex')[f['e']]}" + " crc" * f["c"]
        elif n == "outsum":
            s = f"out l{f['l']} sum"
        elif n == "insum":
            s = f"in l{f['l']}" + " dec" * f["e"] + " sum"
        elif n == "in":
            s = f"in l{f['l']}" + " dec" * f["e"] + " crc" * f["c"]
        elif n == "set":
            s = "set " + " ".join(f"l{i}={f['v'] >> i & 1}" for i in range(4) if f["m"] >> i & 1)
        elif n == "ld":
            if f["e"] == 3:
                return None
            return f"ld {'xy'[f['r']]} {(f['i'], 'rx', 'rxcnt')[f['e']]}"
        else:
            names = {0: ("block",), 1: ("block",), 3: ("reflex", "coll", "err", "rx"), 4: ("tx", "rx"), 5: ("txstuff", "rxdestuff"), 8: ("tx", "rx"), 9: ("tx", "rx")}
            s = ("pull", "push", "irq", "clr", "crcinit", "mode", "halt", "nop", "keep", "undo")[f["e"]] if f["e"] < 10 else None
            if s is None:
                return None
            s += "".join(" " + x for i, x in enumerate(names.get(f["e"], ())) if f["a"] >> i & 1)
        s = s.strip()
        if f["s"]:
            s += " " + t["side"][f["s"]]
        return s + (f" [{f['d']}]" if f["d"] else "")
    return None


def disassemble_byte(word, pc=0):
    """A byte-engine instruction at address `pc`."""
    t = SPEC["byte_engine"]
    op, f = next((o, f) for o in t["ops"] if (f := fields(o, word)) is not None)
    n = op["name"]
    if n == "branch":
        if f["c"] >= len(t["branch"]):
            return None
        return f"{t['branch'][f['c']]} {pc + 1 + (f['o'] ^ 0x80) - 0x80}"
    signed = (f.get("i", 0) ^ 0x20) - 0x20
    return {"alu": lambda: f"{t['alu'][f['f']]} r{f['d']}, r{f['s']}", "addi": lambda: f"addi r{f['d']}, r{f['s']}, {signed}",
            "ld": lambda: f"ld r{f['d']}, [r{f['s']}{signed:+d}]", "st": lambda: f"st r{f['d']}, [r{f['s']}{signed:+d}]",
            "jal": lambda: f"jal r{f['d']}, {f['a']}", "jr": lambda: f"jr r{f['s']}", "waitev": lambda: f"waitev {f['i']}",
            "shift": lambda: f"{('shli', 'shri')[f['r']]} r{f['d']}, {f['i']}", "halt": lambda: ("nop", "halt")[f["h"]],
            }.get(n, lambda: f"{n} r{f['d']}, {f['i']}")()


# ---- generated files

def _span(hi, lo):
    return str(hi) if hi == lo else f"{hi}:{lo}"


def markdown():
    out = ["<!-- Generated from sw/braavos/spec.toml by python -m braavos.spec. Change that file, not this one. -->",
           "# Registers and instructions", "", "| Host address | Words | Contents |", "|---|---|---|"]
    for m in SPEC["memory"].values():
        out.append(f"| {m['base']:#06x} | {m['words']}{' x ' + str(m['count']) if 'count' in m else ''} | {m['doc']} |")
    out += ["", "Access: rw reads back as written; ro is read only; wo only acts on a write; rc is changed by the chip too; "
            "w1c is cleared by writing 1; fifo pushes on a write and pops on a read.", ""]
    for name, b in SPEC["blocks"].items():
        where = f"{0x8000 + b['base']:#06x}" + (f" + {b['stride']:#x} each, {b['count']} of them" if b["count"] > 1 else "")
        out += [f"## {b['doc']}: {where}", "", "| Offset | Register | Reset | Bits | Field | Access | Meaning |", "|---|---|---|---|---|---|---|"]
        for r in b["regs"]:
            at = f"{r['at']:#04x}" + (f" (+{r['stride']} each, {r['count']})" if r.get("count", 1) > 1 else "")
            reset = f"{r['reset']:#x}" if "reset" in r else ""
            for i, f in enumerate(map(Field._make, r["fields"])):
                head = (at, r["name"], reset) if i == 0 else ("", "", "")
                out.append(f"| {head[0]} | {head[1]} | {head[2]} | {_span(f.hi, f.lo)} | {f.name} | {f.access} | {f.doc} |")
        out.append("")
    for key, title in (("bit_engine", "Bit-engine instructions"), ("byte_engine", "Byte-engine instructions")):
        out += [f"## {title}", "", "| 15 to 0 | Assembler |" + (" Meaning |" if key == "bit_engine" else ""),
                "|---|---|" + ("---|" if key == "bit_engine" else "")]
        for o in SPEC[key]["ops"]:
            bar = lambda s: s.replace("|", "\\|")
            out.append(f"| `{o['bits']}` | `{bar(o['text'])}` |" + (f" {o['doc']} |" if "doc" in o else ""))
        lists = {"bit_engine": (("Conditions c, from 0", "cond"), ("Side-set s, from 0", "side")),
                 "byte_engine": (("Functions f, from 0", "alu"), ("Conditions c, from 0", "branch"), ("Event bits, from 0", "events"))}[key]
        out += [""] + [f"{t}: " + ", ".join(x or "none" for x in SPEC[key][k]) + ".  " for t, k in lists] + [""]
    return "\n".join(out).rstrip() + "\n"


def c_header():
    out = ["/* Generated from sw/braavos/spec.toml by python -m braavos.spec. Change that file, not this one. */",
           "#ifndef BRAAVOS_REGS_H", "#define BRAAVOS_REGS_H", ""]
    for n, m in SPEC["memory"].items():
        out += [f"#define BRAAVOS_{n.upper()}_BASE {m['base']:#06x}u", f"#define BRAAVOS_{n.upper()}_WORDS {m['words']}u"]
    for b_name, b in SPEC["blocks"].items():
        out += ["", f"/* {b['doc']} */"]
        for r in b["regs"]:
            p = f"BRAAVOS_{b_name.upper()}_{r['name']}"
            args, at = [], f"{0x8000 + b['base'] + r['at']:#06x}u"
            for arg, n, step in (("i", b["count"], b["stride"]), ("k", r.get("count", 1), r.get("stride", 0))):
                if n > 1:
                    args.append(arg)
                    at += f" + {step:#x}u * ({arg})"
            out.append(f"#define {p}{'(' + ', '.join(args) + ')' if args else ''} ({at})")
            for f in map(Field._make, r["fields"]):
                out.append(f"#define {p}_{f.name}_SHIFT {f.lo}u")
                out.append(f"#define {p}_{f.name}_MASK {((2 << (f.hi - f.lo)) - 1) << f.lo:#06x}u")
    return "\n".join(out + ["", "#endif", ""])


GENERATED = {os.path.join("docs", "registers.md"): markdown, os.path.join("sw", "c", "braavos_regs.h"): c_header}


def stale():
    out = []
    for path, make in GENERATED.items():
        try:
            with open(os.path.join(ROOT, path)) as f:
                same = f.read() == make()
        except FileNotFoundError:
            same = False
        if not same:
            out.append(path)
    return out


def main():
    if "--check" in sys.argv:
        old = stale()
        sys.exit(f"out of date: {', '.join(old)}; run python -m braavos.spec" if old else 0)
    for path, make in GENERATED.items():
        os.makedirs(os.path.dirname(os.path.join(ROOT, path)), exist_ok=True)
        with open(os.path.join(ROOT, path), "w") as f:
            f.write(make())


if __name__ == "__main__":
    main()
