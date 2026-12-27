"""The learner beside the best program without it, on the same made-up devices.

python standin/early.py --by learner|early|usual|paged|paged-firmware [--ahead] --seeds N --name NAME
early: ../bet/bet.py looks up the four answers that are still possible two command bits before the end; with dummy clocks there is time to
wait for the whole command. It has to be told the device's whole table beforehand and never lets go of MISO. usual: always waits for the
whole command. Devices as in spi.py, but every answer of a device has the same length (1 or 2 bytes), which bet.py needs; no transfer is
cut short, because bet.py has no way back from that.
paged: devices with four pages of three registers, where the answer depends on the transfer before (learner, or firmware that listened)."""

import argparse
import json
import multiprocessing
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spi  # noqa: E402
from spi import R, Bench, Bus, assemble, basm  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../bet"))
import bet  # noqa: E402

HALVES = (400, 300, 200, 150, 120, 90, 70, 55, 45, 36, 30, 25, 21, 18, 15, 13, 11, 10, 9, 8, 7, 6, 5, 4, 3)


def draw(rng):
    d, n = spi.draw(rng), rng.choice((1, 2))
    d["table"] = {c: [rng.getrandbits(8) for _ in range(n)] for c in d["order"]}
    d["n"] = n
    return d


def paged(rng):
    """What a register holds depends on the page chosen in the transfer before: a table by command cannot describe it."""
    d = spi.draw(rng)
    pages, regs, n = d["order"][:4], d["order"][4:7], rng.choice((1, 2))
    byte = lambda: rng.getrandbits(8)
    status = {p: [byte()] for p in pages}
    d["items"] = [[(p, status[p]), (r, [byte() for _ in range(n)])] for p in pages for r in regs]
    d["table"], d["n"] = {}, n
    return d


def early(d, half, ahead, seed, k):
    b, rng = Bench(1), random.Random(f"play {seed}")
    bus = Bus(b, d, half)
    b.clock = bus.clock
    bus.clock(5)
    if d["dummy"]:
        k = 0
    dev, regs = bet.Device(0, 8, 8 * d["n"]), [0] * 256
    for c, v in d["table"].items():
        regs[c] = int.from_bytes(bytes(v), "big")
    data = bet.table(dev, k, regs)
    base = bet.FIRST + len(data)
    b.write(R.SRAM_BASE, basm(f"li r7, {base}\njr r7")[0])
    b.write(R.SRAM_BASE + bet.FIRST, data)
    b.write(R.SRAM_BASE + base, bet.lookup(dev, k, base))
    program, size = bet.listen(dev, k)
    pins = dict(lanein0=R.lane_in(R.ui(spi.SCK), R.ui(spi.MOSI)), lanein1=R.lane_in(R.ui(spi.CS), R.ui(5)))
    flip = {"inv_in"} if bus.flip else set()
    b.setup_engine(0, program, div=1, shift=R.shift_cfg(rx_bits=size % 16, rx_lsb=False, autopull=False, autopush=False), lanecfg=R.lane_cfg({0: flip}), **pins)
    late = bet.Device(d["dummy"], 8, 8 * d["n"])            # the dummy clocks are counted with the command
    b.setup_engine(1, bet.answer(late, k), div=1, shift=R.shift_cfg(tx_bits=16 if k else dev.data % 16, tx_lsb=False, autopush=False),
                   lanecfg=R.lane_cfg({0: flip, 3: {"oe"}}), **pins)
    b.write(R.glob(R.G_PINSEL), R.pinsel(1, 3))
    b.write(R.glob(R.G_CTRL), 0x100 | (0x800 if ahead else 0) | 3)
    bus.device = False
    bus.clock(400)
    right = 0
    for q in range(24):
        c = rng.choice(d["order"])
        right += bus.transfer(c, d["n"])[0] == d["table"][c]
        bus.clock(rng.randint(300, 2500))
    return right


def one(a):
    seed, by, ahead, name = a
    d, ok = (paged if by.startswith("paged") else draw)(random.Random(f"{name} {seed}")), []
    for h in HALVES:
        right = spi.play(d, h, "G" if by == "paged-firmware" else "LG", False, seed, cuts=False)[0] if by in ("learner", "paged", "paged-firmware") else early(d, h, ahead, seed, 2 if by == "early" else 0)
        if right == 24:
            ok.append(h)
        elif not ok or h < min(ok) / 2:
            if h < 100:
                break
    return dict(seed=seed, by=by, ahead=ahead, dummy=d["dummy"], bytes=d["n"], ok=ok)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--by", default="learner")
    p.add_argument("--ahead", action="store_true")
    p.add_argument("--seeds", type=int, default=20)
    p.add_argument("--name", default="practice")
    p.add_argument("--jobs", type=int, default=1)
    a = p.parse_args()
    with multiprocessing.Pool(a.jobs) as pool:
        for row in pool.imap(one, [(s, a.by, a.ahead, a.name) for s in range(1, a.seeds + 1)]):
            print(json.dumps(row), flush=True)
