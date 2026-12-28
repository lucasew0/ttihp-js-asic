"""On PYTHONPATH with NIGHT_SALT set, `random.Random(5)` and `random.seed(5)` in a test give another sequence for
every salt: suites with fixed seeds then try new values each time, without a change to the suites."""

import os
import random

_salt = os.environ.get("NIGHT_SALT")
if _salt:
    _Random, _seed = random.Random, random.seed

    class Random(_Random):
        def __new__(cls, *a):
            return _Random.__new__(cls)

        def __init__(self, x=None):
            super().__init__(x)

        def seed(self, x=None, version=2):
            super().seed(None if x is None else f"{_salt}/{x!r}", version)

    random.Random = Random
    random.seed = lambda x=None, version=2: _seed(None if x is None else f"{_salt}/{x!r}", version)
