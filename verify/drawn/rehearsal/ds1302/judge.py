"""Judge for a DS1302 (device side). The partner is the controller: it drives CE and SCLK, and IO while it sends. Rules and limits: TASK.md."""

SIGNALS = {"CE": "in", "SCLK": "in", "IO": "io-down"}
IDLE = {"CE": 0, "SCLK": 0}

# limits of the data sheet for 5 V, in ns
T_DC, T_CDH = 50, 70            # IO before and after a rising edge of SCLK
T_CDD = 200                     # falling edge of SCLK to valid data of the chip
T_CL = T_CH = 250               # SCLK low and high
T_CC, T_CCH, T_CWH = 1000, 60, 1000     # CE to SCLK, SCLK to CE, CE low
T_CDZ = T_CCZ = 70              # CE low, or SCLK high, to the chip's letting go of IO
EPS = 0.5                       # rounding of times, in the chip's favour

CLOCK_NAMES = ["seconds", "minutes", "hours", "date", "month", "day", "year", "control", "trickle charger"]
WP = 0x80


# ----------------------------------------------------------------------------------------------------------- contents

def bcd(n):
    return n // 10 << 4 | n % 10


def legal(rng, reg, wp=None):
    """A value that the controller or the host may put into this clock register"""
    if reg == 0:
        return rng.choice((0, 0x80)) | bcd(rng.randrange(60))
    if reg == 1:
        return bcd(rng.randrange(60))
    if reg == 2:
        return bcd(rng.randrange(24)) if rng.random() < .5 else 0x80 | rng.choice((0, 0x20)) | bcd(rng.randint(1, 12))
    if reg == 3:
        return bcd(rng.randint(1, 31))
    if reg == 4:
        return bcd(rng.randint(1, 12))
    if reg == 5:
        return rng.randint(1, 7)
    if reg == 6:
        return bcd(rng.randrange(100))
    if reg == 7:
        return rng.choice((0, WP)) if wp is None else wp
    return rng.randrange(256)


def legal_clock(rng, wp, n=9):
    return [legal(rng, r, wp) for r in range(n)]


def random_ram(rng, n=31):
    return [rng.randrange(256) for _ in range(n)]


def bits(data):
    return [b >> i & 1 for b in data for i in range(8)]


def hexes(data):
    return " ".join(f"{b:02X}" for b in data)


# --------------------------------------------------------------------------------------------------------- the controller

