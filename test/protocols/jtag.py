"""JTAG test access port, IEEE 1149.1. One step is one rising edge of TCK.

TMS and TDI are read at the rising edge. TDO changes at the falling edge and is read at the next
rising edge, so a step returns the TDO level that was there before it."""

from dataclasses import dataclass

# state: (next with TMS = 0, next with TMS = 1)
NEXT = {
    "RESET": ("IDLE", "RESET"), "IDLE": ("IDLE", "SELECT-DR"),
    "SELECT-DR": ("CAPTURE-DR", "SELECT-IR"), "CAPTURE-DR": ("SHIFT-DR", "EXIT1-DR"),
    "SHIFT-DR": ("SHIFT-DR", "EXIT1-DR"), "EXIT1-DR": ("PAUSE-DR", "UPDATE-DR"),
    "PAUSE-DR": ("PAUSE-DR", "EXIT2-DR"), "EXIT2-DR": ("SHIFT-DR", "UPDATE-DR"),
    "UPDATE-DR": ("IDLE", "SELECT-DR"),
    "SELECT-IR": ("CAPTURE-IR", "RESET"), "CAPTURE-IR": ("SHIFT-IR", "EXIT1-IR"),
    "SHIFT-IR": ("SHIFT-IR", "EXIT1-IR"), "EXIT1-IR": ("PAUSE-IR", "UPDATE-IR"),
    "PAUSE-IR": ("PAUSE-IR", "EXIT2-IR"), "EXIT2-IR": ("SHIFT-IR", "UPDATE-IR"),
    "UPDATE-IR": ("IDLE", "SELECT-DR"),
}
STATES = tuple(NEXT)


@dataclass
class Scan:
    kind: str                         # "IR" or "DR"
    tdi: list
    tdo: list


def bits(value, width):
    return [(value >> i) & 1 for i in range(width)]


def value(bitlist):
    return sum(b << i for i, b in enumerate(bitlist))


# ---- probe side: lists of (tms, tdi), starting and ending in IDLE

def reset():
    return [(1, 1)] * 5 + [(0, 1)]


def scan(kind, data, pause_after=None):
    """Shift `data` (a bit list) through IR or DR; optionally rest in PAUSE after some bits."""
    out = [(1, 1)] * (2 if kind == "IR" else 1) + [(0, 1), (0, 1)]
    for i, b in enumerate(data):
        last = i == len(data) - 1
        stop = pause_after is not None and i == pause_after - 1 and not last
        out.append((int(last or stop), b))
        if stop:
            out += [(0, 1), (0, 1), (1, 1), (0, 1)]          # PAUSE, PAUSE, EXIT2, SHIFT
    return out + [(1, 1), (0, 1)]


def decode(steps, state="RESET"):
    """Scans in a list of (tms, tdi, tdo) as read at the rising edges."""
    out, tdi, tdo = [], [], []
    for tms, di, do in steps:
        if state.startswith("SHIFT"):
            tdi.append(di)
            tdo.append(do)
        elif state.startswith("CAPTURE"):
            tdi, tdo = [], []
        state = NEXT[state][tms]
        if state.startswith("UPDATE"):
            out.append(Scan(state[-2:], tdi, tdo))
    return out


# ---- target side

class Tap:
    """A chip with an ID code, BYPASS and a 16-bit register that reads back what was written."""

    def __init__(self, idcode, ir_width=4, ir_idcode=0xE, ir_user=0xA, user=0):
        assert idcode & 1, "an ID code ends in 1"
        self.idcode, self.ir_width, self.user = idcode, ir_width, user
        self.ir_idcode, self.ir_user = ir_idcode, ir_user
        self.state, self.ir, self.shift, self.tdo = "RESET", ir_idcode, [], 1

    def step(self, tms, tdi):
        """Rising edge. Returns the TDO level read at this edge."""
        tdo = self.tdo
        if self.state == "CAPTURE-IR":
            self.shift = bits(1, self.ir_width)
        elif self.state == "CAPTURE-DR":
            self.shift = bits(self.idcode, 32) if self.ir == self.ir_idcode else \
                bits(self.user, 16) if self.ir == self.ir_user else [0]
        elif self.state.startswith("SHIFT"):
            self.shift = self.shift[1:] + [tdi]
        self.state = NEXT[self.state][tms]
        if self.state == "RESET":
            self.ir = self.ir_idcode
        elif self.state == "UPDATE-IR":
            self.ir = value(self.shift)
        elif self.state == "UPDATE-DR" and self.ir == self.ir_user:
            self.user = value(self.shift)
        self.tdo = self.shift[0] if self.state.startswith("SHIFT") else 1     # changes at the falling edge
        return tdo


def waveform(steps, period_ns, start_ns=0.0):
    """(tck, tms, tdi, tdo) edges from (tms, tdi, tdo) steps, each read in the middle of its period."""
    out = []
    for i, s in enumerate(steps):
        t = start_ns + i * period_ns
        out += [(t, (0, *s)), (t + period_ns / 2, (1, *s))]
    return out + [(start_ns + len(steps) * period_ns, (0, 1, 1, 1))]
