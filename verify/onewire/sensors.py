"""DS18B20 thermometers on one wire, strictly by the data sheet, and a judge of what the master does. From time to time, no steps.

Every sensor has its own timing inside what the data sheet allows: how long it waits before it says that it is there (15 to 60 us)
and how long it says so (60 to 240), when it looks at a bit (15 to 60 us into the slot), how long it holds a 0 (15 to 60). The wire
itself rises slowly, as a resistor and a cable make it. A master that only works with a typical sensor doesn't pass here."""

US, NEVER = 60, 1 << 60                                         # clocks; all times are clocks


def crc8(data):
    c = 0
    for byte in data:
        for k in range(8):
            c = c >> 1 ^ 0x8C * ((c ^ byte >> k) & 1)
    return c


def rom_of(serial, family=0x28):
    """The eight bytes of a sensor with this 48-bit number, as they go over the wire"""
    b = [family, *serial.to_bytes(6, "little")]
    return b + [crc8(b)]


def bits_of(data):
    return [v >> k & 1 for v in data for k in range(8)]


class Sensor:
    """`degrees`: what it will measure, in sixteenths. `r`: random numbers for its timing, or None for a typical one."""

    def __init__(s, serial, degrees=0, r=None, conversion=2000, family=0x28):
        u = (lambda a, b: round(r.uniform(a, b) * US)) if r else lambda a, b: round((a + b) / 2 * US)
        s.rom, s.degrees, s.conversion = rom_of(serial, family), degrees, conversion * US
        s.wait, s.say, s.look, s.hold = u(15, 60), u(60, 240), u(15, 60), u(15, 60)
        s.memory = [0x50, 0x05, 0x4B, 0x46, 0x7F, 0xFF, 0x0C, 0x10]                             # as after switching on: 85 degrees
        s.low = (0, 0)                                          # it pulls from .. until
        s.at, s.fell, s.deaf, s.busy, s.new, s.state, s.here, s.wrong = NEVER, None, 0, -1, None, "asleep", True, 0
        s.now = 0

    def pulls(s, t):
        return s.here and s.low[0] <= t < s.low[1]

    def next(s, t):
        """when something happens on its own"""
        return min([x for x in (*s.low, s.at) if x > t] or [NEVER])

    def answers(s, bits):
        s.out, s.state = list(bits), "answers"

    def hears(s, n, then):
        s.got, s.want, s.then, s.state = [], n, then, "hears"

    def edge(s, t, level):
        s.now = t
        if not level:
            s.fell = t
            if t < s.deaf or s.state == "asleep":
                return
            if s.state == "busy":
                if t < s.busy:
                    s.low = (t, t + s.hold)
            elif s.state == "answers":
                if s.out and not s.out.pop(0):
                    s.low = (t, t + s.hold)
                if not s.out and s.state == "answers" and s.after:
                    s.after()
            else:
                s.at = t + s.look
        elif s.fell is not None and t - s.fell >= 480 * US:
            s.low, s.deaf, s.at, s.after = (t + s.wait, t + s.wait + s.say), t + s.wait + s.say, NEVER, None
            s.hears(8, s.rom_command)

    def tick(s, t, level):
        """its moment to look at the wire"""
        if t != s.at:
            return
        s.at, s.now = NEVER, t
        s.got.append(level)
        if len(s.got) == s.want:
            s.then(s.got)

    def rom_command(s, b):
        c = sum(v << k for k, v in enumerate(b))
        s.place = 0
        if c == 0xCC:
            s.hears(8, s.command)
        elif c == 0x55:
            s.hears(64, lambda b: s.hears(8, s.command) if b == bits_of(s.rom) else s.sleep())
        elif c == 0xF0:
            s.search()
        elif c == 0x33:
            s.after = s.sleep
            s.answers(bits_of(s.rom))
        else:
            s.sleep()

    def sleep(s):
        s.state = "asleep"

    def search(s):
        v = bits_of(s.rom)[s.place]

        def chosen(b):
            s.place += 1
            if b[0] != v:
                s.sleep()
            elif s.place == 64:
                s.hears(8, s.command)
            else:
                s.search()
        s.after = lambda: s.hears(1, chosen)
        s.answers([v, 1 - v])

    def command(s, b):
        c = sum(v << k for k, v in enumerate(b))
        s.after = None
        if c == 0x44 and s.rom[0] == 0x28:
            s.state, s.busy, s.new = "busy", s.now + s.conversion, (s.degrees & 0xFFFF).to_bytes(2, "little")
        elif c == 0xBE and s.rom[0] == 0x28:
            if s.new and s.now >= s.busy:                       # before that it gives the old temperature
                s.memory[:2], s.new = s.new, None
            m = s.memory + [crc8(s.memory)]
            m[2] ^= s.wrong                                     # a mistake on the way
            s.after = s.sleep
            s.answers(bits_of(m))
        else:
            s.sleep()


