"""docs/architecture.md, sections 1 to 3, and docs/info.md: what the chip is, its pins, reset"""

import os
import random
import re

from bench import OUTS, Chip, R, gaps
from braavos.bitasm import assemble
from braavos.byteasm import assemble as byteasm
from quotes import find, leave, read, says

INFO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../info.yaml")
A, I = "architecture", "info"
HERE = "what every test in this folder does"
PURPOSE = "says what something is for, not what it does"


@says(A, "Target: Tiny Tapeout ttihp27a, IHP SG13CMOS5L, {8}x{4} tiles, {60} MHz.")
def test_target(wide, high, mhz):
    text = open(INFO).read()
    assert f'tiles: "{wide}x{high}"' in text and int(re.search(r"clock_hz:\s*(\d+)", text)[1]) == mhz * 1e6


def engines(c):
    """How many engines can be started: the bits of GCTRL that stay"""
    for e in range(4):
        c.engine(assemble("jmp 0").words, e)
    c.go(0xF)
    return bin(c.read(R.glob(R.G_CTRL)) & 0xFF).count("1")


@says(A, "Four small **bit-engines** own the wire: cycle-exact timing, line coding (NRZI, Manchester, bit stuffing), open-drain bus behaviour, clock recovery and a "
         "{4}-slot **reflex table** for half-bit turnarounds such as the I2C ACK.",
      "FIFOs and two bit-serial **CRC/LFSR units** moves words between the planes and computes checksums as bits stream past, for free.")
@says(I, "BRAAVOS is a reprogrammable protocol emulator split into two planes. Four bit-engines run small cycle-exact programs that own the wires: they shift bits through "
         "hardware line coders (NRZI, Manchester, bit stuffing), drive pins push-pull or open-drain with collision detection, and use a {4}-slot reflex table to answer within one "
         "tick (for example the I2C ACK). A mid-plane of FIFOs and two CRC/LFSR units connects them")
def test_two_planes(slots, slots_here):
    c = Chip()
    assert engines(c) == 4 and slots == slots_here
    c.go(0xF0)
    # slots: one that matches everything, each in turn
    for s in range(slots + 1):
        for i in range(8):
            c.put(R.E_REFLEX + i, 0)
        c.write(R.eng(0, R.E_REFLEX + 2 * s), R.reflex(1, 0, 0, 0))
        c.engine(assemble("in l0\nout l0 reflex\nhalt").words)
        c.go(0x401)
        assert (c.reg(R.E_LANES) & 1 == 0) == (s < slots), s
        c.put(R.E_FLAGS, 15)
        c.put(0x0F, 15)
    # a checksum costs no time, and there are two that work side by side
    def send(crc):
        c.engine(assemble(f"pull\nld x 15\na: out l0 tsr {crc}\njmp x-- a\nset l1=0\nhalt").words)
        c.put(R.E_TXFIFO, 0xBEEF)
        for u, poly in ((R.CRC0, 0x1021), (R.CRC1, 0x8005)):
            c.write(R.glob(u), [15 | 1 << 6, poly, 0, 0xFFFF, 0, 0xFFFF, 0])
        c.go(1)
        t = c.sim.uo_out
        c.put(0x0F, 15)
        return t, [c.read(R.glob(u) + 5) for u in (R.CRC0, R.CRC1)]
    def crc(poly, v=0xFFFF):
        for i in range(15, -1, -1):
            v = (v << 1 ^ poly * ((v >> 15 ^ 0xBEEF >> i) & 1)) & 0xFFFF
        return v
    assert send("crc")[1] == [crc(0x1021), crc(0x8005)] and send("")[1] == [0xFFFF] * 2
    times = []
    for word in ("crc", ""):
        c.engine(assemble(f"set l1=1\npull block\nset l1=0\nld x 15\na: out l0 tsr {word}\njmp x-- a\nset l1=1\nhalt").words)
        c.write(R.eng(0, R.E_TXFIFO), 5)
        c.put(0x0F, 15)
        times += gaps(c.watched(100), 1)
        assert not c.reg(R.E_CTRL) & 1
    assert times == [2 + 2 * 16] * 2


