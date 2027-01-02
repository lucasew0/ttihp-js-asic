"""solution.py with the chip's two dividers divided by SPEEDUP, for more tests in the same time: SPEEDUP=4 python bench.py mytest.py fast.py"""
import os

import solution
from solution import PINS, do  # noqa: F401

N = int(os.environ["SPEEDUP"])


def load(host):
    class Faster:
        def __getattr__(self, name):
            return getattr(host, name)

        def setup_engine(self, e, prog, div, **more):
            host.setup_engine(e, prog, div=div // N, **more)
    solution.load(Faster())
