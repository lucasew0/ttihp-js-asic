"""From the phone's loudspeaker to the chip's pin, and what the chip makes of it, in numbers.

  python3 air.py noise SPEED FROM TO     messages with louder and louder noise: chip, chip without the capacitor, ggwave's own decoder
  python3 air.py echo SPEED FROM TO      in rooms with longer and longer echoes
  python3 air.py nothing SEED MINUTES    noise and sounds that are no message: does the chip hear one?"""

import os
import random
import subprocess
import sys

import numpy as np

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
from lib.needs import needs  # noqa: E402

GGTELL = os.environ.get("GGTELL", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ggtell"))
PROTOCOL = {"normal": 9, "fast": 10, "fastest": 11}
RATE = 48000


def ggtell():
    return needs(GGTELL, "ggwave as the phone: phone/ggtell.cpp says how to build it")


def phone(text, speed="normal"):
    """What ggwave sings for this text"""
    return np.frombuffer(subprocess.run([ggtell(), str(len(text)), str(PROTOCOL[speed])], input=text, capture_output=True, check=True).stdout, "<f4")


def ggwave(x, length):
    """The messages that ggwave's own decoder finds"""
    x = (0.4 * x / np.max(np.abs(x))).astype("f4")
    out = subprocess.run([ggtell(), str(length)], input=x.tobytes(), capture_output=True, check=True)
    return [bytes.fromhex(s) for s in out.stdout.decode().split()]


def room(x, r, noise=None, echo=None, late=None):
    """The sound at the microphone. `noise`: how many dB it is louder than the sound (white, 24 kHz wide). `echo`: (seconds until it has died away by 60 dB,
    dB by which all echoes together are louder than the direct sound). Begins `late` samples after the microphone is switched on"""
    late, loud = int(r.integers(2000, 10000)) if late is None else late, np.mean(x ** 2)
    if echo:
        t = np.arange(int(echo[0] * RATE)) / RATE
        h = r.normal(size=len(t)) * 10 ** (-3 * t / echo[0])
        x = np.concatenate([x, np.zeros(len(t))])
        n = len(x)
        x = x + 10 ** (echo[1] / 20) * np.fft.irfft(np.fft.rfft(x, 2 * n) * np.fft.rfft(h / np.sqrt(np.sum(h ** 2)), 2 * n), 2 * n)[:len(x)]
    x = np.concatenate([np.zeros(late), x, np.zeros(6000)])
    return x + r.normal(0, np.sqrt(loud * 10 ** (-60 / 10 if noise is None else noise / 10)), len(x))


def comparator(x, corner=4000.0):
    """Pressed or not, 48,000 times a second, after one resistor and one capacitor"""
    if not corner:
        return (x > 0).astype(int)
    a, y, out = 1 - np.exp(-2 * np.pi * corner / RATE), 0.0, np.empty(len(x))
    for i, v in enumerate(x.tolist()):
        y += a * (v - y)
        out[i] = y
    return (out > 0).astype(int)


def windows(level, speed="normal", first=0):
    """The tone that fits each window best, as the byte-engine works it out. The engine looks at every second level from `first` on"""
    b = level[first::2]
    size = 512 * {"normal": 3, "fast": 2, "fastest": 1}[speed]
    n, t = len(b) // size, np.arange(size)
    b, fit = b[:n * size].reshape(n, size), []
    for k in range(16):
        turn = (t * 128 * (24 + k)) & 0xFFFF
        fit.append(sum(abs((b != (((turn + q) & 0xFFFF) >> 15)).sum(1) - size // 2) for q in (0, 16384)))
    return np.argmax(fit, 0)


def mended(data, length):
    """The message, with at most one wrong byte put right, or None"""
    from sing import product, redundancy
    if redundancy(data[:length], len(data) - length) == data[length:]:
        return data[:length]
    signs, root = [], 1
    for _ in range(len(data) - length):
        v = 0
        for d in data:
            v = product(v, root) ^ d
        signs.append(v)
        root = product(root, 2)
    where = 1
    for k in reversed(range(len(data))):
        if all(product(a, where) == b for a, b in zip(signs, signs[1:])):
            data[k] ^= signs[0]
            return data[:length]
        where = product(where, 2)
    return None


def message(tones, length):
    """The messages in these windows"""
    from sing import ecc
    size, out, k = length + ecc(length), [], 0
    tones = [0] * (6 * size) + tones.tolist()
    k = 6 * size
    while k < len(tones):
        m = tones[k - 6 * size + 3:k + 1:3]
        data = mended([m[2 * j] | m[2 * j + 1] << 4 for j in range(size)], length)
        if data and not set(data) - set(b"0123456789ABCDEFabcdef"):
            out.append(bytes(data))
            tones[:k + 1] = [0] * (k + 1)
        k += 1
    return out


def some_text(r, words=None):
    return "".join(r.choice("0123456789ABCDEF") for _ in range(4 * (words or r.randint(1, 4)))).encode()


def study(what, speed, a, b):
    cases = [dict(noise=n) for n in (0, 6, 9, 12, 15, 18)] if what == "noise" else [dict(echo=(t, d), noise=-20) for t in (0.3, 0.6, 1.2) for d in (0, 6)]
    for c in cases:
        n = [0] * 5
        for k in range(a, b):
            text, r = some_text(random.Random(f"air/{k}")), np.random.default_rng(k)
            x = room(phone(text, speed), r, **c)
            for j, level in enumerate((comparator(x), comparator(x, None))):
                got = message(windows(level, speed), len(text))
                n[j] += text in got
                n[4] += any(g != text for g in got)
            n[2] += text in ggwave(x, len(text))
            n[3] += 1
        print(what, speed, c, "chip", n[0], "chip without a capacitor", n[1], "ggwave", n[2], "of", n[3], "chip: another message", n[4], sep="\t", flush=True)


def nothing(seed, minutes, seconds=20):
    """Hiss, whistling and the phone's own tones in a random order: nobody has sent anything, so every message is one too many"""
    times = np.arange(seconds * RATE) / RATE
    for kind in ("hiss", "whistling", "its tones"):
        heard = 0
        for k in range(minutes * 60 // seconds):
            r = np.random.default_rng([k, *seed.encode()])
            if kind == "hiss":
                x = r.normal(size=len(times))
            else:
                step = 0.1 if kind == "whistling" else 1024 / RATE * 3                          # as long as the phone holds a tone at its fastest
                pitch = r.uniform(300, 5000, int(seconds / step) + 1) if kind == "whistling" else (24 + r.integers(0, 16, int(seconds / step) + 1)) * RATE / 1024
                x = np.sin(2 * np.pi * np.cumsum(pitch[(times / step).astype(int)]) / RATE) + 0.1 * r.normal(size=len(times))
            tones = windows(comparator(x), "fastest")
            heard += sum(len(message(tones, n)) for n in (4, 8, 12, 16))
        print(f"{kind}, {minutes} min: {heard} messages that nobody has sent", flush=True)


if __name__ == "__main__":
    from answer import SPEEDS  # noqa: F401  (sets the paths)
    if sys.argv[1] == "nothing":
        nothing(sys.argv[2], int(sys.argv[3]))
        sys.exit()
    study(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
