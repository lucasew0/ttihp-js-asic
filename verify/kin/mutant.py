"""Can a mistake in the program copy itself into the next chip?

    python kin/mutant.py [bits from] [to] [moments]

The check "hand on nothing wrong" is a part of the program. If the flipped bit switches off the check itself, the damaged chip hands on its damage,
and the next one has no check either: a mutation that lives on. Random flips hardly ever find one, so here EVERY bit of the image is turned over, each
at several moments, in a ring of three. See mutant.cpp for what the model leaves out; `heal.py` has the real chips."""

import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from row import pair  # noqa: E402  (first: it sets the paths)
from kin import VARS, assemble, image  # noqa: E402


def program():
    source = os.path.join(HERE, "mutant.cpp")
    out = os.path.join(tempfile.gettempdir(), "verify-mutant-" + hashlib.sha256(open(source, "rb").read()).hexdigest()[:16])
    if not os.path.exists(out):
        subprocess.run(["g++", "-O3", "-std=c++17", "-o", f"{out}.{os.getpid()}", source], check=True)
        os.replace(f"{out}.{os.getpid()}", out)
    return out


def survivors(code, names, first=0, last=None, moments=3, rounds=12, seed=1, chips=3):
    """[(word, bit, moment, chips that are still damaged, that word in the chip that comes last)] for all that never healed"""
    assert VARS.index("BEAT") == 6, "mutant.cpp looks for the sign of life there"
    head = [chips, len(code), names["VARS"], assemble("pull").words[0], names["begin"], first, len(code) * 16 if last is None else last, moments, rounds, seed]
    out = subprocess.run([program()], input=" ".join(map(str, head + code)), capture_output=True, text=True).stdout.splitlines()
    assert out and out[0] == "alive" and out[-1] == "end", out[-3:]
    return [tuple(map(int, x.split())) for x in out[1:-1]]


def an_image(i=1, **k):
    _, _, a, b, answers = pair("mutant", i)
    return image(a, b, [b.send(x) for x in answers], **k)


if __name__ == "__main__":
    code, names = an_image()
    a, z, moments = [int(x) for x in sys.argv[1:4]] + [0, 16 * len(code), 3][len(sys.argv) - 1:]
    found = survivors(code, names, a, z, moments)
    where = sorted((v, k) for k, v in names.items() if isinstance(v, int) and k.islower())
    for word, bit, m, hurt, _ in found:
        v, k = max(x for x in where if x[0] <= word)
        print(f"word {word} ({k}+{word - v}) bit {bit}, moment {m}: {code[word]:04x} -> {code[word] ^ 1 << bit:04x}, {hurt} chips still damaged")
    print(len(found), "of", (z - a) * moments, "never healed")
