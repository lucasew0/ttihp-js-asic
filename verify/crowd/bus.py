"""An I2C controller with the shortest times that the standard allows, and the devices as plain Python to compare with.

Times are UM10204's, in ns. The chip's pin changes on its clock; a line that is let go rises after `rise`, one that is pulled falls at once.
What the chip drives must be there `setup` before the clock rises and stay until it has fallen."""

from collections import deque

from lib.board import CLOCK_NS, CSN, MOSI, R, SCK

FAST = dict(period=2500.0, high=600.0, low=1300.0, setup=100.0, start=600.0, stop=600.0, free=1300.0, rise=300.0, name="400 kHz")
PLUS = dict(period=1000.0, high=260.0, low=500.0, setup=50.0, start=260.0, stop=260.0, free=500.0, rise=120.0, name="1 MHz")


def scaled(k):
    """The times of 1 MHz, all of them k times as long, except for what the wire needs"""
    return {**PLUS, "period": 1000.0 * k, "high": 260.0 * k, "low": 500.0 * k, "start": 260.0 * k, "stop": 260.0 * k, "free": 500.0 * k, "name": f"{1000 / k:.0f} kHz"}


class Late(Exception):
    pass


class Master:
    def __init__(self, b, times, rng, hold=True):
        self.b, self.t, self.rng, self.hold = b, times, rng, hold
        self.scl = self.sda = 1                 # what we do
        self.other = 1                          # what a real device on the same bus does with the data line
        self.host = deque()                     # levels of the host port, one for each clock
        self.line = 1
        self.last_pull = -1e9
        self.now = b.ns
        self.waves = {"scl": [(b.ns, 1)], "sda": [(b.ns, 1)]}
        self.margin = 1e9

    def step(self):
        b, s = self.b, self.b.sim
        pulled = not self.sda or not self.other or (s.uio_oe >> 1 & 1 and not s.uio_out >> 1 & 1)
        if pulled:
            self.last_pull = b.ns
        self.line = int(not pulled and b.ns - self.last_pull >= self.t["rise"])
        s.uio_in = 0xFC | self.line << 1 | self.scl
        for n, v in (("scl", self.scl), ("sda", self.line)):
            if v != self.waves[n][-1][1]:
                self.waves[n].append((b.ns, v))
        b.spi = self.host.popleft() if self.host else CSN
        b.clock()

    def until(self, t):
        while self.b.ns < t:
            self.step()

    def wait(self, ns):
        self.now += ns
        self.until(self.now)

    def begin(self):
        """START or repeated START; SCL is low or the bus is free"""
        t = self.t
        self.sda = self.other = 1
        least, most = t["high"], t["period"] - t["low"]
        self.high = self.rng.choice((least, most, self.rng.uniform(least, most)))       # the clock may be high for so long, one shape for a message
        if not self.scl:
            self.wait(t["low"])
            self.scl = 1
        else:
            self.now = self.b.ns + self.rng.uniform(0, CLOCK_NS)
        self.wait(t["free"] if self.line else t["start"])
        self.sda = 0
        self.wait(t["start"])
        self.scl = 0

    def bit(self, v, other=1):
        t, high = self.t, self.high
        low = t["period"] - high
        moment = self.rng.uniform(0, low - t["setup"] - (t["rise"] if v else 0) - CLOCK_NS) if self.hold and self.rng.random() < .75 else 0
        self.wait(moment)
        self.sda, self.other = v, other
        self.wait(low - moment)
        changed = self.waves["sda"][-1][0]
        self.margin = min(self.margin, self.b.ns - changed)
        if self.b.ns - changed < t["setup"]:
            raise Late(f"data moved {self.b.ns - changed:.0f} ns before the clock")
        self.scl = 1
        self.wait(high / 2)
        got = self.line
        self.wait(high / 2)
        if v and self.waves["sda"][-1][0] != changed and self.waves["sda"][-1][0] > self.now - high:
            raise Late("data moved while the clock was high")
        self.scl = 0
        return got

    def ninth(self, v, then, other=1):
        """The acknowledge, and in the same clock a "stop" or a "start", as real controllers do it (seen in recordings, ../real)"""
        t = self.t
        self.sda, self.other = v, other
        self.wait(t["period"] - self.high)
        self.scl = 1
        self.wait(max(t["start"], t["stop"]))
        got, self.other = self.line, 1
        if not self.sda or then == "start" and not got:
            then = "stop"
        elif got:                               # a START first; "stop" lets go again
            self.sda = 0
            self.wait(t["start"])
        if then == "stop":
            self.sda = 1
            self.wait(t["rise"] + CLOCK_NS * 2)
        else:
            self.scl = 0
        return got, then

    def byte(self, v, other=False):
        """True if somebody acknowledged. `other`: a real device on the bus does"""
        self.eight(v)
        return self.bit(1, int(not other)) == 0

    def eight(self, v):
        for i in range(7, -1, -1):
            if self.bit(v >> i & 1) != v >> i & 1:
                raise Late("somebody else drives our bits")

    def take(self, more, other=0xFF, then=None):
        """`then`: more is an acknowledge or none, and the message is over in the same clock"""
        v = 0
        for i in range(7, -1, -1):
            v = v << 1 | self.bit(1, other >> i & 1)
        if then:
            return v, self.ninth(int(not more), then)[1]
        self.bit(int(not more))
        return v

    def snatch(self):
        """Gives up in the middle of a byte that it reads: a START in the first bit in which the data line is high"""
        t = self.t
        for _ in range(9):
            self.sda = 1
            self.wait(t["low"])
            self.scl = 1
            self.wait(t["start"])
            if self.line:
                break
            self.scl = 0
        else:
            raise Late("the data line stays low")
        self.sda = 0
        self.wait(t["start"])
        self.scl = 0

    def end(self):
        t = self.t
        self.wait(100)
        self.sda, self.other = 0, 1
        self.wait(t["low"] - 100)
        self.scl = 1
        self.wait(t["stop"])
        self.sda = 1
        self.wait(t["rise"] + CLOCK_NS * 2)
        assert self.line, "somebody holds the data line after a STOP"