class Controller:
    """Makes the transfers, knows what the chip must contain, and measures what the chip did with IO"""

    def __init__(self, w, speed=None):
        self.w, self.rng = w, w.rng
        r = self.rng
        self.speed = speed or r.choice(("limit", "fast", "even", "slow"))
        self.half = r.uniform(260, 1500)
        self.pauses = 0 if self.speed == "limit" else r.choice((0, 0, 0.01, 0.03))
        self.data_style = r.choice(("early", "late", "fall", "any"))
        self.clock, self.ram = [0] * 9, [0] * 31
        self.seen = 0.0                 # IO has been checked up to here
        self.low_since = w.now          # CE
        self.quiet_since = w.now        # CE low, and no traffic of others
        w.note(f"SCLK: {self.speed}" + (f" {self.half:.0f} ns" if self.speed == "even" else "") + f", data: {self.data_style}")

    # speed
    def phase(self):
        r = self.rng
        t = {"limit": 250, "even": self.half}.get(self.speed) or (r.uniform(250, 420) if self.speed == "fast" else r.uniform(700, 4000))
        if self.pauses and r.random() < self.pauses:
            t += r.uniform(1e3, 50e3)
        return t

    def more(self, least, usual):
        """A time that has only a lower limit"""
        r = self.rng
        return least if self.speed == "limit" or r.random() < .3 else least + r.uniform(0, usual)

    # one transfer
    async def transfer(self, what, cmd, cmd_bits=8, out=(), read=0, expect=None, last_pulse=True):
        """Sends cmd_bits of cmd, then the bits `out`, or takes `read` bits. expect: the bits the chip has to answer; None: it has to keep silent.
        last_pulse: a read ends with a whole pulse of SCLK after its last bit, or without it."""
        w, r = self.w, self.rng
        await w.until(self.low_since + self.more(T_CWH, 5e3))
        self.check_io(None)
        w.drive("CE", 1)
        ce, rises, falls = w.now, [], []
        rise = ce + self.more(T_CC, 2e3)
        fall = None
        last_rise = ce - T_CDH
        for bit in [cmd >> i & 1 for i in range(cmd_bits)] + list(out):
            if rises:
                fall = last_rise + self.phase()
                rise = fall + self.phase()
            await self.send(bit, last_rise + T_CDH, fall, rise, falls)
            rises.append(w.now)
            last_rise = rise
        if rises:
            # the last pulse of what the controller sends ends, and it lets go of IO
            fall = last_rise + self.phase()
            await w.until(r.choice((last_rise + T_CDH, r.uniform(last_rise + T_CDH, fall), fall)))
            w.release("IO")
            await w.until(fall)
            w.drive("SCLK", 0)
            falls.append(w.now)
        for i in range(read):
            low = self.phase()
            if i == read - 1 and not last_pulse:
                await w.delay(max(low, T_CDD + T_CCH) - self.T_LAST)
                break
            await w.delay(low)
            w.drive("SCLK", 1)
            rises.append(w.now)
            await w.delay(self.phase())
            w.drive("SCLK", 0)
            falls.append(w.now)
        await w.delay(self.more(T_CCH, 1500) if rises else T_CC)
        w.drive("CE", 0)
        self.low_since = self.quiet_since = w.now
        await w.delay(r.uniform(150, 900))
        self.check_io((what, ce, rises, falls, self.low_since, expect))

    T_LAST = T_CCH              # a read without a last pulse: this much of the last low phase is the time before CE falls

    async def send(self, bit, first, fall, rise, falls):
        """Sets IO between `first` and T_DC before `rise`; SCLK falls at `fall` (None: it is low)"""
        w, r = self.w, self.rng
        latest = rise - T_DC
        change = {"early": first, "late": latest, "fall": min(latest, max(first, fall or first) + 20)}.get(self.data_style) or r.uniform(first, latest)
        change = max(change, w.now)
        steps = [(change, 1)] + ([(fall, 0)] if fall is not None else [])
        for t, is_data in sorted(steps):
            await w.until(t)
            if is_data:
                w.drive("IO", bit)
            else:
                w.drive("SCLK", 0)
                falls.append(w.now)
        await w.until(rise)
        w.drive("SCLK", 1)

    # what the chip did with IO
    def check_io(self, transfer):
        w, start, end = self.w, self.seen, self.w.now
        self.seen = end
        log = [e for e in w.chip_drives("IO", start) if e[0] < end]
        spans, now, since = [], None, None      # spans: [from, to, [(ns, level)]] while the chip drives
        for t, v in log:
            if v is not None and now is None:
                spans.append([t, None, []])
            if v is not None:
                spans[-1][2].append((t, v))
            if v is None and now is not None:
                spans[-1][1] = t
            now = v
        what, ce, rises, falls, ce_low, expect = transfer or ("no transfer", 0, [], [], 0, None)
        windows = []                            # (falling edge, end of the phase, what ends it)
        if expect is not None and len(rises) >= 8:
            for f in falls[7:]:
                up = next((x for x in rises if x > f), None)
                windows.append((f, up, "the rising edge of SCLK") if up is not None else (f, ce_low, "the falling edge of CE"))
        for a, b, _ in spans:
            home = [x for x in windows if x[0] - EPS <= a <= x[1] + T_CCZ]
            if not home:
                w.check(False, f"{what}: the chip drives IO from {a:.0f} ns on, where it must not"
                        + (f" (its answer begins at the falling edge of SCLK at {windows[0][0]:.0f} ns)" if windows and a < windows[0][0] else ""))
                return
            f, e, why = home[-1]
            if b is None or b > e + T_CCZ + EPS:
                w.check(False, f"{what}: the chip has to let go of IO within {T_CCZ} ns after {why} at {e:.0f} ns, and "
                        + ("still drives it" if b is None else f"did so after {b - e:.0f} ns"))
                return
        if expect is None:
            return
        got, bad = [], None
        for i, bit in enumerate(expect):
            if i >= len(windows):
                break
            f, e, _ = windows[i]
            a, b = f + T_CDD + EPS, e - EPS
            if a > b:
                break                           # cut off by CE before the bit had to be there
            level = None
            changes = []
            for t, v in log:
                if t <= a:
                    level = v
                elif t < b:
                    changes.append((t, v))
            final = changes[-1][1] if changes else level
            got.append(final)
            if bad is None and (level != bit or changes):
                say = lambda v: "not driven" if v is None else str(v)
                bad = f"bit {i % 8} of byte {i // 8}: expected {bit} from {T_CDD} ns after the falling edge of SCLK at {f:.0f} ns until {e:.0f} ns, came " \
                      + say(level) + "".join(f", then {say(v)} after {t - f:.0f} ns" for t, v in changes[:3])
        if bad:
            whole = [got[i:i + 8] for i in range(0, len(got) - 7, 8)]
            came = " ".join("--" if None in x else f"{sum(b << i for i, b in enumerate(x)):02X}" for x in whole)
            due = hexes([sum(b << k for k, b in enumerate(expect[i:i + 8])) for i in range(0, len(whole) * 8, 8)])
            w.check(False, f"{what}: {bad}" + (f"; bytes expected {due}, came {came}" if whole else ""))

    # transfers with a meaning; each keeps the model up to date
    @staticmethod
    def command(ram, address, read):
        return 0x80 | ram << 6 | address << 1 | read

    def protected(self):
        return bool(self.clock[7] & WP)

    def name(self, ram, address):
        return f"RAM byte {address}" if ram else CLOCK_NAMES[address]

    async def read(self, ram, address, nbits=8):
        cmd = self.command(ram, address, 1)
        data = bits([(self.ram if ram else self.clock)[address]])
        await self.transfer(f"read of {self.name(ram, address)} (command {cmd:02X}h)" + (f", broken off after {nbits} bits" if nbits < 8 else ""), cmd,
                            read=nbits, expect=data, last_pulse=self.rng.random() < .5)

    async def write(self, ram, address, value, nbits=8):
        cmd = self.command(ram, address, 0)
        await self.transfer(f"write of {value:02X}h to {self.name(ram, address)} (command {cmd:02X}h)" + (f", broken off after {nbits} bits" if nbits < 8 else ""),
                            cmd, out=bits([value])[:nbits])
        if nbits == 8 and (not self.protected() or (not ram and address == 7)):
            (self.ram if ram else self.clock)[address] = value

    async def burst_read(self, ram, nbits=None):
        data = bits(self.ram if ram else self.clock[:8])
        nbits = len(data) if nbits is None else nbits
        cmd = self.command(ram, 31, 1)
        await self.transfer(f"burst read of {nbits} bits of the {'RAM' if ram else 'clock'} (command {cmd:02X}h)", cmd, read=nbits, expect=data,
                            last_pulse=self.rng.random() < .5)

    async def burst_write(self, ram, data, drop=0):
        """drop: so many bits are missing at the end"""
        cmd = self.command(ram, 31, 0)
        out = bits(data)
        out = out[:len(out) - drop]
        await self.transfer(f"burst write of {len(out)} bits to the {'RAM' if ram else 'clock'} (command {cmd:02X}h)", cmd, out=out)
        whole = len(out) // 8
        if self.protected():
            return
        if ram:
            self.ram[:whole] = data[:whole]
        elif whole == 8:
            self.clock[:8] = data

    async def not_for_us(self):
        """A command byte whose bit 7 is 0, and what would follow it"""
        r = self.rng
        if r.random() < .5:                     # a RAM burst whose contents look like commands with a value each
            data = [x for _ in range(r.randint(1, 3)) for x in (self.command(1, r.randrange(31), 0), r.randrange(256))]
            await self.transfer("command 7Eh, whose bit 7 is 0", 0x7E, out=bits(data))
            return
        ram = r.randrange(2)
        address = r.choice((31, r.randrange(31 if ram else 9)))
        cmd = self.command(ram, address, r.randrange(2)) & 0x7F
        n = r.randint(1, 4) if address == 31 and ram else 8 if address == 31 else 1
        what = f"command {cmd:02X}h, whose bit 7 is 0"
        if cmd & 1:
            await self.transfer(what, cmd, read=8 * n)
        else:
            await self.transfer(what, cmd, out=bits(random_ram(r, n) if ram else [legal(r, k) for k in range(8)] if n == 8 else [legal(r, address)]))

    async def other_device(self):
        """SCLK and IO also serve another device, whose own CE the chip doesn't see: a whole write or read of it while our CE is low"""
        w, r = self.w, self.rng
        ram = r.randrange(2)
        cmd = self.command(ram, r.randrange(31 if ram else 8), r.randrange(2))
        last_rise, fall = None, None
        rise = max(w.now, self.low_since) + self.more(T_CC, 2e3)
        for bit in bits([cmd, r.randrange(256)]):
            first = w.now if last_rise is None else last_rise + T_CDH
            if last_rise is not None:
                fall = last_rise + self.phase()
                rise = fall + self.phase()
            await self.send(bit, first, fall, rise, [])
            last_rise = rise
        await w.delay(self.phase())
        w.drive("SCLK", 0)
        self.quiet_since = w.now
        w.release("IO")
        await w.delay(self.more(T_CCH, 1500))
        self.low_since = max(self.low_since, w.now - T_CWH)
        self.check_io(("traffic while CE is low", 0, [], [], 0, None))

    # the host
    async def set_clock(self, values):
        await self.w.until(self.quiet_since + self.more(20e3, 10e3))
        await self.w.host("set_clock", list(values))
        self.clock = list(values)
        await self.w.delay(self.more(5e3, 10e3))

    async def set_ram(self, values):
        await self.w.until(self.quiet_since + self.more(20e3, 10e3))
        await self.w.host("set_ram", list(values))
        self.ram = list(values)
        await self.w.delay(self.more(5e3, 10e3))

    async def compare(self, clock=True, ram=True):
        await self.w.until(self.quiet_since + self.more(20e3, 10e3))
        for wanted, command, model in ((clock, "get_clock", self.clock), (ram, "get_ram", self.ram)):
            if wanted:
                got = await self.w.host(command)
                ok = isinstance(got, (list, tuple)) and list(got) == model
                if not ok:
                    try:
                        said = hexes(got)
                    except (TypeError, ValueError):
                        said = repr(got)
                    self.w.check(False, f"{command}: expected {hexes(model)}, came {said}")
        await self.w.delay(self.more(5e3, 10e3))
        self.check_io(None)


