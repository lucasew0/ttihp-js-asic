"""An independent look at a finished table: the devices themselves (not what was learned), every loss at every moment, every pause of the talker.
Walks through all situations of the three together. Returns (number of situations, "" or what is wrong)."""

from collections import deque


def check(table, talker, listener, lossy, strict=True):
    talker.reset()
    listener.reset()

    def pack(d):
        return {k: v for k, v in d.__dict__.items() if k not in ("how", "asks", "says", "carries", "gone")}

    def load(d, s):
        d.__dict__.update(s)
        d.gone = 0

    def norm(s, by):
        # bytes are numbered; count them from the next one that is due
        f = lambda v: tuple(map(f, v)) if isinstance(v, tuple) else max(v - by, -1) if v is not None else None  # noqa: E731
        return tuple(sorted((k, f(v) if k in ("now", "kept") else v) for k, v in s.items()))
    first = 0, norm(pack(talker), 0), norm(pack(listener), 0), 0, None          # state, talker, listener, next new byte, byte in transit
    arrows, todo = {}, deque([first])
    while todo:
        w = todo.popleft()
        if w in arrows:
            continue
        s, t, l, new, held = w
        act, row = table[s]
        out = arrows[w] = []
        ends = []                                                               # (seen, talker, listener, new, held, taken)
        if act[0] == "T":
            for has in (0, 1):
                load(talker, dict(t))
                (name, byte) = talker.hear((act[1], None), (lambda: new) if has else None)
                n2 = new + (byte is not None and byte == new or pack(talker)["now"] == new)
                if strict and talker.gone and dict(t)["now"] >= 0:
                    return len(arrows), f"state {s}: the talker lets go of a byte that has not arrived"
                after = norm(pack(talker), 0)
                ends.append(((name,), after, l, n2, byte if byte is not None else held, 0))
                ends.append((("LOST",), after, l, n2, held, 0))
        else:
            load(listener, dict(l))
            (name, _), took = listener.hear((act[1], held if len(act) == 3 else None))
            took = () if took is None else took if isinstance(took, tuple) else (took,)
            if took != tuple(range(len(took))):
                return len(arrows), f"state {s}: the listener takes {took} instead of what is due"
            by = len(took)
            after = norm(pack(listener), by)
            h2 = None if held is None else max(held - by, -1)
            ends.append(((name,), norm(dict(t), by), after, new - by, h2, by))
            ends.append((("LOST",), norm(dict(t), by), after, new - by, h2, by))
        ends.append((("LOST",), t, l, new, held, 0))
        for seen, t2, l2, n2, h2, by in ends:
            if seen == ("LOST",) and not lossy:
                continue
            if seen not in row:
                return len(arrows), f"state {s}: no arrow for {seen}"
            w2 = row[seen], t2, l2, n2, h2
            out.append((w2, by))
            todo.append(w2)
    # from everywhere a byte can still arrive
    back, good = {}, set()
    for w, o in arrows.items():
        for w2, by in o:
            back.setdefault(w2, []).append(w)
            if by:
                good.add(w)
    todo = list(good)
    while todo:
        for w in back.get(todo.pop(), ()):
            if w not in good:
                good.add(w)
                todo.append(w)
    return len(arrows), "" if len(good) == len(arrows) else f"{len(arrows) - len(good)} situations without a way on"
