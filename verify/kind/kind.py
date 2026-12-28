"""How kind are our test partners? For each limit that a standard gives to the other end of the wire: what it allows, the worst that our tests
in test/ use, and how far the chip can go.

    python kind/kind.py [name ...]

A row's `trial(value, seed)` runs the chip once with a partner that uses `value`, everything else as usual; True if all is right."""

import os
import random
import sys
from collections import namedtuple
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [os.path.join(HERE, x) for x in ("..", "../fuzz", "../cores")] + [os.path.join(ROOT, "test")]

import test_can as can_fw  # noqa: E402
import test_eth10 as eth_fw  # noqa: E402
import test_ps2 as ps2_fw  # noqa: E402
import test_usb_ls as usb_fw  # noqa: E402
import test as basic  # noqa: E402
from crowd.bus import FAST, Late, Master  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from lib.board import Board, R, run  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402
from protocols import can, eth10 as eth, ps2, usb_ls as usb  # noqa: E402
from protocols.line import lsb_first  # noqa: E402

Limit = namedtuple("Limit", "who what unit allowed used values trial source")


def board():
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 0
    return b


def play(b, wave, drive):
    for t, v in wave:
        while b.ns < t:
            b.clock()
        drive(v)


def shaken(symbols, period, start, jitter, rng):
    """Each edge as far from its place as `jitter` allows, early or late"""
    out, last = [], None
    for i, v in enumerate(symbols):
        if v != last:
            out.append((start + i * period + (rng.choice((-jitter, jitter)) if out else 0), v))
            last = v
    return out


# ---------------------------------------------------------------- Ethernet, 10BASE-T

def eth_listen(seed, jitter=3.0, ppm=0, gap_us=None, preamble=None):
    """One frame of 114 bytes, or two with a gap, into the sniffer of test_eth10.py"""
    rng, b = random.Random(f"eth{seed}"), board()
    frames = [eth_fw.random_frame(rng.randrange(1 << 30), 100 if gap_us is None else 46 + rng.randrange(30)) for _ in range(1 if gap_us is None else 2)]
    run(eth_fw.setup_rx(b.host))
    words, _ = basm(eth_fw.SNIFFER, consts={"LOG": eth_fw.LOG})
    b.write(R.SRAM_BASE, words + [0] * (31 - len(words)))
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << eth_fw.RX)
    b.clock(rng.randrange(60, 80))
    period, t, found = eth.HALF_NS / (1 + ppm * 1e-6), b.ns + 500 + rng.uniform(0, 17), []
    for f in frames:
        half = eth.halves(f)
        if preamble is not None:
            half = half[2 * (56 - preamble):]
        wave = shaken([0] + half, period, t, jitter, rng)
        play(b, wave, lambda v: setattr(b, "ui", v))
        t = b.ns + (gap_us or 0) * 1000
    b.clock(700)
    end = b.read(R.SRAM_BASE + 30)
    if not eth_fw.LOG < end <= 512:
        return False
    log = [b.read(R.SRAM_BASE + eth_fw.LOG + i) for i in range(end - eth_fw.LOG)]
    bits = [w >> i & 1 for w in log for i in range(16)]
    for f in frames:                                        # each frame somewhere in the log
        need = lsb_first(eth.PREAMBLE[-1:] + f)
        found.append("".join(map(str, need)) in "".join(map(str, bits)))
    return all(found)


# ---------------------------------------------------------------- USB, low speed

def usb_listen(seed, jitter=50.0, ppm=0, eop=None, skew=0.0, gap=3.0):
    rng, b = random.Random(f"usb{seed}"), board()
    b.ui = usb.J[0] << 1 | usb.J[1]
    run(usb_fw.setup_rx(b.host))
    words, _ = basm(usb_fw.SNIFFER, consts={"LOG": usb_fw.LOG})
    b.write(R.SRAM_BASE, words)
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << usb_fw.RX | 1 << usb_fw.EOP)
    b.clock(rng.randrange(200, 260))
    sent = rng.sample(usb_fw.traffic(rng.randrange(1000)), 4)
    drive = lambda v: setattr(b, "ui", v[0] << 1 | v[1])  # noqa: E731
    for p in sent:
        start = b.ns + gap * usb.BIT_NS
        if skew or eop is not None:
            wave = usb.waveform(p, skew, eop, start_ns=start)
        else:
            wave = shaken([usb.J] + usb.levels(p), usb.BIT_NS / (1 + ppm * 1e-6), start - usb.BIT_NS, jitter, rng)
        play(b, wave, drive)
    b.clock(600)
    got, now = [], []
    for i in range(sum(len(p) + 2 for p in sent)):
        w = b.read(R.SRAM_BASE + usb_fw.LOG + i)
        if w == 0x8000:
            got.append(bytes(now))
            now = []
        else:
            now.append(w & 0xFF)
    return [g[1:] for g in got] == sent


# ---------------------------------------------------------------- CAN

