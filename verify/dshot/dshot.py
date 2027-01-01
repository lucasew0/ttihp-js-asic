"""An independent golden model of DShot, the digital drone-ESC protocol (Betaflight/BLHeli).

A DShot frame is 16 bits, most significant first: an 11-bit throttle value, a 1-bit telemetry
request, and a 4-bit CRC. Each bit is sent as a pulse of fixed period whose HIGH time encodes the
bit -- about 3/8 of the period for a 0, about 3/4 for a 1 -- so the line is self-clocked and needs no
separate clock wire. DShot150/300/600/1200 differ only in the period. This model is the reference the
chip is judged against: it builds frames, lays out their waveform, and reads a waveform back with the
data-sheet windows. No chip here.

Throttle: 0 is the disarmed idle, 1..47 are commands (beep, reverse, save, ...), 48..2047 are real
throttle. The CRC is the xor of the three nibbles of the 12-bit (throttle<<1 | telemetry) value;
bidirectional DShot inverts it (the ESC then talks back on the same wire -- not modelled here).
"""

THROTTLE_MIN = 48          # 1..47 are commands, 48..2047 are throttle
MAX = 2047

# DShot600 at 60 MHz: bit period 1667 ns = 100 clocks; data-sheet high times 625 ns / 1250 ns.
PERIOD, T0H, T1H = 100, 37, 75


def crc(value, bidir=False):
    """The 4-bit CRC of a 12-bit value (throttle<<1 | telemetry)."""
    cs = value ^ (value >> 4) ^ (value >> 8)
    return (~cs & 0xF) if bidir else (cs & 0xF)


def frame(throttle, telemetry=0, bidir=False):
    """The 16-bit frame for a throttle (0..2047) and a telemetry-request bit."""
    assert 0 <= throttle <= MAX and telemetry in (0, 1)
    value = (throttle << 1) | telemetry
    return (value << 4) | crc(value, bidir)


def decode(frame16, bidir=False):
    """Pull a 16-bit frame apart and check its CRC."""
    value, got = frame16 >> 4, frame16 & 0xF
    return {"throttle": value >> 1, "telemetry": value & 1,
            "value": value, "crc": got, "crc_ok": got == crc(value, bidir)}


def wave(frame16, period=PERIOD, t0h=T0H, t1h=T1H):
    """The line level at each clock for one frame: 16 pulses, most significant bit first."""
    out = []
    for i in range(15, -1, -1):
        high = t1h if (frame16 >> i) & 1 else t0h
        out += [1] * high + [0] * (period - high)
    return out


def edges(levels):
    """Rising edges (indices where the level goes 0->1) and the matching falling edge after each."""
    rises, falls = [], []
    for i in range(1, len(levels)):
        if levels[i] and not levels[i - 1]:
            rises.append(i)
        elif not levels[i] and levels[i - 1]:
            falls.append(i)
    return rises, falls


def read(levels, bidir=False):
    """Read a captured waveform back to a frame and check it -- what a real DShot receiver does.

    It finds the sixteen pulses, takes the bit period from how far apart their rising edges are, and
    calls a bit a 1 when its high time is more than half the period. No fixed clock rate is assumed,
    so it reads the nominal model's waveform and the chip's slightly slower one alike. Returns None if
    there are not sixteen whole pulses."""
    rises, falls = edges([0] + list(levels))           # a leading low, so a bit-0 that starts high still has a rising edge
    if len(rises) < 16:
        return None
    rises = rises[:16]
    gaps = [b - a for a, b in zip(rises, rises[1:])]    # fifteen rising-to-rising periods
    period = sorted(gaps)[len(gaps) // 2]               # median, robust to the idle after the last bit
    bits = 0
    for r in rises:
        fall = next((f for f in falls if f > r), r + period)
        high = fall - r
        bits = (bits << 1) | (1 if high * 2 > period else 0)
    return decode(bits, bidir)


def _selftest():
    # CRC round-trips and the disarmed frame is all zero
    assert frame(0, 0) == 0
    for thr in (0, 1, 47, 48, 1000, 2047):
        for tel in (0, 1):
            for bd in (False, True):
                f = frame(thr, tel, bd)
                d = decode(f, bd)
                assert d["crc_ok"] and d["throttle"] == thr and d["telemetry"] == tel, (thr, tel, bd)
    # normal and bidirectional CRC differ by exactly the four low bits
    assert (frame(1000, 0, False) ^ frame(1000, 0, True)) == 0xF
    # a waveform of a frame reads back to the same frame (including throttle 0 = all-zero bits)
    for thr in (0, 1, 48, 1000, 2047):
        for bd in (False, True):
            assert read(wave(frame(thr, 0, bd)), bd) == decode(frame(thr, 0, bd), bd), thr
    # a flipped CRC nibble is caught
    bad = frame(1000) ^ 0x1
    assert not decode(bad)["crc_ok"]
    print("dshot golden ok")


if __name__ == "__main__":
    _selftest()
