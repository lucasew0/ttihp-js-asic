"""A golden model of the NEC infrared-remote protocol, to judge the chip driving an IR LED.

NEC (used by a great many TV/appliance remotes) sends 32 bits as a gated 38 kHz carrier on one line:
a "mark" is a burst of carrier, a "space" is the carrier off. The bit is in the space length
(pulse-distance): a 0 is a 562.5 us mark then a 562.5 us space, a 1 is the same mark then a
1687.5 us space. A frame is a 9 ms leader mark, a 4.5 ms space, then 32 bits -- address, address
inverted, command, command inverted, each LSB first -- and a final 562.5 us mark to close the last bit.

Everything here is independent of the chip. build_frame()/decode() turn (address, command) into the
bit stream and back (with the two inverted-byte checks); segments() lays the frame out as (mark?, microseconds)
spans; modulate() turns that into a per-tick 0/1 waveform with the carrier actually toggling during a mark,
exactly what the chip drives. Receiver.demod() recovers the spans from such a waveform the way a real
receiver does -- a mark is where the line keeps toggling -- and judge() holds the data-sheet's timing and
carrier windows. US_TICK is microseconds per chip tick (1.0 at the usual divider)."""

# NEC standard timing, in microseconds
LEAD_MARK, LEAD_SPACE = 9000.0, 4500.0
BURST = 562.5                      # the mark of every bit, and the closing mark
ZERO_SPACE, ONE_SPACE = 562.5, 1687.5
FC = 38000.0                       # carrier, Hz
TOL = 0.25                         # fractional tolerance on a span
CARRIER_TOL = 0.06                 # fractional tolerance on the carrier period


def build_frame(address, command):
    """The 32 logical bits, LSB first: address, ~address, command, ~command."""
    assert 0 <= address <= 255 and 0 <= command <= 255
    bytes_ = [address, address ^ 0xFF, command, command ^ 0xFF]
    bits = []
    for b in bytes_:
        for k in range(8):
            bits.append((b >> k) & 1)
    return bits


def decode(bits):
    """(address, command) if the 32 bits are a well-formed NEC frame (both inverted checks hold), else None."""
    if len(bits) != 32:
        return None
    vals = []
    for i in range(4):
        v = 0
        for k in range(8):
            v |= bits[i * 8 + k] << k
        vals.append(v)
    addr, naddr, cmd, ncmd = vals
    if addr ^ naddr != 0xFF or cmd ^ ncmd != 0xFF:
        return None
    return addr, cmd


def segments(bits):
    """The frame as (is_mark, microseconds) spans: leader, each bit's mark+space, closing mark."""
    segs = [(True, LEAD_MARK), (False, LEAD_SPACE)]
    for b in bits:
        segs.append((True, BURST))
        segs.append((False, ONE_SPACE if b else ZERO_SPACE))
    segs.append((True, BURST))
    return segs


def modulate(segs, us_tick=1.0, fc=FC):
    """Per-tick 0/1 samples: during a mark the line toggles at fc, during a space it is 0."""
    half = max(1, round(1e6 / fc / 2 / us_tick))       # ticks per carrier half-period
    out = []
    phase_hi, phase_n = True, 0
    for is_mark, us in segs:
        n = max(1, round(us / us_tick))
        if is_mark:
            for _ in range(n):
                out.append(1 if phase_hi else 0)
                phase_n += 1
                if phase_n >= half:
                    phase_hi, phase_n = not phase_hi, 0
        else:
            out.extend([0] * n)
            phase_hi, phase_n = True, 0                 # a fresh burst starts high
    return out


