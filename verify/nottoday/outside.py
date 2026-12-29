"""Two I2C cores from somebody else, with NOT TODAY between them:   python3 outside.py [first last]
Each seed: a random job, healthy once and then with a failure at a random moment."""
import concurrent.futures
import os
import random
import sys

import lib

import importlib.util

spec = importlib.util.spec_from_file_location("verify_sim", os.path.join(lib.ROOT, "verify", "lib", "sim.py"))    # lib is this directory's
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

IP = os.path.join(lib.ROOT, "verify", "cores", "ip", "i2c", "rtl")
CANARY = (0x3F, 0xA5)


def board():
    src = os.path.join(lib.ROOT, "src")
    files = [os.path.join(lib.HERE, "outside.v"), os.path.join(IP, "i2c_master.v"), os.path.join(IP, "i2c_slave.v")]
    files += [os.path.join(src, f) for f in lib.FILES] + [os.path.join(lib.ROOT, "verify", "fuzz", "sram_fast.v")]
    return S.Sim(files, "nottoday_outside")


class Run:
    def __init__(self, fault=None):
        self.s, self.n, self.fault = board(), 0, fault
        s = self.s
        s.ui_in, s.rst_n = 0x40, 0
        self.clock(10)
        s.rst_n = 1
        self.clock(10)
        for addr, words in lib.chips.image("combined", canary=CANARY, beat=2):
            self.spi([2, addr >> 8, addr & 255] + [b for w in words for b in (w >> 8, w & 255)])
        while not self.spi([3, 0x80, 0xB1, 0, 0, 0]) & 0x80:
            self.clock(2000)
        self.start, self.missed = self.n, 0

    def clock(self, n=1):
        s = self.s
        for _ in range(n):
            if self.fault and hasattr(self, "start") and self.n - self.start == self.fault[0]:
                setattr(s, self.fault[1], 1)
                s.clock()
                setattr(s, self.fault[1], 0)
            else:
                s.clock()
            self.n += 1

    def spi(self, data):
        s, v = self.s, 0
        s.ui_in = 0
        self.clock(5)
        for b in data:
            for i in range(7, -1, -1):
                s.ui_in = (b >> i & 1) << 5
                self.clock(5)
                v = v << 1 | s.uo_out >> 7
                s.ui_in = (b >> i & 1) << 5 | 0x80
                self.clock(5)
        s.ui_in = 0
        self.clock(5)
        s.ui_in = 0x40
        self.clock(5)
        return v & 0xFFFF

    def command(self, addr, read, start, stop, data=()):
        """one command of the controller; returns the bytes it read"""
        s, out, i, sent = self.s, [], 0, False
        s.c_addr, s.c_read, s.c_write, s.c_start, s.c_stop, s.c_valid = addr, int(read), int(not read), int(start), int(stop), 1
        for _ in range(6000000):
            if not read and i < len(data):
                s.w_data, s.w_valid, s.w_last = data[i], 1, int(i == len(data) - 1)
            else:
                s.w_valid = 0
            s.settle()
            taken, w = not sent and s.c_ready, i < len(data) and s.w_ready
            self.clock()
            if taken:
                sent = True
                s.c_valid = 0
            i += bool(w)
            self.missed += s.missed
            if s.r_valid:
                out.append(s.r_data)
            if sent and i == len(data) and len(out) == int(read) and (not stop or not s.busy):
                return out
        raise RuntimeError("the controller is stuck")

    def job(self, script):
        out = []
        for reg, data, n in script:
            self.command(0x68, False, True, not n, [reg] + data)
            for k in range(n):
                out += self.command(0x68, True, k == 0, k == n - 1)
            self.clock(200)
        self.length = self.n - self.start
        while self.fault and self.n - self.start < self.fault[0] + 10:
            self.clock()
        self.clock(1000000 if self.fault else 1000)      # long enough for the heartbeat to notice and mend
        regs = []
        for i in range(64):
            self.s.look = i
            self.s.settle()
            regs.append(self.s.seen)
        return out, regs


def want(script):
    regs, out = [(37 * i + 11) & 255 for i in range(64)], []
    regs[CANARY[0]] = CANARY[1]
    for reg, data, n in script:
        for k, v in enumerate(data):
            regs[reg + k] = v
        out += [regs[(reg + len(data) + k) % 64] for k in range(n)]
    return out, regs


def one(seed):
    rng = random.Random(seed)
    script = []
    for _ in range(4):
        n = rng.randrange(1, 5)
        reg = rng.randrange(0, 0x3E - n)
        script.append((reg, [rng.randrange(256) for _ in range(n)], 0) if rng.random() < .5 else (reg, [], rng.randrange(1, 8)))
    r, bad = Run(), []
    if r.job(script) != want(script) or r.missed:
        bad.append((seed, "healthy"))
    for kind in ("forget", "die", "jam"):
        f = Run((rng.randrange(r.length), kind))
        if f.job(script) != want(script) or f.missed:
            bad.append((seed, kind, f.fault))
    return bad


if __name__ == "__main__":
    a, b = (int(x) for x in (sys.argv[1:] + ["0", "8"])[:2])
    board()
    with concurrent.futures.ProcessPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex:
        bad = sum(ex.map(one, range(a, b)), [])
    print(f"outside cores, seeds {a}-{b - 1}: {4 * (b - a)} runs, {len(bad)} differ", bad[:5])
    raise SystemExit(bool(bad))
