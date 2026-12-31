"""How fast can a computer fetch what a bit-engine hears, or feed what it says, without losing a word?

  python greet/stream.py              the fastest bit rates, usual commands and new ones

`Usual`: ask for the engine's STATUS, then fetch as many words as it says, each with a message of its own. `New`: one message, whose first bytes say how many
words are there; then these words follow at once. Nobody else does anything meanwhile, and a real computer needs some time between two messages, which makes
the usual way slower still."""

import os
import random
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../fuzz"), os.path.join(HERE, "..")]

import conftest  # noqa: E402,F401  (makes the changed chip)
from design import CHIP, TOP  # noqa: E402
from lib.board import CSN, MOSI, SCK, Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

WRITE, READ, FILL, FETCH = 0x02, 0x03, 0x12, 0x13
LISTEN, SAY = ".wrap_target\nin l0\n.wrap", ".wrap_target\nout l0 tsr\n.wrap"


def words(answers):
    return [a << 8 | b for a, b in zip(answers[::2], answers[1::2])]


def greeting(four):
    """What the first four bytes of every message say: words waiting in the queues to the engines, from the engines, and what the mailbox holds"""
    a, b, c, d = four
    return dict(waiting=[a & 7, a >> 3 & 7, b & 7, b >> 3 & 7], there=[c & 7, c >> 3 & 7, d & 7, d >> 3 & 7], mail_space={3: 3, 2: 1, 0: 0}[a >> 6], mail=c >> 6,
                running=b >> 6 & 1, irq=b >> 7, host_irq=d >> 6 & 1)


def talk(b, command, address, data=(), fetch=None, fill=None):
    """One message. `fetch(answers)`: how many bytes follow the first four, asked after the fourth. `fill(answers)`: which bytes follow the first three"""
    out, send = [], [command, address >> 8, address & 255, *data]
    if fetch:
        send.append(0)
    b.spi = 0
    b.clock(b.half)
    while send:
        byte, v = send.pop(0), 0
        for i in range(7, -1, -1):
            b.spi = MOSI if byte >> i & 1 else 0
            b.clock(b.half)
            v = v << 1 | b.sim.uo_out >> 7
            b.spi |= SCK
            b.clock(b.half)
            b.spi &= ~SCK
        out.append(v)
        if fetch and len(out) == 4:
            send += [0] * fetch(out)
        if fill and len(out) == 3:
            send += fill(out)
    b.clock(b.half)
    b.spi = CSN
    b.clock(b.half)
    return out


def listen(ticks, half, new, engine=0, n=120, seed=0):
    """Random bits on a wire, one every `ticks` clocks. Is every word there, in the right order?"""
    b, r = Board(CHIP, TOP, half=half), random.Random(f"{seed}/{engine}")
    bits, now = [r.getrandbits(1) for _ in range((n + 60) * 16 + 4000)], [0]

    def wire(_):
        now[0] += 1
        b.ui = bits[now[0] // ticks % len(bits)] << engine
    b.every_clock.append(wire)
    b.setup_engine(engine, assemble(LISTEN), div=ticks, shift=R.shift_cfg(rx_bits=16, rx_lsb=False, autopush=True, autopull=False), lanein0=R.lane_in(R.ui(engine)))
    b.write(R.glob(R.G_CTRL), [1 << engine])
    queue, status, got = R.eng(engine, R.E_RXFIFO), R.eng(engine, R.E_STATUS), []
    while len(got) < n:
        if new:
            got += words(talk(b, FETCH, queue, fetch=lambda a: 2 * greeting(a)["there"][engine])[4:])
        else:
            for _ in range(words(talk(b, READ, status, fetch=lambda a: 2)[4:])[0] >> 11 & 7):
                got += words(talk(b, READ, queue, fetch=lambda a: 2)[4:])
    return "".join(f"{w:016b}" for w in got) in "".join(map(str, bits))


def say(ticks, half, new, engine=0, n=120, seed=0):
    """The computer feeds an engine that sends a bit every `ticks` clocks. Does the wire show them all, without a gap?"""
    b, r = Board(CHIP, TOP, half=half), random.Random(f"{seed}/{engine}")
    send = [r.getrandbits(16) for _ in range(n)]
    b.setup_engine(engine, assemble(SAY), div=ticks, shift=R.shift_cfg(tx_bits=16, tx_lsb=False, autopush=False, autopull=True), lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.glob(R.G_PINSEL) + R.uo(0), [R.pinsel(engine, 0)])
    queue, status, seen, given = R.eng(engine, R.E_TXFIFO), R.eng(engine, R.E_STATUS), [], 4
    for w in send[:4]:
        b.write(queue, [w])
    b.every_clock.append(lambda s: seen.append(s.uo_out & 1))
    b.write(R.glob(R.G_CTRL), [1 << engine])
    pairs = lambda some: [x for w in some for x in (w >> 8, w & 255)]
    while given < n:
        if new:
            given += (len(talk(b, FILL, queue, fill=lambda a: pairs(send[given:given + 4 - greeting([*a, 0])["waiting"][engine]]))) - 3) // 2
        else:
            for w in send[given:given + 4 - (words(talk(b, READ, status, fetch=lambda a: 2)[4:])[0] >> 8 & 7)]:
                b.write(queue, [w])
                given += 1
    b.clock(16 * 5 * ticks)
    want = "".join(f"{w:016b}" for w in send)
    return any("".join(map(str, seen[p::ticks])).find(want) >= 0 for p in range(ticks))


def fastest(way, half, new, seeds=2):
    """Clocks per bit"""
    best = None
    for ticks in range(64, 1, -1):
        if not all(way(ticks, half, new, engine=k % 4, seed=k) for k in range(seeds)):
            break
        best = ticks
    return best


def line(job):
    way, half = job
    a, b = (60 / fastest(way, half, new) for new in (False, True))
    return f"{way.__name__:6} SCK {30 / half:4.1f} MHz: usual {a:.2f} Mbit/s, new {b:.2f} Mbit/s, {b / a:.1f} times"


if __name__ == "__main__":
    with Pool(4) as pool:
        for x in pool.imap(line, [(way, half) for way in (listen, say) for half in (4, 6)]):
            print(x, flush=True)
