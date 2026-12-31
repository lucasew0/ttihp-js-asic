"""Two descriptions of one chip as gates and registers (a yosys JSON with modules gold and gate): the same registers by name, and
does every register and every pin get the same next value, whatever the registers and the pins hold now?"""
import collections
import random
import re
import sys
import time

from pysat.solvers import Cadical153

GATES = {'$_AND_': lambda a, b: a & b, '$_OR_': lambda a, b: a | b, '$_XOR_': lambda a, b: a ^ b, '$_NAND_': lambda a, b: 1 - (a & b),
         '$_NOR_': lambda a, b: 1 - (a | b), '$_XNOR_': lambda a, b: 1 - (a ^ b), '$_ANDNOT_': lambda a, b: a & (1 - b),
         '$_ORNOT_': lambda a, b: a | (1 - b), '$_NOT_': lambda a: 1 - a, '$_BUF_': lambda a: a, '$_MUX_': lambda a, b, s: b if s else a}


class Side:
    def __init__(self, m):
        self.names = collections.defaultdict(set)
        for n, w in m['netnames'].items():
            for i, b in enumerate(w['bits']):
                self.names[b].add(re.sub(r' \[', '[', n if len(w['bits']) == 1 else f'{n}[{i}]'))
        self.driver, self.reg, self.assume = {}, {}, []
        for c in m['cells'].values():
            k = c['connections']
            if c['type'] == '$_FF_': self.reg[k['Q'][0]] = k['D'][0]
            elif c['type'] == '$assume': self.assume.append((k['A'][0], k['EN'][0]))
            elif c['type'] in GATES: self.driver[k['Y'][0]] = (c['type'], [k[p][0] for p in ('A', 'B', 'S') if p in k])
            elif c['type'] != '$scopeinfo': sys.exit('unknown cell ' + c['type'])
        self.ports = {f'{n}[{i}]': (p['direction'], b) for n, p in m['ports'].items() for i, b in enumerate(p['bits'])}


def copies(h, left, named, width=8192):
    """For each register without a partner: the named one that takes the same value whenever it changes."""
    full = (1 << width) - 1; rnd = random.Random(1); v = {'0': 0, '1': full}
    def val(b):
        todo = [b]
        while todo:
            x = todo[-1]
            if x in v: todo.pop(); continue
            if x not in h.driver: v[x] = rnd.getrandbits(width); continue
            kind, ins = h.driver[x]; miss = [i for i in ins if i not in v]
            if miss: todo += miss; continue
            a = [v[i] for i in ins]
            v[x] = {'$_AND_': lambda: a[0] & a[1], '$_OR_': lambda: a[0] | a[1], '$_XOR_': lambda: a[0] ^ a[1], '$_NOT_': lambda: ~a[0], '$_BUF_': lambda: a[0],
                    '$_NAND_': lambda: ~(a[0] & a[1]), '$_NOR_': lambda: ~(a[0] | a[1]), '$_XNOR_': lambda: ~(a[0] ^ a[1]), '$_ANDNOT_': lambda: a[0] & ~a[1],
                    '$_ORNOT_': lambda: a[0] | ~a[1], '$_MUX_': lambda: (a[1] & a[2]) | (a[0] & ~a[2])}[kind]() & full
            todo.pop()
        return v[b]
    out = {}
    for q in left:
        change = val(h.reg[q]) ^ val(q)
        fits = [p for p in named if not (val(h.reg[p]) ^ val(h.reg[q])) & change]
        if change and fits: out[q] = fits[0]        # only a guess, the solver decides
    return out


