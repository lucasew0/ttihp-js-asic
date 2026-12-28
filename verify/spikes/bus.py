"""python spikes/bus.py [--filter] [--width N] [--program target|controller] [--hold NS]: an I2C message with one noise spike, at every clock and on either line.

UM10204 asks fast-mode devices to ignore spikes of up to 50 ns. The controller here uses the shortest times that fast mode allows. Only the
chip sees the spike. A run is good if both bytes are acknowledged, the host gets the data byte and nothing else, and the next message, without a spike, is right too.
--program controller: the chip is the controller and reads a byte. Good = the right words for the host and the right message on the wires."""

import argparse
import multiprocessing
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "fuzz"), os.path.join(HERE, "..", "events")]

import filter as spike_filter  # noqa: E402
import i2c as target  # noqa: E402
from design import CHIP, TOP  # noqa: E402
from errata.programs import I2C_CONTROLLER  # noqa: E402
from lib.board import Board, R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402

SCL, SDA = 1, 2
CLOCK = 1000 / 60


def message(data, hold=0, phase=0.0):
    """The levels of the controller for each clock, and the clocks at which it reads the two acknowledges. Fast mode's shortest times, in ns.
    `hold`: from the falling clock edge to the change of the data, 0 to 1200."""
    moves, t, reads = [], 700.0 + phase, []
    def at(when, line, v):
        moves.append((when, line, v))
    at(t, SDA, 0)                                           # START
    t += 600
    for byte in (target.ADDRESS << 1, data):
        for i in range(9):
            at(t, SCL, 0)
            at(t + hold, SDA, byte >> 7 - i & 1 if i < 8 else 1)
            t += 1300
            at(t, SCL, 1)
            if i == 8:
                reads.append(int((t + 300) / CLOCK))
            t += 600
    at(t, SCL, 0)
    at(t + 1200, SDA, 0)
    at(t + 1300, SCL, 1)
    at(t + 1900, SDA, 1)                                    # STOP
    end = t + 1900 + 1300
    level, out, moves = {SCL: 1, SDA: 1}, [], sorted(moves, key=lambda m: m[0])
    k = 0
    for n in range(int(end / CLOCK)):
        while k < len(moves) and moves[k][0] <= n * CLOCK:
            level[moves[k][1]] = moves[k][2]
            k += 1
        out.append(level[SCL] * SCL | level[SDA] * SDA)
    return out, reads


def board(filtered=False):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    p = target.target()
    lines = R.uio(0), R.uio(1)
    if filtered:
        lines = spike_filter.setup(b, 1, *lines)
    c = p.cfg
    b.setup_engine(0, assemble(target.TARGET), div=1, shift=c.shift, lanecfg=R.lane_cfg({1: {"od"}}), lanein0=R.lane_in(*lines))
    b.write(R.eng(0, R.E_REFLEX), R.reflex(count=8, mask=0xFF, match=target.ADDRESS << 1, value=0))
    b.write(R.glob(R.G_PINSEL) + R.uio(1), R.pinsel(0, 1))
    b.write(R.glob(R.G_CTRL), 3 if filtered else 1)
    b.clock(60)
    return b


def play(b, wave, reads, *spikes):
    """`spikes`: (clock, line, clocks) each. Returns the acknowledges."""
    s, acks, flip = b.sim, [], {}
    s.ui_in = b.spi | b.ui
    for first, line, width in spikes:
        for n in range(first, first + width):
            flip[n] = flip.get(n, 0) ^ line
    for n, v in enumerate(wave):
        if s.uio_oe >> 1 & 1:
            v &= ~SDA                                       # open drain: the chip pulls
        if n in reads:
            acks.append(v >> 1 & 1)
        s.uio_in = 0xFC | v ^ flip.get(n, 0)
        s.clock()
        b.n += 1
    return acks


def words(b):
    got = []
    while b.read(R.eng(0, R.E_STATUS)) >> 5 & 1:
        got.append(b.read(R.eng(0, R.E_RXFIFO)))
    return got


DATA, ASKED = 0x5C, target.ADDRESS << 1 | 1