def can_listen(seed, ppm=0, bitrate=500_000, quiet=3):
    """Five frames, one after another with `quiet` recessive bits after the end of frame"""
    rng, b = random.Random(f"can{seed}"), board()
    b.ui = 1
    run(can_fw.setup_listen(b.host, can_fw.Rate(bitrate)))
    code, _ = basm(can_fw.LISTENER, consts={"LOG": 32})
    b.write(R.SRAM_BASE, code + [0] * (31 - len(code)))
    b.write(R.glob(R.G_CTRL), 0x100 | 1 << can_fw.RX)
    b.clock(rng.randrange(1300, 1400) * 500_000 // bitrate + 200)
    sent, bits = can_fw.traffic(rng.randrange(1000)), [1]
    for f in sent:
        bits += f.wire(True) + [1] * quiet
    play(b, shaken(bits + [1], 1e9 / bitrate / (1 + ppm * 1e-6), b.ns + 100, 0, rng), lambda v: setattr(b, "ui", v))
    b.clock(12 * 60_000_000 // bitrate)
    end, at, got = b.read(R.SRAM_BASE + 30), 32, []
    while at < end:
        n = b.read(R.SRAM_BASE + at)
        one = []
        for i in range((n + 15) // 16):
            one += can.msb_first(b.read(R.SRAM_BASE + at + 1 + i), min(16, n - 16 * i))
        got.append(one)
        at += 1 + max(1, (n + 15) // 16 if n % 16 else n // 16 + 1)
    if len(got) != len(sent):
        return False
    for f, one in zip(sent, got):
        r = can.parse_bits(one + [1] * 3)
        if (r.frame, r.acked, r.errors) != (f, True, []):
            return False
    return True


# ---------------------------------------------------------------- PS/2

def ps2_listen(seed, low=31.0, high=31.0, before=15.5, after=15.5):
    """Three bytes of a keyboard; times in us. `before`: from the change of the data to the falling clock, `after`: from the rising clock on"""
    rng, b = random.Random(f"ps2{seed}"), board()
    b.setup_engine(0, assemble(ps2_fw.LISTEN), div=ps2_fw.LISTEN_DIV, shift=R.shift_cfg(tx_bits=11, rx_bits=11, autopull=False, autopush=True),
                   lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(R.uio(ps2_fw.CLK), R.uio(ps2_fw.DATA)))
    b.write(R.glob(R.G_CTRL), 1)
    levels, sent = {"c": 1, "d": 1}, [rng.randrange(256) for _ in range(3)]

    def step(us, **new):
        levels.update(new)
        b.sim.uio_in = 0xFF & ~(1 << ps2_fw.CLK) & ~(1 << ps2_fw.DATA) | levels["c"] << ps2_fw.CLK | levels["d"] << ps2_fw.DATA
        b.clock(round(us * 60))
    step(80 + rng.random())
    for byte in sent:
        for bit in ps2.frame(byte):
            step(before, d=bit)
            step(low, c=0)
            step(min(after, high - before), c=1)
            step(max(0, high - before - after))
        step(100, d=1)
    got = [ps2.unpack([w >> i & 1 for i in range(11)]) for w in [b.read(R.eng(0, R.E_RXFIFO)) for _ in sent]]
    return got == [(v, False, []) for v in sent]


# ---------------------------------------------------------------- I2C

def i2c_target(seed, low=1300.0, high=600.0, hold=None):
    """The target of test/test.py takes an address and a byte, and leaves another address alone"""
    rng, b = random.Random(f"i2c{seed}"), Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.setup_engine(2, assemble(basic.I2C_TARGET), div=1, shift=R.shift_cfg(rx_bits=8, rx_lsb=False, autopush=True, autopull=False),
                   lanecfg=R.lane_cfg({1: {"od"}}), lanein0=R.lane_in(R.uio(0), R.uio(1)))
    b.write(R.eng(2, R.E_REFLEX), R.reflex(count=8, mask=0xFE, match=0xA0, value=0))
    b.write(R.glob(R.G_PINSEL) + R.uio(1), R.pinsel(2, 1))
    b.write(R.glob(R.G_CTRL), 4)
    b.clock(60)
    m, v = Master(b, {**FAST, "period": low + high, "low": low, "high": high, "rise": min(300.0, low / 3)}, rng, hold=hold is None), rng.randrange(256)
    try:
        m.begin()
        ok = m.byte(0xA0) and m.byte(v)
        m.end()
        m.begin()
        ok = ok and not m.byte(0xA2)
        m.end()
    except (Late, AssertionError):
        return False
    return ok and [b.read(R.eng(2, R.E_RXFIFO)) for _ in range(3)] == [0xA0, v, 0xA2]


def by(f, name, **fixed):
    return lambda value, seed: f(seed, **{name: value}, **fixed)


# who, what, unit, what the standard allows, the worst in test/, values to try from kind to unkind, trial, where the limit is from
LIMITS = {
    "eth jitter": Limit("Ethernet sender", "edges early or late by", "ns", 13.5, 3, (3, 5, 6, 7, 8, 9, 10, 11, 12, 13.5), by(eth_listen, "jitter"),
                        "IEEE 802.3 clause 14 through UNH-IOL's MAU test 14.2.2"),
    "eth fast": Limit("Ethernet sender", "clock faster by", "ppm", 200, 200, (200, 500, 1000, 2000, 5000, 10000, 20000), by(eth_listen, "ppm"), "802.3: 100 ppm on each side"),
    "eth slow": Limit("Ethernet sender", "clock slower by", "ppm", -200, -200, (-200, -500, -1000, -2000, -5000, -10000, -20000), by(eth_listen, "ppm"), "802.3: 100 ppm on each side"),
    "eth gap": Limit("Ethernet sender", "rest between two frames", "us", 4.7, 350, (350, 100, 20, 9.6, 4.7, 3, 2, 1), by(eth_listen, "gap_us"), "802.3: 47 bits are left at the receiver"),
    "eth preamble": Limit("Ethernet sender", "bits of preamble left", "bits", None, 56, (56, 48, 40, 32, 24, 16, 8, 4), by(eth_listen, "preamble"), "no figure looked up"),
    "usb jitter": Limit("USB host", "edges early or late by", "ns", 37.5, 50, (50, 60, 75, 90, 100, 120, 150, 180, 220), by(usb_listen, "jitter"), "USB 2.0, TUJR1: 75 ns between two edges"),
    "usb fast": Limit("USB host", "clock faster by, with 50 ns of jitter", "ppm", 15000, 15000, (15000, 20000, 30000, 40000, 50000, 60000), by(usb_listen, "ppm"), "USB 2.0"),
    "usb slow": Limit("USB host", "clock slower by, with 50 ns of jitter", "ppm", -15000, -15000, (-15000, -20000, -30000, -40000, -50000, -60000), by(usb_listen, "ppm"), "USB 2.0"),
    "usb short end": Limit("USB host", "both wires low at the end for", "ns", 670, 1333, (1333, 1000, 800, 670, 600, 500, 400, 300, 200), by(usb_listen, "eop"), "USB 2.0, TLEOPR"),
    "usb long end": Limit("USB host", "both wires low at the end for", "ns", 1500, 1333, (1333, 1500, 1700, 2000, 2500, 3000), by(usb_listen, "eop"), "USB 2.0, TLEOPT"),
    "usb skew": Limit("USB host", "both wires low in every change for", "ns", 210, 0, (0, 30, 60, 100, 150, 180, 210, 250, 300), by(usb_listen, "skew"), "USB 2.0, TLST"),
    "usb gap": Limit("USB host", "rest between two packets", "bits", 2, 3, (3, 2, 1.5, 1), by(usb_listen, "gap"), "USB 2.0"),
    "can fast": Limit("CAN node", "clock faster by", "ppm", None, 4000, (4000, 5000, 7000, 10000, 12000, 15800, 20000, 30000), by(can_listen, "ppm"), ""),
    "can slow": Limit("CAN node", "clock slower by", "ppm", None, -4000, (-4000, -5000, -7000, -10000, -12000, -15800, -20000, -30000), by(can_listen, "ppm"), ""),
    "can quiet": Limit("CAN node", "recessive bits between two frames", "bits", 2, 3, (3, 2), by(can_listen, "quiet"), "Bosch CAN 2.0: a START in the third bit counts"),
    "ps2 fast": Limit("PS/2 keyboard", "clock low and high for", "us", 30, 31, (31, 30, 25, 20, 10, 5), lambda v, s: ps2_listen(s, v, v, v / 2, v / 2), "30 to 50 us"),
    "ps2 slow": Limit("PS/2 keyboard", "clock low and high for", "us", 50, 31, (31, 50, 60, 80), lambda v, s: ps2_listen(s, v, v, v / 2, v / 2), "30 to 50 us"),
    "ps2 early": Limit("PS/2 keyboard", "data moves before the clock falls by", "us", 5, 15.5, (15.5, 10, 5, 2, 1, .1), by(ps2_listen, "before"), "5 us"),
    "i2c low": Limit("I2C controller", "clock low for", "ns", 1300, 1333, (1333, 1300, 1000, 700, 500, 300, 200), by(i2c_target, "low"), "UM10204, fast mode"),
    "i2c high": Limit("I2C controller", "clock high for", "ns", 600, 1000, (1000, 600, 400, 260, 150, 100, 60), by(i2c_target, "high"), "UM10204, fast mode"),
    "i2c hold": Limit("I2C controller", "data stays after the clock fell for", "ns", 0, 333, (333, 0), lambda v, s: i2c_target(s, hold=0 if v == 0 else None), "UM10204"),
}


def one(job):
    name, value, seed = job
    return bool(LIMITS[name].trial(value, seed))


def edge(pool, name, seeds):
    """[(value, how many of `seeds` runs are right)]"""
    lim = LIMITS[name]
    return [(v, sum(pool.map(one, [(name, v, s) for s in seeds]))) for v in lim.values]


if __name__ == "__main__":
    with Pool() as pool:
        for name in sys.argv[1:] or LIMITS:
            k, n = LIMITS[name], 20
            r = edge(pool, name, range(n))
            print(f"{name:14} {k.what} [{k.unit}]: allowed {k.allowed}, in our tests {k.used};", " ".join(f"{v}:{c}" for v, c in r), f"(of {n})", flush=True)