class Receiver:
    """Demodulate a gated-carrier waveform back to spans, then to bits -- as an independent IR receiver would."""

    def __init__(self, us_tick=1.0, fc=FC):
        self.us_tick = us_tick
        self.gap = round(1e6 / fc / us_tick) * 2        # a mark is dead no longer than ~2 carrier periods

    def demod(self, samples):
        """[(is_mark, microseconds)] recovered from the 0/1 waveform."""
        # rising/falling edges; a mark is a stretch whose edges never fall silent for more than `gap` ticks
        n = len(samples)
        i = 0
        spans = []
        while i < n:
            if samples[i]:
                # a mark: extend while a transition happens at least every `gap` ticks
                j, last_edge = i, i
                prev = samples[i]
                while j < n and (j - last_edge) <= self.gap:
                    if samples[j] != prev:
                        last_edge, prev = j, samples[j]
                    j += 1
                end = last_edge + 1                      # the mark ends at its last carrier edge
                spans.append((True, (end - i) * self.us_tick))
                i = end
            else:
                j = i
                while j < n and not samples[j]:
                    j += 1
                if j < n:                                # trailing silence is not a span
                    spans.append((False, (j - i) * self.us_tick))
                i = j
        return spans

    def to_bits(self, spans):
        """Spans -> 32 bits, or None if the leader or the pulse-distance shape is wrong."""
        def near(x, target):
            return abs(x - target) <= TOL * target
        if spans and not spans[0][0]:                 # skip a leading idle gap before the frame
            spans = spans[1:]
        if len(spans) < 2 or not (spans[0][0] and near(spans[0][1], LEAD_MARK)):
            return None
        if spans[1][0] or not near(spans[1][1], LEAD_SPACE):
            return None
        bits, k = [], 2
        while k + 1 < len(spans):
            mark, mus = spans[k]
            space, sus = spans[k + 1]
            if not mark or space:
                return None
            if not near(mus, BURST):
                return None
            if near(sus, ZERO_SPACE):
                bits.append(0)
            elif near(sus, ONE_SPACE):
                bits.append(1)
            else:
                return None
            k += 2
        # a closing mark should remain
        if k >= len(spans) or not spans[k][0] or not near(spans[k][1], BURST):
            return None
        return bits if len(bits) == 32 else None

    def receive(self, samples):
        """The whole chain: waveform -> (address, command) or None."""
        bits = self.to_bits(self.demod(samples))
        return decode(bits) if bits is not None else None


def carrier_periods_ok(samples, us_tick=1.0, fc=FC):
    """Every run of carrier toggles has a half-period within tolerance of 1/(2 fc)."""
    want = 1e6 / fc / 2 / us_tick
    run, last = [], None
    for i in range(1, len(samples)):
        if samples[i] != samples[i - 1]:
            if last is not None and (i - last) <= want * 3:     # skip the long gaps between bursts
                run.append(i - last)
            last = i
    if not run:
        return False
    # a gated carrier leaves at most one partial half-period per burst, so judge by the bulk, not every edge
    good = sum(abs(p - want) <= CARRIER_TOL * want for p in run)
    return good / len(run) >= 0.9


def judge(samples, us_tick=1.0, fc=FC):
    """A list of complaints; empty if the waveform is a clean NEC frame by the standard's windows."""
    bad = []
    if not carrier_periods_ok(samples, us_tick, fc):
        bad.append("carrier out of the 38 kHz window")
    spans = Receiver(us_tick, fc).demod(samples)
    while spans and not spans[0][0]:                  # skip a leading idle gap before the frame
        spans = spans[1:]
    if len(spans) < 2:
        bad.append("no marks")
        return bad

    def near(x, target):
        return abs(x - target) <= TOL * target
    if not (spans[0][0] and near(spans[0][1], LEAD_MARK) and not spans[1][0] and near(spans[1][1], LEAD_SPACE)):
        bad.append("leader not 9 ms + 4.5 ms")
    for is_mark, us in spans[2:]:
        if is_mark and not near(us, BURST):
            bad.append(f"mark {us:.0f} us not a 562 us burst")
        if not is_mark and not (near(us, ZERO_SPACE) or near(us, ONE_SPACE)):
            bad.append(f"space {us:.0f} us is neither a 0 nor a 1")
    return bad
