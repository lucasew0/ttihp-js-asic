"""Judge for the drive's end of the Shugart SA800 interface with an IBM 3740 disk. The rules are in TASK.md.

The partner (a floppy disk controller) moves /SELECT, /DIR and /STEP and writes down what it did. When an exchange is over, verdict()
compares everything that the four lines of the drive did with what TASK.md demands."""

SIGNALS = {"/SELECT": "in", "/DIR": "in", "/STEP": "in", "/INDEX": "od", "/TRACK00": "od", "/READY": "od", "/READDATA": "od"}
IDLE = {"/SELECT": 1, "/DIR": 1, "/STEP": 1}
OUTPUTS = ("/INDEX", "/TRACK00", "/READY", "/READDATA")

US, MS = 1e3, 1e6
GATE = 5 * US                                   # outputs follow /SELECT
FIRST = (40 * MS, 60 * MS)                      # first index after `insert`
TURN = (163.3 * MS, 170.0 * MS)
HOLE = (1.2 * MS, 2.2 * MS)
SENSOR = 5 * MS                                 # /TRACK00 after a step
LOAD, SETTLE = 35 * MS, 16 * MS                 # /READDATA after the fall of /SELECT, after the rise of /STEP
STEP, TURNBACK = 8 * MS, 8 * MS                 # from step to step, and so much more if the direction changes
SEAM = 100 * US                                 # /READDATA around the index
MARK = (1372 * US, 1572 * US)                   # index fall to the first pulse of the index mark
WIDTH = (150, 250)
NEAR, FAR = (1600, 2400), (3600, 4400)
CELL = (3920, 4080)
SPARE = 5                                       # bytes
COMMAND = 3 * MS                                # the host's commands
ROUND = 1                                       # ns, for the rounding of floats
LAST_SECTOR = 20.9 * MS                         # from an index to the end of sector 3 at the slowest, and a little


# ------------------------------------------------------------------------------------------------------------- the track
def crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ (0x1021 if crc & 0x8000 else 0)) & 0xFFFF
    return crc


def layout(track, contents):
    """[(data, clock, what it is)] up to the end of the last sector's CRC; only FF after that"""
    out = []

    def plain(n, byte, what):
        out.extend((byte, 0xFF, f"{what}, byte {i + 1} of {n}") for i in range(n))
    plain(SPARE + 40, 0xFF, "gap after the index")       # a track may begin with some more FF, as long as the index mark is in its place
    plain(6, 0, "zeros before the index mark")
    out.append((0xFC, 0xD7, "index mark"))
    plain(26, 0xFF, "gap after the index mark")
    for s in (1, 2, 3):
        plain(6, 0, f"zeros before the ID of sector {s}")
        ident = [0xFE, track, 0, s, 0]
        out.append((0xFE, 0xC7, f"ID mark of sector {s}"))
        for name, v in zip(("track", "side", "sector", "length"), ident[1:]):
            out.append((v, 0xFF, f"{name} number in the ID of sector {s}" if name != "length" else f"length code in the ID of sector {s}"))
        crc = crc16(ident)
        out.append((crc >> 8, 0xFF, f"CRC of the ID of sector {s}, first byte"))
        out.append((crc & 255, 0xFF, f"CRC of the ID of sector {s}, second byte"))
        plain(11, 0xFF, f"gap after the ID of sector {s}")
        plain(6, 0, f"zeros before the data of sector {s}")
        data, deleted = contents.get((track, s), ([0xE5] * 128, 0))
        mark = 0xF8 if deleted else 0xFB
        out.append((mark, 0xC7, f"data mark of sector {s}"))
        out.extend((v, 0xFF, f"data byte {i} of sector {s}") for i, v in enumerate(data))
        crc = crc16([mark] + list(data))
        out.append((crc >> 8, 0xFF, f"CRC of the data of sector {s}, first byte"))
        out.append((crc & 255, 0xFF, f"CRC of the data of sector {s}, second byte"))
        plain(27, 0xFF, f"gap after the data of sector {s}")
    return out


BITS = {(d, c): "".join(str(c >> i & 1) + str(d >> i & 1) for i in range(7, -1, -1)) for d in range(256) for c in (0xFF, 0xC7, 0xD7)}
MARK_SLOT = (SPARE + 46) * 16                           # the slot (half a cell, 2 us) of the index mark's first pulse
SLOTS = 90_000                                  # more than a turn can have


def slots(track_bytes):
    s = "".join(BITS[d, c] for d, c, _ in track_bytes)
    return s + "1" * (SLOTS - len(s))


