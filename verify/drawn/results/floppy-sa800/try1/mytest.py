"""My judge for TASK.md: the partner plays a controller within the limits of the page, writes down what it did, and after
the run the whole history of the four outputs is compared with it."""
import bisect

SIGNALS = {"/SELECT": "in", "/DIR": "in", "/STEP": "in", "/INDEX": "od", "/TRACK00": "od", "/READY": "od", "/READDATA": "od"}
IDLE = {"/SELECT": 1, "/DIR": 1, "/STEP": 1}
US, MS = 1e3, 1e6
OUT = ("/INDEX", "/TRACK00", "/READY", "/READDATA")


# ---- what the disk holds: written from the tables of TASK.md, without a look at the solution
def crc16(data):
    c = 0xFFFF
    for b in data:
        for i in range(7, -1, -1):
            top = (c >> 15) ^ (b >> i & 1)
            c = (c << 1 & 0xFFFF) ^ (0x1021 if top else 0)
    return [c >> 8, c & 255]


assert crc16([0xFE, 3, 0, 2, 0]) == [0x1C, 0x4C]
assert crc16([0xFB] + [0xE5] * 128) == [0x5D, 0x30] and crc16([0xF8] + [0xE5] * 128) == [0x06, 0x3D]
MARK = {0xFC: "11 11 01 11 01 11 10 10", 0xFE: "11 11 01 01 01 11 11 10", 0xFB: "11 11 01 01 01 10 11 11", 0xF8: "11 11 01 01 01 10 10 10"}
MARK = {k: v.replace(" ", "") for k, v in MARK.items()}
PLAIN = ["".join("1" + str(b >> i & 1) for i in range(7, -1, -1)) for b in range(256)]
assert PLAIN[0xA1] == "1110111010101011"
TURN_BYTES = 5320                               # longer than any turn


def track_cells(track, sectors):
    """Half cells from 43 bytes before the index mark on; sectors: {1: (data, deleted), ...}"""
    o = [PLAIN[255]] * 40 + [PLAIN[0]] * 6 + [MARK[0xFC]] + [PLAIN[255]] * 26
    for s in (1, 2, 3):
        data, deleted = sectors.get(s, ([0xE5] * 128, 0))
        head, mark = [track, 0, s, 0], 0xF8 if deleted else 0xFB
        o += [PLAIN[0]] * 6 + [MARK[0xFE]] + [PLAIN[b] for b in head + crc16([0xFE] + head)] + [PLAIN[255]] * 11
        o += [PLAIN[0]] * 6 + [MARK[mark]] + [PLAIN[b] for b in list(data) + crc16([mark] + list(data))] + [PLAIN[255]] * 27
    o += [PLAIN[255]] * (TURN_BYTES - len(o))
    return "".join(o)


MARK_AT = 46 * 16                               # half cells before the index mark


