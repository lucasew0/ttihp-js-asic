"""1-Wire (Maxim/Dallas) master by program alone -- the oracle half: a faithful DS18B20 slave, the
Dallas CRC-8, the standard-speed timing windows, and a reference Python master, all co-simulated on one
open-drain wire at one microsecond a step.

1-Wire is our first open-drain, half-duplex, single-wire bus with a presence pulse and slave-driven read
slots -- unlike every serial line we have done, the master and the slave take turns pulling the SAME wire
low against a pull-up, and a "read" is the master starting a slot and the slave deciding whether to hold
the wire down. This file is the independent judge: a reactive slave that reacts to the resolved wire level
microsecond by microsecond (exactly as the chip test will drive it from b.sim), the CRC-8 a DS18B20 puts at
the end of its ROM and scratchpad, and a timing judge that holds the data-sheet's fixed slot windows (like
a real receiver, not an auto-period one). The chip's bit-engine PHY, built next, drops in where `Master` is.

Standard speed, microseconds. Sources: Analog/Maxim "1-Wire Communication Through Software" (AN126) and the
DS18B20 data sheet; the CRC-8 polynomial x^8+x^5+x^4+1 (0x31, reflected), as on every 1-Wire ROM.
"""

# --- the Dallas/Maxim CRC-8 (reflected 0x31), as it sits at the end of a 1-Wire ROM or scratchpad --------

def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


# --- standard-speed timing windows, microseconds -------------------------------------------------------

class T:
    RESET_LOW_MIN = 480       # master holds low at least this for a reset
    PRESENCE_WAIT = (15, 60)   # slave waits this long after the master releases, then pulls low
    PRESENCE_LOW = (60, 240)  # and holds the presence pulse this long
    PRESENCE_SAMPLE = 70       # master samples presence about here after releasing (must see low)
    W0_LOW = (60, 120)         # a write-0 slot: master low this long
    W1_LOW = (1, 15)           # a write-1 (and a read) slot: master low only this long
    SLOT = 60                  # every bit slot is at least this long, plus >=1us recovery
    READ_SAMPLE = 13           # master samples a read bit about here after starting the slot
    READ_HOLD = 30             # a slave sending a 0 holds the wire low about this long into a read slot


# --- the wire: open drain, low if anyone pulls, else the pull-up holds it high -------------------------

class Wire:
    def __init__(self):
        self.master_low = False
        self.slave_low = False

    @property
    def level(self):
        return 0 if (self.master_low or self.slave_low) else 1


# --- a faithful DS18B20 slave, reacting to the resolved wire one microsecond at a time ------------------

class Slave:
    """Give it a ROM (8 bytes, the 8th a CRC-8 of the first 7) and, optionally, a scratchpad. step(master_low)
    is called every microsecond with whether the master is pulling the wire low; it returns the slave's own
    pull (True = it is pulling low). The resolved wire level for that microsecond is 0 if either pulls."""

    def __init__(self, rom, scratchpad=None, present=True):
        assert len(rom) == 8 and crc8(rom[:7]) == rom[7], "ROM needs a valid CRC-8 in its 8th byte"
        self.rom, self.scratchpad, self.present = rom, scratchpad or [], present
        self.t = 0
        self.prev = 1
        self.low_since = None
        self.mode = "idle"        # idle -> cmd (reset seen) -> sending (a read-ROM/scratchpad answer)
        self.pull_from, self.pull_until = -1, -1      # the slave pulls low during [pull_from, pull_until)
        self.bits_in = []
        self.cmd = None
        self.send_bits = []       # queued outgoing bits (LSB first), one consumed at each read slot start

    def _pulling(self, t):
        return self.pull_from <= t < self.pull_until

    def step(self, master_low):
        slave_low = self._pulling(self.t)
        level = 0 if (master_low or slave_low) else 1
        falling = self.prev == 1 and level == 0
        rising = self.prev == 0 and level == 1
        # only a low the MASTER starts is a slot; the slave's own presence/read pull is not a command
        if falling and master_low:
            self.low_since = self.t
            # at the start of a read slot a sending slave that owes a 0 begins holding the wire low
            if self.mode == "sending" and self.send_bits:
                if self.send_bits.pop(0) == 0:
                    self.pull_from, self.pull_until = self.t, self.t + T.READ_HOLD
        if rising and self.low_since is not None:
            self._released(self.t - self.low_since)
            self.low_since = None
        self.prev = level
        self.t += 1
        return slave_low

    def _released(self, low_len):
        if low_len >= T.RESET_LOW_MIN:                 # a reset -> a presence pulse, if present
            self.bits_in, self.cmd, self.mode = [], None, "cmd"
            if self.present:
                self.pull_from = self.t + 30           # wait ~30 us after the master releases
                self.pull_until = self.t + 30 + 120    # then hold low ~120 us
            return
        if self.mode == "cmd" and self.cmd is None:     # a command bit: short low = 1, long low = 0
            self.bits_in.append(0 if low_len >= 30 else 1)
            if len(self.bits_in) == 8:
                self.cmd = sum(b << i for i, b in enumerate(self.bits_in))
                self._run_command()

    def _run_command(self):
        if self.cmd == 0x33:                            # READ ROM
            self.mode = "sending"
            self.send_bits = [(b >> i) & 1 for b in self.rom for i in range(8)]
        elif self.cmd == 0xCC:                          # SKIP ROM -> await a function command
            self.bits_in, self.cmd, self.mode = [], None, "cmd"
        elif self.cmd == 0xBE and self.scratchpad:       # READ SCRATCHPAD
            self.mode = "sending"
            self.send_bits = [(b >> i) & 1 for b in self.scratchpad for i in range(8)]
        else:
            self.bits_in, self.cmd, self.mode = [], None, "cmd"


