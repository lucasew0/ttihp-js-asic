"""python powerup/ends.py: does any program of a bit-engine, in any file of verify/ and test/, jump behind its own end or run over it? What lies there nobody has written. A word full of zeros
happens to be a jump to the start, so in a simulator such a program works. Programs are recognised by their text; what a program fills in later counts as 1.
(test_powerup.py has one on purpose, and is left out.)"""

import ast
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../..")
sys.path[:0] = [os.path.join(ROOT, "sw")]

from braavos.bitasm import assemble  # noqa: E402

WORDS = "jmp wait out in set ld nop pull push irq clr crcinit mode halt .wrap .wrap_target".split()


def texts(code):
    """(line, text) of all strings that look like a program and can be assembled"""
    for n in ast.walk(ast.parse(code)):
        s = n.value if isinstance(n, ast.Constant) else "".join(v.value if isinstance(v, ast.Constant) else "1" for v in n.values) if isinstance(n, ast.JoinedStr) else None
        if not isinstance(s, str) or len(s) > 5000:
            continue
        lines = [re.sub(r"^\w+:\s*", "", x.split(";")[0].strip()) for x in s.splitlines()]
        lines = [x.split()[0] for x in lines if x]
        if len(lines) > 1 and sum(x in WORDS for x in lines) >= 0.8 * len(lines):
            try:
                yield n.lineno, assemble(re.sub(r"\{[^{}]*\}", "1", s))
            except Exception:                                   # a text that only resembles one, or a piece of one
                continue


def loose(p):
    """What is wrong with it, or None"""
    here = range(p.origin, p.origin + len(p.words))
    out = [i for i, w in enumerate(p.words) if w >> 13 == 0 and w & 63 not in here]
    if out:
        return f"the jump at {out[0]} goes behind the end"
    stops = p.words[-1] >> 8 == 0 or p.words[-1] & 0xE0F0 == 0xC060         # always jumps, or halts
    return None if stops or p.wrap == here[-1] else "it runs over its end"


def files():
    names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "verify/*.py", "test/*.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    return [n for n in names if "/ip/" not in n and "test_powerup" not in n and os.path.exists(os.path.join(ROOT, n))]


if __name__ == "__main__":
    n = bad = 0
    for f in files():
        for line, p in texts(open(os.path.join(ROOT, f)).read()):
            n, what = n + 1, loose(p)
            if what:
                bad += 1
                print(f"{f}:{line}: {what}")
    print(n, "programs,", bad, "with a loose end")
    sys.exit(bad > 0)