# ------------------------------------------------------------------------------------------------------------- scenarios

async def start(w, wp=0, speed=None):
    c = Controller(w, speed)
    first, second = (c.set_clock, legal_clock(w.rng, wp)), (c.set_ram, random_ram(w.rng))
    for fn, values in w.rng.sample((first, second), 2):
        await fn(values)
    return c


def somewhere(r):
    """(ram, address) of a single byte"""
    return (1, r.choice((0, 30, r.randrange(31), r.randrange(31)))) if r.random() < .55 else (0, r.randrange(9))


async def some_write(c, ram=None, address=None):
    r = c.rng
    if ram is None:
        ram, address = somewhere(r)
    await c.write(ram, address, r.randrange(256) if ram else legal(r, address, 0))


async def single_bytes(w):
    c = await start(w)
    for _ in range(6):
        ram, address = somewhere(w.rng)
        if w.rng.random() < .5:
            await c.read(ram, address)
        else:
            await some_write(c, ram, address)
            if w.rng.random() < .6:
                await c.read(ram, address)
    await some_write(c)
    await c.read(*somewhere(w.rng))
    await c.compare()


async def bursts(w):
    r = w.rng
    c = await start(w)
    await c.burst_read(0)
    await c.burst_write(1, random_ram(r, r.choice((31, r.randint(1, 30)))))
    await c.burst_read(1, r.choice((248, 248, 8 * r.randint(1, 30))))
    await c.burst_write(0, legal_clock(r, r.choice((0, WP)), 8))
    for job in r.sample((c.burst_read(0), c.read(*somewhere(r)), c.read(0, 8)), 3):
        await job
    await c.compare()