class Controller:
    """The chip as the controller reads a byte from a target that is a few lines of Python. Every run starts from the same clock."""
    LENGTH = 3900                                           # clocks from the START to well past the STOP

    def __init__(self, filtered):
        b = self.b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
        lines = R.uio(0), R.uio(1)
        if filtered:
            lines = spike_filter.setup(b, 1, *lines)
        b.setup_engine(0, assemble(I2C_CONTROLLER), div=7, shift=R.shift_cfg(tx_bits=9, rx_bits=9, tx_lsb=False, rx_lsb=False, autopull=False),
                       lanecfg=R.lane_cfg({0: {"od"}, 1: {"od"}}), lanein0=R.lane_in(lines[1], lines[0]))
        b.write(R.eng(0, R.E_PC), 0b0011)
        b.write(R.glob(R.G_PINSEL) + R.uio(0), [R.pinsel(0, 1), R.pinsel(0, 0)])
        if filtered:
            b.write(R.glob(R.G_CTRL), 2)
        b.clock(60)
        for w in (ASKED << 1 | 1, 0xFF << 1 | 1):           # it lets the data line go for the byte it reads
            b.write(R.eng(0, R.E_TXFIFO), w)
        b.write(R.eng(0, R.E_CTRL), 3)
        self.fresh = b.sim.snapshot(), b.n

    def run(self, spike=None):
        b, (first, line, width) = self.b, spike or (0, 0, 0)
        b.sim.restore(self.fresh[0])
        b.n = self.fresh[1]
        s, falls, seen, was = b.sim, 0, [], 3
        s.ui_in = b.spi | b.ui
        answer = [1] * 9 + [0] + [DATA >> 7 - k & 1 for k in range(8)] + [1] * 11       # the target's level after so many falling edges
        for n in range(self.LENGTH):
            out, oe = s.uio_out, s.uio_oe
            v = 3 & ~(oe & ~out)                            # open drain
            v &= SCL | answer[min(falls, 28)] * SDA
            if was & SCL and not v & SCL:
                falls += 1
            if was & v & SCL and (was ^ v) & SDA:
                seen.append("STOP" if v & SDA else "START")
            elif v & ~was & SCL:
                seen.append(v >> 1 & 1)
            was = v
            s.uio_in = 0xFC | (v ^ line if first <= n < first + width else v)
            s.clock()
            b.n += 1
        return seen, words(b)


def control_tries(job):
    filtered, width, line, share, of, step = job
    c, bad, n = Controller(filtered), {}, 0
    right = c.run()
    assert right[1] == [ASKED << 1, DATA << 1 | 1] and right[0].count("STOP") == right[0].count("START") == 1, right
    for at in range(share, c.LENGTH - 300, of * step):
        seen, got = c.run((at, line, width))
        n += 1
        if got != right[1]:
            bad.setdefault("wrong data", []).append(at)
        elif seen != right[0]:
            bad.setdefault("wrong on the wires", []).append(at)
    return n, bad


def tries(job):
    hold, filtered, width, line, share, of, step = job
    b, bad, n = board(filtered), {}, 0
    wave, reads = message(0x5C, hold)
    again, reads2 = message(0xA3, hold)
    fresh = b.sim.snapshot(), b.n
    for at in range(share, len(wave) - width, of * step):
        b.sim.restore(fresh[0])
        b.n = fresh[1]
        n += 1
        why = None
        if play(b, wave, reads, (at, line, width)) != [0, 0]:
            why = "no acknowledge"
        elif (w := words(b)) != [0x5C]:
            why = "wrong data"
        else:
            if play(b, again, reads2) != [0, 0] or words(b) != [0xA3]:
                why = "the next message"
        if why:
            bad.setdefault(why, []).append(at)
    return n, bad


def count(program, filtered, width, step=1, hold=0, jobs=4):
    """{line: (moments tried, {what went wrong: [clocks]})}. `program`: target or controller."""
    out, run, who = {}, tries, (hold,)
    if program == "controller":
        run, who = control_tries, ()
    with multiprocessing.Pool(jobs) as p:
        for line, name in ((SCL, "SCL"), (SDA, "SDA")):
            total, bad = 0, {}
            for n, b in p.imap(run, [(*who, filtered, width, line, k * step, jobs, step) for k in range(jobs)]):
                total += n
                for k, v in b.items():
                    bad.setdefault(k, []).extend(v)
            out[name] = total, {k: sorted(v) for k, v in bad.items()}
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--filter", action="store_true")
    a.add_argument("--width", type=int, default=3, help="clocks of 16.7 ns")
    a.add_argument("--program", default="target", choices=("target", "controller"))
    a.add_argument("--step", type=int, default=1)
    a.add_argument("--hold", type=int, default=0, help="ns from the falling clock edge to the change of the data, for the target")
    a = a.parse_args()
    for line, (n, bad) in count(a.program, a.filter, a.width, a.step, a.hold).items():
        print(f"{line}: {n} moments, {sum(map(len, bad.values()))} bad:", {k: len(v) for k, v in bad.items()}, {k: v[:6] for k, v in bad.items()})