# --- a reference Python master: turns a transaction into a microsecond pull-low trace -----------------
# The chip's bit-engine replaces this; here it lets us self-test the slave, the CRC and the judge.

class Master:
    def __init__(self, read_sample=T.READ_SAMPLE, reset_low=T.RESET_LOW_MIN):
        self.read_sample = read_sample
        self.reset_low = reset_low
        self.ops = []      # (kind, payload) recorded for the judge: ('reset',0) ('w',bit) ('r',0)
        self.trace = []    # (t_us, master_low) the master drove -- what the timing judge reads
        self.clock = 0

    def reset(self):
        self.ops.append(("reset", self.reset_low))

    def write_byte(self, byte):
        for i in range(8):
            self.ops.append(("w", (byte >> i) & 1))

    def read_byte(self):
        for _ in range(8):
            self.ops.append(("r", 0))

    # render + co-simulate against a slave; return (bytes_read, presence, slots) ------------------------
    def run(self, slave):
        read_bits, presence = [], None
        for kind, payload in self.ops:
            if kind == "reset":
                presence = self._do_reset(slave, payload)
            elif kind == "w":
                self._slot(slave, low=T.W0_LOW[0] + 5 if payload == 0 else T.W1_LOW[0] + 5, sample=None)
            else:
                read_bits.append(self._slot(slave, low=T.W1_LOW[0] + 5, sample=self.read_sample))
        out = [sum(b << i for i, b in enumerate(read_bits[k:k + 8])) for k in range(0, len(read_bits), 8)]
        return out, presence

    def _step(self, slave, master_low):
        self.trace.append((self.clock, bool(master_low)))
        self.clock += 1
        slave_low = slave.step(master_low)
        return 0 if (master_low or slave_low) else 1

    def _do_reset(self, slave, low):
        for _ in range(low):
            self._step(slave, True)
        seen_low = False
        for us in range(400):                 # watch the line after releasing
            lvl = self._step(slave, False)
            if us == T.PRESENCE_SAMPLE:
                seen_low = (lvl == 0)
        return seen_low

    def _slot(self, slave, low, sample):
        bit = 1
        for us in range(max(low, T.SLOT) + 2):      # a slot lasts the low plus >=60 us and recovery
            lvl = self._step(slave, us < low)
            if sample is not None and us == sample:
                bit = lvl
        return bit


# --- the timing judge: does a recorded master waveform keep the data-sheet's fixed windows? ------------

def judge(trace):
    """trace: list of (t_us, master_low_bool). Returns a list of complaints, empty if every slot is legal.
    A slot is a low stretch; a reset is a low stretch >= 480us; any other must sit in a write window."""
    lows, start = [], None
    for t, low in trace:
        if low and start is None:
            start = t
        elif not low and start is not None:
            lows.append((start, t - start)); start = None
    if start is not None:
        lows.append((start, trace[-1][0] + 1 - start))
    bad = []
    for at, length in lows:
        if length >= T.RESET_LOW_MIN:
            continue
        in_w0 = T.W0_LOW[0] <= length <= T.W0_LOW[1]
        in_w1 = T.W1_LOW[0] <= length <= T.W1_LOW[1]
        if not (in_w0 or in_w1):
            bad.append(f"low of {length} us at {at} us is neither a reset, a write-0 ({T.W0_LOW}) nor a write-1/read ({T.W1_LOW})")
    return bad
