"""A second message on wires that are already in use, which an ordinary device does not notice.

An SPI or I2C device looks at the data on an edge of the clock and does not care how long the clock then stays high, as long as it is
long enough. So the clock can carry one more bit in each of its cycles: high for a short or for a long time. The bit engine needs no
special unit for it. The sender puts the hidden bit on the clock line itself (`out` to the clock's lane) after the shortest high time;
the receiver reads the data line at the edge and then the clock line a little later.

The far side is a core that other people wrote (cores/ip) and sigrok. The idea is older than this chip: see verify/IDEAS.md."""

import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz"), os.path.join(HERE, "..", "cores")]

import test_cores as cores  # noqa: E402
from lib.board import R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

SPI_CORE = [f"spi-slave/{f}.v" for f in ("spi_module", "pos_edge_det", "neg_edge_det")]

# (ticks per clock of the chip, delay while low, shortest high, how much longer) -> one bit takes low + short + longer + 4 ticks
N = 32                              # bits in a frame: with the hidden ones they fill the queue of four words
SPEEDS = {8.6: (1, 1, 1, 1), 7.5: (1, 1, 1, 2), 1.7: (3, 3, 2, 3)}


def interleave(data, hidden):
    bits = [b for pair in zip(data, hidden, strict=True) for b in pair]
    bits += [0] * (-len(bits) % 16)
    return [int("".join(map(str, bits[i:i + 16])), 2) for i in range(0, len(bits), 16)]


def split(words):
    bits = [w >> i & 1 for w in words for i in range(15, -1, -1)]
    return bits[::2], bits[1::2]


def unpack(values):
    return [v >> i & 1 for v in values for i in range(7, -1, -1)]


def pack(bits):
    return [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) // 8 * 8, 8)]


def spi_send(data, hidden, speed):
    """The chip sends to the core. Returns what the core and sigrok read, and the wires, sampled once per clock of the chip."""
    div, low, short, longer = SPEEDS[speed]
    b = cores.bench("bench_spi_slave", SPI_CORE)
    program = assemble(f"""
        set l0=0 l3=1
        wait txavail
        ld x {len(data) - 1}
        set l3=0 [3]
bit:    out l1 tsr side 0 [{low}]       ; the data changes while the clock is low
        nop side 1 [{short}]            ; the edge that everybody looks at
        out l0 tsr [{longer}]           ; the hidden bit: the clock falls now, or stays high
        jmp x-- bit
        set l0=0 [3]
        set l3=1
        halt""")
    words = interleave(data, hidden)
    b.setup_engine(3, program, div=div, shift=R.shift_cfg(tx_bits=16, tx_lsb=False), lanecfg=R.lane_cfg({0: {"oe"}, 1: {"oe"}, 3: {"oe"}}))
    for pin, lane in ((1, 0), (2, 1), (3, 3)):
        b.write(R.glob(R.G_PINSEL) + R.uo(pin), R.pinsel(3, lane))
    for w in words:
        b.write(R.eng(3, R.E_TXFIFO), w)
    seen, line, was = [], [], [0]

    def look(s):
        if line or not s.wire_cs:
            line.append((s.wire_clk, s.wire_mosi))
        if was[0] and not s.busy:
            seen.append(s.rx_data)
        was[0] = s.busy
    b.record(clk=lambda s: s.wire_clk, mosi=lambda s: s.wire_mosi, miso=lambda s: s.wire_miso, cs=lambda s: s.wire_cs)
    b.every_clock.append(look)
    b.write(R.glob(R.G_CTRL), 0b1000)
    b.clock(300 + 40 * len(data))
    decoded = cores.decode(b, ("clk", "mosi", "miso", "cs"), "spi:clk=clk:mosi=mosi:miso=miso:cs=cs", "spi=mosi-data", (0, 0, 0, 1), 240e6)
    return seen, [int(x, 16) for x in decoded], line, b.waves


