"""python verify/timing/against_chip.py [--programs N] [--first S] [--lie]: does the chip ever do what the checker says it cannot?

Random programs with random settings run in the Verilog, with random data, a host that is sometimes late and pins that move at
random. Every time between two edges of a lane must be one that `check.py` listed for that program. `--lie` is the control:
the checker is told a divider one clock longer."""

import argparse
import multiprocessing
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "../heldout")]
from check import CLOCK, Program, TooBig  # noqa: E402
from bench import UO, Bench, R  # noqa: E402

MOST = 40                                                       # ticks: longer times are not told apart


def program(r):
    n = r.randint(5, 16)
    delay = lambda: f" [{r.randrange(8)}]" if r.random() < 0.4 else ""  # noqa: E731
    lane = lambda: f"l{r.randrange(4)}"  # noqa: E731

    def line():
        k = r.random()
        side = r.choice([" side 0", " side 1", " side ~"]) if r.random() < 0.1 else ""
        if k < 0.25:
            c = r.choice(["x--", "y--", "!x--", "txavail", "!txavail", "txempty", "rxspace", f"pin {lane()}", f"!pin {lane()}", "always", "err", "coll"])
            return f"jmp {c} a{r.randrange(n)}"
        if k < 0.33:
            return f"wait {r.choice(['high', 'low', 'rise', 'fall'])} {lane()}{r.choice(['', ' resync'])}" + delay()
        if k < 0.36:
            return "wait txavail" + delay()
        if k < 0.60:
            return f"out {lane()} {r.choice(['tsr', 'tsr', 'tsr', '0', '1'])}" + side + delay()
        if k < 0.66:
            return f"in {lane()}" + side + delay()
        if k < 0.84:
            return f"set {lane()}={r.randrange(2)}" + side + delay()
        if k < 0.94:
            return f"ld {r.choice('xy')} {r.randrange(6)}"
        return r.choice(["nop", "pull", "pull block", "push", "push block"]) + delay()
    return "\n".join([".wrap_target"] + [f"a{i}: {line()}" for i in range(n)] + [".wrap"])


def settings(r):
    coder = r.choice(["raw", "raw", "nrzi", "manchester"])
    stuff = r.random() < 0.3
    return dict(div=r.choice([2, 2.5, 3, 4, 5, 7, 6.5, 8.25, 11 + 179 / 256]), coder=coder, stuff=stuff, n=r.randint(2, 5), ones=r.random() < 0.5,
                bits=r.randint(1, 16), autopull=r.random() < 0.8, own=r.random() < 0.4, half=r.random() < 0.3, side=r.randrange(4))


def one(job):
    seed, lie = job
    r = random.Random(f"timing {seed}")
    text, c = program(r), settings(r)
    shift = R.shift_cfg(c["bits"], 8, False, False, c["autopull"], True)
    code = R.code_cfg(tx=c["coder"], stuff_n=c["n"], ones_only=c["ones"], tx_stuff=c["stuff"])
    lanecfg = R.lane_cfg({i: {"oe"} for i in range(4)})
    sscfg = c["side"] | (R.SS_DPLL_HALF if c["half"] else 0)
    said = []
    for i in range(4):
        p = Program(text, c["div"] + lie, shift, code, lanecfg, sscfg, reads=() if c["own"] else range(4))
        try:
            found = p.times(f"l{i}*", f"l{i}*", MOST * c["div"] * CLOCK, limit=60000)
        except TooBig:
            return seed, "big", 0, 0, 0, ""
        said.append(({k: p.ns(*k) for k in found}, set()))
    b, first = Bench(0), UO if c["own"] else 16             # a lane hears its own pin, or one that moves at random
    b.setup_engine(0, p.prog, div=int(c["div"]), frac=round(c["div"] % 1 * 256), shift=shift, code=code, lanecfg=lanecfg, sscfg=sscfg,
                   lanein0=R.lane_in(first, first + 1), lanein1=R.lane_in(first + 2, first + 3))
    b.write(R.eng(0, R.E_FLAGS + 1), 15)
    for i in range(4):
        b.write(R.glob(R.G_PINSEL) + UO + i, R.pinsel(0, i))
    b.record()
    b.go(0)
    calm = r.random() < 0.5
    for _ in range(150):
        b.ui = r.randrange(16)
        if b.queued(0) < 4 and (calm or r.random() < 0.4):
            b.write(R.eng(0, R.E_TXFIFO), r.choice([0, 0xFFFF, r.randrange(65536), r.randrange(65536)]))
        if r.random() < 0.5:
            b.read(R.eng(0, R.E_RXFIFO))
        b.clock(r.choice([1, 7, 30, 200]))
    seen = bad = 0
    why = ""
    for i in range(4):
        last, level = None, b.pins[0][1] >> UO + i & 1
        for t, v in b.pins[1:]:
            if v >> UO + i & 1 == level:
                continue
            level ^= 1
            if last is not None:
                seen += 1
                ns = (t - last) * CLOCK
                fits = [k for k, x in said[i][0].items() if x.lo - 0.01 <= ns <= x.hi + 0.01]
                said[i][1].update(fits)
                if not fits:
                    bad += 1
                    why = why or f"lane {i}: {t - last} clocks, divider {c['div']}, {c}\n{text}"
            last = t
    alone = {(i, k) for i in range(4) for k in said[i][0] if not k[1]}
    return seed, "bad" if bad else "ok", seen, len(alone), sum(k in said[i][1] for i, k in alone), why


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--programs", type=int, default=100)
    a.add_argument("--first", type=int, default=0)
    a.add_argument("--lie", action="store_true")
    a = a.parse_args()
    with multiprocessing.Pool(4) as pool:
        rows = list(pool.imap(one, [(s, int(a.lie)) for s in range(a.first, a.first + a.programs)]))
    for s, how, *_, why in [x for x in rows if x[1] == "bad"][:3]:
        print(f"program {s}: {why}\n")
    n = {h: sum(x[1] == h for x in rows) for h in ("ok", "bad", "big")}
    print(f"{n}, {sum(x[2] for x in rows)} times measured; of {sum(x[3] for x in rows)} times the checker says a program can take by itself, "
          f"{sum(x[4] for x in rows)} were seen")
    raise SystemExit(n["bad"] > 0)
