"""An independent golden model of a quadrature encoder and an x4 decoder.

A rotary/linear encoder puts out two square waves, A and B, 90 degrees apart. Turning one way the
two-bit code (A<<1|B) walks the Gray cycle 00 -> 01 -> 11 -> 10 -> 00; the other way it walks it
backwards. An x4 decoder counts every edge of either line, so one full quadrature cycle is four
counts, and the sign says which way. A third line, the index Z, pulses once per revolution. This is
what an LS7366R counter chip or an STM32 timer in encoder mode does; nothing here is chip-specific.

`Encoder` makes the A/B/Z waveform for a motion (a list of signed unit steps at chosen clock
spacings). `decode` is the golden x4 decoder the chip's program is held to: signed position, index
handling, and a flag for an illegal transition (both lines change between two samples -- a glitch,
or the shaft turned faster than the samples could follow). It is deliberately simple so that it can
be trusted as the oracle; the chip's firmware is the thing under test."""

# the Gray cycle, one step per +1 of position
CYCLE = [0b00, 0b01, 0b11, 0b10]
STEP = {CYCLE[i]: CYCLE[(i + 1) % 4] for i in range(4)}   # code -> code one +1 step on


def delta(old, new):
    """x4 count change for a code transition: +1 / -1 for a single Gray step, 0 for no change,
    and None for an illegal diagonal (both bits flipped at once)."""
    if old == new:
        return 0
    if STEP[old] == new:
        return +1
    if STEP[new] == old:
        return -1
    return None                                           # 00<->11 or 01<->10: illegal


class Encoder:
    """Build the per-clock (A, B, Z) trace for a motion. `steps` is a list of (+1 or -1, clocks):
    each moves one Gray step and then holds the new code for that many clocks. Z pulses for one
    clock whenever the running position is a multiple of `counts_per_rev` (and not at a glitch)."""

    def __init__(self, counts_per_rev=16, start=0b00):
        self.cpr, self.code, self.pos = counts_per_rev, start, 0

    def trace(self, steps):
        out = []
        for direction, hold in steps:
            self.code = STEP[self.code] if direction > 0 else {v: k for k, v in STEP.items()}[self.code]
            self.pos += 1 if direction > 0 else -1
            z = 1 if self.pos % self.cpr == 0 else 0
            for c in range(hold):
                a, b = (self.code >> 1) & 1, self.code & 1
                out.append((a, b, z if c == 0 else 0))     # Z is a one-clock pulse at the step
        return out


def decode(trace, counts_per_rev=16, start=0b00):
    """Golden x4 decode of a per-clock (A, B, Z) trace (the chip sees the same pins).
    Returns dict(position, revolutions, glitches, last_seen_per_rev)."""
    code, pos, revs, glitches = start, 0, 0, 0
    for a, b, z in trace:
        new = (a << 1) | b
        d = delta(code, new)
        if d is None:
            glitches += 1                                  # illegal: hold the count, flag it
        else:
            pos += d
        code = new
        if z and d is not None:
            revs += 1                                      # index seen
    return dict(position=pos, revolutions=revs, glitches=glitches)


def sample(trace, every):
    """Sub-sample a trace, keeping 1 clock in `every` (how a too-slow poll loop sees the wires).
    Z pulses are OR-ed into the kept sample so a slow loop does not simply lose them."""
    out = []
    for i in range(0, len(trace), every):
        window = trace[i:i + every]
        a, b, _ = window[-1]
        z = 1 if any(w[2] for w in window) else 0
        out.append((a, b, z))
    return out
