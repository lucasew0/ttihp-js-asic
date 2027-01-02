"""Judge for an ADAT Lightpipe sender at 48 kHz. Every rule that is checked here stands in TASK.md; the numbers in [ ] are its sections."""

SIGNALS = {"OPT": "out"}

CELL = 1e9 / (256 * 48_000)         # 81.380 ns, the nominal bit cell
PPM = 1000                          # [3] the mean cell may differ by so much from the nominal one
JITTER = 12.0                       # [3] each edge lies this close to the even grid of cells
START = 200e3                       # [5] the first edge comes at most so long after `start` is done
COMMAND = 5e6                       # [5] the longest time for one command
SLACK = 0.05                        # ns, for rounding in this program
MASK = 0xFFFFFF


# ------------------------------------------------------------------------------------------------ what should be on the wire

def frame_bits(user, row):
    """The 256 bits of a frame, in the order of transmission"""
    bits = [0] * 10 + [1]
    bits += [user >> i & 1 for i in (3, 2, 1, 0)] + [1]             # U3 first
    for sample in row:
        for shift in range(20, -1, -4):
            nibble = sample >> shift & 15
            bits += [nibble >> i & 1 for i in (3, 2, 1, 0)] + [1]   # most significant bit first
    assert len(bits) == 256
    return bits


def place(i):
    """Words for bit i of a frame"""
    if i < 10:
        return f"0 bit {i + 1} of 10 of the sync"
    if i == 10:
        return "the 1 that ends the sync"
    if i < 15:
        return f"user bit U{14 - i}"
    if i == 15:
        return "the 1 after the user bits"
    ch, k = divmod(i - 16, 30)
    if k % 5 == 4:
        return f"the 1 after nibble {k // 5 + 1} of channel {ch + 1}"
    return f"channel {ch + 1}, bit {23 - (k // 5 * 4 + k % 5)}"


def contents(bits):
    """What a receiver would read from 256 bits"""
    user = sum(b << 3 - i for i, b in enumerate(bits[11:15]))
    row = []
    for ch in range(8):
        v = 0
        for k in range(30):
            if k % 5 < 4:
                v = v << 1 | bits[16 + 30 * ch + k]
        row.append(v)
    return f"user {user:#x}, samples " + " ".join(f"{v:06x}" for v in row)


# ------------------------------------------------------------------------------------------------------------ measuring

def hull(points):
    """The points of the convex hull: only they decide about the spread around a straight line"""
    def half(ps):
        out = []
        for x, y in ps:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (y - out[-2][1]) >= (out[-1][1] - out[-2][1]) * (x - out[-2][0]):
                out.pop()
            out.append((x, y))
        return out
    low = half([(x, -y) for x, y in points])
    return half(points) + [(x, -y) for x, y in low]


def best_grid(points, lo, hi):
    """points: (number of the cell, time). The cell length between lo and hi for which the edges lie closest to an even grid, and their greatest distance from it"""
    ps = hull(points)

    def off(cell):
        d = [t - cell * n for n, t in ps]
        return (max(d) - min(d)) / 2
    for _ in range(100):                                            # off() is convex
        a, b = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        if off(a) <= off(b):
            hi = b
        else:
            lo = a
    return (lo + hi) / 2, off((lo + hi) / 2)


# ------------------------------------------------------------------------------------------------------------- the partner

def at_rest(w, when):
    """[2] The wire is low from the beginning up to now"""
    if w.level("OPT") != 0 or any(v for _, v in w.edges("OPT")):
        w.fail(f"OPT must be low until the command start is given, but it is or was high {when}")


async def command(w, name, *args):
    t = w.now
    await w.host(name, *args)
    w.check(w.now - t <= COMMAND, f"the command {name} took {(w.now - t) / 1e3:.0f} us, more than {COMMAND / 1e3:.0f} us")


async def pause(w):
    await w.delay(w.rng.choice([0, w.rng.uniform(0, 30e3), w.rng.uniform(0, 400e3)]))


async def set_up(w, user, table):
    """Give the contents, in either order"""
    await w.delay(w.rng.uniform(100, 1000))
    at_rest(w, "before any command")
    todo = [("set_user", user), ("set_table", [list(r) for r in table])]
    w.rng.shuffle(todo)
    for name, arg in todo:
        await command(w, name, arg)
        at_rest(w, f"after {name}")
        await pause(w)


