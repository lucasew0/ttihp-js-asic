"""Any tests of ours on the changed chip, whose host reads and fills every queue with the new commands and checks what each message begins with:

  PYTHONPATH=. python -m pytest -p greet.along crowd teach

A read of one word from a queue is done by 0x13, a write of one word by 0x12."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (HERE, os.path.join(HERE, "..")) if p not in sys.path]

import conftest  # noqa: E402,F401  (makes the changed chip)
from lib import board as lib_board  # noqa: E402

R = lib_board.R
QUEUES = {R.glob(R.MBOX)} | {R.eng(e, x) for e in range(4) for x in (R.E_TXFIFO, R.E_RXFIFO)}
transfer, done = lib_board.Board.transfer, {"by 0x12": 0, "by 0x13": 0, "others": 0}


def new(self, data):
    data = list(data)
    single = len(data) == (6 if data[0] == 3 else 5)
    if single and data[0] in (2, 3) and data[1] << 8 | data[2] in QUEUES:
        done[f"by 0x1{data[0]}"] += 1
        data[0] |= 0x10
    else:
        done["others"] += 1
    answers = transfer(self, data)
    if len(data) > 3:
        assert all((a & 7) < 5 and (a >> 3 & 7) < 5 for a in answers[:4]), f"no queue holds that many words: {bytes(answers[:4]).hex()}"
    return answers


lib_board.Board.transfer = new


def pytest_terminal_summary(terminalreporter):
    terminalreporter.write_line("\nmessages: " + ", ".join(f"{n} {k}" for k, n in done.items()))