# ------------------------------------------------------------------------------------------------------------- the partner
class Controller:
    def __init__(self, w):
        self.w, self.rng = w, w.rng
        self.contents = {}
        self.track = None
        self.inserted = None                    # when `insert` had its result
        self.selects = []                       # [[fall, rise or None, contents, track at the fall]]
        self.moves = []                         # [(time of the step, old track, new track)], own steps only
        self.holes = []                         # falls of the index
        self.rises = {}                         # fall of a step pulse: its rise
        self.next_step = 0.0
        self.inwards = None                     # direction of the last step, whoever it was for
        self.sectors = 0

    # the host
    async def write(self, track, sector, data=None, deleted=None):
        rng = self.rng
        if data is None:
            data = [rng.randrange(256) for _ in range(128)]
            if rng.random() < 0.3:              # runs of equal bytes, all ones, all zeros
                a = rng.randrange(100)
                data[a:a + 28] = [rng.choice((0x00, 0xFF, 0xFE, 0xFB, 0xA1))] * 28
        deleted = rng.randrange(2) if deleted is None else deleted
        self.contents[track, sector] = (data, deleted)
        await self.host("write_sector", track, sector, list(data), deleted)

    async def host(self, command, *args):
        t = self.w.now
        await self.w.host(command, *args)
        self.w.check(self.w.now - t <= COMMAND, f"the command {command} took {(self.w.now - t) / MS:.2f} ms, should be done within 3 ms")

    async def insert(self, track):
        self.track = track
        await self.host("insert", track)
        self.inserted = self.w.now

    # the wires
    @property
    def selected(self):
        return bool(self.selects) and self.selects[-1][1] is None

    def select(self):
        self.w.drive("/SELECT", 0)
        self.selects.append([self.w.now, None, dict(self.contents), self.track])

    def deselect(self):
        self.w.drive("/SELECT", 1)
        self.selects[-1][1] = self.w.now

    async def step(self, inwards):
        """One step. /DIR is right from 1 us before the pulse until 1 us after it, and anything at other times."""
        w, rng = self.w, self.rng
        at = max(self.next_step + (TURNBACK if self.inwards not in (None, inwards) else 0), w.now + 2 * US)
        self.inwards = inwards
        before = min(at - w.now, rng.choice((1 * US, rng.uniform(1 * US, 50 * US))))
        await w.until(at - before)
        w.drive("/DIR", 0 if inwards else 1)
        await w.until(at)
        w.drive("/STEP", 0)
        t = w.now
        if self.selected:
            new = self.track + 1 if inwards else max(0, self.track - 1)
            self.moves.append((t, self.track, new))
            self.track = new
        await w.delay(rng.choice((10 * US, rng.uniform(10 * US, 200 * US))))
        w.drive("/STEP", 1)
        self.rises[t] = up = w.now
        await w.delay(rng.choice((1 * US, rng.uniform(1 * US, 50 * US))))
        w.drive("/DIR", rng.choice((0, 1, 1 if inwards else 0)))
        self.next_step = up + rng.choice((STEP, rng.uniform(STEP, STEP + 1 * MS)))      # so there are 8 ms between the falls and between the rises

    async def hole(self):
        """Wait for the next index"""
        w = self.w
        if not self.holes:
            t = await w.fall("/INDEX", max(1.0, self.inserted + FIRST[1] + 50 * US - w.now))
            if t is None:
                self.verdict()
                w.fail("no first pulse on /INDEX within 60 ms after the command insert")
        else:
            t = await w.fall("/INDEX", max(1.0, self.holes[-1] + TURN[1] + 50 * US - w.now))
            if t is None:
                self.verdict()
                w.fail(f"no pulse on /INDEX within 170.0 ms after the one at {self.holes[-1] / MS:.3f} ms")
        self.holes.append(t)
        return t

    async def finish(self):
        """Let go of the drive at a random moment, and judge"""
        await self.w.delay(self.rng.uniform(5 * US, 60 * US))
        if self.selected:
            self.deselect()
        await self.w.delay(self.rng.uniform(20 * US, 60 * US))
        self.verdict()

    # --------------------------------------------------------------------------------------------------------- the verdict
    def constant(self, name, a, b, level, why):
        """The wire has to have this level all the time from a to b"""
        if b <= a:
            return True
        now = 1
        for t, v in self.log[name]:
            if t > a:
                break
            now = v
        bad = a if now != level else next((t for t, v in self.log[name] if a < t < b and v != level), None)
        if bad is not None:
            self.w.check(False, f"{name} is {'low' if level else 'high'} at {bad / US:.1f} us, should be {'high' if level else 'low'}: {why}")
        return bad is None

    def while_selected(self, a, b):
        """The parts of a..b in which the drive is selected and has had its 5 us"""
        for s in self.selects:
            x, y = max(a, s[0] + GATE + ROUND), min(b, self.end if s[1] is None else s[1])
            if x < y:
                yield x, y

    def verdict(self):
        w = self.w
        self.end = w.now
        self.log = {n: w.edges(n) for n in OUTPUTS}
        # not selected: all released
        free = 0.0
        for s in self.selects + [[self.end, None]]:
            for n in OUTPUTS:
                self.constant(n, free, s[0], 1, "/SELECT is high" + (" (5 us are allowed after its rise)" if free else ""))
            if s[1] is None:
                break
            free = s[1] + GATE + ROUND
        # ready
        for a, b in self.while_selected(0, self.end):
            self.constant("/READY", a, b, 0, "the drive is selected and the disk is in (5 us are allowed after the fall of /SELECT)")
        self.judge_track00()
        self.judge_index()
        for s in self.selects:
            self.judge_stream(s)
        w.note(f"sectors seen whole: {self.sectors}")

    def judge_track00(self):
        t, track = 0.0, self.selects[0][3] if self.selects else 0
        for at, old, new in self.moves + [(self.end, None, None)]:
            for a, b in self.while_selected(t, at):
                self.constant("/TRACK00", a, b, 0 if track == 0 else 1, f"the head is on track {track}")
            if old is None:
                break
            t, track = at, new
            if (old == 0) != (new == 0):
                t = at + SENSOR + ROUND
                n = sum(at < x < t for x, _ in self.log["/TRACK00"])
                whole = any(s[0] + GATE < at and (s[1] is None or s[1] > t) for s in self.selects)
                if whole:
                    self.w.check(n <= 1, f"/TRACK00 changes {n} times after the step at {at / US:.1f} us, should change once")

    def judge_index(self):
        w, t = self.w, 0.0
        for i, h in enumerate(self.holes):
            for a, b in self.while_selected(t, h):
                self.constant("/INDEX", a, b, 1, "no index is due" if i else "the first index has not come yet")
            if i == 0:
                d = h - self.inserted
                w.check(FIRST[0] - ROUND <= d <= FIRST[1] + ROUND, f"the first pulse on /INDEX begins {d / MS:.3f} ms after the command insert, should be 40 to 60 ms")
            else:
                d = h - self.holes[i - 1]
                w.check(TURN[0] - ROUND <= d <= TURN[1] + ROUND, f"/INDEX falls {d / MS:.3f} ms after its last fall, should be 163.3 to 170.0 ms")
            for a, b in self.while_selected(h, h + HOLE[0] - ROUND):
                self.constant("/INDEX", a + (ROUND if a == h else 0), b, 0, f"the pulse that began at {h / US:.1f} us has to last 1.2 to 2.2 ms")
            t = h + HOLE[1] + ROUND
            n = [v for x, v in self.log["/INDEX"] if h + HOLE[0] < x < t and any(a <= x < b for a, b in self.while_selected(h, t))]
            w.check(n in ([], [1]), f"/INDEX moves {len(n)} times at the end of the pulse that began at {h / US:.1f} us, should rise once")
        for a, b in self.while_selected(t, self.end):
            self.constant("/INDEX", a, b, 1, "a pulse lasts 1.2 to 2.2 ms, and no other is due")

    def judge_stream(self, s):
        """Cut the time of one selection into windows in which /READDATA has to be right"""
        a, b = s[0] + LOAD + ROUND, (self.end if s[1] is None else s[1]) - 1 * US
        cuts = [(h - SEAM, h + SEAM) for h in self.holes] + [(t, self.rises[t] + SETTLE) for t, _, _ in self.moves]
        for i, h in enumerate(self.holes):
            x, y = max(a, h), min(b, self.holes[i + 1] if i + 1 < len(self.holes) else b)
            for p, q in sorted(cuts):
                if q <= x or p >= y:
                    continue
                if p > x:
                    self.judge_window(h, x, min(p - WIDTH[1], y), s)      # a pulse may be cut short when the free time begins
                x = max(x, q)
            if y > x:
                self.judge_window(h, x, y, s)

    def judge_window(self, h, a, b, s):
        w = self.w
        if b - a < 10 * US:
            return
        track = s[3]
        for t, _, new in self.moves:
            if s[0] < t < a:
                track = new
        log = self.log["/READDATA"]
        falls = [(t, log[i + 1][0] if i + 1 < len(log) else None) for i, (t, v) in enumerate(log) if v == 0 and a <= t <= b]
        # pulses and their distances
        if not falls or falls[0][0] - a > FAR[1] + ROUND or b - falls[-1][0] > FAR[1] + ROUND:
            t = a if not falls or falls[0][0] - a > FAR[1] + ROUND else falls[-1][0]
            w.check(False, f"/READDATA: no pulse for more than 4.4 us from {t / US:.1f} us on ({(t - h) / US:.0f} us after the index)")
            return
        for t, r in falls:
            d = (r or self.end) - t
            if not WIDTH[0] - ROUND <= d <= WIDTH[1] + ROUND:
                w.check(False, f"/READDATA: the pulse at {t / US:.2f} us is {d:.0f} ns long, should be 150 to 250 ns")
                return
        got = ["1"]
        for (t, _), (u, _) in zip(falls, falls[1:]):
            d = u - t
            if NEAR[0] - ROUND <= d <= NEAR[1] + ROUND:
                got.append("1")
            elif FAR[0] - ROUND <= d <= FAR[1] + ROUND:
                got.append("01")
            else:
                w.check(False, f"/READDATA: the pulses at {t / US:.2f} and {u / US:.2f} us are {d:.0f} ns apart, should be 1600 to 2400 or 3600 to 4400 ns "
                               f"({(t - h) / US:.0f} us after the index)")
                return
        got = "".join(got)
        first, last = falls[0][0], falls[-1][0]
        half = (last - first) / (len(got) - 1) if len(got) > 1 else 2000
        if len(got) >= 2000 and not w.check(CELL[0] - 1 <= 2 * half <= CELL[1] + 1, f"/READDATA: a cell lasts {2 * half:.1f} ns on average, should be 3920 to 4080 ns"):
            return
        since, n, before = first, 0, first              # the same for each piece of 1000 cells
        for t, _ in falls[1:]:
            n += 1 if t - before < 3000 else 2
            before = t
            if n >= 2000:
                cell = 2 * (t - since) / n
                if not w.check(CELL[0] - 1 <= cell <= CELL[1] + 1, f"/READDATA: from {since / US:.1f} to {t / US:.1f} us a cell lasts {cell:.1f} ns on average, should be 3920 to 4080 ns"):
                    return
                since, n = t, 0
        # where in the track are we? the index mark has to lie at 1472 us +- 100 us behind the index
        plan = layout(track, s[2])
        want = slots(plan)
        half = min(max(half, CELL[0] / 2), CELL[1] / 2)
        slack = 10 * US

        def start(mark):                        # the slot of the first pulse, if the index mark came at this time; for the fastest and the slowest cells
            return [round(MARK_SLOT + 2 * (first - h - mark) / cell) for cell in CELL]
        lo, hi = max(0, min(start(MARK[1] + slack))), max(0, max(start(MARK[0] - slack)))
        place = next((p for p in range(lo, hi + 1) if want.startswith(got, p)), None)
        if place is not None:
            if place <= MARK_SLOT < place + len(got):       # the mark itself was seen
                n = got[:MARK_SLOT - place].count("1")
                d = falls[n][0] - h
                w.check(MARK[0] - ROUND <= d <= MARK[1] + ROUND, f"the index mark begins {d / US:.1f} us after the fall of /INDEX, should be 1372 to 1572 us")
            self.sectors += sum(place <= (SPARE + 73 + 188 * i) * 16 and (SPARE + 73 + 188 * i + 161) * 16 <= place + len(got) for i in range(3))
            return
        far = next((p for p in range(max(0, lo - 5000), hi + 5000) if want.startswith(got, p)), None)
        if far is not None:
            d = (hi + lo) / 2 - far
            w.check(False, f"/READDATA: the right track, but about {abs(d) * half / US:.0f} us too {'late' if d > 0 else 'early'} against the index "
                           f"(the index mark should begin 1372 to 1572 us after the fall of /INDEX)")
            return

        def common(p):                          # how many slots are right from here on
            x, y = 0, len(got)
            while x < y:
                m = (x + y + 1) // 2
                x, y = (m, y) if want.startswith(got[:m], p) else (x, m - 1)
            return x
        place = max(range(lo, hi + 1), key=common)
        at = place + common(place)
        n = at // 16
        d, c, what = plan[n] if n < len(plan) else (0xFF, 0xFF, "gap up to the next index")
        cut = got[max(0, n * 16 - place):(n + 1) * 16 - place]
        when = (first + (at - place) * half) / US
        if n * 16 >= place and len(cut) == 16:
            w.check(False, f"/READDATA at {when:.1f} us, track {track}, {what}: data {int(cut[1::2], 2):02X} with clock {int(cut[::2], 2):02X}, should be {d:02X} with clock {c:02X}")
        else:
            w.check(False, f"/READDATA at {when:.1f} us, track {track}, {what}: pulses {cut}, should be a part of {BITS[d, c]}")


