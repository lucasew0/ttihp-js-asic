"""Devices put together at random, written after the solver was finished."""

from bridge.strangers import SILENCE, Listener, Talker


class DrawnTalker(Talker):
    """For every byte: `knocks` questions that want their own answers, then DATA, numbered 0 .. mod-1, that wants YES with the same number. Around every
    `group` bytes OPEN and SHUT. A wrong answer: nothing changes, or (`touchy`) it starts again with the first question. `asked`: it speaks only when it hears ASK."""

    def __init__(self, rng):
        how = dict(mod=rng.choice((0, 0, 2, 2, 3, 4)), knocks=rng.choice((0, 0, 1, 2)), group=rng.choice((0, 0, 0, 1, 2)), touchy=rng.random() < .4,
                   asked=rng.random() < .4)
        n = how["mod"]
        data, yes = (["DATA"], ["YES"]) if not n else ([f"DATA{k}" for k in range(n)], [f"YES{k}" for k in range(n)])
        opened = how["group"] > 0
        self.asks = tuple(["ASK"] * how["asked"] + [f"GO{k}" for k in range(how["knocks"])] + ["OPENED", "CLOSED"] * opened + yes)
        self.says = tuple([f"MAY{k}" for k in range(how["knocks"])] + ["OPEN", "SHUT"] * opened + data)
        self.carries = tuple(data)
        super().__init__(**how)

    def reset(self):
        super().reset()
        self.step, self.turn, self.inside = 0, 0, 0             # step: 0 .. knocks-1 a question, knocks the byte
        self.door = "shut"

    def want(self):
        h = self.how
        if h["group"] and self.door == "shut":
            return "OPEN", "OPENED"
        if h["group"] and self.inside == h["group"]:
            return "SHUT", "CLOSED"
        if self.step < h["knocks"]:
            return f"MAY{self.step}", f"GO{self.step}"
        n = str(self.turn) if h["mod"] else ""
        return "DATA" + n, "YES" + n

    def hear(self, m, supply):
        h = self.how
        busy = self.now is not None or h["group"] and self.inside == h["group"]
        if m[0] not in ("-", "ASK") and self.at and busy:
            say, answer = self.want()
            if m[0] == answer:
                self.at = 0
                if say == "OPEN":
                    self.door = "open"
                elif say == "SHUT":
                    self.door, self.inside = "shut", 0
                elif say.startswith("MAY"):
                    self.step += 1
                else:
                    self.done()
                    self.step, self.inside = 0, self.inside + bool(h["group"])
                    self.turn = (self.turn + 1) % (h["mod"] or 1)
            elif h["touchy"]:
                self.step = 0
        if h["asked"] and m[0] != "ASK":
            return SILENCE
        if not (h["group"] and self.inside == h["group"]) and self.take(supply) is None:
            return SILENCE
        self.at = 1
        say = self.want()[0]
        return say, self.now if say.startswith("DATA") else None


class DrawnListener(Listener):
    """`knocks` questions in order, each with its own answer, then DATA, numbered or not. A repeated number is answered and not taken. While it is `slow`
    it says BUSY that many times to DATA before it takes it. With `group` the bytes count only at SHUT. What does not fit gets NO, or nothing (`mute`), and
    (`touchy`) takes it back to the first question."""

    def __init__(self, rng):
        how = dict(mod=rng.choice((0, 0, 2, 2, 3, 4)), knocks=rng.choice((0, 0, 1, 2)), slow=rng.choice((0, 0, 1, 2)), group=rng.choice((0, 0, 0, 1, 2)),
                   touchy=rng.random() < .4, mute=rng.random() < .4)
        n = how["mod"]
        data, yes = (["DATA"], ["YES"]) if not n else ([f"DATA{k}" for k in range(n)], [f"YES{k}" for k in range(n)])
        opened = how["group"] > 0
        self.asks = tuple([f"MAY{k}" for k in range(how["knocks"])] + ["SHUT"] * opened + data)
        self.says = tuple([f"GO{k}" for k in range(how["knocks"])] + ["CLOSED"] * opened + yes + ["BUSY"] * (how["slow"] > 0) + ["NO"] * (not how["mute"]))
        self.carries = tuple(data)
        super().__init__(**how)

    def reset(self):
        self.step, self.turn, self.waited, self.kept = 0, 0, 0, ()

    def hear(self, m):
        h, name = self.how, m[0]
        wrong = (SILENCE if h["mute"] else ("NO", None)), None
        if name == "-":
            return SILENCE, None
        if name == "SHUT":
            if not self.kept:
                return wrong
            out, self.kept = self.kept, ()
            return ("CLOSED", None), out
        if name.startswith("MAY"):
            k = int(name[3:])
            if k == self.step or k == self.step - 1:
                self.step = k + 1
                return (f"GO{k}", None), None
            if h["touchy"]:
                self.step = 0
            return wrong
        n = int(name[4:]) if h["mod"] else self.turn
        if h["mod"] and n == (self.turn - 1) % h["mod"] and self.step == 0:
            return (f"YES{n}", None), None
        if n != self.turn or self.step < h["knocks"] or h["group"] and len(self.kept) == h["group"]:
            if h["touchy"]:
                self.step = 0
            return wrong
        if self.waited < h["slow"]:
            self.waited += 1
            return ("BUSY", None), None
        self.waited = self.step = 0
        self.turn = (self.turn + 1) % (h["mod"] or 1)
        yes = f"YES{n}" if h["mod"] else "YES"
        if h["group"]:
            self.kept += (m[1],)
            return (yes, None), None
        return (yes, None), m[1]
