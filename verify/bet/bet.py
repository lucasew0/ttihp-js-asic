"""An SPI device whose answer begins half a clock after the last address bit.

Many real parts with registers do this: an address, then the data at once. A program that waits for the whole address has half an SPI
clock to look the register up. Here the byte-engine starts `k` bits earlier. It hands over the answers of all 2^k registers that are still
possible, bit by bit in turn, and the bit engine throws away the ones that the last address bits rule out."""

import os
import sys
from dataclasses import dataclass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz"), os.path.join(HERE, "..", "cores")]

from design import CHIP, TOP  # noqa: E402
from lib.board import Board, CLOCK_NS, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from braavos.byteasm import assemble as basm  # noqa: E402

SCK, MOSI, CS, MISO = 0, 1, 2, 3        # lanes of the answering engine
IN, OUT = 0, 1                          # engines
FIRST = 28                              # where the table begins: within reach of [r1+n]


@dataclass
class Device:
    """`lead` bits come first and are not looked at (a read bit, for example), then the address, then the answer. SPI mode 0 to 3."""
    lead: int = 0
    address: int = 8
    data: int = 8
    mode: int = 0

    @property
    def bits(self):
        return self.lead + self.address + self.data


def listen(d, k):
    """Hands over all but the last k address bits, with zeros behind them so that they are a place in the table."""
    zeros = max(0, k + {8: 0, 16: 1}[d.data] - 1)
    lead = f"ld x {d.lead - 1}\nskip: wait rise l{SCK}\njmp x-- skip\n" if d.lead else ""
    return assemble(f"""
        .wrap_target
        wait fall l{CS}
{lead}        ld x {d.address - k - 1}
bit:    wait rise l{SCK}
        in l{MOSI}
        jmp x-- bit
        """ + "in l3\n" * zeros + "push\nclr rx\n.wrap"), d.address - k + zeros


def answer(d, k):
    """A tree of jumps follows the last k address bits and enters, for register i, a chain that throws i bits away. The same chain in
    full leads from each bit of the answer to the next one."""
    n, tree = 1 << k, []

    def node(depth, value):
        zero, one = 2 * value, 2 * value + 1
        tree.append(f"n{depth}_{value}: wait rise l{SCK}")
        if depth < k - 1:
            tree.append(f"jmp pin l{MOSI} n{depth + 1}_{one}")
            node(depth + 1, zero)
            node(depth + 1, one)
        else:
            tree.extend([f"jmp pin l{MOSI} s{one}", f"jmp s{zero}"])
    if k:
        node(0, 0)
        if tree[-1] == f"jmp s{n - 2}":
            tree[-2:] = [f"jmp !pin l{MOSI} s{n - 2}"]      # the other case is the next instruction
    return assemble("\n".join([
        f"start: wait fall l{CS}",
        f"ld x {d.lead + d.address - k - 1}",
        f"a: wait rise l{SCK}",
        "jmp x-- a",
        f"ld x {d.data - 1}",
        *tree,
        *[f"s{i}: out l{CS} tsr" for i in range(n - 1, 0, -1)],     # a lane without a pin
        f"s0: wait low l{SCK}",
        f"out l{MISO} tsr",
        f"wait rise l{SCK}",
        f"jmp x-- s{n - 1}",
        ".wrap_target",
        "jmp !txavail start",
        f"out l{CS} tsr",
        ".wrap"]))


def table(d, k, registers):
    """The answers of 2^k registers in turn, bit by bit. Without a bet: a register per word."""
    if k == 0:
        return list(registers)
    n, out = 1 << k, []
    for g in range(0, len(registers), n):
        bits = [registers[g + i] >> b & 1 for b in range(d.data - 1, -1, -1) for i in range(n)]
        out += [int("".join(map(str, bits[j:j + 16])), 2) for j in range(0, len(bits), 16)]
    return out


