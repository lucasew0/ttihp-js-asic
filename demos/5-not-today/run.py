"""A motion sensor that loses its power, forgets its settings or hangs while a program reads it: without the chip and with it.

    python demos/5-not-today/run.py

The program is sw/nottoday, the sensor, the computer and the judge are in verify/nottoday. docs/not-today.md tells how it works."""

import concurrent.futures
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../verify/nottoday")]
from common import Report  # noqa: E402
import demo  # noqa: E402

KINDS = {k: v for k, v in demo.campaign.KINDS.items()}
WITHOUT, WITH = 1, 0


def main():
    demo.lib.build()
    want = demo.golden.transcript(demo.sensor(), demo.SCRIPT)[0]
    good, rng = want.split("w++r+")[-1], random.Random(3)
    r = Report("A sensor that fails 84 times while a program reads it, in simulation of the Verilog")
    with concurrent.futures.ProcessPoolExecutor(os.cpu_count()) as pool:
        end = {d: demo.work((d, []))[0]["end"] for d in (WITHOUT, WITH)}
        jobs = [(d, sorted((rng.randrange(end[d] // 3, end[d]), k) for k in KINDS for _ in range(3))) for d in (WITHOUT, WITH) for _ in range(4)]
        found = list(pool.map(demo.work, jobs))
    lost = {d: [0, 0, 0] for d in end}
    for (d, _), runs in zip(jobs, found):
        for x in runs:
            if x["kill"] >= 0:
                lost[d][0] += 1
                lost[d][1] += x["log"] != want
                lost[d][2] += demo.POLLS - x["log"].count(good)
                if d == WITH and x["log"] != want:
                    print("       seen by the program:", KINDS[x["kind"]])
    n, seen, readings = lost[WITHOUT]
    print(f"  without the chip: the program notices {seen} of {n} failures and loses {readings} of {demo.POLLS * n} readings")
    n, seen, readings = lost[WITH]
    r.line(n - seen, n, "failures that the program does not notice, with the chip on the wire")
    r.line(demo.POLLS * n - readings, demo.POLLS * n, "readings that are right, with the chip on the wire")
    held = max(x["stretch"] for (d, _), runs in zip(jobs, found) if d == WITH for x in runs) / 6e4
    print(f"  the chip made the computer wait for {held:.1f} ms at most")
    r.end()


if __name__ == "__main__":
    main()
