"""Pauses for devices that can't hear each other: how long must each one's round be so that two of them spoil at most one of each other's shouts?

Two packets spoil each other if they begin less than `ROOM` apart. Of `copies` shouts in a row of device i, the a-th and the (a+m)-th are m rounds of i
apart; two shouts of j are n rounds of j apart. If both pairs met, m rounds of i and n rounds of j would differ by less than 2 ROOM. `holds` asks for
every m from 1 to copies-1 and every n that this can't be, with each clock wrong by up to `ppm` in either direction, and not always by the same.
So each of the others spoils at most one shout, and with as many copies as devices one always gets through.

    python shout/periods.py             the shortest rounds found for some numbers of devices and clocks"""

ROOM = 4000                                     # clocks from one beginning to the next that the collector needs (3,940 measured, test_shout.py)


def holds(rounds, copies, ppm, room=ROOM):
    """None, or (i, j, m, n) that could be spoilt twice"""
    e = round(ppm * 1000)                       # whole numbers only: in thousandths of a millionth
    one = 10 ** 9
    for i, a in enumerate(rounds):
        for j, b in enumerate(rounds):
            if i != j:
                for m in range(1, copies):
                    for n in range(0, m * a // b + 3):
                        far = max(m * a * (one - e) - n * b * (one + e), n * b * (one - e) - m * a * (one + e))
                        if far < 2 * room * one:
                            return i, j, m, n
    return None


def find(devices, ppm, copies=None, room=ROOM, step=4):
    """The set with the shortest longest round that a simple search finds: from every beginning on, take whatever fits to all before"""
    copies, best = copies or devices, None
    unit = room // step
    first = 2 * step
    while best is None or first * unit < best[-1]:
        got, t = [first * unit], first + 1
        while len(got) < devices and (best is None or t * unit < best[-1]) and t < 40 * first + 400:
            if all(holds([s, t * unit], copies, ppm, room) is None for s in got):
                got.append(t * unit)
            t += 1
        if len(got) == devices and (best is None or got[-1] < best[-1]):
            best = got
        first += 1
        if first > 4000:
            break
    return best


def worst(rounds, i, copies, r, drift=None):
    """The meanest moments to begin for all the others: each spoils another one of the first `copies` shouts of device i, which begins at 0.
    -> when each device begins its first shout (some before 0)"""
    drift = drift or [1.0] * len(rounds)
    hit = r.sample(range(copies), min(copies, len(rounds) - 1))
    out, k = [0.0] * len(rounds), 0
    for j, b in enumerate(rounds):
        if j != i and k < len(hit):
            b *= drift[j]
            at = hit[k] * rounds[i] * drift[i] + r.uniform(-0.8, 0.8) * 3840
            out[j], k = at - int(at // b + 1) * b, k + 1
    return out


if __name__ == "__main__":
    for devices in (2, 3, 4, 6, 8):
        for ppm in (0, 100, 1000):
            got = find(devices, ppm)
            print(devices, "devices, clocks within", ppm, "ppm:", [x / ROOM for x in got] if got else None,
                  f"every message within {devices * got[-1] / 60000:.1f} ms, wire in use {sum(3840 / x for x in got):.0%}" if got else "")
