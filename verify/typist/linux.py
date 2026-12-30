"""python typist/linux.py SEED 0 2 [messages]: an unknown device talks, the chip types, and an unchanged Linux kernel puts the text on its screen.

As in linux/run.py: an Ubuntu kernel in QEMU, whose USB transfers a host controller of ours carries out on the simulated chip's wires. What is compared is not
key events but what a program gets that reads lines from the kernel's own text console, as `cat > file` would."""

import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../linux")]

import computer  # noqa: E402
import run as bench  # noqa: E402
from computer import MS, Computer, story, talker  # noqa: E402


class Port(bench.Bridge):
    """Where linux/run.py has the mouse. `reports`: (protocol, lesson, how many messages)"""

    def __init__(self, link, reports, talk=print, **clock):
        self.u, self.link, self.talk = computer.partner, link, talk
        self.p, lesson, self.n = reports
        self.h, self.r = Computer(lesson, **clock), random.Random(self.p.name)
        self.reports, self.waiting, self.log, self.fresh, self.opened = [], [], [], True, None
        self.said, self.polls = [], 0
        ask = self.h.in_

        def in_(ack=True, endpoint=0):
            if endpoint:
                self.life()
            return ask(ack, endpoint)
        self.h.in_ = in_

    def life(self):
        """A millisecond with a keep-alive; and after a while the device begins to talk"""
        h = self.h
        self.polls += 1
        if self.polls == 10:
            plan, self.said = story("calm", self.p, self.r, h.b.ns + 1000, self.n)
            h.b.plan = [(t, v[0] << 2 | v[1] << 3 | v[2] << 4) for t, v in plan]
        h.idle_pulse()
        h.wait(MS / computer.partner.BIT - 50)
        del h.line[:-4]


def trial(seed, i, n=8, **clock):
    """(protocol, lines that the program got, lines that the device said, the kernel's messages)"""
    p, lesson = talker(seed, i)
    ports = []

    def port(*a, **k):
        ports.append(Port(*a, **k))
        return ports[0]
    text, _ = bench.linux((p, lesson, n), seconds=12, bridge=port, flags=("-DTEXT",), **clock)
    got = [lesson.got([int(x[k:k + 4], 16) for k in range(0, len(x), 4)]) for x in re.findall(r"BENCH typed ([0-9a-f]+)\r?\n", text)]
    return p, got, [m for _, m, _ in ports[0].said], text


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        p, got, said, text = trial(seed, i, int((sys.argv + ["8"])[4]))
        print(p.name, p.family, f"{p.count} x {p.width} bits:", f"right, {len(got)} lines" if got == said and said else f"WRONG, {len(got)} of {len(said)} lines", flush=True)
        if "-v" in sys.argv or got != said:
            print("\n".join(x for x in text.splitlines() if re.search(r"BENCH|usb 1|hid|input:", x)))
