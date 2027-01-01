"""How fast can an ordinary SPI host on a real board fetch what a bit-engine hears, or feed what it says, without losing a word?

  python swift/rate.py

The host takes MISO when SCK rises, as everybody's first program does, and the pads take 20 ns there and back (../computer/talk.py). It sends 4 bytes, sees in
the greeting how many words wait, needs PAUSE ns to think, and fetches these words in the same message. Between two messages it needs PAUSE ns, too. The
usual way is one message for STATUS and one for each word."""

import os
import random
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import conftest  # noqa: E402,F401  (makes the changed chip)
from talk import CSN, SLOW, T, Computer, R, Wire, words, write  # noqa: E402

PAUSE = 200


def host(clocks, pause=PAUSE, program=False):
    """`program`: the usual program for the PIO of an RP2350, which sees its inputs two of its clocks late"""
    if program:
        from hosts import AT_THE_RISE, Pio
        c = Pio(AT_THE_RISE, round(clocks * 2), T / 2)                      # the PIO runs at 120 MHz
        message = c.message

        def later(data, t, cut=None):
            out, looks, end = message(data, t, cut)
            return out, looks, end + pause
        c.message = later
        return c
    return Computer(clocks * T, rest=pause)


def fetch(w, c, command, address, e):
    """One message: 4 bytes, a pause, and as many words as they promise"""
    edges, looks, end = c.message([command, address >> 8, address & 255, 0], w.now)
    w.run([x for x in edges if x[1:] != (CSN, 1)], end)
    there = int("".join(str(w.at(t)) for t in looks[16 + 8 * (e // 2):][:8]), 2) >> 3 * (e % 2) & 7
    if not there:
        w.run([(end, CSN, 1)], end + PAUSE)
        w.now = end + PAUSE
        return []
    edges, looks, w.now = c.message([0] * 2 * there, end)
    w.run([x for x in edges if x[1:] != (CSN, 0)], w.now)
    bits = "".join(str(w.at(t)) for t in looks)
    return [int(bits[i:i + 16], 2) for i in range(0, len(bits), 16)]


def listen(ticks, computer, way, seed=0, n=100, e=None):
    """Random bits on a wire, one every `ticks` clocks. Is every word there, in the right order?"""
    r = random.Random(seed)
    e = r.randrange(4) if e is None else e
    bits, now = [r.getrandbits(1) for _ in range(20000)], [0]
    w = Wire(phase=r.random() * T, seed=seed)

    def wire(sim):
        now[0] += 1
        w.ui = w.ui & ~31 | bits[now[0] // ticks % len(bits)] << e
    w.each.append(wire)
    slow = Computer(**SLOW)
    for a, v in {R.E_START: 0, R.E_WRAP: 0, R.E_DIV_INT: ticks, R.E_SHIFT: R.shift_cfg(rx_bits=16, rx_lsb=False, autopush=True, autopull=False), R.E_LANEIN0: R.ui(e)}.items():
        w.talk(slow, write(R.eng(e, a), [v]))
    w.talk(slow, write(R.BANK_BASE + 32 * e, [3 << 13]))                    # in l0, for ever
    w.talk(slow, write(R.glob(R.G_CTRL), [1 << e]))
    queue, status, got = R.eng(e, R.E_RXFIFO), R.eng(e, R.E_STATUS), []
    ask = lambda command, a, n: [command, a >> 8, a & 255] + [0] * (1 + 2 * n)              # noqa: E731
    for _ in range(4000):
        if len(got) >= n:
            break
        if way == "usual":
            for _ in range(words(w.talk(computer, ask(3, status, 1)))[0] >> 11 & 7):
                got += words(w.talk(computer, ask(3, queue, 1)))
        else:
            got += fetch(w, computer, {"greet": 0x13, "swift": 0x1B}[way], queue, e)
    return "".join(f"{x:016b}" for x in got) in "".join(map(str, bits)) and len(got) >= n


def fastest(way, clocks, program=False, pause=PAUSE, seeds=3):
    """Clocks per bit of the wire, or None"""
    best = None
    for ticks in range(80, 3, -1):
        if not all(listen(ticks, host(clocks, pause, program), way, seed) for seed in range(seeds)):
            break
        best = ticks
    return best


def line(job):
    way, clocks, program = job
    t = fastest(way, clocks, program)
    return f"{'PIO program' if program else 'SPI block  '} {way:6} SCK {60 / clocks:4.1f} MHz: " + (f"{60 / t:.2f} Mbit/s" if t else "wrong")


if __name__ == "__main__":
    jobs = [(way, c, p) for p in (False, True) for way, c in (("usual", 12), ("usual", 10), ("usual", 6), ("greet", 12), ("greet", 10), ("greet", 6), ("swift", 10), ("swift", 6), ("swift", 5))]
    with Pool(4) as pool:
        for x in pool.imap(line, jobs):
            print(x, flush=True)
