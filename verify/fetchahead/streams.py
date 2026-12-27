"""python verify/fetchahead/streams.py [--seeds N] [--first S]: made-up streams that the byte-engine has to compute on the fly.

A stream is drawn at random: one or two lines, 8 to 16 bits to a word, bits first or last, and a chain of steps that makes
every word from the one before (count, key, table, turn the bytes round, running checksum). Sometimes an engine also reads
the first line back, and the byte-engine sums up what it hears. No gap is allowed anywhere: every bit of every line is
checked in its place, against a stream computed in Python. The bit time shrinks until the chip can't keep up.
The firmware is the same for every chip (VERIFY_SRC); it asks for speed with a bit that an older chip ignores."""

import argparse
import json
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../heldout"))
from bench import UIO, Bench, R, basm  # noqa: E402

WORDS, FAST, TIMES = 100, 1 << 11, (24, 16, 12, 10, 8, 7, 6, 5, 4, 3, 2)
TABLE = 12                                      # its 16 words, and two notes of the program behind them


def draw(rng):
    steps = rng.sample(["key", "count", "table", "swap", "sum", "turn"], rng.randint(0, 4))
    return dict(lines=rng.randint(1, 2), word=rng.randint(8, 16), lsb=rng.random() < 0.5, steps=steps, hears=rng.random() < 0.5,
                seed=rng.getrandbits(16), add=rng.getrandbits(16) | 1, key=rng.getrandbits(16), table=[rng.getrandbits(16) for _ in range(16)])


def words(f):
    """The stream as arithmetic, one word after the other, shared out over the lines in turn."""
    s, n, total, out = f["seed"], 0, 0, []
    for _ in range(3 * WORDS * f["lines"]):                     # it runs on until the bench stops it
        s = v = (s + f["add"]) & 0xFFFF
        for step in f["steps"]:
            if step == "key":
                v ^= f["key"]
            elif step == "count":
                n += 1
                v = (v + n) & 0xFFFF
            elif step == "table":
                v ^= f["table"][v & 15]
            elif step == "swap":
                v = (v >> 8 | v << 8) & 0xFFFF
            elif step == "sum":
                total = (total + v) & 0xFFFF
                v = total
            else:
                v = (v << 3 | v >> 13) & 0xFFFF
        out.append(v)
    return out


def firmware(f):
    """r1 stream, r2 step, r3 key, r4 count, r5 sum, r6 and r7 free. The rest lives in memory."""
    code = {"key": "xor r6, r3", "count": "addi r4, r4, 1\n add r6, r4", "sum": "add r5, r6\n mov r6, r5",
            "table": f"mov r7, r6\n andi r7, 15\n ld r7, [r7+{TABLE}]\n xor r6, r7",
            "swap": "mov r7, r6\n shri r7, 8\n shli r6, 8\n or r6, r7", "turn": "mov r7, r6\n shri r7, 13\n shli r6, 3\n or r6, r7"}
    text = f" li r7, {FAST}\n out r7, 0x80\n li r1, {f['seed']}\n li r2, {f['add']}\n li r3, {f['key']}\n ldi r4, 0\n ldi r5, 0\n b top\n"
    text += "".join(" .word 0\n" for _ in range(30 - 12)) + "top:\n"              # words 12 to 27 the table, 28 and 29 the program's own notes
    for e in range(f["lines"]):
        text += " add r1, r2\n mov r6, r1\n " + "\n ".join(code[s] for s in f["steps"])
        text += f"\nw{e}: in r7, {32 * e + 11}\n andi r7, 0x40\n bne w{e}\n out r6, {32 * e + 12}\n"
    if f["hears"]:                                              # engine 2: add up what came in, count the words
        text += (" in r7, 75\n andi r7, 0x20\n beq done\n in r7, 77\n ld r6, [r0+28]\n add r6, r7\n st r6, [r0+28]\n"
                 " ld r6, [r0+29]\n addi r6, r6, 1\n st r6, [r0+29]\ndone:\n")
    code, _ = basm(text + " b top\n")
    assert len(code) < 256 and code[28] == 0
    return code


def play(f, ticks):
    b = Bench(1)
    for e in range(f["lines"]):
        b.engine(e, " wait txavail\n set l0=0\n.wrap_target\n out l0 tsr\n.wrap", ticks * 1000 / 60, out={0: UIO + e},
                 bits=f["word"] & 15, lsb=f["lsb"])
    if f["hears"]:
        b.engine(2, " wait fall l0 resync\n.wrap_target\n in l0\n.wrap", ticks * 1000 / 60, read={0: UIO},
                 rx_bits=f["word"] & 15, lsb=f["lsb"], autopush=True)
    b.write(R.SRAM_BASE, firmware(f))
    b.write(R.SRAM_BASE + TABLE, f["table"])
    b.record()
    b.write(R.glob(R.G_CTRL), 0x507)
    b.clock(WORDS * f["word"] * ticks + 1000)
    want, n = words(f), f["word"]
    for e in range(f["lines"]):
        level, moves = 1, []
        for t, v in b.pins:
            if v >> e & 1 != level:
                level ^= 1
                moves.append(t)
        if not moves:
            return False
        bits, at, k = [], 0, 0                                  # the level in the middle of every bit after the start bit
        for i in range((WORDS - 1) * n):
            mid = moves[0] + ticks * (i + 1) + ticks / 2
            while k < len(moves) and moves[k] <= mid:
                k += 1
            bits.append(1 ^ (k & 1))
        for j, w in enumerate(want[e::f["lines"]][:WORDS - 1]):
            w = [w >> i & 1 for i in (range(n) if f["lsb"] else reversed(range(n)))]
            if bits[j * n:(j + 1) * n] != w:
                return False
        if any((t - moves[0]) % ticks for t in moves if t < moves[0] + ticks * WORDS * n):
            return False
    if f["hears"]:                                              # what was summed so far is the sum of the first words of line 0
        while b.read(R.glob(R.G_CTRL)) & 0x100:
            b.write(R.glob(R.G_CTRL), 0x2F0)
        total, count = b.read(R.SRAM_BASE + 28), b.read(R.SRAM_BASE + 29)
        if b.read(R.eng(2, R.E_STATUS)) & 4 or count < WORDS - 12:
            return False
        first = want[::f["lines"]]
        return any(total == sum(w & (1 << n) - 1 for w in first[:c]) & 0xFFFF for c in (count, count + 1))
    return True


def one(seed):
    f = draw(random.Random(f"streams {seed}"))
    return seed, {k: f[k] for k in ("lines", "word", "steps", "hears")}, [t for t in TIMES if play(f, t)]


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--seeds", type=int, default=100)
    a.add_argument("--first", type=int, default=1)
    a = a.parse_args()
    with multiprocessing.Pool(4) as p:
        for row in p.imap(one, range(a.first, a.first + a.seeds)):
            print(json.dumps(row), flush=True)
