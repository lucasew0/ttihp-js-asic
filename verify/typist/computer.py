"""A computer with a USB port and an unknown device: what does the chip between them type?

  python typist/computer.py calm SEED 0 8       the device talks with pauses, never more than the chip can keep: every message is a line of text, in order
  python typist/computer.py torrent SEED 0 8    it never stops: whole messages are left out, but every line is one that was said, in this order
  python typist/computer.py pulled SEED 0 8     now and then it is pulled out in the middle of a message and is back 2.5 ms later
  python typist/computer.py rubbish SEED 0 8    noise on its wires, then silence: from then on every message is right
  python typist/computer.py asleep SEED 0 8     the computer sleeps for some milliseconds and wakes the bus as the standard says, and the device talks all the time
  python typist/computer.py calm SEED 0 8 "letting go"    a program from which an idea is missing (typist.WITHOUT)

The computer is that of partner/usb.py (it checks every packet, bit times, checksums, how soon an answer comes) with the rhythm of a real one: a keep-alive
every millisecond, a question for keys every 8 ms, now and then an acknowledgement that gets lost on the way."""

import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../shout")]

import typist  # noqa: E402
from typist import KEYS, partner, usb  # noqa: E402
from lib.board import run  # noqa: E402
from partner_board import Bench  # noqa: E402
from party import talker  # noqa: E402

MS = 1e6
PAUSE = 20_000                                                  # ns that a device has to be quiet after a message (moment.py looks for the least)


class Trouble(Exception):
    pass


def need(ok, what):
    if not ok:
        raise Trouble(what)


class Computer(partner.Host):
    def __init__(self, lesson, program=typist.PROGRAM, half=5, **wave):
        self.b, self.wave, self.seed, self.address, self.turnaround = Bench(half), wave, 0, 0, []
        self.mine, self.line, self.clash = None, [(0.0, usb.J)], 0
        self.b.ui, self.b.look = 1, self._line
        rest = lesson.p.rest
        self.b.device = rest[0] << 2 | rest[1] << 3 | rest[2] << 4
        run(typist.setup(self.b.host, lesson, program))
        self.gaps = random.Random(0)                            # two bit times are the least between two packets
        self.text, self.key, self.toggle, self.times = "", 0, 0, []
        self.wait(20)

    def _line(self, s):
        chip = (s.uo_out >> 1 & 1, s.uo_out & 1) if s.uo_out >> 2 & 1 else None
        self.clash += chip is not None and self.mine is not None
        level = self.mine or chip or usb.J
        if level != self.line[-1][1]:
            self.line.append((self.b.ns, level))
        self.b.ui = level[0] << 1 | level[1]

    def send(self, packet, gap=None):
        return super().send(packet, self.gaps.choice((2, 2.5, 3, 5)) if gap is None else gap)

    def _play(self, wave):
        for t, v in wave:
            self.b.clock(max(0, math.ceil((t - self.b.ns) * 0.06 - 1e-6)))
            self.mine = v
            self._line(self.b.sim)
        self.b.clock(40)
        self.mine = None
        self._line(self.b.sim)

    def idle_pulse(self, rest=8):
        """The keep-alive, and at least so many bit times until the next packet"""
        t = self.b.ns + 3 * partner.BIT
        self._play([(t, usb.SE0), (t + 2 * partner.BIT, usb.J)])
        self.wait(rest)

    def sleep(self, r):
        """Nothing for a while, then 20 ms of K, an end of packet, and 10 ms with keep-alives only"""
        self.b.clock(int(r.uniform(4, 10) * 60_000))
        t = self.b.ns + 1000
        self._play([(t, usb.K), (t + 20 * MS, usb.SE0), (t + 20 * MS + 2 * partner.BIT, usb.J)])
        for _ in range(10):
            self.b.clock(59_000)
            self.idle_pulse()

    def plug_in(self):
        """What Linux does until the keyboard works"""
        r, f = partner.request, partner.descriptor
        self.reset()
        need(self.read(f(1, 64), stop=1) == typist.DEVICE_DESC[:8], "first words of the device")
        self.reset()
        need(self.write(partner.set_address(5)), "no address")
        self.address = 5
        need(self.read(f(1, 18)) == typist.DEVICE_DESC, "device descriptor")
        need(self.read(f(2, 9)) == typist.CONFIG_DESC[:9], "nine bytes of the configuration")
        need(self.read(f(2, len(typist.CONFIG_DESC))) == typist.CONFIG_DESC, "configuration")
        need(self.write(r(0, 9, 1)), "not configured")
        need(self.write(r(0x21, 10)), "SET_IDLE")
        need(self.read(r(0x81, 6, 0x2200, 0, len(typist.REPORT_DESC))) == typist.REPORT_DESC, "report descriptor")

    def ask(self, ack=True):
        """Is there a key?"""
        a = self.in_(endpoint=1, ack=ack)
        need(a, "no answer to the question for keys")
        if a.name == "NAK":
            return False
        need(a.name in usb.DATAS and len(a.payload) == 1, f"{a.name} {a.payload.hex()}")
        if a.name != f"DATA{self.toggle}":                      # the one before once more: our acknowledgement was lost
            return True
        self.toggle ^= 1
        key = a.payload[0]
        if key and key != self.key:
            need(key in KEYS, f"key {key:#x}")
            self.text += KEYS[key]
            self.times.append(self.b.ns)
        self.key = key
        return True

    def use(self, r, end, every=8, lose=0.1):
        """The life of a port until `end` (ns)"""
        n = 0
        while self.b.ns < end:
            t = self.b.ns
            self.idle_pulse(self.gaps.choice((0, 0, 3, 8)))
            n += 1
            if n % every == 0:
                ack = r.random() >= lose
                self.ask(ack)
                if not ack:
                    self.wait(20)
                    self.ask()
                del self.line[:-4]
            self.b.clock(max(0, int((t + MS - self.b.ns) * 0.06)))