def lookup(d, k, base):
    words = max(1, (d.data << k) // 16)
    body = "\n".join(f"ld r3, [r1+{FIRST + i}]\nout r3, {R.eng(OUT, R.E_TXFIFO) & 0xFF}" for i in range(words))
    return basm(f"""
loop:   waitev {1 << IN}
        in r1, {R.eng(IN, R.E_RXFIFO) & 0xFF}
        {body}
        b loop""", origin=base)[0]


def device(d, k, registers, control=0x100):
    assert len(registers) == 1 << d.address
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.ui = 1 << 2 | d.mode >> 1
    data = table(d, k, registers)
    base = FIRST + len(data)
    b.write(R.SRAM_BASE, basm(f"li r7, {base}\njr r7")[0])
    b.write(R.SRAM_BASE + FIRST, data)
    b.write(R.SRAM_BASE + base, lookup(d, k, base))
    program, size = listen(d, k)
    pins = dict(lanein0=R.lane_in(R.ui(0), R.ui(1)), lanein1=R.lane_in(R.ui(2), R.ui(4)))
    flip = {"inv_in"} if d.mode in (1, 2) else set()        # then data is taken on the rising edge in every mode
    b.setup_engine(IN, program, div=1, shift=R.shift_cfg(rx_bits=size % 16, rx_lsb=False, autopull=False, autopush=False),
                   lanecfg=R.lane_cfg({SCK: flip}), **pins)
    b.setup_engine(OUT, answer(d, k), div=1, shift=R.shift_cfg(tx_bits=16 if k else d.data % 16, tx_lsb=False, autopush=False),
                   lanecfg=R.lane_cfg({SCK: flip, MISO: {"oe"}}), **pins)
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(OUT, MISO))
    b.write(R.glob(R.G_CTRL), control | 1 << IN | 1 << OUT)
    b.clock(50)
    return b


def read(b, d, address, period, rng, setup=6.0, pause=600.0):
    """One transaction, at any phase of the chip's clock. The answer is taken on the clock edge and must have stood for `setup` ns. Returns
    the number, or None if a bit was changing."""
    begin = b.ns + rng.uniform(20, 20 + CLOCK_NS)
    first = begin + max(period, 150.0)                      # the first edge on which data is taken
    takes = [first + i * period for i in range(d.bits)]
    end = takes[-1] + period
    idle, half = d.mode >> 1, d.mode & 1                    # half: data is taken on the way back to idle
    word = rng.getrandbits(d.lead) << d.address | address
    got, levels = 0, []
    i = 0
    while b.ns < end + pause:
        t = b.ns + CLOCK_NS                                 # what the chip's next clock edge sees
        phase = (t - first) / period + (.5 if half else 0)
        active = 0 <= phase < d.bits and phase % 1 < .5
        n = int((t - first) / period + .5) if t > first - period / 2 else 0
        mosi = word >> d.lead + d.address - 1 - n & 1 if n < d.lead + d.address else rng.getrandbits(1)
        b.ui = (idle ^ active) | mosi << 1 | (not begin <= t < end) << 2
        b.clock()
        levels.append((b.ns, b.sim.uo_out & 1))
        while i < d.bits and b.ns >= takes[i]:
            if i >= d.lead + d.address and got is not None:
                seen = {v for s, v in levels if takes[i] - setup - CLOCK_NS < s <= takes[i]}
                got = got << 1 | seen.pop() if len(seen) == 1 else None
            i += 1
        levels = levels[-8:]
    return got


def fastest(d, k, rng, periods, tries=40, control=0x100):
    """The shortest SPI clock period in ns at which every read is right, going down from the longest."""
    registers = [rng.getrandbits(d.data) for _ in range(1 << d.address)]
    b, best = device(d, k, registers, control), None
    for period in periods:
        for _ in range(tries):
            a = rng.randrange(1 << d.address)
            if read(b, d, a, period, rng) != registers[a]:
                return best
        best = period
    return best
