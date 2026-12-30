"""python adapter/kernel.py SEED 0 4 [-v]: an unchanged Linux kernel as the computer.

As in linux/run.py: an Ubuntu kernel in QEMU, whose USB transfers a host controller of ours carries out on the simulated chip's wires. A small program there
opens /dev/hidraw0, sends the driver, says three messages, or reads three. No driver of ours is in that Linux, and no web page can do more than this program."""

import os
import random
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../linux")]

import adapter  # noqa: E402
import run as bench  # noqa: E402
from desk import MS, Desk, Session, partner  # noqa: E402
from lesson import Lesson  # noqa: E402
from made_up import Protocol  # noqa: E402


class Port(bench.Bridge):
    """Where linux/run.py has the mouse"""

    def __init__(self, link, job, talk=print, **clock):
        self.u, self.link, self.talk = partner, link, talk
        self.job, self.h = job, Desk(**clock)
        self.reports, self.waiting, self.log, self.fresh, self.opened = [], [], [], True, None
        self.written, self.cuts = 0, []
        ask = self.h.in_

        def in_(ack=True, endpoint=0):
            if endpoint:
                self.h.idle_pulse()
                self.h.wait(1000)
                del self.h.line[:-4]
            return ask(ack, endpoint)
        self.h.in_ = in_

    def control(self, setup, data):
        if not data:
            return super().control(setup, data)
        now = setup == partner.request(0x21, 9, 0x0300, 0, 8)
        assert now or setup == partner.request(0x21, 9, 0x0200, 0, 8), setup.hex()
        self.h.write_report(data, now)
        self.log.append((setup.hex(), 0, data.hex()))
        self.written += 1
        s, load, each = self.job["session"], self.job["load"], self.job["each"]
        s.d = self.h
        if self.written == 1:
            self.h.b.device = self.job["rest"]
        n = self.written - load                                 # writes after the driver, `each` for every message
        if each and n > 0 and (n - 1) % each == 0:
            self.cuts.append(self.h.taken)
        t = self.h.b.ns
        if s.p.dir == "rx" and self.written == load:
            for m in self.job["said"]:
                t = s.device(m, self.job["r"], t + 4 * MS)
        if s.p.dir == "both" and n % each == 0 and 0 < n <= each * len(self.job["said"]):
            s.device(self.job["said"][n // each - 1], self.job["r"], t + 1 * MS)
        return 0, b""


def trial(seed, i, n=3, **clock):
    """(protocol, None or what is wrong, console)"""
    p, r = Protocol(seed, i), random.Random(f"kernel/{seed}/{i}")
    s = Session.__new__(Session)                                # (what a session knows, without a desk of its own)
    s.p, s.lesson = p, Lesson(p)
    s.talk = adapter.Talk(s.lesson)
    load = adapter.reports(s.talk.load(p.count if p.dir != "tx" else 0, s.talk.ahead(0)))
    s.mail = adapter.Mail(s.talk)
    said, answers = [p.message(r) for _ in range(n)], [p.message(r) for _ in range(n)]
    script, each = [("f", x) for x in load], 0
    peek, spot = s.talk.names["PEEK"], s.talk.names["busy"]
    for k in range(n):
        if p.dir != "rx":
            words = s.lesson.send((said if p.dir == "tx" else answers)[k])
            out = adapter.reports(s.talk.say(words))
            each = len(out)
            script += [("w", x) for x in out]
            if not s.talk.ends:
                script.append(("s", (300).to_bytes(8, "little")))
        if p.dir != "tx":
            script.append(("r", bytes([p.count // s.talk.part] + [0] * 7)))
    if p.dir == "tx":
        script.append(("s", (500).to_bytes(8, "little")))
    script += [("f", x) for x in adapter.reports([(peek, 2 * spot)])] + [("p", bytes(8))]
    job = dict(session=s, load=len(load), each=each, said=said, r=r, rest=sum(v << i for i, v in enumerate(p.rest)))
    ports = []

    def port(*a, **k):
        ports.append(Port(*a, **k))
        return ports[0]
    with tempfile.NamedTemporaryFile("w", suffix=".h") as f:
        f.write("".join(f"{{'{w}', {{{', '.join(map(str, x))}}}}},\n" for w, x in script))
        f.flush()
        text, _ = bench.linux(job, seconds=15, bridge=port, flags=(f'-DSCRIPT="{f.name}"',), **clock)
    got = s.heard(bytes.fromhex(x) for x in re.findall(r"BENCH report 8 ([0-9a-f]{16})", text))
    wrong = None
    if p.dir != "tx" and got != said:
        wrong = f"{len(got)} messages of {n}, or wrong ones"
    if p.dir != "rx" and not wrong:
        cuts = ports[0].cuts[:n] + [ports[0].h.b.ns]
        for m, a, b in zip(said if p.dir == "tx" else answers, cuts, cuts[1:]):
            before, waves = s.sent(a)
            waves = [[e for e in w if e[0] <= b] for w in waves]
            if p.lanes > 1:
                waves[0].insert(0, (0.0, before[0]))
                waves[2].insert(0, (0.0, before[2]))
            wrong = wrong or p.judge(m, *waves)
    there = re.search(r"BENCH peek 9 ([0-9a-f]{16})", text)
    code = adapter.image()[0][spot] & 0xFF00 | (adapter.RUN if s.talk.ends else 0)
    if not there or int.from_bytes(bytes.fromhex(there[1])[:2], "little") != code:
        wrong = wrong or "peek"
    return p, wrong, text


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    for i in range(a, b):
        p, wrong, text = trial(seed, i)
        print(p.name, p.family, p.dir, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or "right", flush=True)
        if "-v" in sys.argv or wrong:
            print("\n".join(x for x in text.splitlines() if re.search(r"BENCH|usb 1|hid", x)))