async def write_protect(w):
    r = w.rng
    by_wire = r.random() < .5
    c = await start(w, 0 if by_wire else WP)
    if by_wire:
        await c.write(0, 7, WP)

    async def attempts():
        await c.write(1, r.randrange(31), r.randrange(256))
        await c.write(0, r.randrange(7), 0x01)
        await c.write(0, 8, r.randrange(256))
        await c.burst_write(1, random_ram(r, r.randint(1, 6)))
        await c.burst_write(0, legal_clock(r, 0, 8))
    await attempts()
    await c.read(0, 7)
    await c.read(*somewhere(r))
    await c.burst_read(1, 8 * r.randint(1, 31))         # reads work regardless of WP
    await c.compare()
    await c.write(0, 7, 0)
    await some_write(c, 1, r.randrange(31))
    await some_write(c, 0, r.randrange(7))
    await c.burst_write(0, legal_clock(r, WP, 8))       # allowed, and protects from now on
    await some_write(c, 1, r.randrange(31))
    await c.read(0, 7)
    await c.compare()


async def not_addressed(w):
    r = w.rng
    c = await start(w)

    async def short_command():
        n = r.randint(0, 7)
        await c.transfer(f"a command broken off after {n} bits", r.randrange(256), cmd_bits=n)

    async def short_write():
        ram, address = somewhere(r)
        await c.write(ram, address, r.randrange(256) if ram else legal(r, address, 0), nbits=r.randint(0, 7))

    async def short_read():
        await c.read(*somewhere(r), nbits=r.randint(0, 7))

    async def short_ram_burst():
        await c.burst_write(1, random_ram(r, r.randint(1, 5)), drop=r.randint(1, 7))

    async def short_clock_burst():
        n = r.randint(1, 8)
        await c.burst_write(0, legal_clock(r, 0, 8)[:n], drop=r.randint(1, 7) if n == 8 else r.choice((0, 0, r.randint(1, 7))))

    async def short_burst_read():
        ram = r.randrange(2)
        await c.burst_read(ram, r.randint(1, 60))

    jobs = [short_command, short_write, short_read, short_ram_burst, short_clock_burst, short_burst_read, c.not_for_us, c.not_for_us, c.not_for_us, c.other_device, c.other_device]
    r.shuffle(jobs)
    for job in jobs:
        await job()
        if r.random() < .5:
            await c.read(*somewhere(r))
    await some_write(c)
    await c.read(*somewhere(r))
    await c.compare()


