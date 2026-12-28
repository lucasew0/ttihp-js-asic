"""PS/2 keyboard and mouse frames on two open-drain lines, CLK and DATA.

The device always makes the clock, 10 to 16.7 kHz. A frame is start (0), eight data bits LSB
first, odd parity, stop (1). Device to host: data is valid at each falling edge of CLK. Host to
device: the host holds CLK low for 100 us, pulls DATA low as the start bit and releases CLK; it
then changes DATA after each falling edge, and the device pulls DATA low in the last clock (ACK).

So at the falling edges the line always reads start, data, parity, and then 1 from a device or
0 (its ACK) for a host's frame."""

from dataclasses import dataclass, field

CLK_NS = (60_000, 100_000)            # one period
PHASE_NS = (30_000, 50_000)           # each half of it
INHIBIT_NS = 100_000


def parity(byte):
    return 1 - bin(byte).count("1") % 2


def frame(byte):
    return [0] + [(byte >> i) & 1 for i in range(8)] + [parity(byte), 1]


@dataclass
class Received:
    byte: int
    from_host: bool
    start_ns: float
    errors: list = field(default_factory=list)


def unpack(bits):
    """Eleven bits as read at the falling edges to (byte, from_host, errors)."""
    byte = sum(b << i for i, b in enumerate(bits[1:9]))
    errors = []
    if bits[0]:
        errors.append("bad start bit")
    if bits[9] != parity(byte):
        errors.append("parity error")
    return byte, not bits[10], errors


def decode(wave):
    """All frames in a recorded (clk, data) waveform, with the clock's timing checked."""
    falls, rises, last = [], [], (1, 1)
    for t, (clk, data) in wave:
        if last[0] and not clk:
            falls.append((t, last[1]))        # the level that DATA had when CLK fell
        if clk and not last[0]:
            rises.append(t)
        last = (clk, data)
    out, i = [], 0
    while i < len(falls):
        if falls[i][1]:                        # DATA high: the host stopping the clock
            i += 1
            continue
        part = falls[i:i + 11]
        if len(part) < 11:
            out.append(Received(None, False, part[0][0], [f"only {len(part)} clocks"]))
            break
        byte, from_host, errors = unpack([b for _, b in part])
        for n, ((t0, _), (t1, _)) in enumerate(zip(part, part[1:])):
            low = min(t for t in rises if t > t0) - t0
            if not CLK_NS[0] <= t1 - t0 <= CLK_NS[1]:
                errors.append(f"clock {n} is {t1 - t0:.0f} ns long")
            if not (PHASE_NS[0] <= low <= PHASE_NS[1] and PHASE_NS[0] <= t1 - t0 - low <= PHASE_NS[1]):
                errors.append(f"clock {n} is low for {low:.0f} of {t1 - t0:.0f} ns")
        t0 = part[10][0]                                     # the last clock has no next one; it counts once CLK is seen to rise
        low = min((t - t0 for t in rises if t > t0), default=None)
        if low is not None and not PHASE_NS[0] <= low <= PHASE_NS[1]:
            errors.append(f"clock 10 is low for {low:.0f} ns")
        out.append(Received(byte, from_host, part[0][0], errors))
        i += 11
    return out


def waveform(byte, period_ns=80_000, start_ns=0.0):
    """A device's frame as (clk, data) edges."""
    out = []
    for i, b in enumerate(frame(byte)):
        t = start_ns + i * period_ns
        out += [(t, (1, b)), (t + period_ns / 4, (0, b)), (t + period_ns * 3 / 4, (1, b))]
    return out + [(start_ns + 11 * period_ns, (1, 1))]
