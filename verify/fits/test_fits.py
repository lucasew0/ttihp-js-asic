"""Idea 138 FITS -- the byte-engine assembler must REFUSE an immediate that does not fit its field.

Every immediate field of a byte-engine instruction is narrower than a 16-bit word, so the old assembler's
`value & mask` silently TURNED AN OUT-OF-RANGE VALUE INTO A DIFFERENT LEGAL INSTRUCTION with no error:
`addi r7,r7,-128` became `addi r7,r7,0`, `st r3,[r0+40]` became a store to [r0-24] (the offset field is
SIGN-extended), `waitev 256` became `waitev 0`. Branches were the only field already range-checked. This
test pins the guard now added to sw/braavos/byteasm.py: each field has a fixed range (from the signs/widths
in braavos_byte_engine.v), a value outside it RAISES AsmError, a value inside it assembles to exactly the
word the old assembler gave, and a program that truly wants the wrap can ask for it with wrap=True.

The field ranges, and why (braavos_byte_engine.v):
    addi / ld / st offset   SIGNED   6 bits  -32..31    s6 = {{10{ir[5]}}, ir[5:0]} (sign-extended)
    ldi lui cmpi andi       UNSIGNED 8 bits  0..255     {8'd0,i8} / {i8,..} / vd-{9'd0,i8} / vd&{8'd0,i8}
    in / out / waitev       UNSIGNED 8 bits  0..255     {8'h80,i8} csr addr / events & i8
    jal / call target       UNSIGNED 9 bits  0..511     pc <= ir[8:0]
    shli / shri amount       UNSIGNED 4 bits  0..15      vd << / >> ir[3:0]
    li / .word              16-bit value    -32768..65535

Sim/tooling only: this checks the ASSEMBLER, not the gates (no chip change). It does not judge whether a
field OUGHT to be signed or unsigned -- it takes that from the RTL above.
"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../sw")]

from braavos.byteasm import AsmError, assemble  # noqa: E402

# (name, template(v) -> asm line, lo, hi). Templates place the value as a bare literal.
LD = lambda v: f"ld r1,[r2{v:+d}]"    # noqa: E731  e.g. ld r1,[r2+8] / ld r1,[r2-8]
ST = lambda v: f"st r1,[r2{v:+d}]"    # noqa: E731
FIELDS = [
    ("addi",   lambda v: f"addi r1,r1,{v}", -32, 31),
    ("ld",     LD,                          -32, 31),
    ("st",     ST,                          -32, 31),
    ("ldi",    lambda v: f"ldi r1,{v}",       0, 255),
    ("lui",    lambda v: f"lui r1,{v}",       0, 255),
    ("cmpi",   lambda v: f"cmpi r1,{v}",      0, 255),
    ("andi",   lambda v: f"andi r1,{v}",      0, 255),
    ("in",     lambda v: f"in r1,{v}",        0, 255),
    ("out",    lambda v: f"out r1,{v}",       0, 255),
    ("waitev", lambda v: f"waitev {v}",       0, 255),
    ("jal",    lambda v: f"jal r1,{v}",       0, 511),
    ("call",   lambda v: f"call {v}",         0, 511),
    ("shli",   lambda v: f"shli r1,{v}",      0, 15),
    ("shri",   lambda v: f"shri r1,{v}",      0, 15),
    ("li",     lambda v: f"li r1,{v}",    -32768, 65535),
    (".word",  lambda v: f".word {v}",    -32768, 65535),
]


@pytest.mark.parametrize("name,tmpl,lo,hi", FIELDS, ids=[f[0] for f in FIELDS])
def test_min_and_max_fit(name, tmpl, lo, hi):
    """The exact ends of the range assemble with no error."""
    assert assemble(tmpl(lo))[0], name
    assert assemble(tmpl(hi))[0], name


@pytest.mark.parametrize("name,tmpl,lo,hi", FIELDS, ids=[f[0] for f in FIELDS])
def test_below_min_is_refused(name, tmpl, lo, hi):
    with pytest.raises(AsmError, match="out of range"):
        assemble(tmpl(lo - 1))


@pytest.mark.parametrize("name,tmpl,lo,hi", FIELDS, ids=[f[0] for f in FIELDS])
def test_above_max_is_refused(name, tmpl, lo, hi):
    with pytest.raises(AsmError, match="out of range"):
        assemble(tmpl(hi + 1))


@pytest.mark.parametrize("name,tmpl,lo,hi", FIELDS, ids=[f[0] for f in FIELDS])
def test_in_range_word_is_unchanged(name, tmpl, lo, hi):
    """The guard only ADDS a raise: every in-range value gives the same word the old assembler did
    (which is what wrap=True still does)."""
    for v in {lo, hi, lo + 1, hi - 1, (lo + hi) // 2, 0, 1}:
        if lo <= v <= hi:
            assert assemble(tmpl(v)) == assemble(tmpl(v), wrap=True), (name, v)


# -- the same values, but reached through a constant (name = value) or a label, as real programs do --

def test_constant_out_of_range_is_refused():
    # `cmpi r1, K` with K defined as 256 must be refused, exactly as a literal 256 would be.
    with pytest.raises(AsmError, match="cmpi immediate 256"):
        assemble("K = 256\ncmpi r1, K")
    with pytest.raises(AsmError, match="addi immediate -33"):
        assemble("N = -33\naddi r1, r1, N")
    # a constant inside the range is fine and matches the literal
    assert assemble("K = 200\ncmpi r1, K") == assemble("cmpi r1, 200")


def test_constant_offset_out_of_range_is_refused():
    with pytest.raises(AsmError, match="st immediate 64"):
        assemble("OFF = 64\nst r1, [r2+OFF]")
    assert assemble("OFF = 16\nst r1, [r2+OFF]") == assemble("st r1, [r2+16]")


def test_jump_to_a_label_in_range_is_fine_out_of_range_is_refused():
    # a label names an address; in a short program it is in range.
    prog = "start:\n nop\n jal r1, there\n there:\n halt"
    assert assemble(prog)[0]
    # a target past the 512-word space (via a constant) is refused
    with pytest.raises(AsmError, match="call immediate 512"):
        assemble("FAR = 512\ncall FAR")


def test_in_out_take_a_csr_by_low_byte_or_full_address():
    """in/out reach the 0x8000..0x80FF CSR space; R.eng()/R.glob() give the full address, and the
    assembler masks it to the low byte the hardware re-prepends 0x80 to -- so both forms are one port."""
    # the full address and its low byte assemble to the SAME word
    assert assemble("out r1, 0x800F") == assemble("out r1, 0x0F")
    assert assemble("in r2, 0x8080") == assemble("in r2, 0x80")
    for ok in ("out r1, 0x8000", "out r1, 0x80FF", "in r1, 0", "in r1, 255"):
        assert assemble(ok)[0]
    # a value that is neither a low byte nor a 0x80xx CSR is a wrong address and is refused
    for bad in ("out r1, 256", "out r1, 0x8100", "out r1, 0x1234", "in r1, -1"):
        with pytest.raises(AsmError):
            assemble(bad)


def test_wrap_lets_a_program_truncate_on_purpose():
    """A program that WANTS the field to wrap passes wrap=True and gets the old behaviour, no raise."""
    assert assemble("addi r1,r1,40", wrap=True)[0] == assemble("addi r1,r1,-24", wrap=True)[0]
    assert assemble("waitev 256", wrap=True) == assemble("waitev 0", wrap=True)


def test_a_whole_program_is_byte_identical_with_and_without_the_guard():
    prog = """
        ldi r1, 0
        loop:
        addi r1, r1, 1
        cmpi r1, 10
        ld r2, [r0+3]
        st r2, [r1-4]
        shli r2, 3
        andi r2, 0x0F
        out r2, 0x20
        bne loop
        halt
    """
    assert assemble(prog) == assemble(prog, wrap=True)


# -- CONTROL: without the guard the bug is real (the test can fail) --

def test_control_without_the_guard_an_out_of_range_value_silently_collides():
    """Shows the guard catches a REAL miscompile: with wrap=True (old behaviour) an out-of-range addi
    assembles to the SAME word as a different, legal addi -- the silent bug the guard now refuses."""
    assert assemble("addi r7,r7,-128", wrap=True)[0] == assemble("addi r7,r7,0", wrap=True)[0]
    assert assemble("st r3,[r0+40]", wrap=True)[0] == assemble("st r3,[r0-24]", wrap=True)[0]
    # and the guard does refuse them
    for bad in ("addi r7,r7,-128", "st r3,[r0+40]"):
        with pytest.raises(AsmError):
            assemble(bad)
