"""The chip with a wire on pin uio[0], and what a receiver near the overtone would get"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from radio import CLOCK, FAST, WIDTH, R, image  # noqa: E402  (first: it sets the paths)
from design import CHIP, TOP  # noqa: E402
from lib.board import Board  # noqa: E402

RATE = 250e3


class Sender(Board):
    def __init__(self, f0, **k):
        super().__init__(CHIP, TOP, uio_in=0xFF, ena=1)
        self.f0 = f0
        code, bits, whole, self.labels = image(f0, **k)
        self.words = len(code)
        self.write(R.SRAM_BASE, code + [0] * (512 - len(code)))
        self.write(0x4000, bits.words)
        self.write(R.eng(0, R.E_DIV_INT), [whole, 0])
        self.write(R.eng(0, R.E_START), [0, len(bits.words) - 1])       # and round and round
        self.write(R.glob(R.G_PINSEL), [R.pinsel(0, 0)])
        self.write(0x8090, [15, 0x1021, 0, 0, 0])
        self.write(R.glob(R.G_CTRL), 0x900 if FAST else 0x100)

    def send(self, data, most=0.5):
        """The clocks at which the pin changes, from the first word to the mailbox on until it is let go"""
        words = [len(data)] + [data[i] << 8 | (data[i + 1] if i + 1 < len(data) else 0) for i in range(0, len(data), 2)]
        for w in words:
            while self.read(R.glob(R.MBOX_STAT)) & 7 > 3:
                pass
            self.write(R.glob(R.MBOX), w)
        s, n, edges, seen, start = self.sim, 0, [], s_pin(self.sim), None
        while n < most * CLOCK:
            n += s.quiet(100_000)
            pin = s_pin(s)
            if pin != seen:
                if start is None:
                    start = n
                if pin[1] and pin[0] != seen[0]:
                    edges.append(n - start)
                if not pin[1]:
                    break
                seen = pin
        self.n += n
        self.before = start
        return np.array(edges)


def s_pin(s):
    return s.uio_out & 1, s.uio_oe & 1


def receive(edges, f0, offset=0.0):
    """The pin's signal as a radio tuned to N x 60 MHz + f0 + offset sees it: 250,000 complex samples a second. The copies of the spectrum differ
    from the one around f0 only in strength"""
    n = int(edges[-1]) + 2000
    d = np.zeros(n, np.int32)
    np.add.at(d, edges, 1)
    x = ((np.cumsum(d) & 1) * 2.0 - 1) * np.exp(-2j * np.pi * (f0 + offset) / CLOCK * np.arange(n))
    for k in (8, 6, 5):
        t = np.arange(8 * k + 1) - 4 * k
        h = np.hamming(8 * k + 1) * np.sinc(t / k)
        x = np.convolve(x, h / h.sum(), "same")[::k]
    return x


def receive_far(edges, f, falls=0.0, shaky=0.0, seed=0):
    """The same at `f` itself, say 903.9 MHz, straight from the times of the edges, without the thought of a copy: `falls` is how much later (s) the
    pin falls than it rises, `shaky` the clock's jitter (s). Also returns how strong it is beside the pin's whole swing of 1"""
    t = edges / CLOCK + np.random.default_rng(seed).normal(0, shaky, len(edges)) + np.where(np.arange(len(edges)) % 2, falls, 0)
    step = np.where(np.arange(len(edges)) % 2, -1.0, 1.0) * np.exp(-2j * np.pi * f * t) / (2j * np.pi * f)      # the spectrum of a step
    x = np.zeros(int(edges[-1]) + 2000, complex)
    np.add.at(x, edges, step * CLOCK)
    for k in (8, 6, 5):
        t = np.arange(8 * k + 1) - 4 * k
        h = np.hamming(8 * k + 1) * np.sinc(t / k)
        x = np.convolve(x, h / h.sum(), "same")[::k]
    strong = np.abs(x[100:-100]).mean()
    return x * 2 / np.pi / strong, 2 * strong


def coded(data, sf=7):
    """The places in the chirps, 0 to 2^sf - 1, for a message with header, checksum and code 4/5: written apart from the firmware"""
    def bit(v, i):
        return v >> i & 1
    white, half = 0xFF, []
    for b in data:
        half += [(b ^ white) & 15, (b ^ white) >> 4]
        white = white << 1 & 0xFF | bit(white, 7) ^ bit(white, 5) ^ bit(white, 4) ^ bit(white, 3)
    crc = 0
    for b in data[:-2]:
        crc ^= b << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x1021 * (crc >> 15)) & 0xFFFF
    crc ^= data[-1] | data[-2] << 8
    a, b, c = len(data) >> 4, len(data) & 15, 3
    check = [bit(a, 3) ^ bit(a, 2) ^ bit(a, 1) ^ bit(a, 0), bit(a, 3) ^ bit(b, 3) ^ bit(b, 2) ^ bit(b, 1) ^ bit(c, 0), bit(a, 2) ^ bit(b, 3) ^ bit(b, 0) ^ bit(c, 3) ^ bit(c, 1),
             bit(a, 1) ^ bit(b, 2) ^ bit(b, 0) ^ bit(c, 2) ^ bit(c, 1) ^ bit(c, 0), bit(a, 0) ^ bit(b, 1) ^ bit(c, 3) ^ bit(c, 2) ^ bit(c, 1) ^ bit(c, 0)]
    half = [a, b, c, check[0], int("".join(map(str, check[1:])), 2)] + half + [crc >> 4 * i & 15 for i in range(4)]
    out = []
    while half:
        rows, size = (8, sf - 2) if not out else (5, sf - 2 * (sf > 10))
        words = []
        for x in (half[:size] + [0] * size)[:size]:
            d = [bit(x, 0), bit(x, 1), bit(x, 2), bit(x, 3)]
            words.append(d + ([d[0] ^ d[1] ^ d[2], d[1] ^ d[2] ^ d[3], d[0] ^ d[1] ^ d[3], d[0] ^ d[2] ^ d[3]] if rows == 8 else [d[0] ^ d[1] ^ d[2] ^ d[3]]))
        half = half[size:]
        for i in range(rows):
            bits = [words[(i - j - 1) % size][i] for j in range(size)]
            bits += [sum(bits) % 2, 0] * (size < sf)
            v = int("".join(map(str, bits)), 2)
            for j in (1, 2, 4, 8):
                v ^= v >> j
            out.append((v + 1) % (1 << sf))
    return out


def perfect(data, sf=7, sync=0x34, preamble=8, late=0.0):
    """The same message from a sender with a perfect chirp, `late` in 1/125000 s, as strong as the pin's first overtone"""
    n, fine = 1 << sf, 16
    parts = [(1, 0, n)] * preamble + [(1, (sync >> 4) << 3, n), (1, (sync & 15) << 3, n), (-1, 0, n), (-1, 0, n), (-1, 0, n // 4)] + [(1, s, n) for s in coded(data, sf)]
    f = np.concatenate([(((np.arange(long * 2 * fine) + 0.5) / (2 * fine) + at) % n / n - 0.5) * WIDTH * up for up, at, long in parts])
    x = np.exp(2j * np.pi * np.cumsum(f) / (RATE * fine))
    power = (np.abs(x[:len(x) // fine * fine].reshape(-1, fine).mean(1)) ** 2).mean()
    x = np.concatenate([np.zeros(round(late * 2 * fine)), x])
    return 2 / np.pi / power ** 0.5 * x[:len(x) // fine * fine].reshape(-1, fine).mean(1)


def heard(x, sf=7, start=0.0):
    """Each symbol after the preamble, sync word and turn: (place in the chirp as a number with a fraction, share of its strength that is in the right place)"""
    n = 1 << sf
    k = np.arange(2 * n) / 2
    down = np.exp(-1j * np.pi * (k * k / n - k))
    first, out = round((12.25 * n + start) * 2), []
    for i in range(first, len(x) - 2 * n + 1, 2 * n):
        z = np.abs(np.fft.fft(x[i:i + 2 * n] * down, 32 * n)) ** 2
        z = z[:16 * n] + z[16 * n:]
        out.append((z.argmax() / 16, z.max() / (2 * n * (np.abs(x[i:i + 2 * n]) ** 2).sum())))
    return out


def noisy(x, snr, seed=0):
    """Silence around it, and noise: `snr` in dB within LoRa's 125 kHz"""
    r = np.random.default_rng(seed)
    x = np.concatenate([np.zeros(4000), x, np.zeros(8000)])
    power = 4 / np.pi ** 2 * 10 ** (-snr / 10) * 2              # the swing's first overtone, one side; noise fills twice the width
    return (x + np.sqrt(power / 2) * (r.standard_normal(len(x)) + 1j * r.standard_normal(len(x)))).astype(np.complex64)
