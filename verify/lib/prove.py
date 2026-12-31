"""Shared proof loop: does a Python model, run on every path, agree with the RTL's functions?"""

import multiprocessing as mp
import time

import z3

from lib.sym import Explorer, Sym, SymBool


class Counterexample(Exception):
    """A real difference: these values make the claim false. Printed as FAILED."""


class Undecided(Exception):
    """Nothing proved and no difference shown either: the solver gave up, or the proof itself is not sound here.
    Printed as UNDECIDED. It is no pass, but it does not say that the chip is wrong."""


def refuted(s, *more):
    """False when the solver finds no such case, True when it has one."""
    r = s.check(*more)
    if r == z3.unknown:
        raise Undecided(f"the solver gave no answer: {s.reason_unknown()}")
    return r == z3.sat


def as_term(v, width):
    """Model value as a `width`-bit term plus the fact that nothing was cut off."""
    v = Sym.of(v)
    t = v._pos()
    if t.size() <= width:
        return z3.ZeroExt(width - t.size(), t) if t.size() < width else t, z3.BoolVal(True)
    return z3.Extract(width - 1, 0, t), z3.Extract(t.size() - 1, width, t) == 0


def differences(pairs):
    """pairs: [(name, model value, rtl term)] -> [(name, z3 condition that they differ)]"""
    out = []
    for name, m, r in pairs:
        t, fits = as_term(m, r.size())
        d = z3.simplify(z3.Or(t != r, z3.Not(fits)))
        if not z3.is_false(d):
            out.append((name, d))
    return out


def check_paths(run, assume=(), describe=()):
    """`run()` executes the model and returns pairs to compare. Raises Counterexample or Undecided.
    Returns the number of paths. Also proves that the paths cover every case."""
    possible(assume)
    ex = Explorer(assume)
    seen = []
    for path, pairs in ex.run(run):
        seen.append(z3.And(path) if path else z3.BoolVal(True))
        diff = differences(pairs)
        if not diff:
            continue
        # the explorer's solver already holds the path condition
        if refuted(ex.solver, z3.Or([d for _, d in diff])):
            m = ex.solver.model()
            bad = [n for n, d in diff if z3.is_true(m.eval(d, model_completion=True))]
            values = {str(d): m[d].as_long() for d in m.decls() if m[d].as_long()}
            raise Counterexample(f"{bad} differ for (others 0) {dict(sorted(values.items()))}")
    s = z3.SolverFor("QF_BV")
    s.add(*assume)
    s.add(z3.Not(z3.Or(seen)))
    if refuted(s):
        raise Undecided("the explored paths do not cover every case")
    return ex.paths


def possible(assume):
    """Assumptions that contradict each other would prove anything."""
    s = z3.SolverFor("QF_BV")
    s.add(*assume)
    if assume and not refuted(s):
        raise Undecided("the assumptions can never hold")


def valid(claim, assume=()):
    possible(assume)
    s = z3.SolverFor("QF_BV")
    s.add(*assume)
    s.add(z3.Not(claim))
    if refuted(s):
        raise Counterexample("differs for " + " ".join(str(s.model()).split())[:3000])


def _one(job):
    name, fn, args = job
    t = time.time()
    try:
        n = fn(*args)
        return name, "proved", "", n, time.time() - t
    except Counterexample as e:
        return name, "FAILED", str(e), 0, time.time() - t
    except Undecided as e:
        return name, "UNDECIDED", str(e), 0, time.time() - t


def run_jobs(jobs, workers=None, quiet=False):
    """jobs: [(name, function, args)]. Returns True when all are proved."""
    ok = True
    with mp.Pool(workers or mp.cpu_count(), maxtasksperchild=4) as pool:
        for name, word, err, n, dt in pool.imap_unordered(_one, jobs):
            ok &= word == "proved"
            if word != "proved" or not quiet:
                print(f"{word}  {name}" + (f"  ({n} paths, {dt:.1f} s)" if n else f"  ({dt:.1f} s)")
                      + (f"\n        {err}" if err else ""), flush=True)
    return ok
