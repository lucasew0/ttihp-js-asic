"""A strict S/PDIF receiver. It is told nothing by the sender: it takes the edges of the pin in nanoseconds and holds them against IEC 60958-1
and -3 (consumer). `listen(wire)` returns what it heard, or raises `Bad` with the first reason.

What it asks for
- the pin is driven all the time once the first edge has come;
- one steady rate over the whole recording, within 1000 ppm of 32, 44.1 or 48 kHz (Level II);
- every edge at most a tenth of a half-cell beside that steady grid (a receiver has to stand 0.2 half-cells from end to end);
- biphase mark everywhere, and the three preambles only where they belong: channel 1 with M, or with B at the start of a block, then channel 2 with W;
- a block start in every 192nd frame, not earlier and not later;
- even parity in every subframe;
- a channel status that says what is true: consumer, PCM, the rate that was measured, left and right, and no more bits than it names."""

RATES = {32_000: 0b0011, 44_100: 0b0000, 48_000: 0b0010}         # the code in bits 24 to 27 of the channel status, bit 24 lowest
PPM, BESIDE, BLOCK = 1000, 0.1, 192
MARKS = {"11101000": "B", "11100010": "M", "11100100": "W"}      # after a low half-cell; after a high one everything is turned over


class Bad(Exception):
    pass


class Heard:
    """fs, ppm, peak (furthest edge beside the grid, in half-cells), frames [(left, right)] of 24 bits with sign, blocks [(left, right)] of 192 bits,
    starts (the frames with a block start), valid (share of samples marked as good), at (ns of the first half-cell of each frame)"""


def edges(wire):
    """[(ns, level)] from the first rising edge on. The pin may rest low or float before it."""
    out = []
    for t, v in wire:
        if not out and v != 1:
            continue
        if v is None:
            raise Bad(f"nobody drives the line at {t:.0f} ns")
        if out and v == out[-1][1]:
            continue
        out.append((t, v))
    if len(out) < 200:
        raise Bad("hardly any edges")
    return out


def grid(ev):
    """-> fs, ppm, peak, number of the half-cell at each edge"""
    times = [t for t, _ in ev]
    best = None
    for fs in RATES:
        unit = 1e9 / (fs * 128)
        k, cells = [0], [(b - a) / unit for a, b in zip(times, times[1:])]
        for c in cells:
            k.append(k[-1] + round(c))
        n, sk, st = len(k), sum(k), sum(times)
        slope = (n * sum(a * b for a, b in zip(k, times)) - sk * st) / (n * sum(a * a for a in k) - sk * sk)
        zero = (st - slope * sk) / n
        ppm = (unit / slope - 1) * 1e6
        peak = max(abs(t - zero - slope * a) for a, t in zip(k, times)) / unit
        if best is None or (peak > BESIDE, abs(ppm)) < (best[2] > BESIDE, abs(best[1])):
            best = fs, ppm, peak, k
    fs, ppm, peak, k = best
    if abs(ppm) > PPM:
        raise Bad(f"no rate of the standard, {ppm:.0f} ppm beside {fs}")
    if peak > BESIDE:
        raise Bad(f"an edge {peak:.2f} half-cells beside the grid")
    return best


def listen(wire, until=None, cut=False):
    """until: the end of the recording in ns; a line that fell silent before it is a fault. cut: the recording begins somewhere in the middle, so
    look for the first frame; otherwise the first edge has to be one."""
    ev = edges(wire[1:] if cut else wire)
    h = Heard()
    h.fs, h.ppm, h.peak, k = grid(ev)
    unit = 1e9 / (h.fs * 128)
    if until is not None and until - ev[-1][0] > 3.5 * unit:
        raise Bad("the line falls silent")
    bits = []
    for (_, v), a, b in zip(ev, k, k[1:]):
        if not 1 <= b - a <= 3:
            raise Bad(f"{b - a} equal half-cells in a row")
        bits += [v] * (b - a)
    start = {c: t for (t, _), c in zip(ev, k)}
    h.frames, h.at, h.starts, status, good, left, last, i = [], [], [], [], 0, None, 0, 0
    while cut and MARKS.get("".join(str(b ^ bits[i]) for b in bits[i + 1:i + 9]), "W") == "W":
        i += 1
        if i > 136:
            raise Bad("no frame begins")
    if cut:
        last, i = bits[i], i + 1
    while i + 64 <= len(bits):
        cells = [b ^ last for b in bits[i:i + 64]]
        mark = MARKS.get("".join(map(str, cells[:8])))
        want = "W" if left else "BM"
        if mark is None or mark not in want:
            raise Bad(f"half-cell {i}: {mark or 'no preamble'} where {want} belongs")
        data, was = [], cells[7]
        for a, b in zip(cells[8::2], cells[9::2]):
            if a == was:
                raise Bad(f"half-cell {i}: a bit without its edge")
            data.append(a ^ b)
            was = b
        if sum(data) & 1:
            raise Bad(f"half-cell {i}: parity")
        value = sum(b << n for n, b in enumerate(data[:24]))
        here = value - (value >> 23 << 24), data[26]
        good += not data[24]
        if mark != "W":
            left = here
            h.at.append(start.get(i))
            if mark == "B":
                h.starts.append(len(h.frames))
        else:
            h.frames.append((left[0], here[0]))
            status.append((left[1], here[1]))
            left = None
        last = bits[i + 63]
        i += 64
    if not h.starts or h.starts[0] >= BLOCK:
        raise Bad("no block start in the first 192 frames")
    for n in range(h.starts[0], len(h.frames)):
        if (n in h.starts) != ((n - h.starts[0]) % BLOCK == 0):
            raise Bad(f"block start {'missing' if n not in h.starts else 'too early'} at frame {n}, the first was at {h.starts[0]}")
    h.valid = good / (2 * len(h.frames) + bool(left))
    h.blocks = [tuple(sum(s[c] << j for j, s in enumerate(status[n:n + BLOCK])) for c in (0, 1)) for n in h.starts if n + BLOCK <= len(status)]
    for n, pair in enumerate(h.blocks):
        for c, word in enumerate(pair):
            check_status(word, h, c, [f[c] for f in h.frames[h.starts[n]:h.starts[n] + BLOCK]])
    return h


def check_status(word, h, c, samples):
    field = lambda at, n: word >> at & (1 << n) - 1
    if field(0, 2):
        raise Bad("channel status: not consumer, or not PCM")
    if field(6, 2):
        raise Bad("channel status: unknown mode")
    if field(20, 4) not in (0, c + 1):
        raise Bad(f"channel status: channel {field(20, 4)} on side {c + 1}")
    if field(24, 4) != RATES[h.fs]:
        raise Bad(f"channel status: another rate than the {h.fs} on the line")
    if field(28, 2) == 1 and abs(h.ppm) > 50:
        raise Bad("channel status: claims 50 ppm")
    most = 24 if field(32, 1) else 20
    length = {0: most, 1: most - 4, 2: most - 2, 4: most - 1, 5: most, 6: most - 3}.get(field(33, 3))
    if length is None or any(s & (1 << 24 - length) - 1 for s in samples):
        raise Bad("channel status: more bits than it says")
