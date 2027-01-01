"""python -m mutate.every FILE... [--part K/N] [--out JSON]: every small change of a Verilog file, against the proofs that look at it.

`python -m mutate` draws some changes at random and asks all kinds of tests. This one asks only the proofs, the quick ones first, and
stops at the first that refuses the change, so that all changes of a file can be tried. What no proof refuses is listed, for a person
to decide: does it change nothing that anyone can see, or is there a gap in the proofs?"""

import argparse
import json
import multiprocessing as mp
import os
import shutil
import sys
import tempfile
import time

from lib.prove import _one
from mutate.mutants import mutants

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
QUICK = ("reset", "round trip: start", "round trip: raw", "its parts", "their parts", "pins and register reads", "host port", "FIFO", "CRC", "instruction 7",
         "twins", "instruction OUT, source", "instruction SET", "instruction LD", "instruction JMP", "Manchester", "late", "wait", "WAIT", "CTL")


def jobs_for(name, src):
    from prove import engine, parts, roundtrip, top
    engine.load(src)
    if name == "project.v":
        return top.jobs(src)
    if name == "braavos_bit_engine.v":
        whole = [j for j in top.jobs(src) if "their parts" in j[0] or "whole chip" in j[0]]        # what the top level relies on
        return engine.jobs(src, True) + roundtrip.jobs(src, True) + whole
    word = {"braavos_fifo.v": "FIFO", "braavos_crc.v": "CRC", "braavos_host_spi.v": "host port", "braavos_feeder.v": "feeder"}[name]
    return [j for j in parts.jobs(src) if word in j[0]]


def guarded(job):
    try:
        return _one(job)
    except Exception as e:              # the proof itself stumbles over the change, for example because a register is gone
        return job[0], "STOPPED", repr(e)[:200], 0, 0


def refused_by(name, text):
    """(proof, FAILED | UNDECIDED | STOPPED) or (None, 'passed')"""
    tempfile.tempdir = None
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "src")
        shutil.copytree(SRC, src)
        with open(os.path.join(src, name), "w") as f:
            f.write(text)
        tempfile.tempdir = d            # what Yosys made of this copy goes with it
        try:
            jobs = jobs_for(name, src)
        except Exception as e:
            return "loading", "STOPPED " + repr(e)[:200]
        jobs.sort(key=lambda j: not any(q in j[0] for q in QUICK))
        stopped = None
        with mp.Pool(maxtasksperchild=4) as pool:
            for job, word, err, _, _ in pool.imap_unordered(guarded, jobs):
                if word == "FAILED":
                    return job, word
                if word != "proved":
                    stopped = job, word + " " + err[:200]
        return stopped or (None, "passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+")
    p.add_argument("--part", default="0/1")
    p.add_argument("--step", type=int, default=1, help="only every n-th change")
    p.add_argument("--out")
    a = p.parse_args()
    k, n = map(int, a.part.split("/"))
    done = []
    for name in a.files:
        text = open(os.path.join(SRC, name)).read()
        job, word = refused_by(name, text) if k == 0 else (None, "")
        if job:
            sys.exit(f"{name}: the chip as it is does not pass {job}: {word}")
        todo = [m for m in mutants(name, text) if m.kind != "control" and "_unused" not in m.show(text)[0]][k::n][::a.step]
        for m in todo:
            t, (was, now) = time.time(), m.show(text)
            job, word = refused_by(name, m.apply(text))
            done.append(dict(file=name, line=m.line, kind=m.kind, was=was.strip(), now=now.strip(), proof=job, word=word, seconds=round(time.time() - t)))
            if word != "FAILED":
                print(json.dumps(done[-1]), flush=True)
    print(f"{len(done)} changes, {sum(d['word'] == 'FAILED' for d in done)} refused, {sum(d['word'] == 'passed' for d in done)} passed, the rest stopped a proof")
    if a.out:
        json.dump(done, open(a.out, "w"), indent=1)
