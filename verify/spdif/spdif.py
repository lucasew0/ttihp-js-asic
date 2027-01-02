"""S/PDIF (IEC 60958 consumer, the optical/coax digital-audio link) -- the protocol and an INDEPENDENT receiver.

A real S/PDIF line carries no separate clock. The bits are biphase-mark coded (BMC): there is a transition at
every half-cell (cell) boundary, and an extra transition in the middle of a cell for a 1. A receiver recovers the
clock from those transitions. Three preambles -- B (block + channel A), M (channel A), W (channel B) -- deliberately
BREAK the BMC rule with runs of three equal half-cells, which can occur nowhere else, so the receiver finds the
subframe boundaries by them. Each subframe is 32 slots (bits): 0-3 the preamble, 4-27 a 24-bit sample (LSB first,
MSB in slot 27), 28 V (validity), 29 U (user), 30 C (channel status), 31 P (even parity over slots 4..31). A frame is
two subframes (channel A then B); 192 frames are a block, over which the C bits form a 192-bit channel-status word.

This is the FIRST version's judge, and it is lenient: it checks the line code, the rate (within 6 %), the preambles
and parity, but NOT where the block start stands or that the channel status tells the truth. receiver.py (idea 135's
faithful version) is the strict receiver -- rate within 1000 ppm, edges within 0.1 half-cell, a block start every
192nd frame and nowhere else, and a channel status that agrees with the line. Use receiver.py to judge a real signal.

The decoder here is written from that description alone, to JUDGE a waveform some other thing produced. It is given
the pin sampled once per CHIP CLOCK (60 MHz) -- the real thing a 60 MHz part puts out -- recovers the half-cell unit
from the waveform itself, and checks that unit is a real S/PDIF rate in NANOSECONDS (so a design that set its rate
from the wrong clock is caught, not waved through). It does not share code with any sender. Sim only: an ideal
two-level pin, no transformer/optical front-end, no jitter or cable.
"""

CLOCK = 60_000_000

# half-cell (biphase "cell") rate = frames/s * 64 slots * 2 = fs * 128. For 48 kHz that is 6.144 MHz, and a half-cell
# is exactly 60e6 / 6.144e6 = 9.765625 chip clocks. The three consumer rates and their nominal half-cell, in ns:
RATES = {32_000: None, 44_100: None, 48_000: None}
RATES = {fs: 1e9 / (fs * 128) for fs in RATES}                 # {32000: 244.1 ns, 44100: 177.2 ns, 48000: 162.76 ns}

# Preamble half-cell levels when the previous half-cell was 0 (complement them when it was 1). Each breaks BMC with a
# run of three. B = block start + channel A; M = channel A; W = channel B. (AES3/IEC 60958 names Z, X, Y.)
PREAMBLE = {"B": (1, 1, 1, 0, 1, 0, 0, 0),
            "M": (1, 1, 1, 0, 0, 0, 1, 0),
            "W": (1, 1, 1, 0, 0, 1, 0, 0)}

SLOTS = 32
BLOCK = 192                                                    # frames per channel-status block


class Bad(Exception):
    """The waveform is not legal S/PDIF."""


# ---- the sender's job, written once so the test can build a waveform; NOT used by the decoder ----------------------

def bmc_bit(bit, lvl):
    """One data bit as two half-cell levels, given the last level. A boundary transition always; a mid one for a 1."""
    a = lvl ^ 1                                                # every cell starts with a transition
    b = a ^ (bit & 1)                                          # a 1 transitions again in the middle
    return (a, b), b


def subframe_cells(pre, data28, lvl):
    """64 half-cell levels for one subframe: an 8-cell preamble (matched to the running level) then 28 BMC data bits.
    data28 is slots 4..31 as bits (the last is parity). Returns (cells, new_lvl)."""
    p = PREAMBLE[pre]
    if lvl:                                                    # the table is for a preceding 0; invert after a 1
        p = tuple(c ^ 1 for c in p)
    cells = list(p)
    lvl = p[-1]
    for bit in data28:
        (a, b), lvl = bmc_bit(bit, lvl)
        cells += [a, b]
    return cells, lvl


def parity(data):
    """The parity bit that makes slots 4..31 carry an even number of ones (data is slots 4..30)."""
    return sum(data) & 1


def sample_bits(sample, width=16):
    """A signed sample as slots 4..27: LSB first, MSB in slot 27. A width-bit sample sits in the top of the 24."""
    v = sample & ((1 << width) - 1)
    hi = [(v >> i) & 1 for i in range(width)]                  # LSB..MSB
    return [0] * (24 - width) + hi                             # slots 4..(4+24); aux slots below the sample are 0


def data28(sample, v, u, c, width=16):
    d = sample_bits(sample, width) + [v & 1, u & 1, c & 1]     # slots 4..30
    return d + [parity(d)]                                     # + slot 31 parity


# ---- the receiver: the independent judge -------------------------------------------------------------------------

def runs(levels):
    """The pin, sampled per chip clock, as (level, length_in_clocks) runs."""
    out = []
    for x in levels:
        if out and out[-1][0] == x:
            out[-1][1] += 1
        else:
            out.append([x, 1])
    return [(lv, n) for lv, n in out]