class Drive:
    def __init__(self, w):
        self.w, self.rng = w, w.rng
        self.selects, self.steps, self.disk, self.versions = [], [], {}, []    # [fall, rise]; (fall, rise, own, track before, after); contents
        self.track, self.inserted = None, None
        self.last_step = (-1e12, -1e12, 1)
        self.dir = 1

    async def command(self, *a):
        t = self.w.now
        await self.w.host(*a)
        self.w.check(self.w.now - t <= 3 * MS, f"{a[0]} took {(self.w.now - t) / MS:.2f} ms")

    async def write(self, track, sector, data=None, deleted=None):
        if data is None:
            kind = self.rng.randrange(6)
            data = ([0] * 128, [255] * 128, [self.rng.choice((0xA1, 0xFE, 0xFB, 0xFC))] * 128)[kind] if kind < 3 else [self.rng.randrange(256) for _ in range(128)]
        deleted = self.rng.randrange(2) if deleted is None else deleted
        await self.command("write_sector", track, sector, data, deleted)
        self.disk.setdefault(track, {})[sector] = (list(data), deleted)
        self.versions.append((self.w.now, {t: dict(s) for t, s in self.disk.items()}))

    async def insert(self, track):
        if self.rng.randrange(2):
            await self.w.delay(self.rng.uniform(0, 3 * MS))
        await self.command("insert", track)
        self.track, self.inserted, self.start_track = track, self.w.now, track
        await self.w.delay(20 * US)

    async def select(self, soon=True):
        if not soon:
            await self.w.delay(self.rng.uniform(0, 400 * US))
        if self.selects:
            await self.w.until(max(self.w.now, self.selects[-1][1] + 50 * US, self.last_step[1] + 20 * US))
        self.w.drive("/SELECT", 0)
        self.selects.append([self.w.now, None])

    async def deselect(self):
        await self.w.until(max(self.w.now, self.selects[-1][0] + 50 * US, self.last_step[1] + 20 * US))
        self.w.drive("/SELECT", 1)
        self.selects[-1][1] = self.w.now

    @property
    def selected(self):
        return bool(self.selects) and self.selects[-1][1] is None

    async def noise(self, until):
        """/DIR means nothing now"""
        for _ in range(self.rng.randrange(4)):
            t = self.w.now + self.rng.uniform(0.2 * US, 30 * US)
            if t >= until:
                break
            await self.w.until(t)
            self.w.drive("/DIR", self.rng.randrange(2))

    async def step(self, inwards, width=None, pause=0.0):
        """as early as the page allows, and pause later"""
        w = self.w
        width = width or self.rng.choice((10 * US, 200 * US, self.rng.uniform(10 * US, 200 * US)))
        level = 0 if inwards else 1
        gap = 8 * MS if level == self.last_step[2] else 16 * MS
        last_select = max((t for s in self.selects for t in s if t), default=-1e12)
        t = max(self.last_step[0] + gap, self.last_step[1] + gap - width, last_select + 20 * US, w.now + 1.01 * US) + pause
        await self.noise(t - 1.01 * US)
        await w.until(t - 1.01 * US)
        w.drive("/DIR", level)
        await w.until(t)
        fall = w.now
        w.drive("/STEP", 0)
        await w.until(t + width)
        w.drive("/STEP", 1)
        rise = w.now
        self.last_step = (fall, rise, level)
        before = self.track
        if self.selected:
            self.track = max(0, self.track + (1 if inwards else -1))
        self.steps.append((fall, rise, self.selected, before, self.track))
        await w.delay(1.01 * US)
        w.drive("/DIR", self.rng.randrange(2))
        await self.noise(w.now + 100 * US)

    def check(self):
        """everything the chip did, from the start of the run until now"""
        w, end = self.w, self.w.now
        edges = {n: [(t, v) for t, v in w.edges(n, 0)] for n in OUT}
        times = {n: [t for t, _ in e] for n, e in edges.items()}

        def level(n, t):
            i = bisect.bisect_right(times[n], t) - 1
            return edges[n][i][1] if i >= 0 else 1

        def moves(n, a, b):
            return edges[n][bisect.bisect_left(times[n], a):bisect.bisect_right(times[n], b)]
        selects = [(a, b if b else end) for a, b in self.selects]
        # released while /SELECT is high, before the insert as well
        high = [(1, selects[0][0] if selects else end)] + [(b + 5 * US, n) for (a, b), n in zip(selects, [s[0] for s in selects[1:]] + [end]) if b < end]
        for a, b in high:
            for n in OUT:
                if b > a:
                    w.check(level(n, a) == 1 and not [m for m in moves(n, a, b - 1)], f"{n} not released between {a / US:.1f} and {b / US:.1f} us")
        own = [s for s in self.steps if s[2]]
        for a, b in selects:
            if b - a < 5 * US:
                continue
            w.check(level("/READY", a + 5 * US) == 0 and not moves("/READY", a + 5 * US, b - 1), f"/READY not low in {a / US:.1f}..{b / US:.1f}")
            # /TRACK00
            here = [s for s in own if a <= s[0] <= b]
            before = ([self.start_track] + [s[4] for s in own if s[0] < a])[-1]
            w.check(level("/TRACK00", a + 5 * US) == (before != 0), f"/TRACK00 wrong 5 us after the select at {a / US:.1f}: track {before}")
            want = [(s[0], int(s[4] != 0)) for s in here if (s[3] != 0) != (s[4] != 0)]
            got = moves("/TRACK00", a + 5 * US, b - 1)
            # a step that is cut off by the end of the select within 5 ms may not show its change yet
            if len(want) == len(got) + 1 and want[-1][0] + 5 * MS > b:
                want.pop()
            w.check(len(want) == len(got) and all(g[1] == x[1] and 0 <= g[0] - x[0] <= 5 * MS for g, x in zip(got, want)), f"/TRACK00 moved at {got}, should {want}")
        # /INDEX: the falls and rises that the select did not make
        falls, pulses = [], []
        for a, b in selects:
            m = moves("/INDEX", a + 5 * US, b - 1)
            falls += [t for t, v in m if v == 0]
            for (t, v), (u, x) in zip(m, m[1:]):
                if v == 0:
                    w.check(1.2 * MS <= u - t <= 2.2 * MS, f"index pulse of {(u - t) / MS:.3f} ms")
                    pulses.append(u - t)
        turns = {}
        if falls:
            w.check(falls[0] - self.inserted >= 40 * MS, "index too early")
            turns[0] = falls[0]
            # the number of turns before the first one that was seen
            n0 = round((falls[0] - self.inserted - 50 * MS) / (166.67 * MS))
            lo, hi = falls[0] - self.inserted - n0 * 170.0 * MS, falls[0] - self.inserted - n0 * 163.3 * MS
            w.check(lo <= 60 * MS and hi >= 40 * MS, "first index not 40 to 60 ms after the insert")
            for f, g in zip(falls, falls[1:]):
                n = max(1, round((g - f) / (166.67 * MS)))
                w.check(163.3 * MS <= (g - f) / n <= 170.0 * MS, f"from index to index {(g - f) / n / MS:.3f} ms ({n} turns)")
            # the turns that nobody saw: in between, evenly
            k, known = n0, [(n0, falls[0])]
            for f, g in zip(falls, falls[1:]):
                k += max(1, round((g - f) / (166.67 * MS)))
                known.append((k, g))
            period = (known[-1][1] - known[0][1]) / (known[-1][0] - known[0][0]) if len(known) > 1 else 166.67 * MS
            slack = 20 * US if len(known) > 1 else 1e12
            turns = {n: known[0][1] + (n - known[0][0]) * period for n in range(known[-1][0] + 20)}
            for n, t in known:
                turns[n] = t
            # the present state 5 us after each select
            low = pulses[0] if pulses else 1.7 * MS
            if slack < 1e12:
                for a, b in selects:
                    near = [(a + 5 * US - t) for t in turns.values() if -MS < a + 5 * US - t < 4 * MS]
                    want = int(not any(0 <= x < low for x in near))
                    if all(min(abs(x), abs(x - low)) > slack for x in near) and b > a + 5 * US:
                        w.check(level("/INDEX", a + 5 * US) == want, f"/INDEX should be {want} after the select at {a / US:.1f}")
                        self.midpulse = getattr(self, "midpulse", 0) + (want == 0)
                    for t in turns.values():
                        if a + 10 * US < t - slack and t + slack < b:
                            w.check([m for m in moves("/INDEX", t - slack, t + slack) if m[1] == 0], f"no index at {t / MS:.3f} ms")
        elif selects and [1 for a, b in selects if min(b, end) - max(a, self.inserted + 60 * MS) > 170 * MS]:
            w.fail("no index at all")
        self.turns = turns
        # /READDATA
        seen = 0
        for a, b in selects:
            t = a + 35 * MS
            for s in [s for s in own if a <= s[0] <= b] + [None]:
                stop = s[0] if s else b
                track = ([self.start_track] + [x[4] for x in own if x[0] < stop])[-1]
                if stop > t and turns:
                    seen += self.read(edges["/READDATA"], times["/READDATA"], t, stop, track, a)
                if s:
                    t = max(t, s[1] + 16 * MS)
        w.note(f"{seen} pulses compared, {len(falls)} index pulses, {len(own)} steps of {len(self.steps)}")
        return seen

    def read(self, edges, times, a, b, track, select):
        """the pulses between a and b, turn by turn"""
        w, turns, seen = self.w, self.turns, 0
        disk = ([{}] + [d for t, d in self.versions if t <= select])[-1]
        cells = track_cells(track, disk.get(track, {}))
        for n, t0 in sorted(turns.items()):
            lo, hi = max(a, t0 + 100 * US), min(b, turns.get(n + 1, t0 + 166.67 * MS) - 100 * US)
            if hi - lo < 200 * US:
                continue
            part = edges[bisect.bisect_left(times, lo):bisect.bisect_left(times, hi)]
            falls = [t for t, v in part if v == 0]
            if not falls:
                w.fail(f"no pulses between {lo / MS:.3f} and {hi / MS:.3f} ms")
            w.check(falls[0] - lo < 4.5 * US and hi - falls[-1] < 4.5 * US, f"pulses missing at the ends of {lo / MS:.3f}..{hi / MS:.3f} ms")
            for (t, v), (u, x) in zip(part, part[1:]):
                if v == 0 and not 150 <= u - t <= 250:
                    w.fail(f"read pulse of {u - t:.0f} ns at {t / US:.1f} us")
            bits = ["1"]
            for f, g in zip(falls, falls[1:]):
                d = g - f
                if 1600 <= d <= 2400:
                    bits.append("1")
                elif 3600 <= d <= 4400:
                    bits.append("01")
                else:
                    w.fail(f"{d:.0f} ns between read pulses at {f / US:.1f} us")
            bits = "".join(bits)
            # which half cell is the first one? The index mark comes 1472 +- 100 us after the index
            guess = MARK_AT + (falls[0] - t0 - 1472 * US) / (2 * US)
            fits = [k for k in range(max(0, int(guess - 50)), int(guess + 51) + 1) if abs(k - guess) <= 50 and cells.startswith(bits, k)]
            if not fits:
                k = max(range(max(0, int(guess - 50)), int(guess + 52)), key=lambda k: next((i for i, (x, y) in enumerate(zip(bits, cells[k:])) if x != y), 0))
                i = next((i for i, (x, y) in enumerate(zip(bits, cells[k:])) if x != y), 0)
                w.fail(f"track {track}: wrong from {lo / MS:.3f} ms on; best fit at byte {k / 16:.2f} goes wrong at byte {(k + i) / 16:.2f}")
            # the mark itself, if it is there
            at = bits.find(PLAIN[0] * 3 + MARK[0xFC])
            if lo < t0 + 1200 * US and hi > t0 + 1700 * US:
                w.check(at >= 0, "no index mark")
                t = falls[bits[:at + 48].count("1")]
                self.mark = t - t0
                w.check(abs(t - t0 - 1472 * US) <= 100 * US, f"index mark {(t - t0) / US:.1f} us after the index")
            # the average cell over 1000 cells
            clock = [(p, f) for p, f in zip([i for i, x in enumerate(bits) if x == "1"], falls)]
            for (p, f), (q, g) in zip(clock, clock[2000:]):
                if not 3920 <= (g - f) / (q - p) * 2 <= 4080:
                    w.fail(f"average cell {(g - f) / (q - p) * 2:.0f} ns")
            seen += len(falls)
        return seen


