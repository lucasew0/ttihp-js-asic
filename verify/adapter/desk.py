"""A computer with a USB port, the chip, and a device with a protocol that nobody has heard of.

  python adapter/desk.py SEED 0 16 [without]     one adapter, plugged in once; for each device the computer sends the driver over USB, and then messages go both ways

The computer is that of partner/usb.py (it checks every packet, bit times, checksums, how soon an answer comes). What it knows of the chip is adapter.Talk.
The devices are those of teach/made_up.py in all their eight kinds: they talk, or listen, or ask and want an answer."""

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../typist"), os.path.join(HERE, "../teach")]

import adapter  # noqa: E402  (first: it sets the paths)
from adapter import Mail, Talk, partner, reports, usb  # noqa: E402
import computer as keyboard  # noqa: E402
from computer import MS, Trouble, end, need  # noqa: E402
from lesson import Lesson  # noqa: E402
from lib.board import CLOCK_NS, run  # noqa: E402
from made_up import Protocol  # noqa: E402
from partner_board import Bench  # noqa: E402

BIT = partner.BIT


class Bench2(Bench):
    """The unknown device sits on uio0 to uio2. `out`: [(ns, what the chip drives there)]"""

    def __init__(self, half=5):
        self.out, self.foul = [], []
        super().__init__(half)

    def clock(self, n=1):
        s, stop = self.sim, self.n + n
        while self.n < stop:
            self.wires(s)
            before, pads, k = s.uo_out, (s.uio_out, s.uio_oe), 0
            due = -int(-self.plan[self.at][0] // CLOCK_NS) if self.at < len(self.plan) else stop
            s.ui_in = self.spi | self.ui
            k = s.quiet(min(stop, max(due, self.n + 1)) - self.n)
            self.n += k
            if (s.uio_out, s.uio_oe) != pads:
                self.pads(s)
            if self.look and s.uo_out != before:
                self.look(s)

    def wires(self, s):
        while self.at < len(self.plan) and -int(-self.plan[self.at][0] // CLOCK_NS) <= self.n:
            self.device = self.plan[self.at][1]
            self.at += 1
        s.uio_in = 0xF8 | self.device

    def pads(self, s):
        oe, v = s.uio_oe, s.uio_out
        self.out.append((self.ns, tuple(v >> i & 1 if oe >> i & 1 else None for i in range(3))))
        if oe & ~7:
            self.foul.append((self.ns, oe))


def levels(v):
    return v[0] | v[1] << 1 | v[2] << 2


class Desk(keyboard.Computer):
    def __init__(self, program=adapter.PROGRAM, seed=0, half=5, **wave):
        self.b, self.wave, self.seed, self.address, self.turnaround = Bench2(half), wave, 0, 0, []
        self.mine, self.line, self.clash = None, [(0.0, usb.J)], 0
        self.b.ui, self.b.look = 1, self._line
        self.b.out.append((0.0, (None,) * 3))
        run(adapter.setup(self.b.host, program))
        self.gaps, self.r = random.Random(seed), random.Random(f"desk/{seed}")
        self.toggle, self.frame, self.lose, self.naks, self.lag = 0, None, 0.0, 0, 0   # lag: ns between two reports of a driver
        self.wait(20)

    def plug_in(self):
        r, f, a = partner.request, partner.descriptor, adapter
        self.reset()
        need(self.read(f(1, 64), stop=1) == a.DEVICE_DESC[:8], "first words of the device")
        self.reset()
        need(self.write(partner.set_address(7)), "no address")
        self.address = 7
        need(self.read(f(1, 18)) == a.DEVICE_DESC, "device descriptor")
        need(self.read(f(2, 9)) == a.CONFIG_DESC[:9], "nine bytes of the configuration")
        need(self.read(f(2, 255)) == a.CONFIG_DESC, "configuration")
        need(self.write(r(0, 9, 1)), "not configured")
        self.write(r(0x21, 10))                                 # SET_IDLE: may be refused, and is
        need(self.read(r(0x81, 6, 0x2200, 0, len(a.REPORT_DESC))) == a.REPORT_DESC, "report descriptor")
        self.toggle = 0

    def answer(self, end, bits=20):
        self.asked = end
        return super().answer(end, bits)

    # -------------------------------------------------------------------------------------------- what the operating system does
    def tick(self):
        """The keep-alive, if a millisecond is over"""
        if self.frame is None or self.b.ns >= self.frame + MS:
            self.frame = self.b.ns if self.frame is None or self.b.ns > self.frame + 2 * MS else self.frame + MS
            self.idle_pulse(self.gaps.choice((0, 0, 3, 8)))
            del self.line[:-4]

    def write_report(self, data, now=False):
        """SET_REPORT, as hidraw and WebHID do it. `now`: a feature report, which the chip takes whatever the unknown device does. "Not yet" is asked again; now and then an acknowledgement gets lost on the way to us"""
        self.tick()
        need(self.out("SETUP", "DATA0", partner.request(0x21, 9, 0x0300 if now else 0x0200, 0, len(data))) == "ACK", "SETUP")
        self.taken = None                                       # when the chip took the words
        for _ in range(300):
            self.tick()
            a = self.out("OUT", "DATA1", data)
            need(a in ("ACK", "NAK"), f"answer to the data: {a}")
            if a == "NAK":
                self.naks += 1
                self.wait(self.gaps.choice((3, 40, 400)))
            else:
                self.taken = self.taken or self.asked + self.turnaround[-1] * BIT       # (where the ACK begins: until then the chip may still have waited)
                if self.r.random() >= self.lose:
                    break
        else:
            raise Trouble("never ready")
        self.tick()
        a = self.in_()
        need(a and a.name == "DATA1" and not a.payload, f"end of the transfer: {a}")

    def ask(self):
        """The regular question of the port. A report, or None"""
        ack = self.r.random() >= self.lose
        a = self.in_(endpoint=1, ack=ack)
        need(a, "no answer to the regular question")
        if not ack:
            self.wait(20)
            a = self.in_(endpoint=1)
            need(a, "no answer to the regular question")
        if a.name == "NAK":
            return None
        need(a.name == f"DATA{self.toggle}" and len(a.payload) == 8, f"{a.name} {a.payload.hex()}, not DATA{self.toggle}")
        self.toggle ^= 1
        return a.payload

    def until(self, ns, every=1):
        """The port goes on asking. -> reports"""
        out, n = [], 0
        while self.b.ns < ns:
            self.tick()
            n += 1
            if n % every == 0:
                a = self.ask()
                if a:
                    out.append(a)
            rest = int((min(self.frame + MS, ns) - self.b.ns) / CLOCK_NS)
            if rest > 0:
                self.b.clock(rest + 1)
        return out

    def peek(self, address):
        self.write_report(b"".join(x.to_bytes(2, "little") for x in (self.names["PEEK"], 2 * address) * 2), now=True)
        got = self.read(partner.request(0xA1, 1, 0x0300, 0, 8))
        need(got and len(got) == 8, "peek")
        return [got[i] | got[i + 1] << 8 for i in range(0, 8, 2)]


class Session:
    """A program on the computer talks with one device"""

    def __init__(self, desk, p):
        self.d, self.p, self.lesson = desk, p, Lesson(p)
        self.talk = Talk(self.lesson)
        if p.dir != "rx":
            self.talk.say(self.lesson.send(p.message(random.Random(0))))        # (too long for the queue?)
        desk.names, b = self.talk.names, desk.b
        b.plan, b.at, b.device = [], 0, levels(p.rest)          # the device is plugged in; the old driver still runs
        self.early = []                                         # reports that come while the driver is on its way
        first = self.talk.ahead(desk.peek(self.talk.names["TAG"])[0])
        for x in reports(self.talk.load(p.count if p.dir != "tx" else 0, first)):
            desk.write_report(x, now=True)
            self.early += desk.until(desk.b.ns + desk.lag + 1)  # (a port goes on asking meanwhile, at least once)
        self.mail = Mail(self.talk)
        need(not any(map(self.mail.take, self.early)) and self.mail.next == (first, 0), "a message that nobody has said")
        self.pause = max(3 * p.period, 20_000 if p.count < 4 else 30_000)       # ns that a device has to rest after a message. See trials.py, `moment`

    def device(self, bits, r, after):
        """The device says this from `after` on. -> when it is over"""
        w = [(after + max(0, x), v) for x, v in self.p.wave(bits, r)]
        self.d.b.plan = self.d.b.plan[self.d.b.at:] + [(t, levels(v)) for t, v in w]
        self.d.b.at = 0
        return end(self.p, bits, w)

    def heard(self, reports):
        return [self.lesson.got(m) for m in map(self.mail.take, reports) if m]

    def sent(self, since):
        """As teach/plug.py: edges of the three wires from this moment on, and the levels before it"""
        out = self.d.b.out
        before = [now for t, now in out if t <= since][-1]
        waves = []
        for i in range(3):
            last, wave = before[i], []
            for t, now in out:
                if t > since and now[i] != last:
                    last = now[i]
                    wave.append((t, last))
            waves.append(wave)
        return before, waves

    def say(self, words):
        for x in reports(self.talk.say(words)):
            self.d.write_report(x)

    def message(self, r):
        """One message each way that the protocol has. None or what is wrong"""
        d, p = self.d, self.p
        bits, answer = p.message(r), p.message(r)
        if p.dir == "rx":
            over = self.device(bits, r, d.b.ns + r.uniform(1000, 5e5))
            got = self.heard(d.until(over + 3 * MS))
            return None if got == [bits] else f"{len(got)} messages" if len(got) != 1 else "wrong bits"
        since = d.b.ns
        length = 1.6 * p.wave(bits, r)[-1][0] + (36 if p.period > 500 else 12) * p.period
        if p.dir == "tx":
            self.say(self.lesson.send(bits))
            d.until(d.b.ns + length)
            want = bits
        else:
            self.say(self.lesson.send(answer))
            over = self.device(bits, r, d.b.ns + 20_000 + r.uniform(0, 1e5))
            got = self.heard(d.until(over + (p.width + 8) * p.period + 3 * MS))
            if got != [bits]:
                return f"question: {len(got)} messages" if len(got) != 1 else "question: wrong bits"
            want = answer
        before, waves = self.sent(since)
        wire = 1 if p.lanes > 1 else 0
        if before[wire] != p.rest[wire]:
            return f"at rest {before}"
        if wire:
            waves[0].insert(0, (0.0, before[0]))
            waves[2].insert(0, (0.0, before[2]))
        return p.judge(want, *waves)


def visit(d, p, r, messages=3):
    """The mistakes, one entry for each message"""
    try:
        s = Session(d, p)
        out = [s.message(r) for _ in range(messages)]
    except ValueError as e:
        return [f"no program: {e}"] * messages
    except (Trouble, AssertionError) as e:
        return [f"USB: {str(e)[:90]}"] * messages
    d.b.out, d.b.foul = d.b.out[-1:], d.b.foul + d.b.foul[:0]
    if d.b.foul or d.clash:
        return ["foul"] * messages
    return out


if __name__ == "__main__":
    seed, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    without = (sys.argv + [None])[4]
    d = Desk(adapter.program_without(without) if without else adapter.PROGRAM, seed)
    d.lose = 0.1
    d.plug_in()
    good = total = 0
    for i in range(a, b):
        p = Protocol(seed, i)
        out = visit(d, p, random.Random(f"{seed}/{i}"))
        good, total = good + out.count(None), total + len(out)
        print(p.name, p.family, p.dir, f"{p.count} x {p.width} bits, {p.pulse:.0f} ns:", "right" if not any(out) else set(out), flush=True)
    print(good, "right of", total, "slowest answer", max(d.turnaround), "bit times,", d.naks, "times not yet")
