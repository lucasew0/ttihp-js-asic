"""Reference for the input spike filter (idea 123). One instance per lane.

`length` is cfg_filt[6:4]; `enable` is the lane's bit of cfg_filt[3:0]. The filtered value changes only
after the raw input has held the new level for `length`+1 consecutive clocks, so a pulse of up to
`length` clocks is ignored. While disabled the filtered value tracks the raw input, so enabling is
glitch-free and, with every lane disabled, the engine sees the raw input exactly as before."""


class Lane:
    def __init__(self):
        self.val = 1          # matches the RTL reset (idle high)
        self.cnt = 0

    def step(self, raw, enable, length):
        """Advance one clock with raw input level `raw`. Returns the filtered level for THIS clock
        (the value held before this clock's update, i.e. what `lin` shows on this clock)."""
        out = raw if not enable else self.val
        if not enable:
            self.val, self.cnt = raw, 0
        elif raw == self.val:
            self.cnt = 0
        elif self.cnt >= length:
            self.val, self.cnt = raw, 0
        else:
            self.cnt += 1
        return out
