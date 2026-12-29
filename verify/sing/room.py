"""Studies on the sound worked out in numbers (tests show that the Verilog makes the same, clock by clock).

  python3 room.py noise 0 40     messages 0 to 39: chip and perfect sender at the same noise
  python3 room.py clock 0 40     and a phone whose clock is off"""

import math
import random
import sys

import numpy as np
from ears import RATE, microphone, noisy, phone, speaker
from sing import edges, levels, tones

SNR = (-3, -5, -7, -9)


def perfect(data, speed="fastest"):
    """The same tones without steps, table or rounding: the phases like the chip's, 48,000 floats a second"""
    out, t, first = [np.zeros(7200)], 0, [2 * math.pi * ((i * i << 11) & 0xFFFF) / 65536 for i in range(16)]
    for bins, n in tones(data, speed):
        x = np.arange(t, t + n * 1024) / RATE
        out.append(sum(np.sin(2 * math.pi * (40 + b) * 46.875 * x + first[i]) for i, b in enumerate(bins)) / (4 if len(bins) == 16 else 1))
        t += n * 1024
    return np.concatenate([*out, np.zeros(7200)])


def pair(k, speed="fastest", clock=0.0):
    r = random.Random(f"sing/{k}")
    text = "".join(r.choice("0123456789ABCDEF") for _ in range(4 * r.randint(1, 8))).encode()
    e = edges(levels(text, speed))
    return text, microphone(e, e[-1], clock), perfect(text, speed)


def main(what, a, b):
    count = {}
    for k in range(int(a), int(b)):
        for speed in ("fastest", "normal")[:1 if what == "clock" else 2]:
            for off in (0, 1e-4, 1e-3, 3e-3, 1e-2) if what == "clock" else (0,):
                text, chip, ideal = pair(k, speed, off)
                for snr in (6,) if what == "clock" else SNR:
                    for name, x in (("chip", speaker(chip, 100, 1e5)), ("chip, small speaker", speaker(chip)), ("perfect", ideal))[:3 if not off else 2]:
                        got = phone(noisy(x, snr, np.random.default_rng([k, abs(snr)])))
                        c = count.setdefault((speed, off, snr, name), [0, 0, 0])
                        c[0] += 1
                        c[1] += got == [text]
                        c[2] += any(g != text for g in got)
    for key, c in sorted(count.items(), key=str):
        print(*key, "right", c[1], "of", c[0], "wrong", c[2], sep="\t")


if __name__ == "__main__":
    main(*sys.argv[1:])
