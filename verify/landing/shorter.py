"""Finished programs, made shorter by a machine: `VERIFY_SRC=... LANDING_COUNT=file PYTHONPATH=. python -m pytest -p landing.shorter crowd teach ...`

A pytest plugin. Wherever a program says `waitev` for the word of one engine (or of the mailbox) and reads that word next, the two instructions become one, before it is assembled. Then
the tests of that program run as they are, on the changed chip. Programs with their own idea of where a word lies (rules of proofs, tables of offsets) are not for this."""

import atexit
import os
import re

import landing.conftest  # noqa: F401  (makes the changed chip)
import lib.board  # noqa: F401  (sets the paths)
from braavos import byteasm

PORT = {0x01: 0x0D, 0x02: 0x2D, 0x04: 0x4D, 0x08: 0x6D, 0x20: 0xB0}
old, saved = byteasm.assemble, {}


def shorter(text, consts):
    """-> (the text with fewer instructions, how many)"""
    names, lines, out, n = dict(consts or {}), text.split("\n"), [], 0
    for line in lines:
        m = re.match(r"\s*(\w+)\s*=\s*(\w+)\s*(;.*)?$", line)
        if m:
            names[m[1]] = value(m[2], names)
    todo = [x for x in lines]
    while todo:
        line = todo.pop(0)
        m = re.match(r"(\s*(?:\w+:)?\s*)waitev\s+(\w+)\s*(;.*)?$", line)
        follow = next((k for k, x in enumerate(todo) if x.split(";")[0].strip()), None)
        i = m and follow is not None and re.match(r"\s*in\s+(r[1-7])\s*,\s*(\w+)\s*(;.*)?$", todo[follow])
        if i and value(m[2], names) in PORT and PORT[value(m[2], names)] == value(i[2], names):
            out.append(f"{m[1]}waitev {m[2]}, {i[1]}")
            del todo[follow]
            n += 1
        else:
            out.append(line)
    return "\n".join(out), n


def value(x, names):
    try:
        return int(x, 0)
    except ValueError:
        return names.get(x)


def assemble(text, origin=0, consts=None):
    text, n = shorter(text, consts)
    if n:
        saved[hash(text)] = n
    return old(text, origin, consts) if consts is not None else old(text, origin)


byteasm.assemble = assemble
if "LANDING_COUNT" in os.environ:
    atexit.register(lambda: open(os.environ["LANDING_COUNT"], "a").write(f"{len(saved)} programs, {sum(saved.values())} instructions fewer\n"))
