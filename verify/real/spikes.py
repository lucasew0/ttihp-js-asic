"""python real/spikes.py     a serial line with spikes: 16 recordings of the sigrok project that were made for that, the byte is in the file's name

The receiver of test/ looks at every bit once, in its middle. VOTE looks three times, an eighth of a bit apart, and whoever takes the words
lets two of three decide. Four more instructions, and a tick four times as fast."""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from real.recording import Listener, R, Recording, collection  # noqa: E402
from real.wires import CLOCK, assemble, one, tick, uart_jobs  # noqa: E402

# A tick is an eighth of a bit. Four bits, three looks each, to a word.
VOTE = """
.wrap_target
start:  wait fall l0 resync [3]
        jmp pin l0 start                ; the middle of the start bit
        nop [4]
        ld x 7
bit:    in l0
        in l0                           ; the middle
        in l0
        nop [3]
        jmp x-- bit
.wrap
"""


def vote(rec, baud):
    bit = CLOCK / baud
    rec.end_at_rest(int(bit * 10))
    ears = Listener({0: (assemble(VOTE), dict(**tick(8 * baud), shift=R.shift_cfg(rx_bits=12, autopush=True, autopull=False), lanein0=R.lane_in(R.ui(0))))})
    words = ears.hear(rec, int(bit * 11), idle=int(bit * 14))
    looks = [lo | hi << 12 for lo, hi in zip(words[::2], words[1::2])]
    return [sum((bin(w >> 3 * i & 7).count("1") > 1) << i for i in range(8)) for w in looks]


def results():
    """[(name, right bytes, one look, sigrok, three looks)]"""
    out = []
    for job in uart_jobs():
        if "/errors/glitch" in job.path:
            _, plain, theirs, _ = one(job)
            if plain is not None:
                out.append((job.path, [int(x, 16) for x in re.findall("0x(..)", job.path)], plain, theirs, vote(Recording(job.path, job.lines), 115200)))
    return out


if __name__ == "__main__":
    collection()
    all_ = results()
    for path, want, *read in all_:
        if any(r != want for r in read):
            print(os.path.basename(path), *(bytes(r).hex(" ") for r in read))
    print(f"of {len(all_)}: one look", *(f"{name} {sum(r[i] == r[1] for r in all_)}" for name, i in (("", 2), ("sigrok", 3), ("three looks", 4))))
