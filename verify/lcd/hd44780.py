"""Golden model of a Hitachi HD44780 character-LCD controller on a 4-bit bus, independent of the chip.

It reads the waveform the chip drives on six pins (RS, E, and D4..D7) and reconstructs the bytes the
controller would latch, so idea 125 can check that the chip speaks the strobed parallel protocol. The
controller latches the four data lines on the FALLING edge of E; a byte is two such latches (high nibble
then low) once the 4-bit interface is engaged, but the power-on sequence that engages it is single
nibbles. RW is tied low (write only), so it is not modelled. Credit: the HD44780U datasheet.

No part of this reads the chip's own code; it only watches pins, the way a real panel would.
"""

NS = 1000.0 / 60.0                     # one 60 MHz clock, in ns (the chip's clock)
E_MIN_HIGH_NS = 450.0                  # datasheet PW(EH): E must be high at least this long


class Panel:
    def __init__(self, rs, e, d4, d5, d6, d7, ns_per_clock=NS):
        self.bit = {"RS": rs, "E": e, "D4": d4, "D5": d5, "D6": d6, "D7": d7}
        self.ns = ns_per_clock
        self.bytes = []                # (rs, value) as the controller would see them
        self.min_e_high_ns = None      # shortest E-high pulse seen (for the timing control)
        self.four_bit = False          # the interface starts 8-bit until the 0x2 nibble engages 4-bit
        self._hi = None                # a waiting high nibble, in 4-bit mode

    def _pin(self, word, name):
        return word >> self.bit[name] & 1

    def _nibble(self, word):
        return (self._pin(word, "D4") | self._pin(word, "D5") << 1
                | self._pin(word, "D6") << 2 | self._pin(word, "D7") << 3)

    def feed(self, trace):
        """trace: the pins sampled once per chip clock (a list of ints, one bit per pin). Find every
        falling edge of E, time the pulse, and latch the nibble that stood on the lines. E idles low,
        so edge detection is armed only once E has first been seen low — this discards the undriven
        pins floating high at reset, which would otherwise read as a spurious first falling edge."""
        prev, high_since, armed = 0, None, False
        for t, word in enumerate(trace):
            e = self._pin(word, "E")
            if not armed:                            # wait for the idle-low state the controller needs
                if e == 0:
                    armed, prev = True, 0
                continue
            if e and not prev:                       # rising edge: E pulse begins
                high_since = t
            if not e and prev:                       # falling edge: the controller latches here
                if high_since is not None:
                    ns = (t - high_since) * self.ns
                    self.min_e_high_ns = ns if self.min_e_high_ns is None else min(self.min_e_high_ns, ns)
                self._latch(self._nibble(word), self._pin(word, "RS"))
            prev = e
        return self.bytes

    def _latch(self, nibble, rs):
        if not self.four_bit:
            self.bytes.append((rs, nibble << 4))     # 8-bit init: the controller sees only DB7..DB4
            if nibble == 0x2:                        # "set 4-bit interface" — engage it after this nibble
                self.four_bit = True
            return
        if self._hi is None:                         # first of a pair: the high nibble
            self._hi = (nibble, rs)
        else:                                        # second: the low nibble completes the byte
            hi, hrs = self._hi
            self._hi = None
            self.bytes.append((rs, hi << 4 | nibble))

    def timing_ok(self):
        """True only if every E pulse met the datasheet's minimum high time."""
        return self.min_e_high_ns is not None and self.min_e_high_ns >= E_MIN_HIGH_NS