TURN = 166.67 * MS


async def fill(d, tracks, n):
    for _ in range(n):
        await d.write(d.rng.choice(tracks), d.rng.randint(1, 3))


async def watch(w):
    """All sectors of four tracks, more than a turn of one of them, selected at once"""
    d = Drive(w)
    tracks = w.rng.sample(range(77), 4)
    all_ = [(t, s) for t in tracks for s in (1, 2, 3)]
    w.rng.shuffle(all_)
    for t, s in all_[:w.rng.choice((12, 12, 7, 1))]:
        await d.write(t, s)
    await d.insert(w.rng.choice(tracks))
    await d.select()
    await w.delay(1.6 * TURN)
    w.check(d.check() > 40000, "too little seen")


async def seek(w):
    """Steps as fast as allowed, then a look at the track in the middle of a turn"""
    d = Drive(w)
    base = w.rng.choice((0, 0, 70, w.rng.randrange(71)))
    tracks = [base + i for i in w.rng.sample(range(7), 4)]
    await fill(d, tracks, 10)
    await d.insert(base + w.rng.randrange(7))
    await d.select(w.rng.randrange(2))
    for _ in range(4):
        goal = w.rng.choice(tracks + [base + w.rng.randrange(7)])
        while d.track != goal:
            await d.step(goal > d.track)
        await w.until(d.last_step[1] + 16 * MS + w.rng.choice((12, 40, 170)) * MS)
    await w.delay(TURN)
    d.check()


