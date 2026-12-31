"""The ways an RP2040 or RP2350 talks SPI, for talk.py.

`pl022`   its SPI block (ARM PL022). In mode 0 it lifts CS_n by itself after every byte (ARM DDI 0194, 3.3: with SPH=0 the select "must be pulsed HIGH
          between each data word transfer"), in mode 3 it keeps it low. MISO is taken when SCK rises
`Pio`     a program for its PIO, run instruction by instruction in Nathan Young's emulator (PyPI: rp2040-pio-emulator, with adafruit-circuitpython-pioasm).
          An input is seen two clocks late, because the PIO has the same two registers in a row as we have, unless they are bypassed"""

from collections import deque

import adafruit_pioasm
import pioemu

from talk import CSN, MOSI, SCK, Computer, T

# what everybody writes first: MISO at the rise
AT_THE_RISE = """
.side_set 1
    out pins, 1   side 0 [{low}]
    in  pins, 1   side 1 [{high}]
"""
# ours: MISO at the very end of the bit, just before SCK falls again
AT_THE_END = """
.side_set 1
    out pins, 1   side 0 [{low}]
    nop           side 1 [{high}]
    in  pins, 1   side 1
"""


def nothing(state: pioemu.State) -> int:           # what comes in decides nothing in these programs
    return 0


def pl022(period, mode):
    return Computer(period, None, mode=mode, frames=0 if mode == 3 else 8)


class Pio(Computer):
    """`cycles`: of the PIO per bit. `tick`: ns of one. `late`: clocks an input needs (0 if bypassed)"""

    def __init__(self, text, cycles, tick, late=2):
        low = cycles // 2
        fill = {"low": low - 1, "high": cycles - low - (2 if "nop" in text else 1)}
        self.code, self.tick, self.late, self.cycles = adafruit_pioasm.assemble(text.format(**fill)), tick, late, cycles
        self.rest = self.settle = 0

    def message(self, data, t, cut=None):
        assert cut is None
        out, looks = [(t, SCK, 0), (t + 3 * T, CSN, 0)], []
        t += 3 * T
        t += 4 * self.tick                      # the processor lowers CS_n, then fills the queue
        start = pioemu.State(pin_directions=3, transmit_fifo=deque(v << 24 for v in data))
        level = {0: 1, 1: 0}                    # pin of the emulator: last level (0 MOSI, 1 SCK)
        for before, after in pioemu.emulate(list(self.code), initial_state=start, stop_when=lambda op, s: len(looks) == 8 * len(data), auto_pull=True, pull_threshold=8,
                                            shift_osr_right=False, shift_isr_right=False, out_base=0, out_count=1,
                                            side_set_base=1, side_set_count=1, input_source=nothing):
            for pin, to in ((0, MOSI), (1, SCK)):
                v = after.pin_values >> pin & 1
                if v != level[pin]:
                    level[pin] = v
                    out.append((t + before.clock * self.tick, to, v))
            if self.code[before.program_counter] >> 13 == 2:            # IN
                looks.append(t + (before.clock - self.late) * self.tick)
            last = after.clock
        t += (last + 4) * self.tick             # the last byte is in the queue: the processor lifts CS_n
        out += [(t, CSN, 1), (t + self.tick, SCK, 0)]
        return out, looks, t + 8 * self.tick