class Device:
    def __init__(self, registers):
        self.r, self.at = [list(x) for x in registers], 0

    def point(self, v):
        self.at = v % len(self.r)

    def write(self, v):
        old, free = self.r[self.at]
        self.r[self.at][0] = old & ~free | v & free
        self.at = (self.at + 1) % len(self.r)

    def read(self):
        v = self.r[self.at][0]
        self.at = (self.at + 1) % len(self.r)
        return v


def draw(rng, how_many, room=256):
    """Addresses, sizes, values and writable bits at random. The registers of all devices together fill at most `room`."""
    devices = {}
    for n, a in enumerate(rng.sample(range(8, 0x78), how_many)):
        left = room - (how_many - n - 1)
        size = rng.choice([s for s in (1, 2, 4, 8, 16, 32) if s <= max(1, min(left, 2 * room // how_many))])
        room -= size
        devices[a] = [(rng.getrandbits(8), rng.choice((0, 0xFF, 0xFF, rng.getrandbits(8)))) for _ in range(size)]
    return devices


def wave(m):
    """[(ns, (scl, sda))], for sigrok"""
    level, out = {"scl": 1, "sda": 1}, []
    for t, n, v in sorted((t, n, v) for n in level for t, v in m.waves[n]):
        level[n] = v
        if out and out[-1][0] == t:
            out.pop()
        out.append((t, (level["scl"], level["sda"])))
    return out


def host_write(b, address, word):
    """The levels of the host port for one write, so that it can run beside the bus"""
    sent, real = [], b.transfer
    b.transfer = lambda data: sent.append(data) or [0] * len(data)
    b.write(address, word)
    b.transfer = real
    for data in sent:
        yield from [0] * b.half
        for i in range(8 * len(data)):
            v = MOSI if data[i // 8] >> 7 - i % 8 & 1 else 0
            yield from [v] * b.half + [v | SCK] * b.half
        yield from [0] * b.half + [CSN] * b.half


def talk(m, model, rng, transactions, places=None, hasty=True):
    """Random transactions; every answer is compared with the devices in Python. Returns what was wrong, or None.

    Some addresses belong to real devices on the same bus, which the chip must leave alone. Some bytes break off with a STOP or START, some
    transactions end after the address.
    With `hasty` some messages end in the clock of an acknowledge.
    `places`: address -> where its registers are; then the host changes a register of another device during every transaction."""
    real = [a for a in range(8, 0x78) if a not in model][::2]
    for n in range(transactions):
        parts = rng.choice((("w",), ("r",), ("w", "r"), ("w", "r"), ("p", "r"), ("r", "w"), ("w", "w", "r"), ("b",), ("b", "r"), ("n",), ("n", "r"), ("x", "r"), ("x", "w")))
        a = rng.choice(list(model)) if rng.random() < .85 else rng.randrange(8, 0x78)
        who = [a if rng.random() < .85 else rng.randrange(8, 0x78) for _ in parts]
        rest = [d for d in model if d not in who]
        if places and rest:
            h = rng.choice(rest)
            k, v = rng.randrange(len(model[h].r)), rng.getrandbits(8)
            model[h].r[k][0] = v
            m.host.extend(host_write(m.b, R.SRAM_BASE + places[h] + k, model[h].r[k][1] << 8 | v))
        begun = free = False
        for p, a in zip(parts, who):
            d = model.get(a)
            if not begun:
                m.begin()
            begun = free = False
            if hasty and d is None and a not in real and rng.random() < .5:
                m.eight(a << 1 | (p in "rx"))
                got, then = m.ninth(1, rng.choice(("stop", "start")))
                if not got:
                    return f"transaction {n}: acknowledge of {a:#x}"
                begun, free = then == "start", then == "stop"
                continue
            if m.byte(a << 1 | (p in "rx"), a in real) != (d is not None or a in real):
                return f"transaction {n}: acknowledge of {a:#x}"
            if p == "n" or d is None and a not in real:
                continue
            count = rng.choice((1, 1, 2, 3, rng.randrange(1, 12)))
            if p == "r":
                for i in range(count):
                    want = d.read() if d else rng.getrandbits(8)
                    if hasty and i == count - 1 and rng.random() < .4:
                        got, then = m.take(rng.random() < .5, 0xFF if d else want, rng.choice(("stop", "start")))
                        begun, free = then == "start", then == "stop"
                    else:
                        got = m.take(i < count - 1, 0xFF if d else want)
                    if got != want:
                        return f"transaction {n}: {a:#x} said {got:#x}, not {want:#x}"
            elif p == "x":
                if d and d.read():                      # else no bit of it is high
                    m.snatch()
                    begun = True
                elif d:
                    m.take(False)
                else:
                    m.take(False, rng.getrandbits(8))
            else:
                for i in range(1 if p == "p" else count + 1):
                    v = rng.getrandbits(8)
                    if not m.byte(v, d is None):
                        return f"transaction {n}: byte refused"
                    if d:
                        (d.write if i else d.point)(v)
                if p == "b":
                    m.other = 1
                    for _ in range(rng.randrange(1, 8)):
                        m.bit(rng.getrandbits(1))
        if begun:
            m.byte(0x01)                        # an address that nobody has
        if not free and (begun or rng.random() < .9):
            m.end()
        while m.host:
            m.step()
        m.now = max(m.now, m.b.ns)              # it doesn't hurry to catch up with the time that the host took
    return None


def memory(b, devices, model):
    """Do the registers in the chip hold what the devices should hold?"""
    from crowd.crowd import DEVICES
    for a, d in model.items():
        w = b.read(R.SRAM_BASE + DEVICES + a)
        at, n = w & 0x1FF, len(d.r)
        base = at & ~(n - 1)
        if at - base != d.at or [b.read(R.SRAM_BASE + base + i) & 0xFF for i in range(n)] != [x[0] for x in d.r]:
            return f"device {a:#x}"
    return None