async def zero(w):
    """Around track 0, outwards on track 0, other drives' steps, short and long selects"""
    d = Drive(w)
    await fill(d, [0, 1, 2], 6)
    await d.insert(w.rng.randrange(3))
    for _ in range(25):
        if w.rng.randrange(3) == 0:
            if d.selected:
                await d.deselect()
            else:
                await d.select()
        await d.step(d.track < 3 and w.rng.randrange(5) < 2, pause=w.rng.choice((0, 0, w.rng.uniform(0, 20 * MS))))
    if not d.selected:
        await d.select()
    await w.delay(35 * MS + 1.3 * TURN)
    d.check()


async def rewrite(w):
    """New contents between two selects, for the present track and for others; selected again 20 us after the command"""
    d = Drive(w)
    base = w.rng.randrange(74)
    tracks = [base + i for i in range(4)]
    await fill(d, tracks, w.rng.randrange(6))
    await d.insert(w.rng.choice(tracks))
    for _ in range(5):
        await d.select()
        if w.rng.randrange(2):
            goal = w.rng.choice(tracks)
            while d.track != goal:
                await d.step(goal > d.track)
            if w.rng.randrange(2):
                await w.delay(w.rng.uniform(0, 60 * MS))
        else:
            await w.delay(w.rng.uniform(50 * US, 150 * MS))
        await d.deselect()
        for _ in range(w.rng.choice((1, 1, 2, 8))):
            await d.write(w.rng.choice(tracks + [d.track] * 4), w.rng.randint(1, 3))
        await w.delay(20 * US)
    await d.select()
    await w.delay(35 * MS + 1.3 * TURN)
    d.check()