def compare(d, quiet=False, only=''):
    t0 = time.time(); g, h = Side(d['gold']), Side(d['gate'])
    sat, table, lits = Cadical153(), {}, [0]
    def new():
        lits[0] += 1
        return lits[0]
    one = new(); sat.add_clause([one])
    val = {0: {'1': one, '0': -one}, 1: {'1': one, '0': -one}}      # what each net is worth, as a literal
    # the same pins and the same registers get the same unknown value
    for n, (way, b) in g.ports.items():
        if way == 'input': val[0][b] = val[1][h.ports[n][1]] = new()
    where = {n: b for b in h.reg for n in h.names[b]}; pairs, left = [], set(h.reg)
    single, twice, shared, first, pair = [], [], [], {}, []      # pair: (side, register, register) that are taken to hold the same value
    for b in g.reg:
        hit = {where[n] for n in g.names[b] if n in where}
        if len(hit) != 1: single.append(min(g.names[b], key=len)); val[0][b] = new(); continue
        q = hit.pop(); left.discard(q); val[0][b] = val[1][q] = val[1].get(q) or new(); pairs.append((min(g.names[b], key=len), g.reg[b], h.reg[q]))
        if q in first: pair.append((0, first[q], b)); shared.append(f'{min(g.names[b], key=len)} = {min(g.names[first[q]], key=len)}')
        else: first[q] = b
    # a flow may keep a register twice: guess the copies by random numbers, then prove them like all others
    copy = copies(h, left, {q: n for n, _, q in ((n, 0, where[n]) for n in where if n in {x for b in g.reg for x in g.names[b]})})
    held = {b: p for p in g.reg for b in [next((where[n] for n in g.names[p] if n in where), None)] if b}
    for q in list(left):
        if q in copy and copy[q] in held:
            p = held[copy[q]]; left.discard(q); val[1][q] = val[0][p]
            pairs.append((min(g.names[p], key=len) + ' (copy)', g.reg[p], h.reg[q])); twice.append(min(g.names[p], key=len)); pair.append((1, next(where[n] for n in g.names[p] if n in where), q))
        else: val[1][q] = new()
    def gate(kind, ins):
        f = GATES[kind]; vs = sorted({abs(x) for x in ins if abs(x) != one}); n = len(vs)
        # truth table over the real inputs; small enough to reduce by hand
        rows = []
        for r in range(1 << n):
            at = {v: r >> i & 1 for i, v in enumerate(vs)}; at[one] = 1
            rows.append(f(*[at[abs(x)] if x > 0 else 1 - at[abs(x)] for x in ins]))
        for i in range(n - 1, -1, -1):          # drop inputs that do not matter
            if all(rows[r] == rows[r ^ (1 << i)] for r in range(1 << n)):
                rows = [rows[r] for r in range(1 << n) if not r >> i & 1]; vs.pop(i); n -= 1
        if n == 0: return one if rows[0] else -one
        if n == 1: return vs[0] if rows[1] else -vs[0]
        flip = rows[0]; key = (tuple(vs), tuple(x ^ flip for x in rows))
        if key not in table:
            y = table[key] = new()
            for r in range(1 << n): sat.add_clause([-v if r >> i & 1 else v for i, v in enumerate(vs)] + [y if key[1][r] else -y])
        return -table[key] if flip else table[key]
    def value(s, b):
        side = (g, h, g, h)[s]; todo = [b]
        while todo:
            x = todo[-1]
            if x in val[s]: todo.pop(); continue
            if x not in side.driver: val[s][x] = new(); loose.append((s, min(side.names[x], key=len))); continue
            kind, ins = side.driver[x]; miss = [i for i in ins if i not in val[s]]
            if miss: todo += miss
            else: val[s][x] = gate(kind, [val[s][i] for i in ins]); todo.pop()
        return val[s][b]
    loose = []
    for s, side in ((0, g), (1, h)):
        for a, en in side.assume: sat.add_clause([-value(s, en), value(s, a)])
    if not sat.solve(): sys.exit('the assumptions contradict each other, so everything would be true')
    pairs += [(n, b, h.ports[n][1]) for n, (way, b) in g.ports.items() if way == 'output']
    ask = [p for p in pairs if re.search(only, p[0])]; bad = []; easy = 0
    # Two registers of one side that share one on the other were taken to be equal above, and that each step keeps them so is compared
    # like all the rest. They must also begin so: after a clock with the reset on, from a state in which they may differ.
    is_rst = [b for b in g.reg if 'u.rst' in g.names[b]]
    for s, side in ((2, g), (3, h)):
        val[s] = {b: v for b, v in val[s - 2].items() if b not in side.driver}
        for x, a, b in pair:
            if x == s - 2: val[s][b] = new()
    rst = [val[0][is_rst[0]], val[0][g.ports['clk[0]'][1]]]
    for x, a, b in pair:
        side = (g, h)[x]; y, z = value(x + 2, side.reg[a]), value(x + 2, side.reg[b])
        if y != z and (sat.solve(assumptions=[*rst, y, -z]) or sat.solve(assumptions=[*rst, -y, z])): bad.append(f'{min(side.names[b], key=len)} is {min(side.names[a], key=len)}, but a reset leaves them apart')
    bad += [f'pin {n} is only on one side' for n in sorted(set(g.ports) ^ set(h.ports))]
    for n, a, b in ask:
        x, y = value(0, a), value(1, b)
        if x == y: easy += 1; continue
        if sat.solve(assumptions=[x, -y]) or sat.solve(assumptions=[-x, y]): bad.append(n)
    r = {'compared': len(ask), 'by_shape': easy, 'differ': bad, 'twice': twice, 'shared': shared, 'assumed': len(g.assume) + len(h.assume),
         'only_first': single, 'only_second': [min(h.names[q], key=len) for q in left], 'loose': loose, 'seconds': round(time.time() - t0)}
    if not quiet:
        print(f"{r['compared']} next values compared, {easy} equal by shape, {len(ask) - easy - len(bad)} by the solver, {len(bad)} DIFFER, {r['seconds']} s")
        for k in ('differ', 'twice', 'shared', 'assumed', 'only_first', 'only_second', 'loose'):
            print(f'  {k}:', r[k][:24] if isinstance(r[k], list) else r[k])
    return r
