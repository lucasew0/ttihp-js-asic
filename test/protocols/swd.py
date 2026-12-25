"""Serial Wire Debug. Arm Debug Interface v5 (IHI 0031), chapter "Serial Wire Debug port".

One step is one rising edge of SWCLK. Every transfer here is 46 clocks with a turnaround of one:

    request 8 | turnaround | ACK 3 | data 32, parity | turnaround      (read)
    request 8 | turnaround | ACK 3 | turnaround | data 32, parity      (write)

Bits go LSB first. SWDIO has a pull-up, so a line that nobody drives reads 1."""

from dataclasses import dataclass, field

OK, WAIT, FAULT = 0b001, 0b010, 0b100
RESET_ONES = 50
JTAG_TO_SWD = 0xE79E
DP_DPIDR, DP_ABORT, DP_CTRL, DP_SELECT, DP_RDBUFF = 0x0, 0x0, 0x4, 0x8, 0xC


def bits(value, width):
    return [(value >> i) & 1 for i in range(width)]


def value(bitlist):
    return sum(b << i for i, b in enumerate(bitlist))


def parity(v):
    return bin(v).count("1") & 1


def request(ap, read, addr):
    """The request byte, first bit in bit 0."""
    body = int(ap) | (int(read) << 1) | (((addr >> 2) & 3) << 2)
    return 1 | (body << 1) | (parity(body) << 5) | (1 << 7)


def line_reset(ones=56, idle=4):
    return [1] * ones + [0] * idle


def connect():
    """What a probe sends first: reset, the switch from JTAG to SWD, reset."""
    return [1] * 56 + bits(JTAG_TO_SWD, 16) + [1] * 56 + [0] * 4


# ---- probe side: the levels it drives, None where it lets go of the line

def read(ap, addr, idle=2):
    return bits(request(ap, True, addr), 8) + [None] * 38 + [0] * idle


def write(ap, addr, data, idle=2):
    return bits(request(ap, False, addr), 8) + [None] * 5 + bits(data, 32) + [parity(data)] + [0] * idle


@dataclass
class Transfer:
    ap: bool
    read: bool
    addr: int
    ack: int
    data: int                         # None unless the ACK is OK
    errors: list = field(default_factory=list)


def decode(line):
    """Transfers and line resets ("RESET") in SWDIO levels read at the rising edges."""
    out, i, ones = [], 0, 0
    while i < len(line):
        ones = ones + 1 if line[i] else 0
        if ones and all(line[i:i + RESET_ONES]) and len(line) >= i + RESET_ONES:
            while i < len(line) and line[i]:
                i += 1
            out.append("RESET")
            if line[i:i + 16] == bits(JTAG_TO_SWD, 16):
                i += 16
            continue
        if not line[i]:
            i += 1
            continue
        if len(line) < i + 46:
            break
        head, body = line[i:i + 8], line[i + 8:i + 46]
        ap, rd, addr = bool(head[1]), bool(head[2]), (head[3] << 2) | (head[4] << 3)
        if value(head) != request(ap, rd, addr):
            out.append(Transfer(ap, rd, addr, None, None, ["bad request"]))
            i += 8
            continue
        ack = value(body[1:4])
        if ack != OK:
            out.append(Transfer(ap, rd, addr, ack, None))
            i += 13                                              # request, turnaround, ACK, turnaround
            continue
        d = body[4:37] if rd else body[5:38]
        t = Transfer(ap, rd, addr, ack, value(d[:32]))
        if d[32] != parity(t.data):
            t.errors.append("parity error")
        out.append(t)
        i += 46
    return out


class Target:
    """A debug port with an AP that has an ID register. step() takes the level at a rising edge and
    returns what the target drives afterwards, None when it lets go."""

    def __init__(self, dpidr=0x2BA01477, ap_idr=0x24770011):
        self.dpidr, self.ap_idr = dpidr, ap_idr
        self.ctrl = self.select = self.rdbuff = 0
        self.ones, self.locked, self.rx, self.tx = 0, True, [], []
        self.wait_next = 0                                       # answer this many requests with WAIT

    def _read(self, ap, addr):
        if ap:                                                   # AP reads arrive one transfer late
            old, self.rdbuff = self.rdbuff, self.ap_idr if (self.select & 0xF0) | addr == 0xFC else 0
            return old
        return {DP_DPIDR: self.dpidr, DP_CTRL: self.ctrl, DP_RDBUFF: self.rdbuff}.get(addr, 0)

    def _write(self, ap, addr, data):
        if not ap and addr == DP_CTRL:
            self.ctrl = (data & 0x50000F00) | ((data & 0x50000000) << 1)   # power-up requests are granted
        elif not ap and addr == DP_SELECT:
            self.select = data

    def step(self, level):
        self.ones = self.ones + 1 if level else 0
        if self.ones >= RESET_ONES:
            self.locked, self.rx, self.tx = False, [], []
            return None
        if self.locked:
            return None
        if not self.rx and not level:
            return None                                          # idle
        self.rx.append(level)
        n = len(self.rx)
        if n == 8:
            ap, rd, addr = bool(self.rx[1]), bool(self.rx[2]), (self.rx[3] << 2) | (self.rx[4] << 3)
            if value(self.rx) != request(ap, rd, addr):
                self.locked, self.rx = True, []
                return None
            self.now = ap, rd, addr
            if self.wait_next:
                self.wait_next -= 1
                self.tx, self.end = bits(WAIT, 3), 13
            else:
                self.tx, self.end = bits(OK, 3), 46
                if rd:
                    d = self._read(ap, addr)
                    self.tx += bits(d, 32) + [parity(d)]
        out = None
        if n >= 9 and self.tx:
            out = self.tx.pop(0)
        if n >= 9 and n == self.end:
            if self.end == 46 and not self.now[1]:
                d = self.rx[13:46]
                if d[32] == parity(value(d[:32])):
                    self._write(self.now[0], self.now[2], value(d[:32]))
            self.rx = []
        return out


def run(target, drive):
    """Play a probe's levels against a target model; returns the line as read at each rising edge."""
    line, held = [], None
    for d in drive:
        level = d if d is not None else held if held is not None else 1
        line.append(level)
        held = target.step(level)
    return line


def waveform(line, period_ns, start_ns=0.0):
    """(swclk, swdio) edges; SWDIO is steady around the rising edge in the middle of each period."""
    out = []
    for i, b in enumerate(line):
        t = start_ns + i * period_ns
        out += [(t, (0, b)), (t + period_ns / 2, (1, b))]
    return out + [(start_ns + len(line) * period_ns, (0, 1))]
