"""The golden model of a bit-engine that lets go of the line by itself when it loses against another sender.

  out l0 tsr look yield

`look`   Did somebody pull the line low while the bit before was a released (or driven) 1? Then this sender has lost: the collision flag is set.
`yield`  Who has lost leaves the line alone, from this very bit on, and goes through the rest of its word in silence.

As CAN, I2C and SMBus settle who may speak when several begin at once. The number bits and the bit behind them get both words (a bit is looked at when the next one
goes out), the rest only `yield`: a damaged bit there is no lost race. At the end of the word `jmp coll` tells the program how it went. Only for uncoded bits; the first bit
after a WAIT looks at nothing, for it has no bit before it."""

from model.chip import Chip
from model.engine import Engine, bit


class Yielding(Engine):
    def step(self, instr, wires, *a, **k):
        self.lin, self.raised = self.lane_in(wires), 0
        return super().step(instr, wires, *a, **k)

    def execute(self, *a):
        act = super().execute(*a)
        act.events = act.events | (self.raised << 1)
        return act

    def raw_level(self, instr, lane, b, wire):
        s = self.s
        beaten = bit(instr, 2) & s.tx_seen & bit(wire, lane) & (bit(self.lin, lane) ^ 1)
        self.raised = beaten
        s.collision = s.collision | beaten
        return b | (bit(instr, 1) & s.collision)


class YieldingChip(Chip):
    def reset(self):
        super().reset()
        for e in self.engines:
            e.__class__ = Yielding
