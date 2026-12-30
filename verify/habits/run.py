"""python habits/run.py FILE.json SCRIPT ARGUMENTS...: runs one of our benches and adds what the byte-engine did in it to FILE.json. Then
python habits/watch.py OLD.json NEW.json lists what the second file has that the first never had. Also prints how long the program had to wait at each of its `waitev`: "not at all"
means that it came later than what it waited for."""

import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]

from habits import watch  # noqa: E402

if __name__ == "__main__":
    file, script = sys.argv[1], os.path.abspath(sys.argv[2])
    watch.start()
    sys.argv = sys.argv[2:]
    sys.path[:0] = [os.path.dirname(script)]
    try:
        runpy.run_path(script, run_name="__main__")
    finally:
        for b in watch.blind:
            if b != "busy":
                print("no look into", b)
        known = watch.collect(watch.load(file))
        json.dump(known, open(file, "w"))
        waits = {}
        for name, lib in watch.boards:
            for (i, back), (n, never, lo, hi) in lib.waits().items():
                a = waits.get((name, i, back), (0, 0, 65535, 0))
                waits[name, i, back] = a[0] + n, a[1] + never, min(a[2], lo), max(a[3], hi)
        for (name, i, back), (n, never, lo, hi) in sorted(waits.items(), key=lambda x: x[1][2]):
            print(f"{name} {i:03x} back to {back:03x}: waits {lo} to {hi} clocks, {never} of {n} times not at all")
        print("habits:", {b: len(k[0]) for b, k in known.items()}, "places in", len(watch.boards), "benches")
