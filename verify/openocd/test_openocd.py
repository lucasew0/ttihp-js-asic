"""OpenOCD, which nobody here wrote, debugs the simulated chip (chip.py), and what the port does when bits are lost (port.py)."""

import os
import random

import pytest

import port
import test as chip_fw
import test_jtag as jtag_fw
from braavos.bitasm import assemble
from chip import JTAG, OPENOCD, SWD, Port, Tap, Target, as_commands, openocd
from lib.board import R
from protocols import swd

debugger = pytest.mark.skipif(not os.path.exists(OPENOCD), reason="run openocd/fetch.sh first")
FREE = 0x1C0                            # words of SRAM that the port does not need: from here to 0x1FF


@debugger
def test_targets_of_the_chip_tests():
    """The SWD and JTAG targets of test/ as they are."""
    code, text = openocd(Target(), "init; echo [chip.dap info 0]; shutdown", SWD % 0x2BA01477)
    assert code == 0 and "SWD DPIDR 0x2ba01477" in text and "AP ID register 0x24770011" in text, text
    code, text = openocd(Tap(), "init; irscan chip.cpu 0xa; echo a=[drscan chip.cpu 16 0xbeef]; echo b=[drscan chip.cpu 16 0x1234]; shutdown", JTAG)
    assert code == 0 and f"tap/device found: {jtag_fw.IDCODE:#x}" in text and "a=5aa5" in text and "b=beef" in text, text


@debugger
@pytest.mark.parametrize("khz", [400, 800])
def test_everything_the_host_can_read(khz):
    """Memory, registers and random words, 32 and 16 bits at a time; the host's SPI port sees the same."""
    p, rng = Port(khz), random.Random(khz)
    long, short = [rng.getrandbits(32) for _ in range(20)], [rng.getrandbits(16) for _ in range(9)]
    ok, said, text = p.ask(f"chip.mem write_memory {2 * FREE:#x} 32 {{{' '.join(map(str, long))}}}",
                           f"chip.mem write_memory {2 * FREE + 82:#x} 16 {{{' '.join(map(str, short))}}}",
                           f"chip.mem read_memory {2 * FREE:#x} 32 20", f"chip.mem read_memory {2 * FREE + 82:#x} 16 9",
                           f"mdh {2 * R.glob(R.G_ID):#x} 1", "chip.mem read_memory 0x100 32 16")
    assert ok, text
    assert [int(x, 0) for x in said[2].split()] == long and [int(x, 0) for x in said[3].split()] == short
    assert said[4].endswith(f": {R.CHIP_ID:04x}")
    assert p.b.read(FREE, 40) == [h for v in long for h in (v & 0xFFFF, v >> 16)] and p.b.read(FREE + 41, 9) == short
    assert [int(x, 0) for x in said[5].split()] == [a | b << 16 for a, b in zip(*[iter(p.b.read(0x80, 32))] * 2)]


@debugger
def test_debugger_loads_and_starts_a_protocol():
    """The set-up of a serial transmitter in the free engine, given by the debugger instead of the host; then the characters."""
    ticks, text = 260, "BRAAVOS"

    def setup(b):
        b.setup_engine(3, assemble(chip_fw.UART_TX), div=ticks, shift=R.shift_cfg(tx_bits=8, autopull=False, autopush=False), lanecfg=R.lane_cfg({0: {"oe"}}))
        b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(3, 0))
        b.write(R.eng(3, R.E_CTRL), 3)
    p = Port()
    p.b.record(tx=lambda s: s.uo_out & 1)
    ok, said, out = p.ask(*as_commands(setup), *[f"mwh {2 * R.eng(3, R.E_TXFIFO):#x} {ord(c)}" for c in text], f"mdh {2 * R.glob(R.G_CTRL):#x} 1")
    assert ok and said[-1].endswith("010f"), out                # engine 3 runs beside the port
    p.b.clock(40 * ticks)
    bit, wave = 2 * ticks * 1e3 / 60, p.b.waves["tx"]
    level = lambda t: next(v for at, v in reversed(wave) if at <= t)
    got, t = "", next(at for at, v in wave[1:] if v)            # it rests high once it has sent nothing yet: look for falls after that
    while True:
        t = next((at for at, v in wave if at > t and v == 0), None)
        if t is None:
            break
        assert level(t + 9.5 * bit) == 1
        got += chr(sum(level(t + (1.5 + i) * bit) << i for i in range(8)))
        t += 9.2 * bit
    assert got[-len(text):] == text, got


@debugger
def test_unsupported_size_is_refused():
    ok, _, text = Port().ask("mdb 0x380 4")
    assert not ok and "Size 1 not supported" in text


WRITE = [f"mww {2 * FREE:#x} 0xc3a51e78", f"mdw {2 * FREE:#x} 1"]


