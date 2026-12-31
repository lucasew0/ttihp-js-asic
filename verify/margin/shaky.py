"""python margin/shaky.py (from verify/): how bad a clock does the other side of the wire accept?

The chip plays a UART sender with a deliberately bad clock, using firmware only: engine 0 sends, and
the byte-engine keeps rewriting engine 0's divider from a 16-bit LFSR. The receiver is Alex
Forencich's verilog-uart, which nobody here wrote. The sweep finds where it starts to misread, for
a constant frequency error and for random jitter, and compares both with what follows from sampling
each bit in its middle."""

import multiprocessing as mp
import os
import random
import sys

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), d) for d in ("..", "../fuzz", "../cores")]

from test_cores import R, assemble, basic, basm, bench, collect  # noqa: E402

TICK = 260              # clocks; a bit is two ticks: 115.4 kbaud at 60 MHz
BYTES = int(os.environ.get("BYTES", 60))

SHAKER = """
        li   r1, 0xACE1
        li   r2, MASK
        li   r3, BASE
        li   r5, 0xB400
loop:   mov  r4, r1
        and  r4, r2
        add  r4, r3
        out  r4, DIV            ; the next tick takes the newest value
        mov  r4, r1
        shri r1, 1
        andi r4, 1
        beq  loop
        xor  r1, r5
        b    loop
"""


def trial(job):
    """Wrong bytes out of BYTES for ticks of `tick` clocks plus 0..mask random ones, mean kept at `tick`."""
    tick, mask = job
    b = bench("bench_uart", ["uart/rtl/uart.v", "uart/rtl/uart_tx.v", "uart/rtl/uart_rx.v"], prescale=2 * TICK // 8)
    got, bad = collect(b, "rx_valid", "rx_data"), collect(b, "frame_error", "frame_error")
    b.setup_engine(0, assemble(basic.UART_TX), div=tick, shift=R.shift_cfg(tx_bits=8, autopull=False),
                   lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), R.pinsel(0, 0))
    b.write(R.SRAM_BASE, basm(SHAKER, consts=dict(MASK=mask, BASE=tick - (mask + 1) // 2 if mask else tick, DIV=R.E_DIV_INT))[0])
    b.write(R.glob(R.G_CTRL), 0x101 if mask else 1)
    b.clock(12 * 2 * TICK)
    rng, wrong = random.Random(1), 0
    for _ in range(BYTES):
        v = rng.randrange(256)
        got.clear(), bad.clear()
        b.write(R.eng(0, R.E_TXFIFO), v)
        b.clock(14 * 2 * TICK)              # one byte at a time, so that no error hides in the next byte
        wrong += got != [v] or bool(bad)
    return wrong


def expected(mask, n=20000):
    """The same without a chip: every bit read (k + 1/2) nominal bits after the start edge."""
    rng, wrong = random.Random(2), 0
    for _ in range(n):
        bits = [0] + [rng.getrandbits(1) for _ in range(8)] + [1]
        t, ends = 0.0, []
        for _ in bits:
            t += 2 * TICK + sum(rng.randint(0, mask) - (mask + 1) // 2 for _ in range(2)) if mask else 2 * TICK
            ends.append(t)
        read = [next((b for b, e in zip(bits, ends) if (k + .5) * 2 * TICK < e), 1) for k in range(10)]
        wrong += read != bits
    return wrong / n


if __name__ == "__main__":
    freq = [round(TICK * (1 + p / 100)) for p in (-7, -6, -5, -4, -3, 0, 3, 4, 5, 6, 7)]
    masks = [0, 31, 63, 127, 255]
    with mp.Pool(4) as pool:
        res = pool.map(trial, [(t, 0) for t in freq] + [(TICK, m) for m in masks], chunksize=1)
    print("constant error of the bit time   wrong bytes")
    for t, w in zip(freq, res):
        print(f"  {100 * (t / TICK - 1):+5.1f} %                         {w}/{BYTES}")
    print("random tick, +- % of a tick      wrong bytes   expected from mid-bit sampling")
    for m, w in zip(masks, res[len(freq):]):
        print(f"  {100 * (m + 1) / 2 / TICK if m else 0:5.1f} %                         {w}/{BYTES}          {BYTES * expected(m):.1f}")
