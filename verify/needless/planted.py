"""PLANT=file python -m pytest -p needless.planted ...: a bench runs with one mistake in its program. The file has {"words": the right program, "new": the wrong one}"""

import json
import os

import lib.board  # noqa: F401  (sets the paths)
from braavos import byteasm

old, job = byteasm.assemble, json.load(open(os.environ["PLANT"]))


def assemble(text, origin=0, consts=None):
    words, labels = old(text, origin, consts)
    return (list(job["new"]) if words == job["words"] else words), labels


byteasm.assemble = assemble
