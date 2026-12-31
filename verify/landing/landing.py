"""The golden model of a byte-engine whose WAITEV brings the word along and lands at the right place.

  waitev mask8 [, rd] [, jump]

It sleeps until an event of the mask is there, and takes the lowest one. With rd the word that came is in rd afterwards (from the queue of engine 0 to 3 or from the
mailbox; for other events the timer), and the flags are set as by `in`. With `jump` it goes on 0, 1, 2 ... words further, one for each lower event of the mask:

        waitev 0x25, r1, jump
        b      word_from_0          ; r1 has it already
        b      word_from_2
        ...                         ; the last one needs no branch: a word from the host"""

from model.byte_engine import SLEEP, ByteEngine
from model.chip import Chip
from model.engine import bit, field_, pick

PORT = [0x0D, 0x2D, 0x4D, 0x6D, 0xB8, 0xB0, 0xB8, 0xB8]             # what is read for each event


class Landing(ByteEngine):
    def step(self, run, grant, valid, data, events):
        slept = self.phase == SLEEP
        if slept:                                                   # stopped by the host, it leaves the word in the queue
            events = pick(run | (field_(self.ir, 9, 3) == 0), events, 0)
        super().step(run, grant, valid, data, events)
        if not slept:
            return
        lower = 0                                                   # events of the mask below this one
        for k in range(8):
            if bit(self.ir, k) & bit(events, k):
                if bit(self.ir, 8):
                    self.pc = (self.pc + lower) & 511
                self.dest_or_none(field_(self.ir, 9, 3), PORT[k])
                return
            lower = lower + bit(self.ir, k)

    def dest_or_none(self, rd, port):
        if rd != 0:
            self.dest = rd
            self.access(0, 0x8000 | port)


class LandingChip(Chip):
    def reset(self):
        super().reset()
        self.byte.__class__ = Landing

    landed = frozenset()                                            # (which event, taken into which register, how many words were skipped)

    def step(self, *a, **k):
        old, asleep, pc = self.byte, self.byte.phase == SLEEP, self.byte.pc
        super().step(*a, **k)
        if asleep and old is self.byte and old.phase != SLEEP and old.ir & 0xF00:
            self.landed |= {(old.addr & 255 if old.req else 0, old.dest if old.req else 0, old.pc - pc)}
        self.byte.__class__ = Landing                              # (a reset by G_CTRL makes a new one)
