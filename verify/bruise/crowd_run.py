"""CROWD, a whole bus of I2C devices in one program, with a needle in it"""

import copy
import os
import random
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..")]

import flip  # noqa: E402
from crowd import bus, crowd as C  # noqa: E402
from lib.board import Board, R  # noqa: E402
from nurse import SETTINGS, rounds  # noqa: E402

KEEPS = ("w", "r"), ("w", "r"), ("w",), ("r",), ("p", "r")


class Bench:
    def __init__(self, seed=0, how_many=12):
        self.rng = random.Random(f"bruise crowd {seed}")
        self.devices = bus.draw(self.rng, how_many)
        real, flat = C.Board, flip.files()
        C.Board = lambda files, top, **k: Board(flat, flip.TOP, put=0, **k)
        try:
            self.b = C.crowd(self.devices)
        finally:
            C.Board = real
        self.model = {a: bus.Device(r) for a, r in self.devices.items()}
        self.home = {a: self.b.read(C.DEVICES + a) for a in self.devices}
        self.ram = self.b.read(0, 512)
        self.begin, self.n = self.b.sim.snapshot(), self.b.n
        self.at = bytes(self.begin).index(struct.pack("<512H", *self.ram))          # where the simulator keeps the SRAM

    def fixed(self):
        """Everything that never changes while CROWD runs. A register that the bus can't write is among it, one that it can is not"""
        code = C.firmware()
        out = {C.CODE + i: w for i, w in enumerate(code)}
        out |= {C.DEVICES + a: 0 for a in range(128) if a not in self.devices}
        for a, w in self.home.items():
            out |= {(w & 511) + i: free << 8 | v for i, (v, free) in enumerate(self.devices[a]) if not free}
        listen = C.LISTEN.format(last=6, direction=C.DIRECTION)
        settings = {R.E_SHIFT: R.shift_cfg(tx_bits=9, rx_bits=15, tx_lsb=False, rx_lsb=False, autopull=False, autopush=False),
                    R.E_LANECFG: R.lane_cfg({C.SDA: {"od"}, C.TURNED: {"inv_in"}}), R.E_LANEIN0: R.lane_in(R.uio(C.SCL), R.uio(C.SDA)),
                    R.E_LANEIN1: R.lane_in(R.uio(C.SDA)), R.E_DIV_INT: 1}
        for e, text in ((C.EARS, listen), (C.VOICE, C.ANSWER)):
            p = C.assemble(text)
            out |= {R.BANK_BASE + 32 * e + p.origin + i: w for i, w in enumerate(p.words)}
            out |= {R.eng(e, a): settings.get(a, 0) for a in SETTINGS + [R.E_LANECFG, R.E_DIV_INT]}
            out |= {R.eng(e, R.E_WRAP): p.wrap_target << 8 | p.wrap}
            if e == C.EARS:
                out |= {R.eng(e, R.E_START): p.start}
        out |= {R.glob(R.G_PINSEL) + p: 0 for p in range(14)}
        out[R.glob(R.G_PINSEL) + R.uio(C.SDA)] = R.pinsel(C.VOICE, C.SDA)
        return out

    def trial(self, spot=None, bit=0, late=0, nurse=False, transactions=60, last=15, longer=150, times=bus.PLUS):
        """(what became of it, how many transactions went wrong, number of the last of them, the first complaint). Who is not well after
        so many `transactions` gets the `longer` time"""
        b, rng = self.b, random.Random(f"{spot} {bit} {late}")
        b.sim.restore(self.begin)
        b.n, b.every_clock, b.spi = self.n, [], bus.CSN
        model, m = copy.deepcopy(self.model), None
        m = bus.Master(b, times, rng)
        if spot:
            at = b.n + late

            def needle(s):
                if b.n == at:
                    s.where, s.mask, s.put = flip.NUMBER[spot], 1 << bit, 1
                elif b.n == at + 1:
                    s.put = 0
            b.every_clock = [needle]
        writes = [x for x in rounds(self.fixed(), 16)] if nurse else []
        bad, why, k, gone = [], None, 0, set()
        for n in range(longer):
            if n == transactions and max(bad, default=-1) < n - last:
                break
            if writes:
                while len(m.host) < 2500:
                    m.host.extend(bus.host_write(b, *writes[k % len(writes)]))
                    k += 1
                    if k % len(writes) == 0:
                        while m.host:
                            m.step()
                        self.look(b)
                        m.now = b.ns
            try:
                wrong = bus.talk(m, model, rng, 1)
            except (bus.Late, AssertionError) as e:
                wrong = str(e)
            m.now = b.ns                                        # it waited for the nurse
            if not wrong:
                m.wait(4000)                                    # the last byte is still being written down
                now = self.registers(b)
                gone |= {a for a, (r, _) in now.items() if r is None} if bad else set()     # it was counted, and is again when somebody asks for it
                if any(now[a][0] != [r[0] for r in d.r] for a, d in model.items() if a not in gone):
                    wrong = "a register has changed"
            if wrong:
                bad.append(n)
                why = why or wrong
                while m.host:                                   # the nurse goes on whatever happens on the bus
                    m.step()
                self.clear(m)
                for a, (r, at_) in self.registers(b).items():
                    if r is not None:
                        model[a].at = at_
                        for x, v in zip(model[a].r, r):
                            x[0] = v
        else:
            n += 1
        end = max(bad, default=-1)
        self.rounds = k / len(writes) if writes else 0
        what = "right" if not bad else "healed" if end < n - last else "dead" if len([x for x in bad if x >= n - last]) > last // 2 else "wrong"
        return what, len(bad), end, why

    def registers(self, b):
        out = {}
        ram = self.peek(b)
        for a, h in self.home.items():
            w, n = ram[C.DEVICES + a], len(self.devices[a])
            base = h & 511
            out[a] = ([x & 0xFF for x in ram[base:base + n]], (w & 511) - base) if w >> 9 == h >> 9 and base <= w & 511 < base + n else (None, None)
        return out

    def peek(self, b):
        """The SRAM, without a clock"""
        return struct.unpack_from("<512H", bytes(b.sim.snapshot()), self.at)

    def look(self, b):
        """The nurse's questions. Is every device where it belongs? Its pointer may move, its place and size not. May the bus
        write what it could write before? Does the listener run? Does the
        byte-engine stand still although there is something to read? Does the other engine hold the data line and has stopped?"""
        words = b.read(C.DEVICES, 128)
        for a, h in self.home.items():
            w, n = words[a], len(self.devices[a])
            if w >> 9 != h >> 9 or not h & 511 <= w & 511 < (h & 511) + n:
                b.write(C.DEVICES + a, h)
        words = b.read(C.REGISTERS, 256)
        for a, h in self.home.items():
            for i, (_, free) in enumerate(self.devices[a], (h & 511) - C.REGISTERS):
                if words[i] >> 8 != free:
                    b.write(C.REGISTERS + i, free << 8 | words[i] & 0xFF)
        if not b.read(R.glob(R.G_CTRL)) & 1 << C.EARS:
            b.write(R.glob(R.G_CTRL), 1 << C.EARS)
        if b.read(R.eng(C.EARS, R.E_STATUS)) & 0x20 and len({b.read(R.glob(R.BE_STAT)) for _ in range(4)}) == 1:
            b.write(R.glob(R.G_CTRL), 0x500)
        if not b.read(R.glob(R.G_CTRL)) & 1 << C.VOICE and not b.read(R.eng(C.VOICE, R.E_LANES)) & 1 << C.SDA:
            b.write(R.eng(C.VOICE, R.E_PC), 0xF)                # all its lines high

    @staticmethod
    def clear(m):
        """What a driver does after a mistake: let go, nine clocks if somebody holds the line, and a STOP"""
        m.sda = m.other = 1
        m.now = m.b.ns
        m.wait(2000)
        for _ in range(9):
            if m.line:
                break
            m.scl = 0
            m.wait(2000)
            m.scl = 1
            m.wait(2000)
        m.scl = 0
        m.wait(1000)
        m.sda = 0
        m.wait(1000)
        m.scl = 1
        m.wait(1000)
        m.sda = 1
        m.wait(2000)
        m.sda = 0                               # an empty message: the program writes down where it was
        m.wait(2000)
        m.sda = 1
        m.wait(4000)
