"""A DMX512 line as the lamps and a strict tester see it: written from the numbers of ANSI E1.11, nothing of the sender in it.

It takes the edges of the wire, [(ns, 0, 1 or None while nobody drives it)], and refuses what a sender must not do:

    bit              3.92 to 4.08 us, every edge of a slot on its place counted from the slot's first edge, two stop bits
    break            at least 92 us, mark after it at least 12 us and less than a second
    pause in a frame less than a second
    break to break   at least 1204 us and at most a second
    frame            a start code and at most 512 channels"""

BIT = 3920.0, 4080.0
BREAK, AFTER, APART, SECOND, SLOTS = 92_000, 12_000, 1_204_000, 1_000_000_000, 513
SMALL = 20                                                      # ns: our clock is 16.7 ns long


class Refused(Exception):
    pass


def frames(wire, end):
    """-> [(when its break begins, [slots], whether it was over before `end`)]; `end`: when the recording stops"""
    runs, since = [], None
    for k, (t, v) in enumerate(wire):
        if v is None:
            if since is not None:
                raise Refused(f"nobody drives the line at {t:.0f}")
            continue
        since = t
        if runs and runs[-1][2] == v:
            continue
        runs.append([t, None, v])
    if not runs:
        raise Refused("nobody drives the line")
    for a, b in zip(runs, runs[1:]):
        a[1] = b[0]
    runs[-1][1] = end
    if runs[0][2] != 1 and runs[0][1] - runs[0][0] < BREAK:
        raise Refused("does not begin at rest")
    found, k = [], 0
    while k < len(runs):
        a, b, v = runs[k]
        if v:
            if found and b - a >= SECOND:
                raise Refused(f"a second of silence at {a:.0f}")
            k += 1
            continue
        last = k == len(runs) - 1
        if b - a > 9 * BIT[1] + SMALL:                           # longer than any slot can be low
            if b - a < BREAK and not last:
                raise Refused(f"a break of {b - a:.0f} ns at {a:.0f}")
            if b - a >= SECOND:
                raise Refused(f"a break of a second at {a:.0f}")
            if found:
                if a - found[-1][0] < APART:
                    raise Refused(f"breaks {a - found[-1][0]:.0f} ns apart at {a:.0f}")
                if a - found[-1][0] > SECOND:
                    raise Refused(f"no frame for a second at {a:.0f}")
                if not found[-1][1]:
                    raise Refused(f"a frame without a start code at {a:.0f}")
                found[-1][2] = True
            if not last:
                long = runs[k + 1][1] - b
                if long < AFTER and k + 1 < len(runs) - 1:
                    raise Refused(f"a mark of {long:.0f} ns after the break at {b:.0f}")
            found.append([a, [], False])
            k += 1
            continue
        if last and end - a <= 11 * BIT[1]:
            break                                                # cut inside a slot
        if not found:
            raise Refused(f"a slot before any break at {a:.0f}")
        bits, at, j = [], 0, k                                   # a slot: where can each edge be?
        while at < 11 and j < len(runs):
            x, y, level = runs[j]
            if level and (y - a >= 11 * BIT[0] - SMALL or j == len(runs) - 1):
                if y - a < 11 * BIT[0] - SMALL:
                    at = None                                    # cut
                    break
                if at > 9:
                    raise Refused(f"the slot at {a:.0f} ends with one stop bit")
                bits += [1] * (11 - at)
                at = 11
                j += 1
                break
            n = round((y - a) / 4000)
            if n > 11 or n <= at or not n * BIT[0] - SMALL <= y - a <= n * BIT[1] + SMALL:
                if j == len(runs) - 1:
                    at = None
                    break
                raise Refused(f"an edge {y - a:.0f} ns into the slot at {a:.0f}")
            bits += [level] * (n - at)
            at = n
            j += 1
        if at is None or at < 11:
            break
        if bits[0] or bits[9:] != [1, 1]:
            raise Refused(f"no slot at {a:.0f}: {bits}")
        found[-1][1].append(sum(b << i for i, b in enumerate(bits[1:9])))
        if len(found[-1][1]) > SLOTS:
            raise Refused("more than 512 channels")
        k = j
    if found and end - found[-1][0] > SECOND + 30_000_000:
        raise Refused("no frame for a second at the end")
    return [tuple(f) for f in found]


def answers(wire, end, baud):
    """An ordinary serial line, 8 bits, no parity, one stop bit -> the bytes, each bit looked at in its first and last fifth."""
    bit, out, k = 1e9 / baud, [], 0
    edges = [(t, v) for t, v in wire if v is not None]

    def level(t):
        return [v for x, v in edges if x <= t][-1]

    while k < len(edges):
        t, v = edges[k]
        if v:
            k += 1
            continue
        seen = [(level(t + (i + .2) * bit), level(t + (i + .8) * bit)) for i in range(10)]
        if any(a != b for a, b in seen) or seen[0][0] or not seen[9][0] or t + 9.8 * bit > end:
            raise Refused(f"no byte at {t:.0f}")
        out.append(sum(a << i for i, (a, _) in enumerate(seen[1:9])))
        while k < len(edges) and edges[k][0] < t + 9.8 * bit:
            k += 1
    return bytes(out)
