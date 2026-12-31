"""Do the tests notice a wrong number? Every number that a test quotes is changed by one in the text, one at a time, and the tests of that sentence run.

    python manual/by_one.py [-1]           (4 processes, about 3 minutes)"""

import io
import multiprocessing
import re
import sys
import time
from contextlib import redirect_stdout

import conftest  # noqa: F401
import quotes
import test_manual  # noqa: F401


def places():
    """[(document, where in its text, the number as it stands there)]"""
    out = set()
    for d, q, _ in quotes.CLAIMS:
        m = quotes.find(quotes.read(d), q)
        out |= {(d, m.start(i), m[i]) for i in range(1, m.re.groups + 1)}
    return sorted(out)


def changed(s, by):
    if s.startswith("0x"):
        return f"0x{max(0, int(s, 16) + by):0{len(s) - 2}X}"
    return f"{float(s) + by * 10 ** -len(s.split('.')[1]):.{len(s.split('.')[1])}f}" if "." in s else str(abs(int(s) + by))


def one(job):
    """The first test that fails with this number changed, or None"""
    (doc, at, s), by = job
    text = quotes.read(doc)
    new = text[:at] + changed(s, by) + text[at + len(s):]
    t0 = time.time()
    for f, said in quotes.tests():
        spots = [quotes.find(text, q) for d, q in said if d == doc]
        if not any(at in [m.start(i) for i in range(1, m.re.groups + 1)] for m in spots):
            continue
        try:
            with redirect_stdout(io.StringIO()):
                quotes.run(f, said, {doc: new})
        except Exception as e:
            return job, f.__name__, f"{type(e).__name__} {str(e)[:60]}", time.time() - t0
    return job, None, "", time.time() - t0


def main(by):
    todo = places()
    quotes.run(*quotes.tests()[0])                                  # builds the bench once
    slow = 0
    left = []
    with multiprocessing.Pool(4) as pool:
        for ((d, at, s), _), name, why, dt in pool.imap_unordered(one, [(p, by) for p in todo]):
            slow = max(slow, dt)
            if name is None:
                text = quotes.read(d)
                left.append((d, at, f"{re.sub(chr(96), '', text[max(0, at - 50):at])}>>{s}<<{text[at + len(s):at + len(s) + 40]}"))
            elif "-v" in sys.argv:
                print(d, at, s, name, why, f"{dt:.1f} s", flush=True)
    print(f"{len(todo)} numbers, each changed by {by:+}: {len(todo) - len(left)} noticed. Longest {slow:.0f} s. Not noticed:")
    for d, _, t in sorted(left):
        print(f"  {d}: ...{t}...")


if __name__ == "__main__":
    main(-1 if "-1" in sys.argv else 1)
