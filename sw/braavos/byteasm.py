"""BRAAVOS byte-engine assembler.

    label:  op operands          ; comment

    add/sub/and/or/xor/shl/shr/mov rd, rs
    addi rd, rs, imm6            ldi rd, imm8          lui rd, imm8      li rd, imm16 (2 words)
    ld rd, [rs+imm6]             st rd, [rs+imm6]
    in rd, port                  out rd, port          (port 0..255, the CSR map)
    b/beq/bne/bcs/bcc/bmi/bpl label
    jal rd, label   call label (= jal r7)   jr rs   ret (= jr r7)
    waitev mask8    cmpi rd, imm8    andi rd, imm8    shli rd, n    shri rd, n
    halt   nop      .word value      name = value (constant)
"""

import re

ALU = {"add": 0, "sub": 1, "and": 2, "or": 3, "xor": 4, "shl": 5, "shr": 6, "mov": 7}
BR = {"b": 0, "beq": 1, "bne": 2, "bcs": 3, "bcc": 4, "bmi": 5, "bpl": 6}

# Each immediate field is narrower than a 16-bit word, so a value that does not fit is
# silently truncated by the `& mask` below and assembles into a DIFFERENT legal instruction
# with no error (e.g. `addi r7,r7,-128` -> addi r7,r7,0; `st r3,[r0+40]` -> [r0-24] because
# the offset field is sign-extended; `waitev 256` -> waitev 0). The RANGE of each field,
# and whether the byte-engine sign- or zero-extends it, is fixed by braavos_byte_engine.v:
#   addi / ld / st offset : s6 = {{10{ir[5]}}, ir[5:0]}  -> SIGNED   6 bits, -32..31
#   ldi / lui / cmpi / andi / waitev                     -> UNSIGNED 8 bits, 0..255
#   in / out port : bus_addr <= {8'h80, i8}              -> a CSR, low byte 0..255 OR the
#                                                           full address 0x8000..0x80FF (same port)
#   jal / call target                                    -> UNSIGNED 9 bits, 0..511
#   shli / shri amount                                   -> UNSIGNED 4 bits, 0..15
#   li / .word                                           -> a whole 16-bit value, -32768..65535
# Branches were already range-checked; this extends the same check to every other field.
# A program that WANTS a field to wrap can assemble with wrap=True to skip the check.
CSR_BASE = 0x8000  # in/out reach {8'h80, i8}; R.eng()/R.glob() give the full 0x80xx address (regs.CSR_BASE)
SURVEY = None      # if set to a list, out-of-range immediates are recorded there instead of raised


class AsmError(Exception):
    pass


def _refuse(what, v, why):
    if SURVEY is not None:
        import os
        SURVEY.append((what, v, why[0], why[1], os.environ.get("PYTEST_CURRENT_TEST", "import").split(" ")[0]))
        return
    raise AsmError(f"{what} immediate {v} out of range {why[0]}..{why[1]}")


def _imm(v, lo, hi, what):
    """Check an immediate fits its field, then return it (the caller still applies `& mask`)."""
    if not (lo <= v <= hi):
        _refuse(what, v, (lo, hi))
    return v


def _csr(v, what):
    """in/out name a CSR in the 0x8000..0x80FF space (the byte-engine prepends 0x80 to the 8-bit field),
    so a program may write the bare low byte (0..255) or the full address R.eng()/R.glob() gives; both
    mask to the same port. A value that is neither is a wrong address and is refused."""
    if not (0 <= v <= 255 or CSR_BASE <= v <= CSR_BASE + 255):
        _refuse(what, v, (0, 255))
    return v


def _reg(t):
    m = re.fullmatch(r"r([0-7])", t.strip().lower())
    if not m:
        raise AsmError(f"expected register r0..r7, got {t!r}")
    return int(m.group(1))


def _size(op):
    return 2 if op == "li" else 1


