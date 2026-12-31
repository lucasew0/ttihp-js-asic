"""The golden model of a bit-engine that keeps appointments and notes the time.

  wait time          until the timer has reached the next word of the TX queue; the word is taken. Up to 32,767 clocks ahead. If the moment has gone by already, the engine goes
                     on at once and the error flag is set
  wait rise l0 stamp until the edge; what the timer showed in that clock goes into the RX queue. If that is full, the moment is lost and the error flag is set

All engines read the same timer, so that they can act on the same clock or a chosen number of clocks apart, whatever the byte-engine is doing meanwhile. ARTIQ, which runs quantum
experiments, does all its input and output like this (RTIO, by Sebastien Bourdeauducq), and Intel's network chips send a packet at a launch time."""

from model.chip import Chip
from model.engine import Engine, bit, field_


class OnTime(Engine):
    now = 0

    def op_wait(self, instr, lin, fifo, act):
        s, source = self.s, instr & 15
        if source == 5:
            since = (self.now - fifo.tx_head) & 0xFFFF
            if fifo.tx_empty or bit(since, 15):
                return
            act.tx_pop = 1
            if since != 0:
                s.error, act.events = 1, act.events | 4
        elif source == 6:
            lane, pol = field_(instr, 4, 2), bit(instr, 7)
            now, before = bit(lin, lane), bit(s.lin_d, lane)
            if now == before or now != pol:
                return
            s.rx_level = now
            self.push(self.now, fifo, act, 1)
        else:
            return super().op_wait(instr, lin, fifo, act)
        if s.half == 0:
            self.side_set(instr)
        self.stalled()
        act.resync = bit(instr, 6)
        s.delay = field_(instr, 8, 3)
        s.pc = self.next_pc()


class OnTimeChip(Chip):
    kind = OnTime

    def reset(self):
        super().reset()
        for e in self.engines:
            e.__class__ = self.kind

    def step(self, *a, **k):
        for e in self.engines:
            e.now = self.glue.timer
        return super().step(*a, **k)
