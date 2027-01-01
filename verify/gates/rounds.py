"""Random tests on the finished gates for a while, several at once, every round with new programs and a new random power-up.

    VERIFY_GATES=DIR python -m gates.rounds KIND SCALE MINUTES FIRST_SEED

DIR is written by gates/netlist.py. No round starts after MINUTES. A line per round says how to repeat it; one failure ends with exit code 1."""

import os
import re
import subprocess
import sys
import threading
import time

VERIFY = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [VERIFY, os.path.join(VERIFY, "fuzz"), os.path.join(VERIFY, "..", "sw")]


def main(kind, scale, minutes, seed, at_once=os.cpu_count()):
    from design import CHIP, TOP
    from lib.sim import build
    t = time.time()
    build(CHIP, TOP)                    # once, before the rounds need it
    print(f"simulator built in {time.time() - t:.0f} s", flush=True)
    end, seeds, lock, failed, cases = time.time() + 60 * float(minutes), iter(range(int(seed), int(seed) + 10**5)), threading.Lock(), [], []

    def worker():
        while time.time() < end:
            with lock:
                s = next(seeds)
            own = dict(FUZZ_RANDOM="1", FUZZ_SCALE=scale, VERIFY_POWERUP=str(s))
            args = ["-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--tb=short", "--hypothesis-show-statistics", f"--hypothesis-seed={s}",
                    "fuzz", "-k", kind]
            t = time.time()
            r = subprocess.run([sys.executable, *args], cwd=VERIFY, env=dict(os.environ, **own), capture_output=True, text=True)
            n = sum(map(int, re.findall(r"(\d+) passing", r.stdout)))
            with lock:
                cases.append(n)
                print("passed" if r.returncode == 0 else "FAILED", kind, "cases", n, f"{time.time() - t:.0f} s:",
                      " ".join(f"{k}={v}" for k, v in own.items()), "python", " ".join(args), flush=True)
                if r.returncode:
                    failed.append(s)
                    print(r.stdout[-12000:], r.stderr[-3000:], flush=True)

    workers = [threading.Thread(target=worker) for _ in range(at_once)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    print(f"{kind}: {len(cases)} rounds, {sum(cases)} cases passed, failed rounds {failed}")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