class Bus:
    """The wire of a board `b` at uio`pin`, with sensors. `rise`: clocks until the resistor has pulled it up."""

    def __init__(s, b, sensors, pin=0, rise=0):
        s.b, s.sensors, s.pin, s.rise = b, sensors, pin, rise
        s.level, s.pulled, s.up_at, s.drives = 1, False, 0, False
        s.lows, s.bad, s.high_since, s.released = [], [], 0, None
        b.every_clock.append(lambda sim: s.moment())            # while the host talks to the chip
        s.keep = (b.sim.uio_in | 0xFF) & ~(1 << pin)

    def say(s, text):
        s.bad.append(f"{s.b.n / US:.1f} us: {text}")

    def master(s, down):
        """The judge: the chip begins or ends pulling."""
        t = s.b.n
        if down:
            if s.lows:
                at, n = s.lows[-1]
                if n >= 480 * US and t - at - n < 480 * US:
                    s.say(f"only {(t - at - n) / US:.0f} us for the sensors to say that they are there, 480 needed")
                if n < 480 * US and t - at < 61 * US:
                    s.say(f"a slot of {(t - at) / US:.1f} us, 61 needed")
            if not s.level or t - s.high_since < US:
                s.say("no rest between two slots")
            s.began = t
        else:
            n = t - s.began
            s.lows.append((s.began, n))
            if not (US <= n <= 15 * US or 60 * US <= n <= 120 * US or 480 * US <= n <= 960 * US):
                s.say(f"pulled for {n / US:.1f} us: no 1, no 0 and no reset")

    def settle(s):
        """who pulls now; the level follows, upwards only after `rise`"""
        sim, t = s.b.sim, s.b.n
        if sim.uio_oe >> s.pin & 1 and sim.uio_out >> s.pin & 1:
            s.say("the chip drives the wire high")
        d = bool(sim.uio_oe >> s.pin & 1 and not sim.uio_out >> s.pin & 1)
        if d != s.drives:
            s.drives = d
            s.master(d)
        for _ in range(3):
            p = d or any(x.pulls(t) for x in s.sensors)
            if p != s.pulled:
                s.pulled = p
                s.up_at = NEVER if p else t + s.rise
            new = 0 if p else 1 if t >= s.up_at else s.level
            if new == s.level:
                break
            s.level = new
            if new:
                s.high_since = t
            for x in s.sensors:
                if x.here:
                    x.edge(t, new)
        sim.uio_in = s.keep | s.level << s.pin

    def run(s, clocks, stop=lambda: False):
        b, end = s.b, s.b.n + clocks
        s.settle()
        while b.n < end and not stop():
            t = min([end, *(x.next(b.n) for x in s.sensors if x.here)] + ([s.up_at] if s.up_at > b.n else []))
            b.n += b.sim.quiet(max(1, t - b.n))
            for f in b.every_clock:                             # this wire, and who else looks at the pins
                f(b.sim)

    def moment(s):
        """what the sensors do at this clock"""
        for x in s.sensors:
            if x.here:
                x.tick(s.b.n, s.level)
        s.settle()
