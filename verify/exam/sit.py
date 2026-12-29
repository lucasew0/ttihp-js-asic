"""One subject of the exam: python exam/sit.py SUBJECT SEED FROM TO

Every question is drawn from SHA-256 of "SEED/SUBJECT/number", so whoever knows the seed knows all questions, and nobody does before. Prints a line for each
question: its number, `right` or `wrong`, and what it was."""

import hashlib
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
VERIFY = os.path.join(HERE, "..")


def number(seed, subject, i):
    return int(hashlib.sha256(f"{seed}/{subject}/{i}".encode()).hexdigest()[:12], 16)


def use(*folders):
    sys.path[:0] = [os.path.join(VERIFY, f) for f in folders]


# Each subject: a function of (seed, i) that returns (right?, what it was)
def driver(seed, i, shortest=(40, 4000)):
    use("teach")
    from study import formats
    family, way, taught, _, untaught = formats((f"{seed}/driver", i, shortest))
    return taught == "right" and untaught == "wrong", f"{family} {way}, before the lesson: {untaught}"


def limit(seed, i):
    return driver(seed + "/limit", i, (20, 150))


def hear(seed, i):
    use("hear", "teach")
    from hear import Lesson, check, replay
    from made_up import Protocol
    from survey import chip, refused
    p = Protocol(f"{seed}/hear", 16 * (i // 7) + i % 7, (40, 150))
    lesson, r = Lesson(p), random.Random(number(seed, "hear", i))
    v = check(p, lesson, 9)
    if v.word == "proved":
        wrong = chip(p, lesson, r)
        return not wrong, f"{p.family}, proved, {wrong} of 20 messages wrong"
    if v.word != "refuted":
        return False, f"{p.family}, no answer"
    should, golden = int(v.why.split(" is ")[1][0]), replay(p, lesson, v)[-1]
    return golden[-1] != should and refused(p, lesson, v)[:len(golden)] == golden, f"{p.family}, refused: {v.why}"


def cable(seed, i):
    use("cable")
    from study import one
    what = ("plug", "pull", "cut")[i % 3]
    return one((what, number(seed, "cable", i), None))[2], what


def crowd(seed, i):
    use(".")
    from crowd.study import many
    why = many((number(seed, "crowd", i), i % 2))
    return not why, why or ("1 MHz" if i % 2 else "400 kHz")


def never(seed, i):
    use("never")
    from study import one
    what = ("clean", "noise", "key")[i % 3]
    return one((what, number(seed, "never", i), 16))[2], what


def heal(seed, i):
    use("kin")
    from heal import Patient, draw
    if i // 10 not in KEPT:
        KEPT.clear()
        KEPT[i // 10] = Patient(f"{seed}/heal", i // 10)
    r = random.Random(number(seed, "heal", i))
    spot, bit = draw(r)
    how, _, messages = KEPT[i // 10].trial(spot, bit, r.randrange(150000), r)
    return how != "never", f"{how}, {spot} {bit}, {messages} messages"


KEPT = {}


def sing(seed, i):
    use("sing")
    from device import text
    p, right, what = text(f"{seed}/sing", i)
    return right, f"{p.family}, {what}"


def model(seed, i, chip=None, scale="0.5"):
    env = dict(os.environ, FUZZ_RANDOM="1", FUZZ_SCALE=scale, FUZZ_FIRST="1", **({"VERIFY_SRC": chip} if chip else {}))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "fuzz", f"--hypothesis-seed={number(seed, 'model', i)}"],
                       cwd=VERIFY, env=env, capture_output=True, text=True)
    return r.returncode == 0, r.stdout.strip().splitlines()[-1]


def untouched(seed, i):
    """The same with nothing changed: nobody may complain"""
    return spoiled(seed, i, True)


def spoiled(seed, i, healthy=False):
    """A chip with one small mistake in its Verilog has to fail. (Some of these mistakes change nothing that anybody could see)"""
    use(".")
    from fuzz.design import SRC
    from mutate.mutants import mutants
    r, all_of_them = random.Random(number(seed, "spoiled", i)), []
    files = [f for f in sorted(os.listdir(SRC)) if f.endswith(".v") and f != "sram_bb.v"]
    text = {f: open(os.path.join(SRC, f)).read() for f in files}
    for f in files:
        all_of_them += mutants(f, text[f])
    m = None if healthy else r.choice(all_of_them)
    with tempfile.TemporaryDirectory() as d:
        d = shutil.copytree(SRC, os.path.join(d, "src"))
        for f in ("sw", "test"):
            os.symlink(os.path.abspath(os.path.join(SRC, "..", f)), os.path.join(d, "..", f))
        if m:
            with open(os.path.join(d, m.file), "w") as f:
                f.write(m.apply(text[m.file]))
        env, by = dict(os.environ, VERIFY_SRC=d), "nobody"
        for subject, n in (("sing", 7), ("driver", 16), ("crowd", 2)):
            try:
                out = subprocess.run([sys.executable, os.path.abspath(__file__), subject, f"{seed}/spoiled/{i}", "0", str(n)], env=env, capture_output=True, text=True,
                                     timeout=240).stdout            # (a healthy chip needs less than a minute; a broken one can keep its host waiting for ever)
            except subprocess.TimeoutExpired:
                out = ""
            if out.count(" right ") < n:
                by = subject
                break
        else:
            if not model(seed + "/spoiled", i, d, "0.5")[0]:
                by = "model"
    if healthy:
        return by == "nobody", f"noticed by {by}"
    return by != "nobody", f"noticed by {by}: {m.file}:{m.line} {' => '.join(m.show(text[m.file]))}"


if __name__ == "__main__":
    subject, seed, a, b = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    for i in range(a, b):
        try:
            right, what = globals()[subject](seed, i)
        except Exception as e:                                  # whatever goes wrong is a wrong answer
            right, what = False, f"{type(e).__name__}: {e}"
        print(i, "right" if right else "wrong", str(what).replace("\n", " ")[:200], flush=True)
