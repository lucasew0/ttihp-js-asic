"""PROGRAMS=directory PYTHONPATH=. python -m pytest -p needless.collect crowd teach ...: keeps every program that the tests assemble, as a file with its text, where it lies and its constants"""

import hashlib
import json
import os

import lib.board  # noqa: F401  (sets the paths)
from braavos import byteasm

old, where = byteasm.assemble, os.environ["PROGRAMS"]


def assemble(text, origin=0, consts=None):
    words, labels = old(text, origin, consts)
    name = hashlib.sha1(json.dumps(words).encode()).hexdigest()[:12]
    path = os.path.join(where, name + ".json")
    if not os.path.exists(path):
        with open(path, "w") as f:
            json.dump(dict(text=text, origin=origin, consts=consts or {}, words=words, labels=labels, by=os.environ.get("PYTEST_CURRENT_TEST", "import").split(" ")[0]), f)
    return words, labels


byteasm.assemble = assemble
