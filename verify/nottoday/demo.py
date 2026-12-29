"""A motion sensor that loses its power, forgets or hangs while a program reads it: with and without the chip.

    python3 demo.py [failures per kind]"""
import concurrent.futures
import os
import random
import sys

import campaign
import golden
import lib

CANARY = (0x1F, 0xA5)           # the motion threshold: this program does not use it
DRIVER = [("w", 0x68, [0x6B, 0x80]), (".",), ("p", 60000),                       # reset
          ("w", 0x68, [0x6B, 0x01]), (".",), ("w", 0x68, [0x19, 7]), (".",),     # wake up, sample rate
          ("w", 0x68, [0x1A, 3]), (".",), ("w", 0x68, [0x1B, 0x18, 0x10]), (".",),       # filter, ranges
          ("w", 0x68, [0x75]), ("r", 0x68, 1), (".",)]                           # who are you?
POLLS = 12
POLL = [("w", 0x68, [0x3B]), ("r", 0x68, 14), (".",), ("p", 6000)]
SCRIPT = DRIVER + POLL * POLLS


def sensor():
    class Planted(golden.Motion):
        def planted(self):
            self.reg[CANARY[0]] = CANARY[1]
    g = Planted(7, reset=(0x6B, 0x80))
    g.planted()
    return g


def work(a):
    direct, kills, *script = a
    o = dict(type=3, seed=7, resetreg=0x6B, resetval=0x80, dip=2000, direct=direct, limit=40000000, jump=bool(kills), endpause=0 if direct else 2000000)
    im = lib.chips.image("combined", canary=CANARY, beat=4, reset=0x6B80)
    return lib.run(lib.build(), im, script[0] if script else SCRIPT, kills, **o)


def main():
    n = int(sys.argv[1]) if sys.argv[1:] else 12
    lib.build()
    g = sensor()
    want = golden.transcript(g, SCRIPT)
    good = want[0].split("w++r+")[-1]
    rng = random.Random(3)
    with concurrent.futures.ProcessPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex:
        healthy = [work((d, []))[0] for d in (1, 0)]
        assert healthy[1]["log"] == want[0], (healthy[1]["log"], want[0])
        one = [work((d, [], DRIVER + POLL * 4))[0]["end"] - work((d, [], DRIVER + POLL * 3))[0]["end"] - 6000 for d in (1, 0)]
        print(f"one reading of 14 bytes at 400 kbit/s: {one[0] / 60:.0f} us without the chip, {one[1] / 60:.0f} us with it")
        print(f"healthy: {healthy[0]['end'] / 6e4:.2f} ms without the chip, {healthy[1]['end'] / 6e4:.2f} ms with it")
        jobs = [(d, sorted((rng.randrange(healthy[1 - d]["end"] // 3, healthy[1 - d]["end"]), k) for k in campaign.KINDS for _ in range(n // 4)))
                for d in (1, 0) for _ in range(4)]
        res = list(ex.map(work, jobs))
    bad = 0
    for d in (1, 0):
        print("without the chip" if d else "with the chip")
        for k, name in campaign.KINDS.items():
            rs = [r for (dd, _), rr in zip(jobs, res) if dd == d for r in rr if r["kind"] == k and r["kill"] >= 0]
            hurt = [r for r in rs if r["log"] != want[0]]
            polls = sum(r["log"].count(good) for r in rs)
            bad += len(hurt) if not d else 0
            print(f"  {name:22} {len(rs)} failures, {len(hurt)} seen by the program, {POLLS * len(rs) - polls} of {POLLS * len(rs)} readings lost or wrong"
                  + ("" if d else f", clock held for at most {max(r['stretch'] for r in rs) / 6e4:.1f} ms"))
    return bad


if __name__ == "__main__":
    raise SystemExit(bool(main()))