async def listen(w, user, table, frames):
    """Start the stream, and compare `frames` frames (and the piece of the next one that was heard) with the contents"""
    at_rest(w, "before start")
    begin = w.now
    await command(w, "start")
    if not any(v for _, v in w.edges("OPT", begin)) and await w.rise("OPT", START) is None:
        w.fail(f"no edge on OPT within {START / 1e3:.0f} us after start was done")
    first = next(t for t, v in w.edges("OPT", begin) if v)
    await w.until(first + (frames * 256 + 20) * CELL * (1 + PPM * 1e-6) + 100)
    end = w.now
    loose = next((t for t, v in w.chip_drives("OPT") if v is None), None)
    w.check(loose is None, f"the chip let go of OPT at {(loose or 0) / 1e3:.3f} us: it has to drive it all the time, high or low")     # [2]
    times = [t for t, v in w.edges("OPT", first)]
    w.note(f"user {user:#x}, {len(table)} rows, {frames} frames, {len(times)} edges")

    # the edges, as bits: the first one is the 1 that ends the first sync
    want = [frame_bits(user, r) for r in table]
    got, points, last, bad = [0] * 10 + [1], [(0, first)], first, None
    for t in times[1:]:
        cells = (t - last) / CELL
        n = round(cells)
        if abs(cells - n) > 0.35 or not 1 <= n <= 11:
            bad = (t, f"OPT was still for {t - last:.1f} ns, which is {cells:.2f} bit cells; it must be a whole number from 1 to 11, but for the {JITTER:.0f} ns that each edge may be off")
            break
        got += [0] * (n - 1) + [1]
        points.append((len(got) - 11, t))
        last = t
    if bad is None and end - last > 11.5 * CELL:
        bad = (end, f"OPT has not moved since {last / 1e3:.3f} us: the stream must go on without a break")

    # the contents
    for f in range(len(got) // 256 + 1):
        have = got[256 * f:256 * f + 256]
        should = want[f % len(table)]
        wrong = next((i for i, (a, b) in enumerate(zip(have, should)) if a != b), None)
        if wrong is not None:
            text = f"frame {f + 1} after start (row {f % len(table)} of {len(table)}): {place(wrong)} should be {should[wrong]} and came as {have[wrong]}"
            text += f"; expected {contents(should)}"
            if len(have) == 256:
                text += f"; read in these places: {contents(have)}"
            w.fail(text)
    if bad:
        w.fail(f"frame {len(got) // 256 + 1} after start, after {place(len(got) % 256 - 1 if len(got) % 256 else 255)}: {bad[1]}")
    # the timing
    mean = (points[-1][1] - first) / points[-1][0]
    cell, off = best_grid(points, CELL * (1 - PPM * 1e-6), CELL * (1 + PPM * 1e-6))
    w.note(f"mean cell {mean:.4f} ns, best grid {cell:.4f} ns, greatest distance {off:.2f} ns")
    w.check(off <= JITTER + SLACK, f"no even grid of bit cells of {CELL:.3f} ns +-{PPM} ppm has all edges within {JITTER:.0f} ns: the best one has {cell:.4f} ns, "
            f"and an edge {off:.1f} ns away from it; the mean cell was {mean:.4f} ns ({(mean / CELL - 1) * 1e6:+.0f} ppm)")
    w.check(len(got) >= 256 * frames, f"only {len(got)} bits came in the time of {256 * frames}")


# ------------------------------------------------------------------------------------------------------------- the contents

def random_table(w, rows=None):
    """Rows that are all different, so that a wrong one shows"""
    rows = rows or w.rng.randint(1, 4)
    return [[w.rng.getrandbits(24) for _ in range(8)] for _ in range(rows)]


EDGE = [0x000000, 0xFFFFFF, 0x800000, 0x000001, 0x7FFFFF, 0xFFFFFE, 0xAAAAAA, 0x555555, 0xF0F0F0, 0x0F0F0F]


# ------------------------------------------------------------------------------------------------------------- the scenarios

async def random_contents(w):
    await w.delay(w.rng.uniform(0, 100e3))
    user, table = w.rng.randrange(16), random_table(w)
    await set_up(w, user, table)
    await listen(w, user, table, w.rng.randint(8, 24))


async def extreme_contents(w):
    """Long still stretches and edges in every cell"""
    def value():
        return w.rng.choice(EDGE + [1 << w.rng.randrange(24), MASK ^ 1 << w.rng.randrange(24)])
    table = [[value() for _ in range(8)] for _ in range(w.rng.randint(1, 4))]
    special = w.rng.randrange(4)
    if special < 2:
        table[w.rng.randrange(len(table))] = [(0, MASK)[special]] * 8
    user = w.rng.choice([0, 15, 1, 2, 4, 8])
    await set_up(w, user, table)
    await listen(w, user, table, w.rng.randint(8, 24))


async def contents_replaced(w):
    """Several contents before the start; the last ones hold"""
    user = table = None
    for _ in range(w.rng.randint(2, 3)):
        user = w.rng.choice([u for u in range(16) if u != user])
        table = random_table(w, w.rng.choice([n for n in range(1, 5) if table is None or n != len(table)]))
        await set_up(w, user, table)
    await listen(w, user, table, w.rng.randint(8, 16))


async def long_stream(w):
    """Long enough to show a break, a drift or a counter that runs over"""
    user, table = w.rng.randrange(16), random_table(w)
    await set_up(w, user, table)
    await listen(w, user, table, w.rng.randint(300, 600))


SCENARIOS = {
    "random contents": (random_contents, 30_000),
    "extreme contents": (extreme_contents, 30_000),
    "contents replaced before start": (contents_replaced, 50_000),
    "long stream": (long_stream, 45_000),
}