def receive(line, n, speed, rng, knows=True):
    """Another chip, whose clock is not the sender's: up to 100 ppm off and at any phase; every look at the wires is up to 5 ns early or late."""
    div, _, short, longer = SPEEDS[speed]
    b = cores.bench_chip()
    # Halfway between the two lengths. The data is read one clock after the edge is seen, the hidden bit `middle` clocks later
    middle = (short + 1) * div + (longer + 2) * div // 2 - 1
    later = f"in l1 [{min(7, middle - 1)}]\n" + (f"nop [{middle - 9}]\n" if middle > 8 else "") + "in l0"
    b.setup_engine(0, assemble(f".wrap_target\nwait rise l0\n{later if knows else 'in l1'}\n.wrap"), div=1,
                   shift=R.shift_cfg(rx_bits=16 if knows else 8, rx_lsb=False, autopull=False), lanein0=R.lane_in(R.ui(0), R.ui(1)))
    b.write(R.glob(R.G_CTRL), 1)
    b.clock(20)
    at, step = rng.random(), 1 + rng.uniform(-1e-4, 1e-4)
    while at < len(line):
        clk, data = line[min(max(0, int(at + rng.uniform(-.3, .3))), len(line) - 1)]
        b.ui = data << 1 | clk
        b.clock()
        at += step
    b.ui = 0
    b.clock(20)
    got = []
    while b.read(R.eng(0, R.E_STATUS)) & 0x20:
        got.append(b.read(R.eng(0, R.E_RXFIFO)))
    if not knows:
        return got
    data, hidden = split(got)
    return data[:n], hidden[:n]


TOO_FAST = {15: (1, 0, 0, 0)}


@pytest.mark.parametrize("speed", SPEEDS)
def test_spi(speed):
    rng = random.Random(f"under{speed}")
    for _ in range(8):
        data, hidden = [[rng.getrandbits(1) for _ in range(N)] for _ in "ab"]
        core, decoded, line, _ = spi_send(data, hidden, speed)
        assert core == decoded == pack(data)
        for _ in range(8):
            assert receive(line, N, speed, rng) == (data, hidden)
        assert receive(line, N, speed, rng, knows=False) == pack(data)         # our own ordinary program
        # Other hidden bits: nothing changes for the ordinary devices, and the receiver reads the other bits
        other = [1 - h for h in hidden]
        core, decoded, line, _ = spi_send(data, other, speed)
        assert core == decoded == pack(data)
        assert receive(line, N, speed, rng) == (data, other)
        # Control: the witnesses do read the wire
        wrong = [data[0] ^ 1] + data[1:]
        core, decoded, *_ = spi_send(wrong, hidden, speed)
        assert core == decoded == pack(wrong) != pack(data)


def test_the_ordinary_device_has_limits():
    """At 15 MHz the clock is low for a single clock of the core after a long high time. The core needs two between bytes and loses
    data; sigrok does not. So the shortest high and low times of the device's data sheet have to be kept."""
    rng = random.Random("limit")
    data, hidden = [[rng.getrandbits(1) for _ in range(N)] for _ in "ab"]
    SPEEDS.update(TOO_FAST)
    try:
        core, decoded, *_ = spi_send(data, [1] * N, 15)
        assert decoded == pack(data) != core
        _, decoded, *_ = spi_send(data, hidden, 15)
        assert decoded == pack(data)
        core, *_ = spi_send(data, [0] * N, 15)
        assert core == pack(data)
    finally:
        SPEEDS.pop(15)


def check_bits(data):
    return [d ^ (data[k - 3] if k >= 3 else 0) for k, d in enumerate(data)]


def repair(data, hidden):
    """A wrong data bit upsets its own check and the one three bits later; a wrong check upsets only itself."""
    data = list(data)
    for k in range(len(data)):
        upset = [hidden[j] ^ data[j] ^ (data[j - 3] if j >= 3 else 0) for j in (k, k + 3) if j < len(data)]
        if len(upset) == 2 and all(upset):
            data[k] ^= 1
    return data


