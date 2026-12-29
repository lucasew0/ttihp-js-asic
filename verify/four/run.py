"""python four/run.py [--seed S] [--groups N] [--fast] [--spoil] [--once] [--jobs J]: how many groups of four made-up protocols come out right?

  default     shortest pulse 70 to 700 ns
  --fast      shortest pulse 20 to 150 ns. A clock is 16.7 ns, so much of this is out of reach. It is here to show where the limit lies
  --spoil     the control: in each group one pulse of one lane is lost. That lane has to be refused, and the other three have to stay the same

Every lane also runs alone, with the same bits at the same times: next to the other three it must do the same, half clock for half clock.
The default seed is the commit of the chip's Verilog, so nobody could choose it. A protocol without a program counts as wrong.
On the gates of a finished layout: VERIFY_GATES=netlist.nl.v python four/run.py --once (45 minutes; results/gates.jsonl)."""

import argparse
import json
import multiprocessing
from collections import Counter

import four

COMMIT = "1773146dcac2ab13f8e9d006dc47aecf87ce4169"
NORMAL, FAST = (70, 700), (20, 150)
STEPS = 20, 30, 40, 50, 70, 100, 150, 250, 701


def one(job):
    seed, i, shortest, spoil, once = job
    lanes = four.draw(seed, i, shortest)
    found = four.play(lanes)
    out = [dict(group=i, engine=x.e, protocol=x.p.name, family=x.p.family, dir=x.p.dir, pulse_ns=round(x.p.pulse, 1), wrong=why)
           for x, (why, _) in zip(lanes, found)]
    met = four.together(lanes)
    if spoil:
        k = i % 4
        bad = four.play(lanes, spoil=k)
        return out, met, (bad[k][0] is not None or found[k][0] is not None, all(bad[j] == found[j] for j in range(4) if j != k))
    alone = [] if once else [four.play(lanes, only=e)[e] == found[e] for e in range(4) if lanes[e].lesson]
    return out, met, (sum(alone), len(alone))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--seed", default=COMMIT)
    a.add_argument("--groups", type=int, default=160)
    a.add_argument("--fast", action="store_true")
    a.add_argument("--spoil", action="store_true")
    a.add_argument("--once", action="store_true", help="don't run each lane alone as well: five times faster, for the gates of a layout")
    a.add_argument("--jobs", type=int)
    a.add_argument("--save", help="one line of JSON for each lane")
    o = a.parse_args()
    with multiprocessing.Pool(o.jobs) as pool:
        found = pool.map(one, [(o.seed, i, FAST if o.fast else NORMAL, o.spoil, o.once) for i in range(o.groups)], chunksize=1)
    lanes = [x for out, _, _ in found for x in out]
    right = sum(not x["wrong"] for x in lanes)
    whole = sum(not any(x["wrong"] for x in out) for out, _, _ in found)
    print(f"{right} of {len(lanes)} protocols right, {whole} of {o.groups} groups with all four right. "
          f"In {sum(met for _, met, _ in found)} groups all four messages were on the wires at the same moment")
    if o.spoil:
        print(f"one pulse lost: refused in {sum(z[0] for _, _, z in found)} of {o.groups}, the other three unchanged in {sum(z[1] for _, _, z in found)}")
    elif not o.once:
        print(f"beside the others the same as alone, half clock for half clock: {sum(z[0] for _, _, z in found)} of {sum(z[1] for _, _, z in found)}")
    for low, high in zip(STEPS, STEPS[1:]):
        part = [x for x in lanes if low <= x["pulse_ns"] < high]
        if part:
            print(f"  shortest pulse {low} to {high} ns: {sum(not x['wrong'] for x in part)} of {len(part)}")
    for f in four.FAMILIES:
        part = [x for x in lanes if x["family"] == f]
        print(f"  {f:6} {sum(not x['wrong'] for x in part)} of {len(part)}")
    print("  what went wrong:", dict(Counter(x["wrong"].split(":")[0] if "no program" in x["wrong"] else x["wrong"] for x in lanes if x["wrong"])))
    if o.save:
        with open(o.save, "w") as f:
            f.writelines(json.dumps(x) + "\n" for x in lanes)


if __name__ == "__main__":
    main()
