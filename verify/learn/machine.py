"""A state machine as a table: `table[state][input] = (output, next state)`, start 0. Inputs are 0, 1, ..."""

import random
from collections import deque
from itertools import product


def _table(model):
    order = [model.initial_state]
    for s in order:
        for x in (0, 1):
            if s.transitions[x] not in order:
                order.append(s.transitions[x])
    at = {id(s): i for i, s in enumerate(order)}
    return smallest([tuple((s.output_fun[x], at[id(s.transitions[x])]) for x in (0, 1)) for s in order])


def smallest(m):
    """The same machine with states that nobody can tell apart merged, numbered in the order of a search from the start."""
    group, count = [0] * len(m), 1
    while True:
        looks = [(group[i], *((o, group[n]) for o, n in row)) for i, row in enumerate(m)]
        ids = {}
        group = [ids.setdefault(k, len(ids)) for k in looks]
        if len(ids) == count:
            break
        count = len(ids)
    one = {g: i for i, g in enumerate(group)}
    order, at = [group[0]], {group[0]: 0}
    for g in order:
        for _, n in m[one[g]]:
            if group[n] not in at:
                at[group[n]] = len(order)
                order.append(group[n])
    return [tuple((o, at[group[n]]) for o, n in m[one[g]]) for g in order]


def of(system, seed=1, walks=40, length=150):
    """Question `system` (reset, step) until no test finds a difference. It knows the two inputs, nothing else.

    A guess is tested with random walks in which an input often repeats, by holding an input for long from
    near every state, so that what lies behind a long shift is seen, and with the W-method. Returns (machine, number of guesses)."""
    from aalpy.base import SUL, Oracle
    from aalpy.learning_algs import run_KV
    rng = random.Random(seed)

    class Box(SUL):
        def pre(self):
            system.reset()

        def post(self):
            pass

        def step(self, x):
            return system.step(x)

    class Tests(Oracle):
        rounds = 0

        def find_cex(self, guess):
            self.rounds += 1
            m = _table(guess)
            for words in (self.walks(), long_holds(m), complete_tests(m)):
                for w in words:
                    self.sul.post()
                    self.sul.pre()
                    s = 0
                    for i, x in enumerate(w):
                        o, s = m[s][x]
                        if self.sul.step(x) != o:
                            return w[:i + 1]
            return None

        def walks(self):
            for _ in range(walks):
                w = []
                while len(w) < length:
                    w += [rng.getrandbits(1)] * rng.choice((1, 1, 1, 2, 3, 5, rng.randint(1, 40)))
                yield tuple(w[:length])
    box = Box()
    oracle = Tests([0, 1], box)
    return _table(run_KV([0, 1], box, oracle, automaton_type="mealy", print_level=0)), oracle.rounds


def written(tap, step, copy, inputs=2):
    """The exact machine of a model in Python, by visiting all its states."""
    key = lambda t: repr(sorted(vars(t).items()))
    states, todo, table = {key(tap): 0}, [tap], []
    for t in todo:
        row = []
        for x in range(inputs):
            n = copy(t)
            o = step(n, x)
            if key(n) not in states:
                states[key(n)] = len(todo)
                todo.append(n)
            row.append((o, states[key(n)]))
        table.append(tuple(row))
    return smallest(table)


def difference(a, b):
    """Shortest input sequence on which the two machines answer differently, or None: every sequence is covered."""
    seen, todo = {(0, 0): ()}, deque([(0, 0)])
    while todo:
        p, q = todo.popleft()
        for x in range(len(a[0])):
            (o, n), (r, m) = a[p][x], b[q][x]
            path = seen[p, q] + (x,)
            if o != r:
                return path
            if (n, m) not in seen:
                seen[n, m] = path
                todo.append((n, m))
    return None


def paths(m):
    """A shortest way to each state."""
    way, todo = {0: ()}, deque([0])
    while todo:
        s = todo.popleft()
        for x in range(len(m[0])):
            n = m[s][x][1]
            if n not in way:
                way[n] = way[s] + (x,)
                todo.append(n)
    return way


def answers(m, word, s=0):
    out = []
    for x in word:
        o, s = m[s][x]
        out.append(o)
    return tuple(out)


def tellers(m):
    """Input words that tell any two states apart (a characterising set)."""
    words, groups = [], [list(range(len(m)))]
    while True:
        g = next((g for g in groups if len(g) > 1), None)
        if g is None:
            return words
        p, q = g[:2]
        seen, todo, found = {(p, q): ()}, deque([(p, q)]), None
        while found is None:
            a, b = todo.popleft()               # the machine is minimal, so there is a difference
            for x in range(len(m[0])):
                (o, n), (r, k) = m[a][x], m[b][x]
                w = seen[a, b] + (x,)
                if o != r:
                    found = w
                    break
                if (n, k) not in seen:
                    seen[n, k] = w
                    todo.append((n, k))
        words.append(found)
        groups = [list(h) for g in groups for h in _split(m, g, found)]


def _split(m, group, word):
    by = {}
    for s in group:
        by.setdefault(answers(m, word, s), []).append(s)
    return by.values()


def long_holds(m, length=45):
    way = paths(m)
    return [way[s] + near + (x,) * length for s in way for n in range(5) for near in product((0, 1), repeat=n) for x in (0, 1)]


def complete_tests(m):
    """Chow's W-method: tests that no wrong system passes, if it has no more states than `m`."""
    way, w = paths(m), tellers(m)
    tests = {way[s] + mid + t for s, mid, t in product(way, ((), *((x,) for x in range(len(m[0])))), w)}
    starts = {t[:k] for t in tests for k in range(len(t))}
    return sorted(tests - starts)                # the start of a longer test adds nothing
