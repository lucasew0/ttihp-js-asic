"""python radio/study.py [--sf 7] [--count N] [--seed S] [--jobs J] [--snr 20 0 -5 ...]        random messages from the chip, through noise, to an independent receiver

Needs LORA_PYTHON (see judge.py). Beside the chip a perfect sender with the same messages and the same noise.
  --without   controls: moment, carry"""

import argparse
import multiprocessing
import os
import random
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from air import Sender, noisy, perfect, receive  # noqa: E402
from radio import LONGEST  # noqa: E402

PLACES = 3.9e6, 4.1e6, 7.9e6, 8.1e6, 13.92e6, 14.9e6           # 903.9 to 914.9 MHz with the 15th copy, 433.92 with the 7th
WITHOUT = {"moment": ("        li   r4, NEAR\n", "        ldi  r4, STEP\n"),       # sees a jump too late to set it on time, by up to 2 us
           "carry": ("        add  r4, r5\n", "        nop\n")}                # what rounding leaves is forgotten
PYTHON = os.environ.get("LORA_PYTHON")


def message(r, sf):
    return bytes(r.randrange(256) for _ in range(r.randrange(2, LONGEST + 1 if sf < 9 else 25)))


def one(job):
    sf, seed, without = job
    r = random.Random(f"radio{sf}-{seed}")
    f0, data = r.choice(PLACES), message(r, sf)
    chip = Sender(f0, sf=sf, change=(WITHOUT[without],) if without else ())
    off = r.uniform(-8e3, 8e3)                                  # the two crystals
    late = r.randrange(480)                                     # clocks: when between two samples of the receiver it begins
    n = receive(chip.send(data, 0.15 * 2 ** (sf - 7)) + late, f0, off)
    p = perfect(data, sf, late=late / 480)
    return data, n, p * np.exp(-2j * np.pi * off / 250e3 * np.arange(len(p)))


def judge(sf, signals):
    """What the independent receiver makes of each"""
    with tempfile.TemporaryDirectory() as d:
        names = [os.path.join(d, str(i)) for i in range(len(signals))]
        for n, x in zip(names, signals):
            x.astype(np.complex64).tofile(n)
        out = "".join(subprocess.run([PYTHON, os.path.join(HERE, "judge.py"), str(sf), *names[i:i + 20]], capture_output=True, text=True).stdout
                      for i in range(0, len(names), 20))        # it does not live through many files
    got = {w[1]: bytes.fromhex(w[2]) if len(w) > 2 else b"" for w in (line.split() for line in out.splitlines()) if w and w[0] == "RECEIVED"}
    return [got[n] for n in names]


def ears(job):
    return judge(*job)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sf", type=int, default=7)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--snr", type=float, nargs="+", default=[20])
    ap.add_argument("--noises", type=int, default=1, help="different noises for each message")
    ap.add_argument("--without", choices=WITHOUT)
    a = ap.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        runs = pool.map(one, [(a.sf, a.seed + i, a.without) for i in range(a.count)], 1)
        for snr in a.snr:
            for who, k in ("chip", 1), ("perfect sender", 2):
                x = [noisy(run[k], snr, 1000 * a.seed + 100 * j + i) for j in range(a.noises) for i, run in enumerate(runs)]
                got = sum(pool.map(ears, [(a.sf, x[i::a.jobs]) for i in range(a.jobs)]), [])
                want = sum(([run[0] for run in runs * a.noises][i::a.jobs] for i in range(a.jobs)), [])
                print(f"SF{a.sf}, {snr:+.1f} dB, {who}: {sum(g == w for g, w in zip(got, want))} of {len(want)}", flush=True)


if __name__ == "__main__":
    main()
