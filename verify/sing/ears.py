"""What a phone hears. The judge is ggwave itself (0.4.3, MIT licence, unchanged), with a small command line around it: raw 48,000 floats a second in, the
messages out. GGDEC names the program, ggdec.cpp says how to build it."""

import os
import subprocess
import sys

import numpy as np

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
from lib.needs import needs  # noqa: E402

GGDEC = os.environ.get("GGDEC", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ggdec"))
RATE = 48000


def microphone(edges, end, clock=0.0, silence=0.15):
    """The pin as 48,000 samples a second, without what lies above 20 kHz, as every sound card does it. `clock`: by how much the phone's clock is faster
    (0.001: a thousandth)"""
    step = 60e6 / RATE / 4 / (1 + clock)
    t0, n = edges[0] - silence * 60e6, int((edges[-1] - edges[0] + 2 * silence * 60e6) / step) // 4 * 4
    e = np.concatenate([[t0], np.asarray(edges, float), [max(end, edges[-1]) + silence * 60e6 + 1e6]])
    high = np.concatenate([[0], np.cumsum(np.diff(e) * (np.arange(len(e) - 1) % 2))])
    fine = np.diff(np.interp(t0 + step * np.arange(n + 1), e, high)) / step
    k = np.arange(-128, 129)
    low = np.sinc(k * 22 / 96) * np.hamming(257)
    return np.convolve(fine, low / low.sum(), "same")[::4]


def speaker(x, low=500.0, high=6000.0):
    """A small speaker and a cheap microphone: no direct voltage, little below `low`, little above `high` (one pole each)"""
    a, b, y, z, out = np.exp(-2 * np.pi * low / RATE), np.exp(-2 * np.pi * high / RATE), 0.0, 0.0, np.empty(len(x))
    last = x[0]
    for i, v in enumerate(x):
        y = a * (y + v - last)
        last = v
        z += (1 - b) * (y - z)
        out[i] = z
    return out


def noisy(x, snr, r):
    """White noise over the whole 24 kHz, `snr` dB below the sound (its power while it sounds)"""
    x = x - np.mean(x)
    loud = np.mean(x[RATE // 4:-RATE // 4] ** 2)
    return x + r.normal(0, np.sqrt(loud / 10 ** (snr / 10)), len(x))


def phone(x):
    """The messages that ggwave finds"""
    x = x - np.mean(x)
    x = (0.4 * x / np.max(np.abs(x))).astype("f4")
    out = subprocess.run([needs(GGDEC, "ggwave as the judge: sing/ggdec.cpp says how to build it")], input=x.tobytes(), capture_output=True, timeout=120)
    return [bytes.fromhex(s) for s in out.stdout.decode().split()]
