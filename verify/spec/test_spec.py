"""spec.toml against everything that repeats it: generated files, regs.py, both assemblers, the Verilog."""

import random

import pytest
from hypothesis import given, strategies as st

from design import CHIP, FIXES, SEARCH, TOP, examples
from lib.board import Board, R, run
from hypothesis import settings

from braavos import spec
from braavos.bitasm import AsmError, assemble as bit_assemble
from braavos.byteasm import assemble as byte_assemble

ALL = list(spec.registers())
BY_NAME = {(r.block, r.name, *r.index): r for r in ALL}


def bits(value, f):
    return value >> f.lo & (2 << f.hi - f.lo) - 1


def test_generated_files_are_up_to_date():
    assert not spec.stale(), "run python -m braavos.spec"


def test_fields_do_not_overlap():
    for r in ALL:
        seen = 0
        for f in r.fields:
            mask = ((2 << f.hi - f.lo) - 1) << f.lo
            assert 15 >= f.hi >= f.lo and not seen & mask, (r.name, f.name)
            seen |= mask
    assert len({r.port for r in ALL}) == len(ALL), "two registers at one address"


def test_addresses_in_regs_py():
    for name, off in dict(CTRL=R.E_CTRL, START=R.E_START, WRAP=R.E_WRAP, DIV_INT=R.E_DIV_INT, DIV_FRAC=R.E_DIV_FRAC, SHIFT=R.E_SHIFT,
                          CODE=R.E_CODE, LANECFG=R.E_LANECFG, LANEIN0=R.E_LANEIN0, LANEIN1=R.E_LANEIN1, SSCFG=R.E_SSCFG, STATUS=R.E_STATUS,
                          TXFIFO=R.E_TXFIFO, RXFIFO=R.E_RXFIFO, FLAGS=R.E_FLAGS, PC=R.E_PC, REFLEX_MATCH=R.E_REFLEX, REFLEX_CTL=R.E_REFLEX + 1,
                          Y=R.E_YCNT, LANES=R.E_LANES).items():
        for e in range(4):
            assert BY_NAME["engine", name, e, 0].port + R.CSR_BASE == R.eng(e, off), name
    for name, off in dict(GCTRL=R.G_CTRL, ID=R.G_ID, PINSEL=R.G_PINSEL, MAILBOX=R.MBOX, MAILBOX_STATUS=R.MBOX_STAT, HOST_IRQ=R.HOST_IRQ,
                          BYTE_STATUS=R.BE_STAT, TIMER=R.TIMER).items():
        assert BY_NAME["global", name, 0, 0].port + R.CSR_BASE == R.glob(off), name
    assert (BY_NAME["crc", "CFG", 0, 0].port, BY_NAME["crc", "CFG", 1, 0].port) == (R.CRC0, R.CRC1)
    m = spec.SPEC["memory"]
    assert (m["sram"]["base"], m["sram_b"]["base"], m["store"]["base"], m["store"]["words"], m["csr"]["base"]) == \
        (R.SRAM_BASE, R.SRAM_B_BASE, R.BANK_BASE, R.STORE_WORDS, R.CSR_BASE)
    assert spec.SPEC["chip"]["id"] == R.CHIP_ID


flag, two = st.booleans(), st.integers(0, 3)


@given(st.integers(1, 16), st.integers(1, 16), flag, flag, flag, flag)
def test_shift_cfg(tx, rx, tl, rl, pull, push):
    v = R.shift_cfg(tx, rx, tl, rl, pull, push)
    got = {f.name: bits(v, f) for f in BY_NAME["engine", "SHIFT", 0, 0].fields}
    assert got == dict(TX_BITS=tx % 16, RX_BITS=rx % 16, TX_LSB=tl, RX_LSB=rl, AUTOPULL=pull, AUTOPUSH=push)


CODES = ("raw", "nrzi", "manchester")


@given(st.sampled_from(CODES), st.sampled_from(CODES), st.integers(1, 8), flag, flag, flag, flag, flag, two)
def test_code_cfg(tx, rx, n, ones, txs, rxs, thomas, dpll, lane):
    v = R.code_cfg(tx, rx, n, ones, txs, rxs, thomas, dpll, lane)
    got = {f.name: bits(v, f) for f in BY_NAME["engine", "CODE", 0, 0].fields}
    assert got == dict(TX=CODES.index(tx), RX=CODES.index(rx), STUFF_N=n - 1, ONES_ONLY=ones, TX_STUFF=txs, RX_DESTUFF=rxs,
                       THOMAS=thomas, DPLL=dpll, DPLL_LANE=lane)


