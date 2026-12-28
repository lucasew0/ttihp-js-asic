"""Finds a translator between a talker and a listener, or shows that there is none.

The translator is the only one who starts anything: it sends one message to one side and gets the answer, one exchange after the other. It never sees
whether a message was lost on the way there or the answer on the way back; it only sees LOST. So it knows a set of situations in which the world may be.
A plan is safe if in every situation of that set the listener takes every byte of the talker once and in order (and, with `strict`, no byte is
reported as arrived before the listener has taken it), and it never gets stuck: from everywhere a delivery can still be reached. None means that no plan
exists, "too many" that the search was cut off after `limit` sets. With `strict` one byte of memory (`keep`) is enough, because only one byte is ever under way."""

from collections import deque

LOST = ("LOST",)


class Game:
    def __init__(self, talker, listener, t_says, l_asks, keep=1, lossy="", strict=False, limit=200_000, tidy=False, doubt=None):
        self.tidy, self.doubt = tidy, doubt
        self.T, self.L, self.keep, self.lossy, self.strict, self.limit = talker, listener, keep, lossy, strict, limit
        # how many of the bytes sent before does the listener still have in its hands at most?
        self.far = max((ago for row in listener for (_, took), _ in row.values() for ago in took if ago != '?'), default=0)
        self.actions = [("T", m) for m in dict.fromkeys(m for m, _ in talker[0])]
        for m in listener[0]:
            self.actions += [("L", m, k) for k in range(keep)] if m in l_asks else [("L", m)]

    def shift(self, w, by):
        """Count from the next byte due; those long delivered are all alike."""
        t, now, new, l, sent, kept = w
        f = lambda b: None if b is None else max(b - by, -1)  # noqa: E731
        return t, f(now), new - by, l, tuple(map(f, sent)), tuple(map(f, kept))

    def talker(self, w, m):
        """[(answer, next situation or None if a rule is broken)], with and without a byte to give"""
        out = []
        for has in (0, 1):
            t, now, new, l, sent, kept = w
            (name, fresh, gone), t2 = self.T[t][m, has]
            bad = False
            if gone:
                bad = self.strict and now >= 0
            if fresh == "new":
                now, new = new, new + 1
            answer = (name,)
            if fresh:
                kept = (kept + (now,))[-self.keep:]
            out.append((answer, None if bad else (t2, now, new, l, sent, kept), (t2, now, new, l, sent, w[5]), has))
        return out

    def listener(self, w, a):
        t, now, new, l, sent, kept = w
        (name, took), l2 = self.L[l][a[1]]
        if len(a) == 3:
            if a[2] >= len(kept):
                return None                                                          # nothing there to send
            sent += (kept[-1 - a[2]],)
        by = 0
        for ago in took:
            if ago == "?" or ago >= len(sent) or sent[-1 - ago] != by:
                return (name,), None, 0
            by += 1
        return (name,), self.shift((t, now, new, l2, sent[len(sent) - self.far:] if self.far else (), kept), by), by

    def outcomes(self, belief, a):
        """{what the translator sees: (set of situations, was something delivered for sure)}, or None if the action can break a rule"""
        out = {}

        def add(seen, w, by):
            s = out.setdefault(seen, [set(), True])
            s[0].add(w)
            s[1] = s[1] and by > 0
        for w in belief:
            if a[0] == "T":
                for answer, ok, lost, _ in self.talker(w, a[1]):
                    if ok is None:
                        return None
                    add(answer, ok, 0)
                    if "T" in self.lossy:
                        add(LOST, lost, 0)
            else:
                r = self.listener(w, a)
                if r is None or r[1] is None:
                    return None
                add(r[0], r[1], r[2])
                if "L" in self.lossy:
                    add(LOST, r[1], 0)
            if a[0] in self.lossy:
                add(LOST, w, 0)
        return {k: (frozenset(s), by) for k, (s, by) in out.items()}

    def solve(self):
        """The plan {belief: (action, {seen: belief})}, None if there is none, or "too many" """
        self.complete = True
        # a situation: (talker state, its byte, next new byte, listener state, bytes sent to the listener, kept bytes), bytes counted from the next one due
        start = frozenset([(0, None, 0, 0, (), ())])
        moves, todo = {}, deque([start])
        while todo:
            b = todo.popleft()
            if b in moves:
                continue
            if len(moves) >= self.limit:
                self.complete = False                                                # what was not looked at counts as a dead end, so a plan is still a plan
                break
            moves[b] = m = {}
            # tidy: one thing at a time. Fetch a byte, bring it over until that is certain, then go back to the talker
            side = "L" if any(w[5] and w[5][-1] >= 0 for w in b) else "T"
            for a in self.actions:
                if self.tidy and a[0] != side:
                    continue
                o = self.outcomes(b, a)
                # more bytes on their way than the translator, the listener and the talker can hold: one of them is lost for good
                if o is None or any(w[2] > self.keep + self.far + 1 + (w[1] is not None) for s, _ in o.values() for w in s):
                    continue
                if self.doubt and any(len(s) > self.doubt for s, _ in o.values()):
                    continue
                m[a] = o
                todo.extend(s for s, _ in o.values() if s not in moves)
        self.seen = len(moves)
        alive = set(moves)
        while True:
            rank, plan = {}, {}
            wave = True
            step = 0
            while wave:
                step += 1
                wave = []
                for b in alive:
                    if b in rank:
                        continue
                    best = None
                    for a, o in moves[b].items():
                        if all(s in alive for s, _ in o.values()) and any(by or s in rank for s, by in o.values()):
                            good = sum(by or s in rank for s, by in o.values()) / len(o)
                            if best is None or good > best[0]:
                                best = good, a
                    if best:
                        wave.append((b, best[1]))
                for b, a in wave:
                    rank[b], plan[b] = step, a
            if len(rank) == len(alive):
                break
            alive = set(rank)
            if start not in alive:
                return None if self.complete else "too many"
        out, todo = {}, [start]
        for b in todo:
            if b not in out:
                out[b] = plan[b], {k: s for k, (s, _) in moves[b][plan[b]].items()}
                todo.extend(out[b][1].values())
        return out


def solve(talker, listener, t_says, l_asks, **kw):
    """First plans that do one thing at a time and never leave more than a few situations open, which are found faster. If there is none, any plan. So None
    still means that there is none at all."""
    for tidy, doubt in ((True, 2), (True, 4), (True, 8), (False, None)):
        g = Game(talker, listener, t_says, l_asks, tidy=tidy, doubt=doubt, **kw)
        plan = g.solve()
        if isinstance(plan, dict):
            break
    return plan, g


# A talker and a listener without any difficulty, on a line that loses nothing. If there is no translator between X and one of these, there is none between
# X and anything else: it could do inside itself whatever the other device does.
SOURCE = [{(m, has): ((("DATA", "new", False), 1) if has else (("-", None, False), 0)) for m in ("-", "YES") for has in (0, 1)},
          {(m, has): ((("-", None, True), 0) if m == "YES" else (("DATA", "same", False), 1)) for m in ("-", "YES") for has in (0, 1)}]
SINK = [{"-": (("-", ()), 0), "DATA": (("YES", (0,)), 0)}]


def hopeless(machine, carries, talker, limit=6000):
    """Is this device alone enough to make every translator impossible on a bad line?"""
    if talker:
        return solve(machine, SINK, carries, ("DATA",), lossy="T", strict=True, limit=limit)[0] is None
    return solve(SOURCE, machine, ("DATA",), carries, lossy="L", strict=True, limit=limit)[0] is None
