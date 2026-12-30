"""The watcher's list for the USB mouse said: our host hands over a movement only while the bus rests. So here it does it at any moment.

  python arrivals/moves.py SEED 0 4 [old]          `old`: the host's side as it was before, for comparison

The computer asks for movements again and again, now and then an acknowledgement gets lost, it reads descriptors and configures the mouse anew. Meanwhile the
host hands over numbered movements, its transfer runs beside the bus, clock by clock. Each movement must arrive once and in order; only one that was waiting
when the mouse was configured anew may be missing."""

import os
import random
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, x) for x in ("../partner", "..")]

from usb import Host, descriptor, fw, request, set_address, usb  # noqa: E402
from lib.board import CSN, MOSI, SCK  # noqa: E402


@types.coroutine
def tick():
    yield


class Beside:
    """Host work that goes on while the wires move"""
    def __init__(self, board):
        self.b, self.job = board, None
        board.every_clock.append(self.step)
        self.host = type(board.host)(board)
        self.host.xfer = self.xfer

    async def level(self, spi):
        self.b.spi = spi
        for _ in range(self.b.half):
            await tick()

    async def xfer(self, data):
        out = []
        await self.level(0)
        for byte in data:
            v = 0
            for i in range(7, -1, -1):
                bit = MOSI if byte >> i & 1 else 0
                await self.level(bit)
                v = v << 1 | self.b.sim.uo_out >> 7
                await self.level(bit | SCK)
            out.append(v)
        await self.level(0)
        await self.level(CSN)
        return out

    def step(self, _):
        if self.job:
            try:
                self.job.send(None)
            except StopIteration:
                self.job = None


async def old(h, payload):
    """send_report as it was"""
    R = fw.R
    if await h.read(R.SRAM_BASE + fw.REPORT):
        return False
    toggle = await h.read(R.SRAM_BASE + fw.TOGGLE)
    await h.write(R.SRAM_BASE + fw.SPARE, fw.packet_image(usb.data(f"DATA{toggle & 1}", payload)))
    await h.write(R.SRAM_BASE + fw.REPORT, fw.SPARE)
    return True


def trial(seed, i, movements=60, send=None, calm=False, anew=0.04, rest=3000):
    """-> (movements sent, received, thrown away by the computer, configured anew, what is wrong). `anew`: how often it is, `rest`: clocks between two movements at most"""
    r, h, side = random.Random(f"{seed}/{i}"), Host(), None
    side, send = Beside(h.b), send or fw.send_report
    given, got, state = [], [], dict(toggle=0, thrown=0, anew=0)
    lost = set()

    async def hands():
        for k in range(1, movements + 1):
            for _ in range(r.randrange(0, rest)):
                await tick()
            while not await send(side.host, k.to_bytes(4, "little")):
                pass
            given.append(k)

    def configure():
        assert h.write(request(0, 9, 1))
        state["toggle"] = 0
        state["anew"] += 1

    h.reset()
    assert h.write(set_address(5))
    h.address = 5
    configure()
    side.job = hands()
    idle = 0
    while idle < 5:
        what = r.random()
        if not calm and what < anew:
            before = len(given)
            configure()
            lost |= {before, before + 1, len(given), len(given) + 1}
        elif what < anew + 0.08:
            assert h.read(descriptor(1, 18)) == fw.DEVICE_DESC
        ack = r.random() > 0.1
        p = h.in_(endpoint=1, ack=ack)
        assert p, "no answer"
        h.wait(r.choice((2, 3, 9, 30)))
        if p.name == "NAK":
            idle += side.job is None
            continue
        idle = 0
        if p.name == f"DATA{state['toggle']}":
            got.append(int.from_bytes(p.payload, "little"))
            state["toggle"] ^= 1
        else:                                                   # the computer has it already: it acknowledges and throws it away
            state["thrown"] += got[-1:] != [int.from_bytes(p.payload, "little")]
    wrong = None
    if got != sorted(set(got)) or not set(got) <= set(given):
        wrong = "twice or in a wrong order"
    elif state["thrown"]:
        wrong = "the computer threw something new away"
    elif set(given) - set(got) - lost:
        wrong = f"missing: {sorted(set(given) - set(got) - lost)}"
    return len(given), len(got), state["thrown"], state["anew"] - 1, wrong


if __name__ == "__main__":
    for i in range(int(sys.argv[2]), int(sys.argv[3])):
        print(i, *trial(sys.argv[1], i, send=old if "old" in sys.argv else None), flush=True)
