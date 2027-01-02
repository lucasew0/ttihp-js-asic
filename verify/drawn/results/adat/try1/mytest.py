"""Judge for TASK.md. Grid: some cell length within +-1000 ppm and some start so that every edge is within 12 ns (least
possible worst error, by ternary search over the length). Stricter than the page, as a margin: the grid must also hold
when it is tied to the first edge with exactly T, over the whole run."""
T = 1e9 / 12.288e6
LOW, HIGH, TOL = 81.299, 81.462, 12.0
SIGNALS = {"OPT": "out"}
CORNER = [0, 0xFFFFFF, 0x800000, 1, 0x7FFFFF, 0xAAAAAA, 0x555555, 0x0F0F0F]


def frame(user, row):
    s = "0" * 10 + "1" + format(user, "04b") + "1"
    for v in row:
        b = format(v, "024b")
        s += "".join(b[i:i + 4] + "1" for i in range(0, 24, 4))
    assert len(s) == 256
    return s


EXAMPLE = [0x123456, 0xFFFFFF, 0, 0x800001, 0xABCDEF, 0x7FFFFF, 0x10, 0xC0FFEE]
assert frame(2, EXAMPLE) == format(0x0025194e95b7fffffff084210862108423adf3befdfffffff0842118721fffbd, "0256b")


def worst(edges, cells, length):
    d = [e - c * length for e, c in zip(edges, cells)]
    return (max(d) - min(d)) / 2


def changes(w, since):
    """w.edges without the entry at time 0, which is the level at rest and not an edge"""
    e = w.edges("OPT", since)
    return e[1:] if e and e[0] == (0.0, 0) else e


def check_stream(w, since, done, user, rows, end):
    edges = changes(w, since)
    if not edges:
        w.fail("no edge")
        return
    first = edges[0][0]
    w.check(edges[0][1] == 1, "the first edge does not rise")
    w.check(first <= done + 200_000, f"first edge {first - done:.0f} ns after start was done")
    w.check(all(a[1] != b[1] for a, b in zip(edges, edges[1:])), "two edges with one level")
    frames = [frame(user, r) for r in rows]
    # expected edges, counted in cells from bit 0 of the first frame
    want, n = [], 0
    last = 10 + (end - first) / T
    while n * 256 < last:
        want += [n * 256 + i for i, b in enumerate(frames[n % len(rows)]) if b == "1"]
        n += 1
    times = [t for t, _ in edges]
    inside = [c for c in want if c < last - 1]
    w.check(len(times) >= len(inside), f"{len(times)} edges, {len(inside)} expected")
    for i, (t, c) in enumerate(zip(times, want)):
        err = t - first - (c - 10) * T
        if abs(err) > TOL:
            w.fail(f"edge {i} (frame {c // 256}, bit {c % 256}) is {err:.1f} ns from the grid that starts at the first edge")
            return
    w.check(len(times) <= len(want), "too many edges")
    want = want[:len(times)]
    lo, hi = LOW, HIGH
    for _ in range(40):
        a, b = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        if worst(times, want, a) < worst(times, want, b):
            hi = b
        else:
            lo = a
    w.check(worst(times, want, lo) <= TOL, f"best grid: {worst(times, want, lo):.1f} ns")
    strict = max(abs(t - first - (c - 10) * T) for t, c in zip(times, want))
    w.note(f"{len(rows)} rows, {n} frames, {len(times)} edges, best grid {lo:.4f} ns +-{worst(times, want, lo):.2f} ns, "
           f"tied to the first edge at T: {strict:.2f} ns; first edge {first - done:.0f} ns after done")


def quiet(w):
    w.check(w.level("OPT") == 0 and not changes(w, 0), "OPT is not dark before start")
    drives = w.chip_drives("OPT", 0)
    w.check(bool(drives) and all(d[1] == 0 for d in drives), "OPT is not driven low")


async def timed(w, command, *args):
    t = w.now
    await w.host(command, *args)
    w.check(w.now - t <= 5_000_000, f"{command} took {(w.now - t) / 1e6:.2f} ms")


def table(w, n):
    return [[w.rng.choice(CORNER) if w.rng.random() < .3 else w.rng.randrange(1 << 24) for _ in range(8)] for _ in range(n)]


async def go(w, user, rows, frames):
    quiet(w)
    given = w.now
    await timed(w, "start")
    done = w.now
    edges = changes(w, given)
    t0 = edges[0][0] if edges else await w.rise("OPT", 200_000)
    if t0 is None:
        w.fail("no edge within 200 us")
        return
    await w.until(max(w.now, t0) + frames * 256 * T)
    check_stream(w, given, done, user, rows, w.now)


def rows_scenario(n, frames):
    async def run(w):
        user, rows = w.rng.randrange(16), table(w, n)
        first = [("set_user", user), ("set_table", rows)]
        w.rng.shuffle(first)
        for c in first:
            await timed(w, *c)
            if w.rng.random() < .5:
                await w.delay(w.rng.uniform(0, 300_000))
        await go(w, user, rows, frames)
    return run


async def replaced(w):
    """Commands over and over, in any order, tables that shrink and grow"""
    user = rows = None
    for _ in range(w.rng.randrange(2, 9)):
        if w.rng.random() < .5:
            user = w.rng.randrange(16)
            await timed(w, "set_user", user)
        else:
            rows = table(w, w.rng.randrange(1, 5))
            await timed(w, "set_table", rows)
        quiet(w)
        if w.rng.random() < .3:
            await w.delay(w.rng.uniform(0, 1_000_000))
    if user is None:
        user = w.rng.randrange(16)
        await timed(w, "set_user", user)
    if rows is None:
        rows = table(w, w.rng.randrange(1, 5))
        await timed(w, "set_table", rows)
    await go(w, user, rows, 20)


async def parity(w):
    """Odd and even numbers of 1 bits, in tables of each length; all 0, all 1"""
    n = w.rng.randrange(1, 5)
    rows = w.rng.choice([[[0] * 8] * n, [[0xFFFFFF] * 8] * n, [[0] * 7 + [1]] * n, [EXAMPLE] * n])
    user = w.rng.choice([0, 15, 2, 8, 1])
    await timed(w, "set_table", rows)
    await timed(w, "set_user", user)
    await go(w, user, rows, 20)


SCENARIOS = {
    "one row": (rows_scenario(1, 12), 30_000),
    "two rows": (rows_scenario(2, 16), 30_000),
    "three rows": (rows_scenario(3, 20), 30_000),
    "four rows": (rows_scenario(4, 20), 30_000),
    "replaced": (replaced, 60_000),
    "parity": (parity, 30_000),
    "long": (lambda w: rows_scenario(w.rng.randrange(1, 5), 1000)(w), 60_000),
}
