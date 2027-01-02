"""The LENIENT FIRST judge for idea 137, for glow.py. strip.py is the strict receiver -- it knows three data sheets at
once (WS2812B, WS2812B-V5, SK6812), refuses a loose pin (this judge's levels() reads an undriven pin as low), checks
the low after each bit, groups anew at every rest and refuses a line that ends inside an LED. This one passes some of
those (see judge137.py in the review), so it is kept only as the simple check for glow.py's four fixed LEDs.

An independent WS2812B / NeoPixel receiver, written from the datasheet, sharing no code with glow.py.

It is handed the data wire sampled once per chip clock (so it knows nothing of the sender's divider) and judges
everything in NANOSECONDS against the WS2812B datasheet, so a sender that took its bit time from the wrong clock is
refused (the 129/133 trap). A bit is a high pulse then a low, 1.25 us in all; the high says the value:

    a 0 high  0.40 us   datasheet window 0.25 - 0.55 us
    a 1 high  0.80 us   datasheet window 0.65 - 0.95 us

A high between the windows (0.55 - 0.65 us) is ambiguous and refused. A low of 50 us or more latches the frame. Each
pixel is 24 bits, GREEN then RED then BLUE, MSB first; the first 24 bits are the first LED in the chain, and so on.

decode(levels) -> list of (g, r, b); flaws(levels) -> the reasons it is not a clean WS2812 frame (empty = clean).
"""

CLOCK = 60_000_000
NS = 1e9 / CLOCK

T0H = (250.0, 550.0)            # a 0's high, ns (0.40 us +-0.15)
T1H = (650.0, 950.0)            # a 1's high, ns (0.80 us +-0.15)
BIT_NS = 1250.0                 # a whole bit
BIT_TOL = 600.0                 # datasheet +-0.6 us on the period
RESET_NS = 50_000.0            # >= 50 us low latches the frame


def _runs(levels):
    """[(level, clocks)] from the per-clock samples; a level of None (undriven) is kept distinct."""
    out = []
    for v in levels:
        if out and out[-1][0] == v:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return [(v, n) for v, n in out]


def _segments(levels):
    """Drop the leading idle (low or undriven, before the first high) and return the rest [(level, ns)],
    keeping the trailing low -- that long low IS the latch. A level of None (undriven) is kept distinct."""
    runs = _runs(levels)
    while runs and runs[0][0] != 1:
        runs.pop(0)
    return [(v, n * NS) for v, n in runs]


def flaws(levels):
    """Every reason the wire is not a clean WS2812 frame; empty means clean."""
    out = []
    seg = _segments(levels)
    if any(v is None for v, _ in seg):            # undriven during the burst (the leading idle is already dropped)
        out.append("the pin is not always driven")
    # the burst must be whole bits: high, low, high, low, ...
    if not seg:
        return out + ["nothing on the wire"]
    if seg[0][0] != 1:
        out.append("a frame must start with a high")
    i, bits = 0, 0
    while i < len(seg):
        hv, hns = seg[i]
        if hv != 1:
            out.append(f"expected a high at bit {bits}")
            break
        lo = seg[i + 1] if i + 1 < len(seg) else None
        if lo is None:
            out.append("the last bit has no low")
            break
        lv, lns = lo
        if lv not in (0, None):
            out.append("a high must be followed by a low")
            break
        zero = T0H[0] <= hns <= T0H[1]
        one = T1H[0] <= hns <= T1H[1]
        if not (zero or one):
            out.append(f"high {hns:.0f} ns at bit {bits} is in neither window")
            break
        if lns >= RESET_NS:                       # a latch ends this run of bits
            if (bits + 1) % 24 != 0:
                out.append(f"a frame of {bits + 1} bits is not a whole number of pixels")
            bits = 0
        else:
            period = hns + lns
            if abs(period - BIT_NS) > BIT_TOL:
                out.append(f"bit {bits} is {period:.0f} ns, not ~1250")
                break
            bits += 1
        i += 2
    return out


def decode(levels):
    """The pixels on the wire, as (green, red, blue) per LED in the chain. Assumes flaws() is empty."""
    seg = _segments(levels)
    pixels, byte, nbit = [], 0, 0
    acc = []                                      # the 24-bit groups, flushed at a latch or at the end
    i = 0
    while i + 1 < len(seg):
        hns = seg[i][1]
        bit = 1 if T1H[0] <= hns <= T1H[1] else 0
        byte = (byte << 1) | bit
        nbit += 1
        if nbit == 8:
            acc.append(byte)
            byte, nbit = 0, 0
        i += 2
    for k in range(0, len(acc) - len(acc) % 3, 3):
        pixels.append((acc[k], acc[k + 1], acc[k + 2]))
    return pixels
