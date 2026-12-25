"""Run plain Python code on symbolic integers.

The golden models are ordinary Python on ordinary non-negative ints. Called with `Sym` values
instead, the same code is executed once per path: every `if` on a symbolic value asks `Explorer`
which way to go, and it later comes back for the other way. `Sym` follows Python's integer rules
(results grow, nothing wraps silently), so a mask that the model forgot shows up as a difference
from the hardware instead of being hidden."""

import z3

_active = None


class ModelError(Exception):
    pass


def _bits(n):
    return max(1, n.bit_length())


class Sym:
    """A non-negative integer held in a z3 bit-vector that is always wide enough.
    A difference may be negative; it is only good for being masked (`&`) straight away."""
    __slots__ = ("t", "neg")
    __hash__ = None

    def __init__(self, t, neg=False):
        self.t, self.neg = t, neg

    @staticmethod
    def of(v):
        if isinstance(v, Sym):
            return v
        if isinstance(v, SymBool):
            return Sym(z3.If(v.t, z3.BitVecVal(1, 1), z3.BitVecVal(0, 1)))
        if v < 0:
            raise ModelError("negative constant")
        return Sym(z3.BitVecVal(int(v), _bits(int(v))))

    @property
    def w(self):
        return self.t.size()

    def _pos(self):
        if self.neg:
            raise ModelError("a difference was used without masking it")
        return self.t

    def _ext(self, w):
        t = self._pos()
        return z3.ZeroExt(w - t.size(), t) if w > t.size() else t

    def _pair(self, o, extra=0):
        o = Sym.of(o)
        w = max(self.w, o.w) + extra
        return self._ext(w), o._ext(w)

    def __add__(self, o):
        a, b = self._pair(o, 1)
        return Sym(a + b)
    __radd__ = __add__

    def __sub__(self, o):
        o = Sym.of(o)
        w = max(self.w, o.w) + 24
        return Sym(self._ext(w) - o._ext(w), neg=True)

    def __rsub__(self, o):
        return Sym.of(o) - self

    def __and__(self, o):
        o = Sym.of(o)
        if self.neg or o.neg:
            a, b = (self, o) if self.neg else (o, self)
            b._pos()
            if b.w > a.w:
                raise ModelError("mask is wider than the difference")
            return Sym(z3.Extract(b.w - 1, 0, a.t) & b.t)
        w = min(self.w, o.w)
        return Sym(z3.Extract(w - 1, 0, self.t) & z3.Extract(w - 1, 0, o.t))
    __rand__ = __and__

    def __or__(self, o):
        a, b = self._pair(o)
        return Sym(a | b)
    __ror__ = __or__

    def __xor__(self, o):
        a, b = self._pair(o)
        return Sym(a ^ b)
    __rxor__ = __xor__

    def __lshift__(self, o):
        if isinstance(o, int):
            return Sym(z3.Concat(self._pos(), z3.BitVecVal(0, o))) if o else self
        w = self.w + (1 << o.w) - 1
        if w > 256:
            raise ModelError("shift amount is too wide")
        w = max(w, o.w)
        return Sym(self._ext(w) << o._ext(w))

    def __rlshift__(self, o):
        return Sym.of(o) << self

    def __rshift__(self, o):
        if isinstance(o, int):
            return Sym(z3.Extract(self.w - 1, o, self._pos())) if o < self.w else Sym(z3.BitVecVal(0, 1))
        a, b = self._pair(o)
        return Sym(z3.LShR(a, b))

    def __rrshift__(self, o):
        return Sym.of(o) >> self

    def _cmp(self, o, f):
        a, b = self._pair(o)
        return SymBool(f(a, b))

    def __eq__(self, o): return self._cmp(o, lambda a, b: a == b)
    def __ne__(self, o): return self._cmp(o, lambda a, b: a != b)
    def __lt__(self, o): return self._cmp(o, z3.ULT)
    def __le__(self, o): return self._cmp(o, z3.ULE)
    def __gt__(self, o): return self._cmp(o, z3.UGT)
    def __ge__(self, o): return self._cmp(o, z3.UGE)
    def __bool__(self): return bool(self != 0)
    def __int__(self): raise ModelError("a symbolic value was turned into an int")
    __index__ = __int__


class SymBool:
    __slots__ = ("t",)
    __hash__ = None

    def __init__(self, t):
        self.t = t

    def __bool__(self):
        if _active is None:
            raise ModelError("symbolic branch outside an Explorer")
        return _active.branch(self.t)


def pick(cond, a, b):
    """`a if cond else b`, but one path instead of two when it is symbolic."""
    if cond.__class__ is int or cond.__class__ is bool:
        return a if cond else b
    if isinstance(cond, Sym):
        cond = cond != 0
    if not isinstance(cond, SymBool):
        return a if cond else b
    x, y = Sym.of(a), Sym.of(b)
    p, q = x._pair(y)
    return Sym(z3.If(cond.t, p, q))


class Explorer:
    """Depth-first over all feasible paths of `fn`; `assume` is a list of z3 facts that always hold."""

    def __init__(self, assume=(), fixed=()):
        self.assume = list(assume)
        self.solver = z3.SolverFor("QF_BV")
        self.solver.add(*self.assume)
        self.paths = 0

    def branch(self, cond):
        cond = z3.simplify(cond)
        if z3.is_true(cond):
            return True
        if z3.is_false(cond):
            return False
        i = self.pos
        self.pos += 1
        if i < len(self.trail):
            side = self.trail[i][0]
        else:
            yes = self.solver.check(cond) != z3.unsat
            no = self.solver.check(z3.Not(cond)) != z3.unsat if yes else True
            side = yes
            self.trail.append([side, yes and no])      # second: the other side is still to do
        c = cond if side else z3.Not(cond)
        self.path.append(c)
        if i >= self.asserted:
            self.solver.push()
            self.solver.add(c)
            self.asserted += 1
        return side

    def run(self, fn):
        """Yield (path condition as a list, result of fn()) for every path."""
        global _active
        self.trail, self.asserted = [], 0
        while True:
            self.pos, self.path = 0, []
            _active = self
            try:
                result = fn()
            finally:
                _active = None
            self.paths += 1
            yield list(self.path), result
            while self.trail and not self.trail[-1][1]:
                self.trail.pop()
            if not self.trail:
                while self.asserted:
                    self.solver.pop()
                    self.asserted -= 1
                return
            while self.asserted >= len(self.trail):
                self.solver.pop()
                self.asserted -= 1
            self.trail[-1] = [not self.trail[-1][0], False]


def choose(items, index):
    """items[index]; an index past the end gives the last item."""
    if not isinstance(index, Sym):
        return items[min(index, len(items) - 1)]
    v = items[-1]
    for i in range(len(items) - 2, -1, -1):
        v = pick(index == i, items[i], v)
    return v
