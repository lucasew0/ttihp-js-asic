"""Does a program use a word that nobody has written since the power came on?

  PYTHONPATH=. POWERUP=1 python -m pytest -p powerup.watch DIRECTORY ...       the list is at the end; UNWRITTEN=file writes it there (JSON)

In a simulator a fresh memory is mostly full of zeros. In a real chip it holds random bits, and a program that has forgotten to set a variable to 0 works on the desk and fails on the
board. POWERUP=1 (2, 3 ...) starts every simulation of verify/ with random bits. This plugin names the place: which word was used, and by whom."""

import ctypes
import json
import os
from collections import defaultdict

from lib import sim

HERE = os.path.dirname(os.path.abspath(__file__))
WHAT = ("byte-engine carries out word", "byte-engine reads word", "host reads word", "bit-engine carries out a word of its store, engine", "byte-engine reads an empty queue at")
found, libs, build = defaultdict(set), {}, sim.build            # (what, address, program counter) -> tests


def build_(files, top, defines=()):
    files = list(files)
    if any(os.path.basename(f) == "project.v" for f in files):
        files.append(os.path.join(HERE, "watch.v"))
    out = build(files, top, defines)
    if out[0] not in libs:
        libs[out[0]] = ctypes.CDLL(out[0])
    return out


def take(name):
    one = (ctypes.c_int * 3)()
    for lib in libs.values():
        while lib.unwritten_take(one):
            found[tuple(one)].add(name)


def pytest_configure(config):
    sim.build = build_


def pytest_runtest_teardown(item):
    take(item.nodeid)


def lines():
    return [f"{WHAT[w]} {a:#x}, program counter {pc:#x}: {len(t)} tests, first {sorted(t)[0]}" for (w, a, pc), t in sorted(found.items())]


def pytest_terminal_summary(terminalreporter):
    take("outside a test")
    terminalreporter.section("used, but written by nobody")
    for x in lines():
        terminalreporter.write_line(x)
    if "UNWRITTEN" in os.environ:
        json.dump([[*k, sorted(t)] for k, t in found.items()], open(os.environ["UNWRITTEN"], "w"))
