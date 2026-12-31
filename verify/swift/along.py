"""Any tests of ours on the changed chip, whose host does everything with the four early commands, as fast as a bench without delays allows, and checks what
each message begins with:

  PYTHONPATH=. python -m pytest -p swift.along crowd teach          (HALF: clocks for half a period of SCK, 3 unless given)

A read of one word from a queue is done by 0x1B, a write of one word by 0x1A, all others by 0x0B and 0x0A."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, "..")) if p not in sys.path]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib import board as lib_board  # noqa: E402

R, HALF = lib_board.R, int(os.environ.get("HALF", 3))
QUEUES = {R.glob(R.MBOX)} | {R.eng(e, x) for e in range(4) for x in (R.E_TXFIFO, R.E_RXFIFO)}
transfer, done = lib_board.Board.transfer, {c: 0 for c in (0x0A, 0x0B, 0x1A, 0x1B)}


def early(self, data):
    data = list(data)
    if data[0] not in (2, 3):
        return transfer(self, data)
    single = len(data) == (6 if data[0] == 3 else 5) and data[1] << 8 | data[2] in QUEUES
    data[0] |= 0x18 if single else 0x08
    done[data[0]] += 1
    half, self.half = self.half, HALF
    try:
        answers = transfer(self, data)
    finally:
        self.half = half
    if len(data) > 3:
        assert all((a & 7) < 5 and (a >> 3 & 7) < 5 for a in answers[1:3 if data[0] & 1 == 0 else 4]), f"no queue holds that many words: {bytes(answers[:4]).hex()}"
    return answers


lib_board.Board.transfer = early


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line("\nmessages: " + ", ".join(f"{n} by 0x{c:02X}" for c, n in done.items()))
