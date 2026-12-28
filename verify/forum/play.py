"""python verify/forum/play.py [name ...] [--seeds N] [--spoil]: recordings that strangers posted, played to the chip and by it."""

import argparse
import multiprocessing
import sys
import time

from oneline import ANSWERS, CHIP, OUT, UIO, R, Wire
from heldout.bench import UO
import odd_programs as F
import recordings as D

CLOCK = 60e6


def damage(rng, message, first=0, good=lambda m: False):
    """One or two bits of the recording are wrong. Where the checksum is a mere sum, not two that make up for each other."""
    while True:
        m = bytearray(message)
        for i in rng.sample(range(8 * first, 8 * len(m)), rng.choice((1, 2))):
            m[i // 8] ^= 1 << i % 8
        if not good(m):
            return bytes(m)


def wait_for(b, what, limit_ms):
    end = b.n + limit_ms * 60e3
    while not (got := what()):
        if b.n > end:
            return got
        b.wait(50)
    return got


def expect(b, what, got, want, spoil=False):
    if spoil:                                                       # the control has nothing to say about this one
        return
    b.results.append(([f"{what}: {got}"], [f"{what}: {want}"]))


def settle(b, ms):
    """Until the wire has been still for so long."""
    while b.n - b.pins[-1][0] < ms * 60e3:
        b.clock(round(b.pins[-1][0] + ms * 60e3) - b.n + 1)


def in_time(b, bit, since, what):
    """What the chip said, and that its first bit came at most so late (kept for the report)."""
    if got := b.serial_bytes(bit):
        b.delays.append((got[0][0] - since) / 60)
    return bytes(x for _, x in got)


# ---------------------------------------------------------------- the washing machine: the chip is the board that is asked
def washer(b, spoil):
    bit = CLOCK / 9600
    b.serial(bit)
    for me in (0x10, 0x20):
        b.load(F.WASHER, bit, me=me, crc=(15, 0x1021))
        b.go(0, 1, pump=True)
        b.wait(6000)
        for message, answer in D.WASHER:
            mine, sent = message[1] & 0xF0 == me, damage(b.rng, message, 2) if spoil else message
            b.record()
            end = b.say(sent, bit)
            b.clock(end - b.n)
            if not mine:
                b.say([answer], bit, at=b.n + round(bit))           # somebody else answers, or the sender itself
            settle(b, 4)
            expect(b, message.hex(), in_time(b, bit, end, "answer").hex(), f"{answer:02x}" if mine else "", spoil and not mine)
            expect(b, "whole", b.mail(), [10])
        b.write(R.glob(R.G_CTRL), 0x600)


def washer_sends(b, spoil):
    """The chip sends every recorded message; the device answers, sometimes only the second or third time, or not at all."""
    bit = CLOCK / 9600
    b.serial(bit)
    b.load(F.WASHER, bit, me=0x10, crc=(15, 0x1021))
    b.go(0, 1, pump=True)
    b.wait(6000)
    for message, answer in D.WASHER:
        everybody, deaf = not message[1] & 0xF0, b.rng.choice((0, 0, 1, 3, 4))
        b.write(R.SRAM_BASE + OUT, list(message[:-2]))
        b.record()
        b.write(R.glob(R.MBOX), 1)
        for k in range(1 if everybody else 5):
            whole = len(message) + everybody
            got = wait_for(b, lambda: len(b.serial_bytes(bit)) >= whole and b.serial_bytes(bit), 40)
            if not got:
                break
            b.clock(max(0, round(got[-1][0] + 9.6 * bit) - b.n))
            want = message + bytes([0x1A] * everybody)              # this chip is number 1
            expect(b, f"sent {k}", bytes(x for _, x in got).hex(), (damage(b.rng, want) if spoil else want).hex())
            b.record()
            if not everybody and k >= deaf:
                b.say([answer], bit, at=b.n + round(bit * b.rng.uniform(0.6, 8)))
                break
            if not everybody and deaf and b.rng.random() < 0.5:
                b.say([answer & 0xF0 | 7], bit, at=b.n + round(bit * 2))
        expect(b, "tries", k, 0 if everybody else min(deaf, 4), spoil)
        settle(b, 4)
        expect(b, "told", b.mail(), [0x100 if everybody or deaf < 4 else 0x1FF], spoil)


# ---------------------------------------------------------------- the e-bike: the chip is the display (number C) or the motor (number 0)
def words(answers):
    out = []
    for command, data in answers:
        out += [command << 8 | len(data), *data]
    return out + [0]


def bike_message(body, tens=2):
    check = D.crc([0x10] + body, 8, 0xA1, 0x07, True)
    return bytes([0x10] + [x for v in body for x in [v] * (1 + (v == 16))] + [check] * (tens if check == 16 else 1))


def bike(b, spoil):
    bit = CLOCK / 9600
    b.serial(bit)
    after = D.crc(b"\x10", 8, 0xA1, 0x07, True)
    for me in (0xC0, 0x00):
        b.load(F.BIKE, bit, me=me, after10=after, crc=(7 | 1 << 5 | 1 << 10, 0xA1))
        b.go(0, 1, pump=True)
        talk = dict(D.BIKE_TALK)
        for m in D.BIKE:
            mine = m in talk and m[1] & 0xF0 == me
            if mine and talk[m][1] & 15 == 2:                       # what the host has laid ready is what the recording says
                b.write(R.SRAM_BASE + ANSWERS, words([(m[3], talk[m][4:-1])]))
            elif m[1] & 15 == 1:
                b.write(R.SRAM_BASE + ANSWERS, [0])
            b.record()
            sent = damage(b.rng, m, 1) if spoil else m
            end = b.say(sent, bit, pause=0.5)
            b.clock(end - b.n)
            settle(b, 3)
            got = in_time(b, bit, end, "answer")
            if mine:
                expect(b, m.hex(), got.hex(), talk[m].hex())
            elif m[1] & 0xF0 != me:
                expect(b, m.hex(), got.hex(), "", spoil)
            expect(b, "whole", b.mail(), [10])
        for _ in range(8):                                          # made up: 10s among the data, and a checksum of 10 sent twice
            body = [me | 1, 0x20 | b.rng.randrange(1, 5), b.rng.randrange(0x40, 256)]
            body += [b.rng.choice((0x10, b.rng.randrange(256))) for _ in range(body[1] & 15)]
            data = [b.rng.choice((0x10, b.rng.randrange(256))) for _ in range(b.rng.randrange(8))]
            b.write(R.SRAM_BASE + ANSWERS, words([(body[2], data)]))
            b.record()
            ask = bike_message(body)
            end = b.say(damage(b.rng, ask, 2) if spoil else ask, bit, pause=0.5)
            b.clock(end - b.n)
            settle(b, 3)
            answer = bike_message([0x22, me | len(data), body[2], *data], 1)
            expect(b, "made up " + ask.hex(), in_time(b, bit, end, "answer").hex(), answer.hex())
            expect(b, "whole", b.mail(), [10])
        b.write(R.glob(R.G_CTRL), 0x600)


# ---------------------------------------------------------------- three air conditioners. LG's 104 bits a second are played 20 times too fast
def air(name, baud, crc=(0, 0), first=0, send=slice(None)):
    def run(b, spoil):
        bit = CLOCK / baud
        b.serial(bit, t=9 if bit / 4 > 65535 else 4)
        b.load(F.LISTEN, bit, crc=crc, **F.LISTENERS[name])
        b.go(0, 1, pump=True)
        b.clock(round(25 * bit))
        for m in D.MESSAGES[name]:
            b.say(damage(b.rng, m, first, D.GOOD[name]) if spoil else m, bit)
            b.clock(round((len(m) * 10 + 25) * bit))
            expect(b, m.hex(), b.mail(), [10])
        for m in D.MESSAGES[name]:
            words = m[send]
            b.write(R.SRAM_BASE + OUT, list(words))
            b.record()
            b.write(R.glob(R.MBOX), len(words))
            b.clock(round((len(m) * 11 + 5) * bit))
            expect(b, "sent", bytes(x for _, x in b.serial_bytes(bit)).hex(), (damage(b.rng, m) if spoil else m).hex())
            read = b.sigrok(f"uart:baudrate={round(baud)}", dict(rx=CHIP), "uart=rx-data", round(1e9 / baud / 40)) if not spoil else []
            expect(b, "sigrok", "".join(read).lower(), m.hex(), spoil)
    return run


# ---------------------------------------------------------------- the printer: 8 bits and even parity, 230,400 a second
def printer(b, spoil):
    bit = CLOCK / 230400
    b.serial(bit, parity=True)
    b.go(0, 1)
    back = int(D.PRINTER[0][::-1], 2)
    data = [back] + [b.rng.randrange(256) for _ in range(20)]
    b.record()
    for x in data:
        word = x | (bin(x).count("1") & 1) << 8
        end = b.say([damage(b.rng, [x])[0] if spoil else x], bit, parity=True)
        b.clock(end + 200 - b.n)
        expect(b, f"{x:02x}", b.received(1), [word | 1 << 9])
    b.record()
    b.send((0, [x | (bin(x).count("1") & 1) << 8 for x in data]))
    b.wait(400)
    expect(b, "sent", [x for _, x in b.serial_bytes(bit, parity=True)], [damage(b.rng, [x])[0] for x in data] if spoil else data)


# ---------------------------------------------------------------- the length of a pulse is the bit
def spans(b, pin=CHIP):
    p = [(t, v >> pin & 1) for t, v in b.pins]
    p = [x for k, x in enumerate(p) if not k or x[1] != p[k - 1][1]]
    return [(v, (t2 - t) / 60) for (t, v), (t2, _) in zip(p, p[1:])]


def low_pulses(name, start, short, long, gap, lengths, posted, w):
    """`short`, ...: from and to in us, as posted. `lengths`: bits of made-up messages beside the recorded ones."""
    def run(b, spoil):
        b.engine(1, F.PULSES_IN, 25000, read={0: UIO}, rx_bits=8, autopush=True)
        b.go(1)
        rng = b.rng
        messages = posted + ["".join(rng.choice("01") for _ in range(n)) for n in lengths for _ in range(4)]
        left = 0
        for m in messages:
            sent = "".join(str(int(x) ^ 1) if k == 5 and spoil else x for k, x in enumerate(m))
            pulses = [(0, start)] + [(0, long if x == "1" else short) for x in sent]
            line = [x for level, span in pulses for x in ((0, rng.uniform(*span) * 60), (1, rng.uniform(*gap) * 60))]
            end = b.edges(line)
            b.clock(end + 6000 - b.n)
            got = b.received(1)[2 if left == 7 else 1:]             # first the start pulse, which also completes 7 bits left behind
            left = b.read(R.eng(1, R.E_YCNT)) & 31
            expect(b, m, "".join(f"{x ^ 255:08b}" for x in got) + "?" * left, m[:len(m) // 8 * 8] + "?" * (len(m) % 8), spoil and len(m) < 8)
        b.write(R.glob(R.G_CTRL), 0x20)
        for m in messages:
            if len(m) % 8:
                continue
            b.engine(0, F.PULSES_OUT.format(last=len(m) - 1, sync=round(sum(start) / 50) - 9), 25000, out={0: UIO, 1: UO}, read={1: UO}, od=(0,), bits=8)
            b.record()
            b.go(0)
            b.send((0, [int(m[k:k + 8], 2) for k in range(0, len(m), 8)]))
            b.wait(400 * len(m) + 1000)
            want = "S" + (m if not spoil else m[:-1] + str(int(m[-1]) ^ 1))
            got = spans(b)[1:]
            fits = {k: lambda t, a=a, z=z: 0.97 * a <= t <= 1.03 * z for k, (a, z) in dict(S=start, **{"0": short, "1": long}).items()}
            expect(b, "sent", "".join(next((k for k, f in fits.items() if f(t)), "?") for v, t in got if not v), want)
            expect(b, "gaps", all(0.97 * gap[0] <= t <= 1.03 * gap[1] for v, t in got if v), True, spoil)
    return run


def high_pulses(short, program, high, low, lengths):
    """13 bits. `high`, `low`: us for a 0 and for a 1. The posts have no whole message, so these are made up."""
    def run(b, spoil):
        b.engine(1, F.HIGHS_IN, short * 1000 / 18, read={0: UIO}, rx_bits=13, autopush=True)
        b.engine(0, program, short * 1000 / 4 if program is F.SAME_PERIOD else short * 1000 / 9, out={0: UIO, 1: UO}, read={1: UO}, bits=13, start={0: 0})
        b.go(1)
        b.wait(8 * short)
        messages = [b.rng.randrange(8192) for _ in range(6)]
        for m in messages:
            bits = [m >> 12 - k & 1 for k in range(13)]
            pause = b.rng.choice(lengths)                            # the posts disagree: the pause is constant, or the whole
            b.edges([x for v in bits for x in ((1, high[v] * 60), (0, (pause[v]) * 60))], unit=short * 60)
            b.wait(13 * 3.2 * short + 10 * short)
            expect(b, f"{m:013b}", [f"{x:013b}" for x in b.received(1)], [f"{m ^ spoil:013b}"])
        b.write(R.glob(R.G_CTRL), 0x20)
        for m in messages:
            b.record()
            b.go(0)
            b.send((0, [m]))
            b.wait(13 * 3.2 * short + 10 * short)
            got = spans(b)[1:]
            expect(b, "sent", "".join("01"[t > 1.5 * short] for v, t in got if v), f"{m ^ spoil:013b}")
            expect(b, "times", max(abs(t / high[t > 1.5 * short] - 1) for v, t in got if v) < 0.03
                   and max(abs(t / low[got[2 * k][1] > 1.5 * short] - 1) for k, (v, t) in enumerate(got[1::2])) < 0.03, True, spoil)
    return run


HAVE = dict(washer=washer, washer_sends=washer_sends, bike=bike, lg=air("lg", 104 * 20, send=slice(-1)),
            midea=air("midea", 4800, (15 | 1 << 5 | 1 << 10, 0xA001), 5, slice(-2)),
            xye=air("xye", 4800, first=2, send=slice(-2)), printer=printer,
            tool=low_pulses("tool", (390, 420), (94, 108), (198, 205), (98, 104), (15, 16, 24), D.TOOL, 8),
            steps=low_pulses("steps", (300, 300), (100, 100), (200, 200), (100, 100), (8,), D.STEPS, 8),
            fan=high_pulses(900, F.SAME_PAUSE, (900, 1800), (500, 500), [(500, 500)]),
            treadmill=high_pulses(1600, F.SAME_PERIOD, (1600, 3200), (3200, 1600), [(1600, 1600), (3200, 1600)]))


def one(job):
    name, seed, spoil = job
    t = time.time()
    b = Wire(f"{name} {seed}", rest=0 if name in ("fan", "treadmill") else 1)
    b.delays = []
    HAVE[name](b, spoil)
    bad = [f"got {got}\n    want {want}" for got, want in b.results if got != want]
    return name, seed, len(b.results), bad, b.delays, sum(b.programs.values()), len(getattr(b, "code", ())), time.time() - t


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("names", nargs="*", default=list(HAVE))
    a.add_argument("--seeds", type=int, default=1)
    a.add_argument("--first", type=int, default=1)
    a.add_argument("--spoil", action="store_true", help="control: every message has wrong bits, so nothing should fit")
    a.add_argument("--jobs", type=int, default=3)
    a.add_argument("-v", action="store_true")
    a = a.parse_args()
    fails = 0
    with multiprocessing.Pool(a.jobs) as p:
        for n, s, items, bad, delays, size, code, t in p.imap_unordered(one, [(n, s, a.spoil) for n in a.names or HAVE for s in range(a.first, a.first + a.seeds)]):
            fails += bool(bad)
            late = f", answers after {min(delays):.0f} to {max(delays):.0f} us" if delays else ""
            print(f"{n:13} seed {s}: {items - len(bad)} of {items} right{late}, {size} + {code} words, {t:.0f} s", *bad[:20 if a.v else 3], sep="\n  ", flush=True)
    sys.exit(f"{fails} failed" if fails else 0)
