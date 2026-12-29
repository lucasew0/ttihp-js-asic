"""Your first program: an invented bus with one wire, a sender and a receiver. docs/first-program.md explains every line.

    python examples/first/run.py              send four bytes, draw the wire, measure it
    python examples/first/run.py 0x12 0x34    send these

Change send.bit, receive.bit or the settings below and run it again. Needs Verilator 5."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
sys.path[:0] = [os.path.join(ROOT, "verify"), os.path.join(ROOT, "verify", "fuzz")]

from design import CHIP, TOP  # noqa: E402
from lib.board import CLOCK_NS, Board, R  # noqa: E402  (R: names of registers and helpers for settings, sw/braavos/regs.py)
from braavos.bitasm import assemble  # noqa: E402


def program(name):
    return assemble(open(os.path.join(HERE, name)).read())


def main(words):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)                            # the chip in a simulator, after reset
    TICK = 30                                                           # clocks of 60 MHz: 0.5 us

    # Engine 0 sends. 8 bits to a word, lowest first. Lane 0 drives its pin
    b.setup_engine(0, program("send.bit"), div=TICK, shift=R.shift_cfg(tx_bits=8, tx_lsb=True, autopull=False), lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))               # the pin uo[0] shows engine 0, lane 0
    # Engine 1 receives. Its lane 0 listens to uo[0], inside the chip
    b.setup_engine(1, program("receive.bit"), div=TICK, shift=R.shift_cfg(rx_bits=8, rx_lsb=True, autopush=True), lanein0=R.lane_in(R.uo(0)))

    b.record(wire=lambda s: s.uo_out & 1)
    b.write(R.glob(R.G_CTRL), 0b0011)                                   # start both on the same clock
    for w in words:
        b.write(R.eng(0, R.E_TXFIFO), w)                                # four words fit into the queue
    b.clock(int((len(words) * 8 * 3 + 20) * 1000 / CLOCK_NS))
    heard = [b.read(R.eng(1, R.E_RXFIFO)) for _ in words]

    edges = b.waves["wire"]
    first = next(t for t, v in edges if v == 0)
    level = lambda t: [v for u, v in edges if u <= t][-1]
    print("one character is 0.5 us, the first byte:")
    print("  " + "".join("_" if level(first + 500 * k + 250) == 0 else "-" for k in range(48)))
    print("  " + "".join(f"{words[0] >> i & 1}     " for i in range(8)))
    bad = 0
    falls = [(t, next(u for u, x in edges if u > t) - t) for t, v in edges if v == 0]           # when it falls, and how long it is low
    sent = [w >> i & 1 for w in words for i in range(8)]
    for bit, (t, low) in zip(sent, falls):
        bad += abs(low - (1000 if bit else 2000)) > 20                  # the rules, not the program: 1 us or 2 us
    bad += len(falls) != len(sent)
    print("sent   ", [hex(w) for w in words])
    print("heard  ", [hex(w) for w in heard])
    print("PASS" if heard == words and not bad else f"FAIL: {bad} pulses are not as the rules want them")
    return bad or heard != words


if __name__ == "__main__":
    sys.exit(bool(main([int(x, 0) for x in sys.argv[1:5]] or [0xA5, 0x00, 0xFF, 0x3C])))
