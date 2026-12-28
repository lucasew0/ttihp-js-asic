"""python census/breaks.py [--seed S] [--count N] [--runs N] [--jobs N] [--only FILE] --out FILE.npz

Breaks the bit-engine in N small ways (mutate/) and plays the same random runs on each: which run notices which fault?
A run notices a fault if anything on the engine's ports is ever different from the sound Verilog's."""

import argparse
import hashlib
import json
import os
import random
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import dice  # noqa: E402
import numpy as np  # noqa: E402

from mutate.mutants import mutants  # noqa: E402

ENGINE, REST = "braavos_bit_engine.v", ("braavos_fifo.v",)
PORTS = ("pc_o", "running", "lane_out", "lane_oe", "rx_avail", "tx_space", "irq", "crc_init_tx", "crc_init_rx", "tx_crc_v", "rx_crc_v")


def traces(files, runs, sound=None):
    """What the ports did in every run, as one number each; with `sound`, whether it differs from those."""
    field, out = dice.Field(files), []
    for k in range(runs):
        r, log = random.Random(f"breaks {k}"), []

        def look(s):
            log.append([getattr(s, n) for n in PORTS] + [s.tx_crc_v and s.tx_crc_bit, s.rx_crc_v and s.rx_crc_bit,
                       0 if s.csr_addr == 13 and not s.rx_avail else s.csr_rdata])       # an empty queue shows old words
        field.play(dice.draw(r), look, before=r)
        name = hashlib.md5(str(log).encode()).digest()
        out.append(name if sound is None else name != sound[k])
    return out


def one(job):
    src, text, runs, sound = job
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, ENGINE)
        with open(path, "w") as f:
            f.write(text)
        return traces([path] + [os.path.join(src, n) for n in REST], runs, sound)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--src", default=os.path.join(HERE, "..", "..", "src"))
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--count", type=int, default=300)
    p.add_argument("--runs", type=int, default=2000)
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    p.add_argument("--only", help="the faults in this file of results of `python -m mutate` instead of drawing some")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    text = open(os.path.join(a.src, ENGINE)).read()
    every = mutants(ENGINE, text)
    if a.only:
        with open(a.only) as f:
            wanted = {(r["start"], r["now"]) for r in json.load(f)}
        chosen = [m for m in every if (m.start, m.show(text)[1]) in wanted]
    else:
        chosen = random.Random(a.seed).sample(every, a.count)
    sound = traces([os.path.join(a.src, n) for n in (ENGINE, *REST)], a.runs)
    done = []
    with ProcessPoolExecutor(a.jobs) as pool:
        for row in pool.map(one, [(a.src, m.apply(text), a.runs, sound) for m in chosen]):
            done.append(row)
            print(len(done), "of", len(chosen), chosen[len(done) - 1].line, sum(row), flush=True)
    np.savez_compressed(a.out, noticed=np.array(done, bool), start=[m.start for m in chosen], line=[m.line for m in chosen])


if __name__ == "__main__":
    main()
