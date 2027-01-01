"""An HD44780 display as its data sheet (HD44780U, Rev. 0.0) describes it, as a judge: it knows what is on the glass.

It looks at the six wires only. Each instruction takes time, and a display that is busy does not take another one. The
display is off after power-up, and only the start-up sequence of Fig. 24 puts it into 4-bit mode for certain. The times are
those for 2.7 to 4.5 V, the longer ones, and the execution times those of the slowest oscillator allowed (190 kHz, where
the tables are for 270 kHz)."""

SLOW = 270 / 190
POWER_UP, FIRST, SECOND = 40e6, 4.1e6, 100e3                    # ns: before the first 3, after it, after the second 3
SHORT, LONG = 37e3 * SLOW, 1.52e6 * SLOW                        # most instructions; clear and home
HIGH, CYCLE, SET_UP, DATA, HOLD = 450, 1000, 60, 195, 20


class Display:
    def __init__(self):
        self.t = dict.fromkeys(("RS", "E", "D"), 0)             # when each last changed, ns
        self.rs = self.e = self.d = 0
        self.rise = None
        self.wrong = []                                         # complaints with their time
        self.kicks, self.free = 0, POWER_UP                     # no instruction before `free`
        self.four = self.on = False
        self.half = None
        self.lines = self.step = None
        self.ram, self.at = [None] * 128, None                  # None: nobody knows what stands there
        self.log = []                                           # (ns, rs, byte)

    def say(self, t, what):
        self.wrong.append((round(t), what))

    def wires(self, t, rs, e, d):
        """The levels from time t (ns) on. Changes on one clock come together, so E counts as before the others."""
        if e != self.e:
            if e:
                if self.rise is not None and t - self.rise < CYCLE:
                    self.say(t, "E again too soon")
                if t - self.t["RS"] < SET_UP or rs != self.rs:
                    self.say(t, "RS too late before E")
                self.rise = t
            elif self.rise is not None:
                if t - self.rise < HIGH:
                    self.say(t, f"E high for {t - self.rise:.0f} ns only")
                if t - self.t["D"] < DATA:
                    self.say(t, "data too late")
                self.latch(t, self.rs, self.d)
            self.t["E"] = t
        for name, old, new in (("RS", self.rs, rs), ("D", self.d, d)):
            if new != old:
                if self.rise is not None and (e or t - self.t["E"] < HOLD):
                    if name == "RS" or not e:
                        self.say(t, name + " changes while E counts")
                self.t[name] = t
        self.rs, self.e, self.d = rs, e, d

    def latch(self, t, rs, d):
        if not self.four:
            if t < self.free:
                return self.say(t, "busy or not awake yet")
            return self.do(t, rs, d << 4)
        if self.half is None:
            if t < self.free:
                self.say(t, "busy")
            self.half = d
        else:
            self.half, high = None, self.half
            self.do(t, rs, high << 4 | d)

    def do(self, t, rs, b):
        self.log.append((t, rs, b))
        self.free = t + SHORT
        if self.kicks < 3:                                      # until three 0011 have come the interface is not certain
            if rs or b >> 4 != 3:
                return self.say(t, f"{b:02x} during start-up")
            self.kicks += 1
            self.free = t + (FIRST, SECOND, SHORT)[self.kicks - 1]
        elif rs:
            if self.at is None or self.step is None or not self.four or self.lines is None:
                return self.say(t, "a character before the start-up is over")
            self.ram[self.at] = b
            self.at = self.next(self.at)
        elif b & 0x80:
            self.at = b & 0x7F
        elif b & 0x40:
            self.at = None                                      # own characters are not modelled
        elif b & 0x20:
            if not self.four:
                if b >> 4 != 2:
                    return self.say(t, "another function set")
                self.four = True
            elif self.lines is None:
                self.lines = 1 + (b >> 3 & 1)
                if b & 0x10:
                    self.say(t, "back to 8 bits")
            else:
                self.say(t, "lines set twice")
        elif b & 0x10:
            self.say(t, "shift, not modelled")
        elif b & 8:
            self.on = bool(b & 4)
        elif b & 4:
            self.step = 1 if b & 2 else -1
        elif b & 2:
            self.at, self.free = 0, t + LONG
        elif b & 1:
            self.ram, self.at, self.free = [32] * 128, 0, t + LONG

    def next(self, a):
        if self.lines == 2:
            return {0x27: 0x40, 0x67: 0}.get(a, a + 1) if self.step > 0 else {0x40: 0x27, 0: 0x67}.get(a, a - 1)
        return (a + self.step) % 80

    def glass(self):
        """What a person reads, or None if the display is off"""
        if not self.on or self.lines != 2:
            return None
        return ["".join("?" if c is None else chr(c) for c in self.ram[a:a + 16]) for a in (0, 0x40)]