def assemble(text, origin=0, consts=None, wrap=False):
    consts = dict(consts or {})
    chk = (lambda v, lo, hi, what: v) if wrap else _imm
    csr = (lambda v, what: v) if wrap else _csr
    labels = {}
    items = []
    pc = origin
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"([A-Za-z_]\w*)\s*=\s*(.+)", line)
        if m:
            consts[m.group(1)] = int(m.group(2), 0)
            continue
        while True:
            m = re.match(r"^([A-Za-z_]\w*):\s*(.*)$", line)
            if not m:
                break
            labels[m.group(1)] = pc
            line = m.group(2).strip()
        if not line:
            continue
        op = line.split()[0].lower()
        items.append((pc, line))
        pc += _size(op)

    def val(t):
        t = t.strip()
        if t in labels:
            return labels[t]
        if t in consts:
            return consts[t]
        return int(t, 0)

    words = []
    for pc, line in items:
        parts = line.split(None, 1)
        op = parts[0].lower()
        a = [x.strip() for x in parts[1].split(",")] if len(parts) > 1 else []
        if op in ALU:
            words.append((0 << 12) | (_reg(a[0]) << 9) | (_reg(a[1]) << 6) | ALU[op])
        elif op == "addi":
            words.append((1 << 12) | (_reg(a[0]) << 9) | (_reg(a[1]) << 6) | (chk(val(a[2]), -32, 31, "addi") & 0x3F))
        elif op in ("ldi", "lui", "cmpi", "andi"):
            code = {"ldi": 2, "lui": 3, "cmpi": 12, "andi": 13}[op]
            words.append((code << 12) | (_reg(a[0]) << 9) | (chk(val(a[1]), 0, 255, op) & 0xFF))
        elif op == "li":
            v = chk(val(a[1]), -32768, 65535, "li") & 0xFFFF
            words.append((2 << 12) | (_reg(a[0]) << 9) | (v & 0xFF))
            words.append((3 << 12) | (_reg(a[0]) << 9) | (v >> 8))
        elif op in ("ld", "st"):
            m = re.fullmatch(r"\[\s*(r[0-7])\s*(?:([+-])\s*(\w+))?\s*\]", a[1])
            if not m:
                raise AsmError(f"bad address {a[1]!r}")
            off = val(m.group(3)) if m.group(3) else 0
            if m.group(2) == "-":
                off = -off
            words.append(((4 if op == "ld" else 5) << 12) | (_reg(a[0]) << 9)
                         | (_reg(m.group(1)) << 6) | (chk(off, -32, 31, op) & 0x3F))
        elif op in ("in", "out"):
            words.append(((6 if op == "in" else 7) << 12) | (_reg(a[0]) << 9) | (csr(val(a[1]), op) & 0xFF))
        elif op in BR:
            off = val(a[0]) - (pc + 1)
            if not -128 <= off <= 127:
                raise AsmError(f"branch out of range at {pc}")
            words.append((8 << 12) | (BR[op] << 8) | (off & 0xFF))
        elif op in ("jal", "call"):
            rd, tgt = (_reg(a[0]), a[1]) if op == "jal" else (7, a[0])
            words.append((9 << 12) | (rd << 9) | (chk(val(tgt), 0, 511, op) & 0x1FF))
        elif op in ("jr", "ret"):
            rs = _reg(a[0]) if op == "jr" else 7
            words.append((10 << 12) | (rs << 6))
        elif op == "waitev":
            words.append((11 << 12) | (chk(val(a[0]), 0, 255, "waitev") & 0xFF))
        elif op in ("shli", "shri"):
            words.append((14 << 12) | (_reg(a[0]) << 9) | (int(op == "shri") << 4) | (chk(val(a[1]), 0, 15, op) & 15))
        elif op == "halt":
            words.append(0xF001)
        elif op == "nop":
            words.append(0xF000)
        elif op == ".word":
            words.append(chk(val(a[0]), -32768, 65535, ".word") & 0xFFFF)
        else:
            raise AsmError(f"unknown op {op!r} at {pc}")
    return words, labels