# ------------------------------------------------------------------------------------------------------------- the scenarios
async def begin(w, track, near=()):
    """Contents for the track (and for some others), disk in, drive selected within 1 ms"""
    c = Controller(w)
    todo = [(t, s) for t in {track, *near} if 0 <= t <= 76 for s in (1, 2, 3) if t == track or w.rng.random() < 0.7]
    todo = [x for x in todo if w.rng.random() < 0.75]           # a sector without contents now and then
    w.rng.shuffle(todo)
    for t, s in todo:
        await c.write(t, s)
    await w.delay(w.rng.uniform(0, 300 * US))
    await c.insert(track)
    await w.delay(w.rng.uniform(20 * US, 900 * US))
    c.select()
    await w.delay(w.rng.uniform(20 * US, 500 * US))
    return c


async def read_track(w):
    c = await begin(w, w.rng.choice((0, w.rng.randrange(1, 77), w.rng.randrange(1, 77))))
    w.drive("/DIR", w.rng.randrange(2))
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


async def full_turn(w):
    c = await begin(w, w.rng.randrange(77))
    await c.hole()
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


async def step_and_read(w):
    rng = w.rng
    n, inwards = rng.randint(1, 3), rng.random() < 0.5
    track = rng.randrange(0, 77 - n) if inwards else rng.choice((n, rng.randrange(n, 77)))
    goal = track + n if inwards else track - n
    c = await begin(w, track, (goal, goal - 1, goal + 1))
    for _ in range(n):
        await c.step(inwards)
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


