"""python bruise/study.py cable|crowd [--nurse] [--old] [--any N] [--registers M] [--seed S] [--jobs J] [--save FILE]

One stored bit of a working chip turns over, at a random moment. What becomes of it?
  right    nobody outside notices
  healed   something was wrong, and then nothing any more
  dead     silence at the end: whoever is at the other side notices, and can begin anew
  wrong    still wrong at the end, and it talks

  --any        so many of all the bits      --registers   so many of those that are neither SRAM nor a bit-engine's program
  --nurse      the computer beside the chip writes everything that never changes again and again, and asks a question or two
  --old        the program as it was before this test"""

import argparse
import collections
import multiprocessing
import os
import pickle
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import flip  # noqa: E402
import nurse as nurse_  # noqa: E402

BEFORE = (("        bne  busy\n", "        bne  done\n"), ("listen: st   r0, [r5+LANECFG]\n        ldi  r1, RXPC", "listen: ldi  r1, RXPC"),
          ("addi r1, r1, 8                  ; the asking", "addi r1, r1, 4                  ; the asking"), ("        bcs  each ", "        bne  each "))


def draw(seed, of_all, of_registers, late):
    """[(spot, bit, moment)], none twice"""
    r = random.Random(f"bruise study {seed}")
    bits = [(n, b) for n, w in flip.SPOTS for b in range(w)]
    out = r.sample(bits, of_all)
    out += r.sample([x for x in bits if group(x[0]) == "registers" and x not in out], of_registers)
    return [(n, b, r.randrange(late)) for n, b in out]


def start(what, old, nurse):
    global trial
    if what == "crowd":
        import crowd_run
        if old:                                                 # three constants of the program loaded only once
            C = crowd_run.C
            C.EARLY = C.EARLY.replace("        waitev 1\n", "again:  waitev 1\n", 1).replace("idle", "again")
            C.PLAY = C.PLAY.replace("idle", "again")
        bench = crowd_run.Bench()

        def trial(job):
            return job, bench.trial(*job, nurse=nurse)
    else:
        import cable_run
        bench = cable_run.Bench(0, change=BEFORE if old else ())

        def trial(job):
            helper = nurse_.Nurse(cable_run.fixed(change=BEFORE if old else ()), look=cable_run.look) if nurse else None
            return job, bench.trial(*job, helper)


def one(job):
    return trial(job)


def group(name):
    return "SRAM" if name.startswith("sram.mem") else "programs of the bit-engines" if ".g_word[" in name else "registers"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("cable", "crowd"))
    p.add_argument("--nurse", action="store_true")
    p.add_argument("--old", action="store_true")
    p.add_argument("--any", type=int, default=100)
    p.add_argument("--registers", type=int, default=100)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--save")
    a = p.parse_args()
    jobs = draw(a.seed, a.any, a.registers, 5000 if a.what == "cable" else 20000)
    with multiprocessing.Pool(a.jobs, start, (a.what, a.old, a.nurse)) as pool:
        res = pool.map(one, jobs, chunksize=4)
    for name, part in (("of all bits", res[:a.any]), ("of registers", res[a.any:])):
        for g in ("SRAM", "programs of the bit-engines", "registers"):
            n = collections.Counter(r[0] for j, r in part if group(j[0]) == g)
            if n:
                print(f"{name}, {g}:", *(f"{n[k]} {k}" for k in ("right", "healed", "dead", "wrong")))
    for j, r in res:
        if r[0] == "wrong" or r[0] == "dead" and group(j[0]) == "registers":
            print(" ", *j, *r)
    if a.save:
        with open(a.save, "wb") as f:
            pickle.dump(res, f)


if __name__ == "__main__":
    main()