@says(A, "One shared {16}-bit **byte-engine**, running from a single IHP SRAM macro,")
@says(I, "them to a {16}-bit byte-engine that runs from an IHP SRAM and handles framing, addressing and the host mailbox.")
def test_width_of_the_byte_engine(a, b):
    c = Chip()
    m = c.byte(byteasm("li r1, 0xFFFF\nli r2, 256\nst r1, [r2+0]\naddi r1, r1, 1\nst r1, [r2+1]\nhalt")[0])
    assert m[:2] == [2 ** a - 1, 0] and a == b


def memory(c, base, most):
    """(words, bits) of a memory: what it takes and gives back before it repeats"""
    c.write(base, [(i * 40503 ^ 0xFFFF) & 0xFFFF for i in range(most)])
    n = next((n for n in (16, 32, 64, 128, 256, 512, 1024) if c.read(base) == ((n * (most // n - 1)) * 40503 ^ 0xFFFF) & 0xFFFF), 0)
    c.write(base, 0xFFFF)
    return n, bin(c.read(base)).count("1")


@says(A, "byte-engine ({16}-bit, SRAM {512}x{16})", "{4} program stores ({32}x{16} latch) mid-plane: {4}x TX FIFO, {4}x RX FIFO, {2}x CRC/LFSR, mailbox",
      "Program stores (bit-program latches, SRAM) are not reset: they are always reloaded by the host after reset or after the design is reselected.")
def test_the_picture(width, words, bits, stores, store, sbits, tx, rx, crcs):
    c = Chip()
    assert width == 16 and memory(c, 0, 1024) == (words, bits)
    c = Chip()
    c.write(R.BANK_BASE, [i ^ 0xA500 for i in range(128)])
    assert [c.read(R.BANK_BASE + i) for i in range(store * stores)] == [i ^ 0xA500 for i in range(128)]
    c.write(R.BANK_BASE + store * stores, [0] * 128)                # beyond it there is nothing
    assert c.read(R.BANK_BASE, 128) == [i ^ 0xA500 for i in range(128)]
    c.write(R.BANK_BASE, 0xFFFF)
    assert bin(c.read(R.BANK_BASE)).count("1") == sbits
    c.write(R.BANK_BASE, 0xA500)
    for e in range(tx):                                             # a queue of its own for each engine
        c.put(R.E_TXFIFO, [e] * 1, e)
        c.engine([0xE000] * 32, e)
    assert [c.reg(R.E_TXFIFO, e) for e in range(4)] == [1] * tx and tx == rx
    units = [a for a in range(0x80, 0x100, 8) if c.write(R.glob(a) + 1, 0x5A5A) or c.read(R.glob(a) + 1) == 0x5A5A]
    assert len(units) == crcs
    c.write(0, [7, 8, 9])
    c.write(R.BANK_BASE, [7, 8, 9])
    c.sim.rst_n = 0
    c.clock(20)
    c.sim.rst_n = 1
    c.clock(5)
    assert c.read(0, 3) == c.read(R.BANK_BASE, 3) == [7, 8, 9]


@says(A, "| ui[{7}] / ui[{6}] / ui[{5}] | host SPI SCK / CS_n / MOSI (mode {0}, SCK <= clk/{8}) |", "| uo[{7}] / uo[{6}] | host SPI MISO / host IRQ (set by the byte-engine) |",
      "SPI mode {0}. `{0x02} addrH addrL dH dL ...` writes {16}-bit words with auto-increment; `{0x03} addrH addrL dummy` then reads.")
@says(I, "From the RP2350, use SPI mode {0} on ui[{7}] (SCK), ui[{6}] (CS_n), ui[{5}] (MOSI) and uo[{7}] (MISO), with SCK at most clk/{8} (faster than clk/{10}, take MISO when SCK falls again, not when it rises). "
         "Write `{0x02} addrH addrL` followed by "
         "{16}-bit words; read with `{0x03} addrH addrL {0x00}`. Reading address {0x8081} returns the chip ID {0xC401}.")
def test_host_port(sck, csn, mosi, mode, div, miso, irq, mode2, wcmd, bits, rcmd, mode3, sck3, csn3, mosi3, miso3, div3, rises, wcmd3, bits3, rcmd3, dummy, idreg, chip_id):
    assert (sck, csn, mosi, miso, mode, div, wcmd, rcmd, bits) == (sck3, csn3, mosi3, miso3, mode3, div3, wcmd3, rcmd3, bits3) and mode == mode2
    assert str(rises) == find(read(A), "Taking it when SCK rises needs clk/{10} or slower")[1]         # tested there
    c = Chip()
    half = div // 2
    assert 2 * half == div

    def talk(data):
        """Only from what the documents say. Mode 0: the clock rests low, bits are taken on its rising edge; mode 1 to 3 differ in one of these"""
        rest, late = mode >> 1, mode & 1
        pins = lambda clock, cs, d: setattr(c.sim, "ui_in", (clock ^ rest) << sck | cs << csn | d << mosi)
        out = []
        pins(0, 0, 0)
        for _ in range(half):
            c.sim.clock()
        for v in data:
            got = 0
            for i in range(7, -1, -1):
                pins(late, 0, v >> i & 1)
                for _ in range(half):
                    c.sim.clock()
                got = got << 1 | c.sim.uo_out >> miso & 1
                pins(1 - late, 0, v >> i & 1)
                for _ in range(half):
                    c.sim.clock()
            pins(0, 0, 0)
            out.append(got)
        for _ in range(2 * half):
            c.sim.clock()
        pins(0, 1, 0)
        for _ in range(2 * half):
            c.sim.clock()
        return out
    r = random.Random(1)
    words = [r.getrandbits(bits) for _ in range(20)]
    talk([wcmd, 0, 40] + [b for w in words for b in (w >> 8, w & 255)])
    got = talk([rcmd, 0, 40, dummy] + [0] * 40)[4:]
    assert [got[2 * i] << 8 | got[2 * i + 1] for i in range(20)] == words
    got = talk([rcmd, idreg >> 8, idreg & 255, dummy, 0, 0])[4:]
    assert got[0] << 8 | got[1] == chip_id
    assert not c.sim.uo_out >> irq & 1                              # the byte-engine sets it
    c.byte(byteasm("ldi r1, 1\nout r1, 0xB2\nhalt")[0])
    assert c.sim.uo_out >> irq & 1


HEARS = "a: jmp pin l{0} b\nset l3=0\njmp a\nb: set l3=1\njmp a"


@says(A, "| ui[{4}:{0}] | protocol inputs (P16..P20) |", "| uo[{5}:{0}] | protocol outputs (P8..P13) |", "| uio[{7}:{0}] | protocol bidirectional pins, open-drain capable (P0..P7) |",
      "The {19} protocol pins are reached through a crossbar: each bit-engine has {4} logical lanes. Every lane picks any input source (any uio, any ui[{4}:{0}], or the "
      "internal loopback of any uo[{5}:{0}]), and every output pin picks which engine/lane drives it.", "──── {4} lanes each ──── pin crossbar ──── ui[{4}:{0}], uo[{5}:{0}], uio[{7}:{0}]")
def test_crossbar(ui1, ui0, uo1, uo0, uio1, uio0, pins, lanes, uia, uib, uoa, uob, lanes2, uic, uid, uoc, uod, uioc, uiod):
    assert (ui1, ui0, uo1, uo0, uio1, uio0) == (uia, uib, uoa, uob, uioc, uiod) == (uic, uid, uoc, uod, uioc, uiod) and lanes == lanes2
    ui, uo, uio = ([*range(a, b + 1)] for a, b in ((ui0, ui1), (uo0, uo1), (uio0, uio1)))
    assert len(ui) + len(uo) + len(uio) == pins
    c = Chip()
    # every output pin, every engine and lane
    for e in range(4):
        c.put(R.E_LANECFG, OUTS, e)
    for k, pin in enumerate(uio + [8 + p for p in uo]):
        for e, lane in ((k % 4, k // 4 % 4), (3 - k % 4, 3), (1, 3 - k % 4)):
            for x in range(4):
                c.put(0x0F, 15 if x != e else 15 & ~(1 << lane), x)
            c.write(R.glob(R.G_PINSEL) + pin, R.pinsel(e, lane))
            low = lambda: not (c.sim.uo_out >> pin - 8 if pin >= 8 else c.sim.uio_out >> pin) & 1
            assert low(), (pin, e, lane)
            c.put(0x0F, 15, e)
            assert not low() and (pin >= 8 or c.sim.uio_oe >> pin & 1)
            c.write(R.glob(R.G_PINSEL) + pin, 0)
    # every input, on every lane: lane 3 of engine 0 shows at uo5 or uo0 what it hears
    sources = [("uio", p, p) for p in uio] + [("uo", p, 8 + p) for p in uo] + [("ui", p, 16 + p) for p in ui]
    assert lanes == 4
    c.write(R.glob(R.G_PINSEL) + 8, [R.pinsel(1, 0)] * 6)
    c.write(R.eng(1, 0x0F), 15)
    for lane in range(lanes):
        for kind, p, source in sources:
            show = 0 if kind == "uo" and p == 5 else 5
            c.engine(assemble(HEARS.format(lane)).words, inputs=[source if i == lane else 0x1F for i in range(4)])
            c.write(R.glob(R.G_PINSEL) + 8 + show, R.pinsel(0, 3))
            c.go(1)
            for v in (1, 0, 1):
                if kind == "uio":
                    c.sim.uio_in = 0xFF & ~(1 << p) | v << p if v else 0xFF & ~(1 << p)
                elif kind == "ui":
                    c.ui = v << p
                else:
                    c.write(R.eng(1, 0x0F), v)
                c.clock(12)
                assert c.sim.uo_out >> show & 1 == v, (lane, kind, p)
            c.go(0x10)
            c.sim.uio_in, c.ui = 0xFF, 0
            c.write(R.eng(1, 0x0F), 15)
            c.write(R.glob(R.G_PINSEL) + 8 + show, R.pinsel(1, 0))


@says(A, "Loopback lets one chip run controller and target of a protocol against each other with no external wiring.")
def test_loopback():
    c = Chip()
    c.engine(assemble("set l0=1 l1=1 [7]\npull block\nset l1=0 [3]\nld x 15\na: out l0 tsr [2]\njmp x-- a\nset l1=1\n.wrap").words)
    c.engine(assemble("wait fall l1\nset l0=1 [4]\nld x 15\na: in l0 [2]\njmp x-- a\npush block\n.wrap").words, 1, inputs=[R.LOOP_UO(0), R.LOOP_UO(1), 31, 31], wrap=5)
    c.put(R.E_WRAP, 6)
    c.go(3)
    for w in (0x1234, 0xFFFF, 0, 0xA5C3):
        c.put(R.E_TXFIFO, w)
        c.clock(200)
        assert c.reg(R.E_RXFIFO, 1) == w


@says(A, "| clk, rst_n | system clock ({60} MHz target, RP2350 supplied), synchronous reset |",
      "`rst_n` (synchronised internally) clears every control flop: engines halted, FIFOs empty, flags clear, pin crossbar disconnected (all uio as inputs).")
def test_reset(mhz):
    assert int(re.search(r"clock_hz:\s*(\d+)", open(INFO).read())[1]) == mhz * 1e6
    from braavos import spec
    c = Chip()
    r = random.Random(2)
    for _ in range(3):
        for reg in r.sample(list(spec.registers()), 60):
            c.write(R.CSR_BASE + reg.port, r.getrandbits(16))
        c.write(R.glob(R.G_PINSEL), [R.pinsel(r.randrange(4), r.randrange(4)) for _ in range(14)])
        for e in range(4):
            c.write(R.BANK_BASE + 32 * e, [r.getrandbits(16) for _ in range(32)])
        c.write(0, [r.getrandbits(16) for _ in range(100)])
        c.write(R.glob(R.G_CTRL), 0x10F)
        c.clock(500)
        c.sim.rst_n = 0                                             # it works on the clock: nothing happens between two edges
        before = c.sim.uo_out, c.sim.uio_oe, c.sim.uio_out
        c.sim.settle()
        assert before == (c.sim.uo_out, c.sim.uio_oe, c.sim.uio_out)
        c.clock(8)
        assert c.sim.uio_oe == 0
        c.sim.rst_n = 1
        c.clock(4)
        assert c.sim.uio_oe == 0 and not c.read(R.glob(R.G_CTRL))
        for e in range(4):
            assert c.reg(R.E_STATUS, e) == 0 and c.reg(R.E_FLAGS, e) == 0
        for reg in spec.registers():
            if reg.reset is not None:
                assert c.read(R.CSR_BASE + reg.port) == reg.reset, reg.name


@says(A, "Stopping an engine keeps its queues, lane levels, counters and flags, and its pins stay connected: a lane left at {0} goes on holding an open-drain wire low. So the host at "
         "least writes {0} to the `PINSEL` of the old pins and {15} to register {0x0F} (lets go of all four lanes) first.")
def test_stopping(low, off, levels, reg):
    c = Chip()
    c.engine(assemble("ld x 77\nld y 99\nin l0\nset l0=0\nirq\na: jmp a").words, lanes=R.lane_cfg({0: {"od"}}))
    c.write(R.glob(R.G_PINSEL), R.pinsel(0, 0))
    c.put(R.E_TXFIFO, [1])
    c.put(R.E_TXFIFO, [2])
    c.ui = 1
    c.go(1)
    c.clock(20)
    held = lambda: c.sim.uio_oe & 1 and c.sim.uio_out & 1 == low
    state = lambda: [c.reg(x) for x in (R.E_FLAGS, R.E_PC, R.E_YCNT, R.E_LANES)] + [c.reg(R.E_STATUS) & ~16]
    before = state()
    assert held() and before[0] == 8 and before[1] >> 8 == 77 and before[2] == 99 << 8 | 1
    c.go(0x10)
    c.clock(50)
    assert held() and state() == before and not c.read(R.glob(R.G_CTRL))
    c.write(R.CSR_BASE + reg, levels)
    assert not c.sim.uio_oe & 1 and c.reg(R.E_LANES) == 15
    c.write(R.CSR_BASE + reg, 0)
    assert held()
    c.write(R.glob(R.G_PINSEL), off)
    assert not c.sim.uio_oe & 1


leave(A, "# BRAAVOS: dual-plane protocol emulator (architecture spec, v0.1) Status: draft for review.", "a title")
leave(A, "## 1. Idea in one paragraph A protocol is split where real communication silicon splits it.", PURPOSE)
leave(A, "A **mid-plane** of", "a name")
leave(A, "owns the frame: headers, addressing, command parsing, CRC finalisation and the host mailbox.", PURPOSE)
leave(A, "Everything (both program stores and all configuration) is loaded at run time by the host over SPI, so the chip can run protocols it was never designed for.", HERE)
leave(A, "``` host SPI (RP2350) ──► host port ──► CSR bus ◄────────────────", "a picture of what the sections below say")
leave(A, "IN/OUT ports", "a picture of what the sections below say")
leave(A, "one per engine", "a picture; test_the_picture reads all four")
leave(A, "BE0 BE1 BE2 BE3 (bit-engines: coder, OD, reflex, DPLL)", "a picture of what the sections below say")
leave(A, "## 2. Pins | Pin | Use |", "a title")
leave(A, "External Pmod: series resistors only for push-pull lines; pull-ups (and 3.3 V tolerant level shifting) for open-drain buses (I2C, 1-Wire); a CAN transceiver for real CAN; "
         "a USB LS transceiver or resistor network for USB.", "about parts outside the chip")
leave(A, "## 3. Reset and volatility", "a title")
leave(A, "Nothing relies on power-up values.", "verify/powerup/ tests all programs with random memory")
leave(A, "A program can also be exchanged without `rst_n`, while the other engines go on.", "verify/washing/ does it 100 times")
leave(A, "`verify/washing/wash.py` leaves an engine exactly as after a reset (proved).", "verify/washing/proofs.py")
leave(I, "## How it works", "a title")
leave(I, "Everything is loaded at run time over the host SPI port. See `docs/architecture.md`. ## How to test", HERE)
leave(I, "## External hardware None for push-pull protocols (UART, SPI). Open-drain buses (I2C, 1-Wire) need pull-up resistors on the uio pins used; CAN and USB need a transceiver Pmod.",
      "about parts outside the chip")
