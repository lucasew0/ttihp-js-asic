"""Helpers shared by the line models: clock error, edge jitter and CRC."""

import random


def crc_bits(bits, width, poly, init):
    """Plain CRC register, most significant bit first, over an iterable of bits."""
    reg, top, mask = init, 1 << (width - 1), (1 << width) - 1
    for b in bits:
        fb = bool(reg & top) ^ bool(b)
        reg = (reg << 1) & mask
        if fb:
            reg ^= poly
    return reg


def lsb_first(data):
    return [(byte >> i) & 1 for byte in data for i in range(8)]


def from_lsb_first(bits):
    return bytes(sum(b << i for i, b in enumerate(bits[n:n + 8])) for n in range(0, len(bits) - 7, 8))


def msb_first(value, width):
    return [(value >> i) & 1 for i in range(width - 1, -1, -1)]


def to_int(bits):
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def edges(symbols, period_ns, start_ns=0.0, ppm=0.0, jitter_ns=0.0, seed=0):
    """Levels, one per period, to a waveform with the sender's clock error and edge jitter.

    A positive `ppm` is a fast sender (short bits). Each edge moves by a uniform random amount in
    +-jitter_ns around its ideal place, so jitter does not add up along the frame."""
    rng = random.Random(seed)
    period = period_ns / (1 + ppm * 1e-6)
    out, last = [], None
    for i, level in enumerate(symbols):
        if level != last:
            j = rng.uniform(-jitter_ns, jitter_ns) if out else 0.0
            out.append((start_ns + i * period + j, level))
            last = level
    return out


def clean(wave):
    """Drop repeated levels."""
    out = []
    for t, v in wave:
        if not out or out[-1][1] != v:
            out.append((t, v))
    return out