async def track_zero(w):
    rng = w.rng
    track = rng.randint(0, 1)
    c = await begin(w, track, (0, 1, 2))
    back = rng.randint(1, 2)
    for _ in range(rng.randint(track + 1, 4 - back)):           # at least one too many; four steps in all at most
        await c.step(False)
    for _ in range(back):
        await c.step(True)
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


async def another_drive(w):
    rng = w.rng
    track = rng.randrange(0, 74)
    c = await begin(w, track, (track - 1, track + 1, track + 2))
    h = await c.hole()
    if rng.random() < 0.6:                                      # let go in the middle of the index pulse, and come back
        await w.until(h + rng.uniform(100 * US, 700 * US))
        c.deselect()
        await w.delay(rng.uniform(50 * US, 300 * US))
        c.select()
        await w.until(h + rng.uniform(2.3 * MS, 8 * MS))
    else:
        await w.until(h + rng.uniform(2.3 * MS, LAST_SECTOR))
    c.deselect()
    await w.delay(rng.uniform(20 * US, 2 * MS))
    for _ in range(rng.randint(1, 3)):                          # these steps are for another drive
        await c.step(rng.random() < 0.5)
    await w.delay(rng.uniform(150 * US, 5 * MS))
    c.select()
    await w.delay(rng.uniform(20 * US, 1 * MS))
    for _ in range(rng.randint(0, 2)):                          # and these for this one
        await c.step(rng.random() < 0.5)
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


async def new_contents(w):
    rng = w.rng
    track = rng.randrange(77)
    c = await begin(w, track)
    h = await c.hole()
    await w.until(h + rng.uniform(15 * MS, LAST_SECTOR))
    c.deselect()
    await w.delay(rng.uniform(50 * US, 2 * MS))
    for s in rng.sample((1, 2, 3), rng.randint(1, 3)):
        await c.write(track, s)
    await w.delay(rng.uniform(20 * US, 5 * MS))
    if rng.random() < 0.7:                                      # the 35 ms end among the sectors of the next turn, mostly
        await w.until(h + 166.7 * MS - LOAD + rng.uniform(0, 13 * MS))
    c.select()
    h = await c.hole()
    await w.until(h + LAST_SECTOR)
    await c.finish()


SCENARIOS = {
    "read a track": (read_track, 130_000),
    "a full turn": (full_turn, 300_000),
    "step and read": (step_and_read, 130_000),
    "track zero": (track_zero, 130_000),
    "another drive": (another_drive, 300_000),
    "new contents": (new_contents, 300_000),
}
