"""Every order in which things can happen on the wires, for one bit-engine program.

The other side of the wires changes one line at a time and waits until the program is at rest again. From every situation
that can be reached (the engine's state, the rules' state, the levels) every possible next change is tried, until nothing
new turns up. So the answer covers all sequences of changes, of any length and with any data. How fast the changes may come
is not covered here (opponent/, timing/). The engine is the Python model that is proved equal to the Verilog; `replay` runs a
sequence on the Verilog of the whole chip."""

import os
import sys
from collections import deque
from dataclasses import astuple, fields

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.join(HERE, ".."), os.path.join(HERE, "../../sw"), os.path.join(HERE, "../../test")) if p not in sys.path]
from braavos import regs as R  # noqa: E402
from braavos.bitasm import assemble  # noqa: E402
from model import engine as M  # noqa: E402

NAMES = [f.name for f in fields(M.State)]
CALM = ("tx_gap", "rx_gap", "tx_wait", "rx_wait", "tx_seen", "rx_seen", "tx_timed", "rx_timed", "tx_run", "rx_run", "tx_last",
        "rx_last", "rx_level", "lin_d", "irq", "frac")    # only stuffing, NRZI, the host or a fraction would look at them


class Program:
    """`lanes`: lane -> name of the wire it is on. `drives`: the lanes that drive it, "od" (open drain) or "oe"."""

    def __init__(self, text, lanes, drives, shift, reflex=(), code=0, queue=()):
        assert not code, "raw bits only"
        self.text, self.words, self.lanes, self.drives = text, assemble(text), lanes, drives
        p = self.words
        self.shift, self.reflex = shift, tuple(reflex)
        self.cfg = M.Config(start=p.start, wrap_top=p.wrap, wrap_bot=p.wrap_target, div_int=1, shift=shift,
                            lane=R.lane_cfg({i: {how} for i, how in drives.items()}))
        for k in range(len(self.reflex) // 2):
            self.cfg.rf_mask[k], self.cfg.rf_match[k], self.cfg.rf_ctl[k] = self.reflex[2 * k] >> 8, self.reflex[2 * k] & 255, self.reflex[2 * k + 1]
        self.queue = list(queue)                                # replies that never run out
        self.code = list(p.words) + [0xE000] * (64 - len(p.words))
        self.msb, self.log = not shift >> 9 & 1, None

    def begin(self):
        return M.State(run=1, pc=self.cfg.start)

    def wires(self, s, outside):
        """The levels: a line is low if either side pulls it low; a push-pull pin is the engine's alone."""
        w = dict(outside)
        for lane, how in self.drives.items():
            n, level = self.lanes[lane], s.lanes >> lane & 1
            w[n] = w.get(n, 1) & level if how == "od" else level
        return w

    def settle(self, state, was, outside, room=4, limit=400):
        """The other side's levels go from `was` to `outside`; clocks until the engine is at rest. Returns (state, words pushed, words taken, [levels, each time they change])."""
        e, s = M.Engine(True, self.cfg, M.State(*state)), None
        s = e.s
        seen, words, queue, taken = [], [], list(self.queue), 0
        level = lambda w: sum(w[n] << i for i, n in self.lanes.items())
        delay = [self.wires(s, was)] * 2                      # the chip's two input stages
        s.lin_d = level(delay[0])
        rounds = {}
        for t in range(limit):
            now = self.wires(s, outside)
            if not seen or seen[-1] != now:
                seen.append(now)
            lin = level(delay[0])
            delay = [delay[1], now]
            fifo = M.Fifos(queue[0] if queue else 0, int(not queue), int(len(words) >= room))
            act = e.execute(self.code[s.pc], lin, fifo)
            e.advance_divider(lin, act.resync, s.run)
            s.lin_d = lin
            if act.tx_pop:
                queue.pop(0)
                taken += 1
            if act.rx_push:
                words.append(act.rx_data)
            if t > 3:
                key = self.key(s)
                if key in rounds:                               # it goes round: always leave it at the same point of the round
                    loop = [k for k, at in rounds.items() if at >= rounds[key]]
                    return min(loop), words, taken, seen
                rounds[key] = t
                if act.tx_pop or act.rx_push or delay[0] != now:
                    rounds.clear()
        raise AssertionError(f"not at rest after {limit} clocks: {s}")

    def key(self, s):
        v = dict(zip(NAMES, astuple(s)))
        for n in CALM:
            v[n] = getattr(M.State, n)
        v["rsr"] = s.rsr & ((1 << s.rx_cnt) - 1) if self.msb else s.rsr >> (16 - s.rx_cnt) << (16 - s.rx_cnt) if s.rx_cnt else 0
        if not s.tx_cnt:
            v["tsr"] = 0
        return tuple(v[n] for n in NAMES)


def walk(program, rules, lines, start, limit=400_000):
    """Try every change of every line in `lines` from every situation. A line called "full" is the host: 1 means that the
    receive queue has no room. `program.log`, if it is a list, gets (situation, line, new situation, levels, words, words taken). Returns (situations, changes tried, [(what, sequence)])."""
    at, words, _, _ = program.settle(astuple(program.begin()), start, start)
    first_at = (at, rules.begin(), tuple(sorted(start.items())))
    came, todo, tried, wrong = {first_at: None}, deque([first_at]), 0, {}

    def way(k):
        out = []
        while came[k]:
            k, line = came[k]
            out.append(line)
        return out[::-1]
    while todo:
        k = todo.popleft()
        state, rule, outside = k
        for line in lines:
            outside = dict(outside)
            out = dict(outside)
            before = program.wires(M.State(*state), out)
            out[line] ^= 1
            new, words, taken, seen = program.settle(state, outside, out, room=0 if out.get("full") else 4)
            tried += 1
            holds = {program.lanes[i] for i, how in program.drives.items() if how == "oe" or not M.State(*new).lanes >> i & 1}
            rule2, why = rules.step(rule, before, seen, words, holds)
            if why:
                if why not in wrong:
                    wrong[why] = way(k) + [line]
                continue                                        # what follows a mistake is not looked at
            k2 = (new, rule2, tuple(sorted(out.items())))
            if program.log is not None:
                program.log.append((k, line, k2, seen[-1], words, taken))
            if k2 not in came:
                came[k2] = (k, line)
                todo.append(k2)
                assert len(came) < limit, "too many situations"
    return len(came), tried, wrong


def on_the_chip(program, log, start, pins, gap=40):
    """The same changes on the Verilog of the whole chip, every one of them: the levels and the words must be the same.
    `pins`: line -> pin (0 to 7 are pulled up, 16 on are inputs only). The program runs in engine 0."""
    from fuzz.design import CHIP, TOP
    from lib.board import Board
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    at = [pins[program.lanes.get(i, next(iter(pins)))] for i in range(4)]
    b.setup_engine(0, program.words, div=1, shift=program.shift, lanecfg=program.cfg.lane, lanein0=R.lane_in(at[0], at[1]), lanein1=R.lane_in(at[2], at[3]))
    if program.reflex:
        b.write(R.eng(0, R.E_REFLEX), list(program.reflex))
    for i in program.drives:
        b.write(R.glob(R.G_PINSEL) + pins[program.lanes[i]], R.pinsel(0, i))
    s = b.sim

    def put(outside):
        b.ui = sum(outside[n] << p - 16 for n, p in pins.items() if p >= 16 and n in outside)
        for _ in range(gap):
            low = sum(1 << p for n, p in pins.items() if p < 8 and not outside.get(n, 1))
            s.ui_in, s.uio_in = b.spi | b.ui, ((s.uio_out & s.uio_oe) | (s.uio_oe ^ 255)) & (low ^ 255)
            s.clock()

    def level(n):
        p = pins[n]
        return s.uo_out >> p - 8 & 1 if 8 <= p < 16 else s.uio_in >> p & 1 if p < 8 else b.ui >> p - 16 & 1
    put(start)
    for v in program.queue:
        b.write(R.eng(0, R.E_TXFIFO), v)
    b.write(R.glob(R.G_CTRL), 1)
    put(start)
    saved = {log[0][0]: s.snapshot()}
    for k, line, k2, want, words, taken in log:
        s.restore(saved[k])
        b.ui = 0
        put(dict(k2[2]))
        got = {n: level(n) for n in want}
        assert got == want, (k, line, got, want)
        if words:                                               # the host fetches them, while the wires stand still
            have = [b.read(R.eng(0, R.E_RXFIFO)) for _ in words]
            assert have == words, (k, line, have, words)
        for v in program.queue[:taken]:
            b.write(R.eng(0, R.E_TXFIFO), v)
        if k2 not in saved:
            saved[k2] = s.snapshot()
    return len(log)
