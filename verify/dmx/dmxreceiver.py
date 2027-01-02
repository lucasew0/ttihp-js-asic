"""An independent DMX512 (ANSI E1.11) receiver, written from the spec, sharing no code with a sender.

DMX512 is the stage-lighting control line: one controller drives a chain of up to 32 fixtures (dimmers,
moving heads, LED pars) over one differential pair, 512 channels a frame, 8 bits a channel. On the wire it
is asynchronous serial at EXACTLY 250 kbit/s -- 4 us a bit -- idle HIGH, and a frame is:

    BREAK          line LOW    >= 88 us   (a framing break, longer than any byte can make)
    MARK AFTER BREAK (MAB)  HIGH >= 8 us
    then one SLOT after another, each an async byte:
        START bit   LOW   1 bit (4 us)
        8 DATA bits       LSB first
        2 STOP bits HIGH  (so a slot is 11 bits = 44 us)
    the FIRST slot is the START CODE (0x00 = standard dimmer data); slots 1..512 are the channels.
    Between slots the line idles HIGH (Mark Time Between Slots, 0 .. long); another BREAK starts the next frame.

This receiver is handed the wire sampled once per chip clock (60 MHz), so it knows nothing of the sender's
own divider, and it judges every time in NANOSECONDS against the spec -- a sender that took its bit time from
the wrong clock is refused (it samples at the spec's 4 us and the start/stop framing then fails). It checks the
break and MAB are long enough, every slot frames (start LOW, 8 data, 2 stop HIGH), and the pin is always driven.

Sim only: an ideal two-level logic pin, no RS-485 transceiver, no fixture. Credit: ANSI E1.11 (DMX512-A),
the DMX512 packet structure as documented by Wikipedia, SparkFun and ETC.
"""

CLOCK = 60_000_000
NS = 1e9 / CLOCK               # nanoseconds a chip clock
BIT_NS = 4000.0                # 250 kbit/s
BREAK_MIN_NS = 88_000.0        # a receiver must accept a break this long (spec min)
MAB_MIN_NS = 8_000.0           # mark after break, receiver min
MAB_MAX_NS = 1_000_000.0       # a MAB longer than this is really an idle line, not a frame
SAMPLE = 0.5                   # sample each bit at its middle


class Bad(Exception):
    """The wire is not valid DMX512."""


def _runs(wire):
    """[(level, clocks), ...] run-length of the sampled wire."""
    out = []
    for s in wire:
        b = 1 if s else 0
        if out and out[-1][0] == b:
            out[-1][1] += 1
        else:
            out.append([b, 1])
    return out


def frames(wire):
    """Yield one frame (list of slot bytes, the start code first) for each BREAK/MAB found in the wire.
    Raises Bad on a malformed frame. A sender that drives nothing (an undriven pin read as a constant) makes
    no break and yields nothing."""
    if any(s is None for s in wire):
        raise Bad("the pin is not driven at every moment")
    n = len(wire)
    i = 0
    any_frame = False
    slot_clks = int(round(11 * BIT_NS / NS))        # a whole slot: 11 bits
    while i < n:
        i = _find_break(wire, i, n)                 # a low run at least BREAK_MIN long
        if i is None:
            break
        while i < n and not wire[i]:
            i += 1                                  # skip to the end of the break low
        mab0 = i                                    # MARK AFTER BREAK
        while i < n and wire[i]:
            i += 1
        if i >= n:
            raise Bad("the wire ended in the mark after break")
        mab = (i - mab0) * NS
        if mab < MAB_MIN_NS:
            raise Bad(f"mark after break too short: {mab:.0f} ns")
        if mab > MAB_MAX_NS:
            raise Bad(f"mark after break too long: {mab:.0f} ns")
        # i sits at the first slot's START bit (a falling edge). Read slots until the next break or the idle end.
        slots = []
        while i < n:
            if wire[i]:                             # a mark (high) between slots or before the next break
                j = i
                while j < n and wire[j]:
                    j += 1
                if j >= n:
                    break                           # trailing idle: the frame ends
                i = j                               # fall to the next falling edge
            # at a low: is it a start bit, or the next frame's break?
            run = i
            while run < n and not wire[run]:
                run += 1
            if (run - i) * NS >= BREAK_MIN_NS:
                break                               # a break's low: this frame ends, the next begins here
            slots.append(_slot(wire, i, n))
            i += slot_clks
        if not slots:
            raise Bad("a frame with no slots")
        any_frame = True
        yield slots
    if not any_frame:
        return


def _find_break(wire, i, n):
    """The index where the next BREAK (a low run at least BREAK_MIN long) begins, or None. A too-short low
    (a stray glitch, or a slot we have no break for) is skipped."""
    while i < n:
        while i < n and wire[i]:
            i += 1                                  # skip high
        if i >= n:
            return None
        low0 = i
        while i < n and not wire[i]:
            i += 1
        if (i - low0) * NS >= BREAK_MIN_NS:
            return low0
    return None


def _bit(wire, start_clk, k, n):
    """The level of data/framing bit k (0 = start bit), sampled at its middle."""
    idx = start_clk + int(round((k + SAMPLE) * BIT_NS / NS))
    if idx >= n:
        raise Bad("the wire ended inside a slot")
    return 1 if wire[idx] else 0


def _slot(wire, start_clk, n):
    """Read one async byte starting at its falling edge (start bit). Check framing, return the data byte."""
    if _bit(wire, start_clk, 0, n) != 0:
        raise Bad("a slot without a start bit")
    value = 0
    for k in range(8):
        if _bit(wire, start_clk, 1 + k, n):
            value |= 1 << k                         # LSB first
    for k in (9, 10):
        if _bit(wire, start_clk, k, n) != 1:
            raise Bad("a slot without its two stop bits")
    return value


def decode(wire):
    """The channels of the first complete frame: returns (start_code, [ch1, ch2, ...]). Raises Bad if none."""
    for slots in frames(wire):
        return slots[0], slots[1:]
    raise Bad("no DMX frame on the wire")


def channels(wire, want=None):
    """Just the channel bytes (no start code) of the first frame; padded/truncated to `want` if given."""
    _, ch = decode(wire)
    if want is not None:
        ch = (ch + [0] * want)[:want]
    return ch