async def new_contents(w):
    r = w.rng
    c = await start(w, r.choice((0, WP)))
    for _ in range(2):
        ram, address = somewhere(r)
        await c.read(ram, address)
        if ram:
            await c.set_ram(random_ram(r))
        else:
            await c.set_clock(legal_clock(r, 0))
        await c.read(ram, address)
    await c.set_clock(legal_clock(r, 0))
    await c.burst_read(0)
    await some_write(c)
    await c.compare()
    await c.set_ram(random_ram(r))
    await c.burst_read(1, 8 * r.randint(2, 31))
    await c.compare(clock=r.random() < .5)


async def at_the_limits(w):
    """2 MHz, and the shortest pause everywhere"""
    r = w.rng
    c = await start(w, speed="limit")
    for _ in range(3):
        ram, address = somewhere(r)
        await some_write(c, ram, address)
        await c.read(ram, address)
        await c.read(*somewhere(r))
    await c.burst_write(1, random_ram(r))
    await c.burst_read(1)
    await c.burst_write(0, legal_clock(r, 0, 8))
    await c.burst_read(0)
    await some_write(c)
    await c.read(*somewhere(r))
    await c.compare()


LIMIT_US = 60_000
SCENARIOS = {"single bytes": (single_bytes, LIMIT_US), "bursts": (bursts, LIMIT_US), "write protect": (write_protect, LIMIT_US),
             "not addressed and broken off": (not_addressed, LIMIT_US), "new contents from the host": (new_contents, LIMIT_US),
             "at the limits": (at_the_limits, LIMIT_US)}
