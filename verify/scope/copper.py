"""A real wire with a device on it, and four parts on the board: the chip sees its voltage only through two of its ordinary input pins.

        wire ---- the device, a pull-up resistor, perhaps somebody else who holds it
          |-------------------------- pin LOOK (sees 0 or 1, as always)
          '--- RS ---+--- RD ---+--- R1 --- pin SLOW (fast pulses)
                     |          |
                pin SENSE       C1

All voltages are parts of the chip's supply. The levels at which the pins change, their hysteresis and their noise are not known to the program, nor how far
the parts are off."""

import ctypes
import hashlib
import os
import random
import subprocess
import tempfile

CLOCK = 1e3 / 60                        # ns
RS, RD, R1, C1, CPIN = 68e3, 33e3, 3.3e3, 22e-9, 8e-12
D, I = ctypes.c_double, ctypes.c_int32


class State(ctypes.Structure):
    _fields_ = [(n, D) for n in "v slow node turn period rs rd r1 c1 cpin load".split()] + [("g", D * 4), ("gv", D * 4), ("limit", D * 2), ("hyst", D), ("noise", D),
                                                                                            ("seed", ctypes.c_uint64)] + [(n, I) for n in "level k events pins look sense slow_pin".split()]


def library():
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "copper.c")
    name = os.path.join(tempfile.gettempdir(), f"copper-{hashlib.sha256(open(source, 'rb').read()).hexdigest()[:16]}.so")
    if not os.path.exists(name):
        subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-o", f"{name}.{os.getpid()}", source, "-lm"], check=True)
        os.replace(f"{name}.{os.getpid()}", name)
    return ctypes.CDLL(name)


class Wire:
    def __init__(self, events, board=0, high=1.0, on=50.0, up=None, load=60e-12, held=None, noise=0.002, period=0.0):
        """`board`: which chip and parts these are. `events`: [(ns, level)] of the device, repeated every `period` ns; None: nobody there. `up`: None if the device
        drives both levels, else the pull-up to the supply in ohm (the device only pulls down). `high`: the supply of a device that drives both. `on`: its
        resistance. `held`: (ohm, volt) of somebody else"""
        r = random.Random(f"wire/{board}")
        off = lambda x, part: x * r.uniform(1 - part, 1 + part)
        nothing = 1e-7                                          # nothing is perfect
        device = [(1 / up, 1 / up)] if up else []
        both = [[*device, (1 / on, v * high / on)] for v in (0, 1)] if events and not up else [[*device, (1 / on, 0.0)] if events else device, device]
        pulls = [[(nothing, 0.0), *x, *([(1 / held[0], held[1] / held[0])] if held else [])] for x in both] + [[(1 / 40, v / 40)] for v in (0, 1)]
        g, gv = [sum(a for a, _ in x) for x in pulls], [sum(b for _, b in x) for x in pulls]
        self.ideal = dict(low=gv[0] / g[0], high=gv[1] / g[1], tau=load / (g[1] + 1 / (RS + RD)) * 1e9)       # (the scope's own resistors pull too)
        self.at = (D * max(1, len(events or [])))(*[t for t, _ in events or []])
        self.to = (I * max(1, len(events or [])))(*[v for _, v in events or []])
        self.s = State(v=self.ideal["high"], slow=0, node=0.5, turn=0, period=period, rs=off(RS, 0.01), rd=off(RD, 0.01), r1=off(R1, 0.05), c1=off(C1, 0.2),
                       cpin=off(CPIN, 0.3), load=load, g=(D * 4)(*g), gv=(D * 4)(*gv), limit=(D * 2)(r.uniform(0.42, 0.58), r.uniform(0.42, 0.58)),
                       hyst=r.uniform(0, 0.06), noise=noise, seed=r.getrandbits(63) | 1, level=1, k=0, events=len(events or []))
        self.lib = library()

    def run(self, sim, clocks, t, look, sense, slow):
        """The chip and its wire, so many clocks from t ns on"""
        s, c = self.s, sim._lib
        s.look, s.sense, s.slow_pin = look, sense, slow
        self.lib.run(ctypes.byref(s), self.at, self.to, ctypes.c_void_p(sim._p), ctypes.c_uint32(clocks), D(t), D(CLOCK), c.get_uio_out, c.get_uio_oe, c.set_uio_in, c.clock_)
