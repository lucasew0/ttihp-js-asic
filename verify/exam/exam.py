"""Sits the exam: python exam/exam.py [--seed TEXT] [--jobs 4] [--only driver,hear]

Without --seed the questions come from the weather in weather.txt. PLAN.md, published before that weather was, says what is asked, how, and what we expect."""

import argparse
import multiprocessing
import os
import subprocess
import sys

from dice import seed as from_weather

HERE = os.path.dirname(os.path.abspath(__file__))
# subject: (questions, right answers we predict: from, to, questions in one go, what is asked)
SUBJECTS = {
    "driver": (320, 313, 320, 20, "a device with a made-up protocol, 40 to 4,000 ns, brings its own driver; the chip then speaks it"),
    "limit": (320, 214, 262, 20, "the same at 20 to 150 ns, where we know that the chip is often too slow"),
    "hear": (140, 139, 140, 10, "will this listener hear every message? The proof's answer against the Verilog"),
    "cable": (120, 119, 120, 6, "two chips on any four wires, crossed, broken, touching, pulled: nothing may be lost"),
    "crowd": (160, 159, 160, 10, "one chip plays 1 to 112 I2C devices at 400 kHz or 1 MHz"),
    "never": (120, 119, 120, 6, "two chips whose wire format changes with every message, also with noise and with a wrong key"),
    "heal": (200, 197, 200, 10, "three chips in a ring, one of all stored bits turns over; they repair each other"),
    "sing": (160, 155, 160, 20, "the chip turns what it heard into the text and the code of a song for a phone"),
    "model": (6, 6, 6, 1, "2,000 or so random programs and settings, the Verilog and the golden model in step"),
    "spoiled": (24, 14, 24, 1, "control: a chip with one small mistake in its Verilog must fail (some mistakes change nothing)"),
}


def sit(job):
    out = subprocess.run([sys.executable, os.path.join(HERE, "sit.py"), *map(str, job)], capture_output=True, text=True)
    lines = out.stdout.splitlines()
    return job, lines if len(lines) == job[3] - job[2] else lines + ["? wrong the questions ended early: " + out.stderr[-200:].replace("\n", " ")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--only", default=",".join(SUBJECTS))
    a = ap.parse_args()
    if not a.seed:
        with open(os.path.join(HERE, "weather.txt")) as f:
            a.seed = from_weather(f.read().splitlines())
    print("seed", a.seed, flush=True)
    os.environ.setdefault("VERIFY_OPT", "-O3")
    jobs = [(s, a.seed, k, min(k + SUBJECTS[s][3], SUBJECTS[s][0])) for s in a.only.split(",") for k in range(0, SUBJECTS[s][0], SUBJECTS[s][3])]
    right, wrong = dict.fromkeys(a.only.split(","), 0), []
    with multiprocessing.Pool(a.jobs) as pool:
        for (s, *_), lines in pool.imap(sit, jobs):
            right[s] += sum(x.split(" ", 2)[1] == "right" for x in lines)
            wrong += [f"{s} {x}" for x in lines if x.split(" ", 2)[1] != "right"]
            print(f"{s}: {right[s]} right so far", flush=True)
    print("\n| subject | questions | predicted | right | as predicted? |\n|---|---|---|---|---|")
    for s, n in right.items():
        q, low, high, _, what = SUBJECTS[s]
        print(f"| **{s}**: {what} | {q} | {low} to {high} | {n} | {'yes' if low <= n <= high else 'NO'} |")
    print("\nNot right:\n" + "\n".join(wrong))


if __name__ == "__main__":
    main()