def test_repair():
    """What it can be used for: the hidden bits repair the data, on a bus whose ordinary device has no check at all."""
    rng, speed = random.Random("repair"), 7.5
    data = [rng.getrandbits(1) for _ in range(N - 3)] + [0] * 3
    *_, line, _ = spi_send(data, check_bits(data), speed)
    rises = [i for i in range(1, len(line)) if line[i][0] and not line[i - 1][0]]
    assert len(rises) == N
    for k in range(N - 3):
        hurt = [(c, d ^ (rises[k] - 2 <= i < rises[k] + 4)) for i, (c, d) in enumerate(line)]        # a disturbance on the data wire
        got, hidden = receive(hurt, 64, speed, rng)
        assert [i for i in range(N) if got[i] != data[i]] == [k]                 # control: without the hidden bits it is wrong
        assert repair(got, hidden) == data
        assert receive(hurt, 64, speed, rng, knows=False) != pack(data)


def test_i2c():
    """The chip writes to verilog-i2c's target at 357 kbit/s, within the fast-mode limits, and a second engine reads along."""
    rng = random.Random("i2c")
    message = [0x2A << 1, 0xDE, 0x01, 0x7F, 0x80]
    data = [b for v in message for b in unpack([v]) + [1]]                        # the ninth bit lets go for the ACK
    for hidden in ([rng.getrandbits(1) for _ in data], [0] * len(data), [1] * len(data)):
        b = cores.i2c_bench(target_address=0x2A, target_on=1)
        received = cores.collect(b, "t_rx_valid", "t_rx_data")
        b.setup_engine(1, assemble(f"""
        wait txavail
        ld x {len(data) - 1}
        set l0=0 [7]                    ; START
        set l1=0 [1]
bit:    out l0 tsr [5]                  ; SDA changes while SCL is low
        nop [5]
        set l1=1
        wait high l1                    ; the target may hold SCL low
        nop [4]
        out l1 tsr [2]                  ; the hidden bit: SCL falls now, or stays high
        set l1=0
        jmp x-- bit
        set l0=0 [7]
        set l1=1 [7]
        set l0=1                        ; STOP
        halt"""), div=7, shift=R.shift_cfg(tx_bits=16, tx_lsb=False), lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}),
                       lanein0=R.lane_in(R.uio(0), R.uio(1)))
        b.setup_engine(2, assemble(".wrap_target\nwait rise l1\nin l0 [6]\nin l1\n.wrap"), div=7,
                       shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopull=False), lanein0=R.lane_in(R.uio(0), R.uio(1)))
        b.write(R.eng(1, R.E_PC), 0b0011)
        for pin in (0, 1):
            b.write(R.glob(R.G_PINSEL) + R.uio(pin), R.pinsel(1, pin))
        b.write(R.eng(1, R.E_START), 0)
        words, got = interleave(data, hidden), []
        for w in words[:4]:
            b.write(R.eng(1, R.E_TXFIFO), w)
        begin = b.ns
        b.write(R.glob(R.G_CTRL), 0b0110)
        for w in words[4:]:                                                       # a word lasts 1,344 clocks
            b.clock(1000)
            b.write(R.eng(1, R.E_TXFIFO), w)
        for _ in range(len(data)):
            b.clock(200)
            while b.read(R.eng(2, R.E_STATUS)) & 0x20:
                got.append(b.read(R.eng(2, R.E_RXFIFO)))
        assert received == message[1:]
        text = cores.i2c_seen(b)
        assert [t for t in text if ":" in t] == ["Address write: 2A"] + [f"Data write: {v:02X}" for v in message[1:]], text
        assert len(got) == 2 * len(data) // 16
        seen, under = split(got)
        want = [d if k % 9 != 8 else 0 for k, d in enumerate(data)]               # the target pulls the ACK low
        assert (seen, under) == (want[:len(seen)], hidden[:len(seen)])
        edges = [(t, v) for t, v in b.waves["scl"] if t > begin]
        highs = [b2 - a for (a, v), (b2, _) in zip(edges, edges[1:]) if v][:len(data)]
        lows = [b2 - a for (a, v), (b2, _) in zip(edges, edges[1:]) if not v][1:len(data)]
        assert min(highs) >= 600 and min(lows) >= 1300, (min(highs), min(lows))
        print("SCL high", sorted({round(h) for h in highs}), "low", sorted({round(v) for v in lows}))