@given(two, two, st.integers(0, 31), st.integers(0, 255), st.integers(0, 255), flag, flag)
def test_other_packers(engine, lane, count, mask, match, value, irq):
    v = R.pinsel(engine, lane)
    assert {f.name: bits(v, f) for f in BY_NAME["global", "PINSEL", 0, 0].fields} == dict(LANE=lane, ENGINE=engine, ENABLE=1)
    m, c = R.reflex(count, mask, match, value, irq)
    assert {f.name: bits(m, f) for f in BY_NAME["engine", "REFLEX_MATCH", 0, 0].fields} == dict(MATCH=match, MASK=mask)
    assert {f.name: bits(c, f) for f in BY_NAME["engine", "REFLEX_CTL", 0, 0].fields} == dict(COUNT=count, VALUE=value, IRQ=irq, ENABLE=1)


def ignored(ops, word):
    """The word without the bits that the spec marks as ignored."""
    op = next(o for o in ops if spec.fields(o, word) is not None)
    return word & int("".join("0" if c == "x" else "1" for c in op["bits"]), 2)


def test_bit_assembler_takes_every_word_back():
    """Disassemble all 65536 words and assemble them again: nothing but ignored bits may change."""
    known = 0
    for w in range(1 << 16):
        text = spec.disassemble_bit(w)
        if text is None or text == "set" or text.startswith("set side") or text.startswith("set ["):
            continue
        want = ignored(spec.SPEC["bit_engine"]["ops"], w)
        f = next(f for o in spec.SPEC["bit_engine"]["ops"] if (f := spec.fields(o, w)) is not None)
        op = text.split()[0]
        if op == "jmp" and "pin" not in text:
            want &= ~(3 << 6)                                                    # the lane matters only to pin
        elif op == "set":
            want &= ~(0xF & ~(want >> 4))                                        # levels of lanes that are not set
        elif op == "ld" and f["e"]:
            want &= ~0xFF
        elif op in ("pull", "push"):
            want &= ~0xE
        elif op in ("crcinit", "mode", "keep", "undo"):
            want &= ~0xC
        elif op in ("irq", "halt", "nop"):
            want &= ~0xF
        assert bit_assemble(text).words == [want], (hex(w), text)
        known += 1
    assert known > 40000


def test_byte_assembler_takes_every_word_back():
    for w in range(1 << 16):
        text = spec.disassemble_byte(w, 200)
        if text is not None:
            words, _ = byte_assemble(text, origin=200)
            assert words == [ignored(spec.SPEC["byte_engine"]["ops"], w)], (hex(w), text)


# ---- the Verilog

@pytest.fixture(scope="module")
def chip():
    return Board(CHIP, TOP, uio_in=0xFF, ena=1)


def test_reset_values(chip):
    for r in ALL:
        if r.reset is not None:
            assert chip.read(R.CSR_BASE + r.port) == r.reset, (r.name, r.index)


def test_unlisted_addresses_read_zero(chip):
    listed = {r.port for r in ALL}
    assert [a for a in range(256) if a not in listed and chip.read(R.CSR_BASE + a)] == []


def test_writable_fields(chip):
    """Ones, zeros and random words: rw fields read back, every bit that the spec does not name reads 0."""
    rng = random.Random(1)
    plain = [r for r in ALL if any(f.access == "rw" for f in r.fields) and r.name != "TWIN"]
    for turn in range(6):
        wrote = {}
        for r in rng.sample(plain, len(plain)):
            wrote[r.port] = v = (0xFFFF, 0, rng.getrandbits(16))[min(turn, 2)]
            chip.write(R.CSR_BASE + r.port, v)
        for r in rng.sample(plain, len(plain)):                 # only now, so that a write to the wrong place shows
            got, v = chip.read(R.CSR_BASE + r.port), wrote[r.port]
            got &= ~sum((2 << f.hi) - (1 << f.lo) for f in r.fields if f.access == "ro")     # these follow the pins
            want = sum(bits(v, f) << f.lo for f in r.fields if f.access == "rw")
            if not FIXES:
                want &= {"SSCFG": 7}.get(r.name, 0xFFFF)
            if r.name == "CFG" and r.port >> 3 == R.CRC0 >> 3 or r.name == "CFG" and not SEARCH:
                want &= 0x17FF                                  # only the second checksum unit can search
            assert got == want, (r.name, r.index, hex(v), hex(got))
    for v in (0xFFFF, 0x0012, 0x0021, 0):                       # by itself, since it resets engines
        chip.write(R.CSR_BASE + R.TWIN, v)
        assert chip.read(R.CSR_BASE + R.TWIN) == v & 0x33
