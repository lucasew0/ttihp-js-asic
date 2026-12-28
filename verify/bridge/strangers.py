"""Made-up devices that move bytes over a line in their own way. Each is a state machine: hear(message or silence) -> what it says.

A message is (name, byte or None). A talker has bytes to give and may let go of one only when its protocol says that it has arrived;
a listener takes bytes. `heard` on a listener and `gone` on a talker are what the owner of the device sees."""

SILENCE = ("-", None)              # what is on the line when nobody has anything to say


class Device:
    asks, says, carries = (), (), ()              # messages it understands, messages it sends, those of both with a byte

    def __init__(self, **how):
        self.how = how
        self.reset()

    def copy(self):
        new = object.__new__(type(self))
        new.__dict__.update(self.__dict__)
        return new

    def key(self):
        return tuple(sorted((k, v) for k, v in self.__dict__.items() if k != "how"))


class Talker(Device):
    """`supply` is what the owner puts in: next() gives the next byte or None when there is none now."""

    def reset(self):
        self.now = None                           # the byte that it is trying to hand over
        self.gone = 0
        self.at = 0

    def take(self, supply):
        if self.now is None and supply:
            self.now = supply()
        return self.now

    def done(self):
        self.now = None
        self.gone += 1


class Push(Talker):
    """Sends the byte, again after every silence, until it hears YES."""
    asks, says, carries = ("YES",), ("DATA",), ("DATA",)

    def hear(self, m, supply):
        if m[0] == "YES" and self.at:
            self.done()
            self.at = 0
            return SILENCE
        if self.take(supply) is None:
            return SILENCE
        self.at = 1
        return ("DATA", self.now)


class Numbered(Talker):
    """The same with a number, 0 and 1 in turn, that the answer must repeat."""
    asks, says, carries = ("YES0", "YES1"), ("DATA0", "DATA1"), ("DATA0", "DATA1")

    def reset(self):
        super().reset()
        self.turn = 0

    def hear(self, m, supply):
        if m[0] == f"YES{self.turn}" and self.at:
            self.done()
            self.at, self.turn = 0, 1 - self.turn
            return SILENCE
        if self.take(supply) is None:
            return SILENCE
        self.at = 1
        return (f"DATA{self.turn}", self.now)


class Polled(Talker):
    """Speaks only when asked. ASK for the byte, NEXT lets go of it; or, with `eager`, every ASK lets go of the last."""
    asks, says, carries = ("ASK", "NEXT"), ("DATA", "EMPTY", "OK"), ("DATA",)

    def hear(self, m, supply):
        if m[0] == "NEXT":
            if self.at:
                self.done()
                self.at = 0
            return ("OK", None)
        if m[0] == "ASK":
            if self.at and self.how.get("eager"):
                self.done()
                self.at = 0
            if self.take(supply) is None:
                return ("EMPTY", None)
            self.at = 1
            return ("DATA", self.now)
        return SILENCE


class Knocks(Talker):
    """Asks whether it may send, sends on GO, waits for YES. After silence it knocks again."""
    asks, says, carries = ("GO", "YES", "NO"), ("MAY", "DATA"), ("DATA",)

    def hear(self, m, supply):
        if m[0] == "YES" and self.at == 2:
            self.done()
            self.at = 0
            return SILENCE
        if self.take(supply) is None:
            return SILENCE
        if m[0] == "GO" and self.at == 1:
            self.at = 2
            return ("DATA", self.now)
        self.at = 1
        return ("MAY", None)


class Session(Talker):
    """HELLO, then up to `n` bytes, each answered by YES, then BYE. NO at any time ends the session."""
    asks, says, carries = ("YES", "NO"), ("HELLO", "DATA", "BYE"), ("DATA",)

    def reset(self):
        super().reset()
        self.left = 0                             # at: 0 outside, 1 said hello, 2 sent a byte, 3 said bye

    def hear(self, m, supply):
        if m[0] == "NO":
            self.at = 0
            return SILENCE
        if m[0] == "YES":
            if self.at == 1:
                self.left = self.how.get("n", 2)
                self.at = 4
            elif self.at == 2:
                self.done()
                self.left -= 1
                self.at = 4
            elif self.at == 3:
                self.at = 0
                return SILENCE
        if self.at == 0:
            if self.take(supply) is None:
                return SILENCE
            self.at = 1
        elif self.at == 4:
            self.at = 2 if self.left and self.take(supply) is not None else 3
        return {1: ("HELLO", None), 2: ("DATA", self.now), 3: ("BYE", None)}[self.at]