def outcome(k):
    """One clock of the session has the wrong level: "right", "reported" by the debugger, or "silent"."""
    p = Port(600, damage=[k])
    p.b.write(FREE, [0x1111, 0x2222])
    ok, said, _ = p.ask(*WRITE)
    if not ok:
        return "reported"
    return "right" if p.b.read(FREE, 2) == [0x1E78, 0xC3A5] and said[1].endswith(": c3a51e78") else "silent"


@debugger
def test_every_damaged_bit_is_noticed():
    clean = Port(600)
    assert clean.ask(*WRITE)[0]
    got = [outcome(k) for k in random.Random(9).sample(range(2080, len(clean.log)), 24)]
    assert "silent" not in got and "reported" in got and "right" in got, got


@debugger
def test_control_a_port_that_forgets(monkeypatch):
    """Without the error flag of the standard, damaged data get lost and the debugger says nothing."""
    monkeypatch.setattr(port, "PORT", port.PORT.replace("bad:    ldi  r1, 0x80", "bad:    b    idle2"))
    clean = Port(600)
    assert clean.ask(*WRITE[:1])[0]
    data = max(i for i in range(len(clean.log)) if clean.log[i:i + 32] == swd.bits(0xC3A51E78, 32))
    assert outcome(data + 5) == "silent"


# ---- without the debugger: transfers that are cut short

def clock(t, drive):
    line, half = [], round(3e4 / t.khz)
    for d in drive:
        t.dio = d
        t.b.ui &= ~1
        t.b.clock(half)
        line.append(t.line)
        t.b.ui |= 1
        t.b.clock(half)
    return line


def by_the_model(drive):
    """The line with the model of test/protocols/swd.py; a 0 from either side wins, as on the chip's open-drain pin."""
    target, held, line = swd.Target(dpidr=port.DPIDR), None, []
    for d in drive:
        line.append(int(d != 0 and held != 0))
        held = target.step(line[-1])
    return line


@pytest.mark.parametrize("ones", [50, 100])
def test_cut_short(ones):
    """Every kind of transfer stops after any number of clocks and a line reset follows. After 50 ones the port must answer when the model
    does (its own bits can shorten the run); after 100 always. Afterwards it must still do its work."""
    chip = Port(600)
    before = swd.connect() + swd.read(0, 0) + swd.write(0, 4, 0x50000000) + swd.write(0, 8, 0) + swd.write(1, 0, 0x12) + \
        swd.write(1, 4, 2 * FREE) + swd.write(1, 12, 0x55AA1234)
    clock(chip, before)
    saved, answers = chip.b.sim.snapshot(), 0
    again = [1] * ones + [0] * 4 + swd.read(0, 0)
    ok = lambda line: line[-39:-36] == [1, 0, 0] and swd.value(line[-36:-4]) == port.DPIDR
    for n in range(16):
        ap, rd, a = n & 1, n >> 1 & 1, n >> 2 << 2
        whole = swd.read(ap, a, 0) if rd else swd.write(ap, a, 0x380, 0)
        for cut in range(1 + n % 3, 47, 3):
            chip.b.sim.restore(saved)
            chip.b.ui, chip.dio = 0, None
            clock(chip, whole[:cut])
            good = ok(clock(chip, again))
            assert good == ok(by_the_model(before + whole[:cut] + again)), (ap, rd, a, cut)
            assert good or ones == 50, (ap, rd, a, cut)
            if good:
                answers += 1
                got = swd.decode(clock(chip, swd.write(0, 0, 0x1E) + swd.write(0, 8, 0) + swd.write(1, 0, 0x12) + swd.write(1, 4, 2 * FREE) + swd.read(1, 12) + swd.read(0, 12)))
                assert [x.ack for x in got] == [swd.OK] * 6 and got[-1].data == 0x55AA1234, (ap, rd, a, cut)
    assert answers > 100


def test_damaged_data_are_refused():
    """A write with bad parity: not done, later transfers get FAULT, CTRL/STAT shows why, ABORT ends it."""
    t = Port(600)
    broken = swd.write(1, 12, 0x12345678)
    broken[20] ^= 1
    got = swd.decode(clock(t, swd.connect() + swd.read(0, 0) + swd.write(0, 4, 0x50000000) + swd.write(1, 4, 2 * FREE) + swd.write(1, 12, 0x11112222) + broken))
    assert [x.ack for x in got if x != "RESET"] == [swd.OK] * 5
    fault = swd.bits(swd.request(1, 0, 12), 8) + [None] * 5 + [0] * 3
    line = clock(t, fault + swd.read(0, 4) + swd.write(0, 0, 0x1E) + swd.write(1, 4, 2 * FREE) + swd.read(1, 12) + swd.read(0, 12))
    assert line[9:12] == swd.bits(swd.FAULT, 3)
    got = swd.decode(line[16:])
    assert got[0].data == 0xF0000080 and got[-1].data == 0x11112222 and all(x.ack == swd.OK for x in got)