def end(p, m, wave):
    """When a message is over. Bits at its end that look like the wire at rest make it longer than its last edge"""
    bits = {"nrz": m, "async": m[-p.width:]}.get(p.family, [])
    last = next((k for k, b in enumerate(reversed(bits)) if b != p.idle), len(bits)) + (p.family == "async")
    return wave[-1][0] + last * p.period


def noise(p, r, start):
    t, plan = start, []
    while t < start + 3 * MS:
        t += r.choice((r.uniform(20, 200), r.uniform(100, 5000), r.uniform(1e3, 1e5)))
        plan.append((t, tuple(r.getrandbits(1) for _ in range(3))))
    return plan + [(t + 50, p.rest)]


def story(kind, p, r, start, n):
    """What the device does: [(ns, levels)], [(end, bits, was it whole?)]"""
    t, plan, said = start, [], []
    for _ in range(n):
        m = p.message(r)
        w = [(t + max(0, x), v) for x, v in p.wave(m, r)]
        if kind == "pulled" and r.random() < 0.3:
            w = w[:r.randrange(1, len(w))]
            plan += w + [(w[-1][0] + 1, p.rest)]
            said.append((w[-1][0], m, False))
            t = w[-1][0] + 2.5 * MS
            continue
        plan += w
        said.append((w[-1][0], m, True))
        t = end(p, m, w) + max(3 * p.period, PAUSE) + (r.uniform(0, 6e4) if kind == "torrent" else r.choice((r.uniform(0, 1e5), r.uniform(1e5, 1e6), r.uniform(1e6, 5e6))))
    return plan, said


def lines(lesson, text):
    """Lines of text -> messages"""
    out = []
    for line in text.split("\n")[:-1]:
        need(len(line) == 4 * lesson.p.count, f"line {line!r}")
        out.append(lesson.got([int(line[k:k + 4], 16) for k in range(0, len(line), 4)]))
    return out


def judge(kind, got, said, slots):
    whole = [m for _, m, sure in said if sure]
    if kind in ("calm", "rubbish", "asleep"):
        need(got == whole, f"{len(got)} lines for {len(whole)} messages" if len(got) != len(whole) else "wrong text")
    elif kind == "torrent":
        need(len(got) >= min(slots - 1, len(whole)), f"only {len(got)} lines, {slots} places")
        rest = iter(whole)
        need(all(g in rest for g in got), "a line that nobody said, or in a wrong order")
    else:
        # A message cut off just before its end may have been understood, and a listener that counts time may take the rest after an accident for bits
        k = 0
        for g in got:
            j = next((j for j in range(k, len(said)) if said[j][1] == g), None)
            if j is None:
                need(any(not s for _, _, s in said[max(0, k - 1):k + 2]), "a line that nobody said, and no accident near")
                continue
            need(not any(s for _, _, s in said[k:j]), "a whole message is missing")
            k = j + 1
        need(not any(s for _, _, s in said[k:]), "a whole message is missing at the end")


def follow(c, r, plan, every, first=None):
    """The device does what is planned, and then nothing until the chip has typed all that it has to say"""
    c.b.plan, c.b.at = [(t, v[0] << 2 | v[1] << 3 | v[2] << 4) for t, v in plan], 0
    if first:
        first(r)
    c.use(r, plan[-1][0] + 3 * MS, every)
    idle = 0
    while idle < 4:
        before = len(c.times)
        c.use(r, c.b.ns + 3 * every * MS, every)
        idle = idle + 1 if len(c.times) == before else 0
    need(c.key == 0, "a key is still down")
    need(not c.clash, "two transmitters on the bus")


def trial(kind, seed, i, n=None, every=1, without=None, **k):
    """(protocol, None or what is wrong, lines typed). `without`: see typist.WITHOUT"""
    p, lesson = talker(seed, i)
    r = random.Random(f"typist/{kind}/{seed}/{i}")
    slots = typist.image(p.count, lesson.listen)[1]
    n = n or (4 * slots if kind == "torrent" else min(slots - 1, 12))
    c = Computer(lesson, typist.program_without(without) if without else typist.PROGRAM, **k)
    try:
        c.plug_in()
        c.b.clock(r.randrange(60000))
        if kind == "rubbish":
            follow(c, r, noise(p, r, c.b.ns + 2000), every)
            lines(lesson, c.text)                               # whatever it made of that, it is whole lines
            c.text = ""
        plan, said = story(kind, p, r, c.b.ns + 2000 + r.random() * 1000, n)
        follow(c, r, plan, every, c.sleep if kind == "asleep" else None)
        got = lines(lesson, c.text)
        judge(kind, got, said, slots)
        return p, None, len(got)
    except (Trouble, AssertionError) as e:
        return p, str(e) or "?", c.text.count("\n")


if __name__ == "__main__":
    kind, seed, a, b = *sys.argv[1:3], int(sys.argv[3]), int(sys.argv[4])
    good = total = 0
    for i in range(a, b):
        p, wrong, n = trial(kind, seed, i, every=int(os.environ.get("EVERY", "1")), without=(sys.argv + [None])[5])
        good += not wrong
        total += n
        print(kind, p.name, p.family, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", wrong or f"right, {n} lines", flush=True)
    print(kind, good, "right of", b - a, "with", total, "lines")
