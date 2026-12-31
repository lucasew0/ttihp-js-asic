"""Any tests of ours on the changed chip, with every read done by the second command, and the host as fast as a bench without delays allows:

  PYTHONPATH=. python -m pytest -p early.along crowd typist          (HALF: clocks for half a period of SCK, 2 unless given)"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, "..")) if p not in sys.path]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib import board as lib_board  # noqa: E402

HALF = int(os.environ.get("HALF", 2))
transfer, reads = lib_board.Board.transfer, [0]


def fast(self, data):
    if data[0] != 3:
        return transfer(self, data)
    half, self.half = self.half, HALF
    try:
        return transfer(self, [0x0B, *data[1:]])
    finally:
        self.half = half
        reads[0] += 1


lib_board.Board.transfer = fast


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line(f"\nreads with the second command: {reads[0]}")