async def blinks(w):
    """Short selects around and in the index pulse, and steps for others meanwhile"""
    d = Drive(w)
    await fill(d, [5], 2)
    await d.insert(w.rng.choice((0, 5)))
    await d.select()
    await w.delay(5 * US)
    t = await w.fall("/INDEX", 65 * MS)
    w.check(t is not None, "no index")
    await w.delay(w.rng.uniform(0.01, 0.9) * MS)
    await d.deselect()
    for turn in range(1, 4):
        await d.step(w.rng.randrange(2))
        await w.until(t + turn * 166.656 * MS - w.rng.uniform(0, 300 * US))
        while w.now < t + turn * 166.656 * MS + 2.5 * MS:
            await d.select()
            await w.delay(w.rng.choice((50 * US, w.rng.uniform(50, 400) * US)))
            await d.deselect()
            await w.delay(w.rng.choice((50 * US, w.rng.uniform(50, 200) * US)))
    await d.select()
    await w.delay(1.3 * TURN)
    d.check()
    w.check(getattr(d, "midpulse", 0) >= 3, "no select in the middle of an index pulse")


async def anything(w):
    """A long mix"""
    d = Drive(w)
    base = w.rng.choice((0, 0, 73, w.rng.randrange(74)))
    tracks = [base + i for i in range(4)]
    await fill(d, tracks, w.rng.randrange(13))
    await d.insert(w.rng.choice(tracks))
    for _ in range(30):
        what = w.rng.randrange(10)
        if what < 3:
            await (d.deselect() if d.selected else d.select(w.rng.randrange(2)))
        elif what < 7:
            inwards = w.rng.randrange(2)
            if d.selected and d.track == 76:
                inwards = 0
            for _ in range(w.rng.choice((1, 1, 2, 3))):
                if not (d.selected and d.track == 76 and inwards):
                    await d.step(inwards, pause=w.rng.choice((0, w.rng.uniform(0, 9 * MS))))
        elif what < 9:
            await w.delay(w.rng.choice((w.rng.uniform(0, 30 * MS), w.rng.uniform(0, 200 * MS))))
        elif not d.selected:
            await d.write(w.rng.choice(tracks), w.rng.randint(1, 3))
            await w.delay(20 * US)
    if not d.selected:
        await d.select()
    await w.delay(51 * MS + 1.2 * TURN)
    d.check()


async def ends(w):
    """All the way from one end to the other and back, 8 ms a step"""
    d = Drive(w)
    await fill(d, [0, 76, 38, 75], 12)
    await d.insert(0)
    await d.select()
    for _ in range(76):
        await d.step(1)
    await w.delay(16 * MS + 1.1 * TURN)
    for _ in range(78):
        await d.step(0)
    await w.delay(16 * MS + 1.1 * TURN)
    d.check()


SCENARIOS = {"watch": (watch, 700_000), "seek": (seek, 2_500_000), "zero": (zero, 2_500_000), "rewrite": (rewrite, 2_500_000),
             "blinks": (blinks, 1_500_000), "anything": (anything, 8_000_000), "ends": (ends, 3_000_000)}