class Listener(Device):
    def reset(self):
        self.at = 0

    # hear(m) -> (what it says, the byte that it took or None)


class Plain(Listener):
    """Takes every DATA and says YES."""
    asks, says, carries = ("DATA",), ("YES",), ("DATA",)

    def hear(self, m):
        return (("YES", None), m[1]) if m[0] == "DATA" else (SILENCE, None)


class Counts(Listener):
    """Takes DATA0 and DATA1 in turn; a repeated one is answered but not taken."""
    asks, says, carries = ("DATA0", "DATA1"), ("YES0", "YES1"), ("DATA0", "DATA1")

    def hear(self, m):
        if m[0] == "-":
            return SILENCE, None
        n = int(m[0][-1])
        new = n == self.at
        if new:
            self.at = 1 - self.at
        return (f"YES{n}", None), m[1] if new else None


class Asker(Listener):
    """Asks by itself after every silence, takes one byte, says YES, and asks for the next."""
    asks, says, carries = ("DATA", "EMPTY"), ("ASK", "YES"), ("DATA",)

    def hear(self, m):
        if m[0] == "DATA" and self.at:
            self.at = 0
            return ("YES", None), m[1]
        if m[0] == "EMPTY" and self.at:
            self.at = 0
            return SILENCE, None
        self.at = 1
        return ("ASK", None), None


class Door(Listener):
    """MAY, GO, DATA, YES. A byte without GO is refused with NO; with `slow` it says WAIT that many times first."""
    asks, says, carries = ("MAY", "DATA"), ("GO", "WAIT", "YES", "NO"), ("DATA",)

    def hear(self, m):
        slow = self.how.get("slow", 0)
        if m[0] == "MAY":
            if self.at < slow:
                self.at += 1
                return ("WAIT", None), None
            self.at = 9
            return ("GO", None), None
        if m[0] == "DATA":
            if self.at == 9:
                self.at = 0
                return ("YES", None), m[1]
            return ("NO", None), None
        return SILENCE, None


class Store(Listener):
    """HELLO opens, DATA is kept and counts only when BYE comes; it holds `n` bytes. Another HELLO throws away what was not closed."""
    asks, says, carries = ("HELLO", "DATA", "BYE"), ("YES", "NO"), ("DATA",)

    def reset(self):
        self.at, self.kept = 0, ()

    def hear(self, m):
        if m[0] == "HELLO":
            self.at, self.kept = 1, ()
            return ("YES", None), None
        if m[0] == "DATA":
            if not self.at or len(self.kept) == self.how.get("n", 2):
                return ("NO", None), None
            self.kept += (m[1],)
            return ("YES", None), None
        if m[0] == "BYE":
            if not self.at:
                return ("NO", None), None
            out, self.at, self.kept = self.kept, 0, ()
            return ("YES", None), out or None
        return SILENCE, None


class Busy(Listener):
    """Takes DATA and says nothing; HOW gives BUSY `n` times and then READY. DATA while busy is lost."""
    asks, says, carries = ("DATA", "HOW"), ("BUSY", "READY"), ("DATA",)

    def hear(self, m):
        if m[0] == "DATA":
            if self.at:
                return SILENCE, None
            self.at = self.how.get("n", 1) + 1
            return SILENCE, m[1]
        if m[0] == "HOW":
            self.at = max(self.at - 1, 0)
            return (("BUSY" if self.at else "READY"), None), None
        return SILENCE, None


TALKERS = [Push(), Numbered(), Polled(), Polled(eager=1), Knocks(), Session(n=1), Session(n=2), Session(n=3)]
LISTENERS = [Plain(), Counts(), Asker(), Door(), Door(slow=2), Store(n=1), Store(n=2), Busy(n=1), Busy(n=3)]