def half_cell_unit(rs):
    """Recover the half-cell length in clocks from the shortest runs (a BMC run is 1, 2 or 3 of them)."""
    short = sorted(n for _, n in rs)[: max(4, len(rs) // 4)]   # the shortest quarter are one-cell runs
    return sum(short) / len(short)


def check_rate(unit_clocks):
    """unit_clocks is the measured half-cell. Return (fs, ns). Raise if it is no S/PDIF rate -- this is the net that a
    sender which took its timing from the wrong clock falls into, judged in ns against the real 60 MHz part."""
    ns = unit_clocks * 1e9 / CLOCK
    for fs, nom in RATES.items():
        if abs(ns - nom) <= 0.06 * nom:                        # 6 %: generous for recovery, far tighter than a clock slip
            return fs, ns
    raise Bad(f"half-cell {ns:.1f} ns is no S/PDIF rate (want ~{', '.join(f'{v:.0f}' for v in RATES.values())} ns)")


def cells(levels):
    """The waveform as a flat list of half-cell levels, with the recovered unit. Each run is round(len/unit) cells. A
    long low run at the very start or end is idle (the pin before the first word / after the last) and is trimmed; any
    other run of four or more cannot happen in S/PDIF and is left in to be caught."""
    rs = runs(levels)
    unit = half_cell_unit(rs)
    fs, ns = check_rate(unit)
    ncells = [max(1, round(n / unit)) for _, n in rs]
    lo, hi = 0, len(rs)
    if ncells and ncells[0] > 3 and rs[0][0] == 0:            # leading idle low
        lo = 1
    if hi - 1 > lo and ncells[-1] > 3 and rs[-1][0] == 0:     # trailing idle low
        hi -= 1
    rs, ncells = rs[lo:hi], ncells[lo:hi]
    flat = []
    for (lv, _), k in zip(rs, ncells):
        flat += [lv] * k
    return flat, ncells, unit, fs


def match_preamble(eight):
    """Which preamble these 8 half-cells are, or None. Tries both polarities."""
    t = tuple(eight)
    for name, pat in PREAMBLE.items():
        if t == pat or t == tuple(c ^ 1 for c in pat):
            return name
    return None


def decode_subframe(flat, i):
    """Decode one subframe starting at half-cell i: (preamble, sample, v, u, c, ok_parity, next_i). Raises on a
    malformed cell stream."""
    if i + 2 * SLOTS > len(flat):
        raise Bad("short subframe")
    pre = match_preamble(flat[i:i + 8])
    if pre is None:
        raise Bad("no preamble at a subframe boundary")
    j = i + 8
    bits = []
    for _ in range(SLOTS - 4):                                 # slots 4..31, two half-cells each
        a, b = flat[j], flat[j + 1]
        if a == flat[j - 1]:                                   # a slot must open with a boundary transition
            raise Bad("missing boundary transition (not BMC)")
        bits.append(a ^ b)                                     # a mid transition is a 1
        j += 2
    field = sum(bit << k for k, bit in enumerate(bits[:24]))   # the whole 24-bit audio field (MSB in slot 27)
    v, u, c = bits[24], bits[25], bits[26]
    ok = (sum(bits) & 1) == 0                                  # slots 4..31 even -> parity holds
    return pre, field, v, u, c, ok, j


def sample_of(field, width=16):
    """The width-bit sample out of the 24-bit audio field (the sample occupies the top bits, MSB in slot 27)."""
    return field >> (24 - width)


def decode(levels, want_frames=None):
    """Decode a pin waveform into frames. Returns dict(fs, frames=[(Asample,Bsample), ...], cstat=[bits per channel],
    parity_ok, preambles). Raises Bad on anything illegal. Clock is recovered and checked against a real rate in ns."""
    flat, lengths, unit, fs = cells(levels)
    if max(lengths) > 3:
        raise Bad(f"a run of {max(lengths)} half-cells (BMC allows at most 3, only in a preamble)")
    # start at the first preamble
    i = next((k for k in range(len(flat) - 8) if match_preamble(flat[k:k + 8])), None)
    if i is None:
        raise Bad("no preamble found")
    frames, cstat_a, cstat_b, preambles, par_ok = [], [], [], [], True
    a_field = None
    while i + 2 * SLOTS <= len(flat):
        pre, field, v, u, c, ok, i = decode_subframe(flat, i)
        preambles.append(pre)
        par_ok = par_ok and ok
        if pre in ("B", "M"):                                  # channel A
            a_field = field
            cstat_a.append(c)
        else:                                                  # W, channel B
            frames.append((a_field, field))
            cstat_b.append(c)
        if want_frames and len(frames) >= want_frames:
            break
    return dict(fs=fs, unit=unit, frames=frames, cstat_a=cstat_a, cstat_b=cstat_b,
                parity_ok=par_ok, preambles=preambles)


def flaws(levels):
    """Everything wrong with a waveform, as a list (empty = clean). A legality check beside decode()."""
    bad = []
    try:
        flat, lengths, _unit, _fs = cells(levels)
    except Bad as e:
        return [str(e)]
    if max(lengths) > 3:
        bad.append("run longer than three half-cells")
    # DC balance: biphase mark + these preambles are DC-free, so over any whole subframe the highs and lows match.
    i = next((k for k in range(len(flat) - 8) if match_preamble(flat[k:k + 8])), None)
    if i is None:
        return bad + ["no preamble"]
    seq = []
    while i + 2 * SLOTS <= len(flat):
        block = flat[i:i + 2 * SLOTS]
        if sum(block) * 2 != len(block):
            bad.append("a subframe is not DC-balanced")
        try:
            pre, *_rest, ok, i = decode_subframe(flat, i)
        except Bad as e:
            bad.append(str(e))
            break
        seq.append(pre)
        if not ok:
            bad.append("parity fails in a subframe")
    # preamble order: B only at a block start, then channel A (M) / channel B (W) alternate
    for k in range(1, len(seq)):
        if seq[k] == "W" and seq[k - 1] not in ("B", "M"):
            bad.append("channel B preamble not after channel A")
        if seq[k] in ("B", "M") and seq[k - 1] != "W":
            bad.append("channel A preamble not after channel B")
    return bad
