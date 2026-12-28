"""Small wrong changes to Python, one at a time: the slips that whoever writes a model could make.

    for s in slips(text): s.apply()      the changed program
Another comparison, a number off by one, plus for minus, `and` for `or`, a condition that always or never holds, a
statement that is not there."""

import ast
import copy
from dataclasses import dataclass

COMPARE = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
           ast.In: ast.NotIn, ast.NotIn: ast.In}
ARITHMETIC = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.BitAnd: ast.BitOr, ast.BitOr: ast.BitAnd, ast.BitXor: ast.BitOr, ast.LShift: ast.RShift,
              ast.RShift: ast.LShift, ast.Mult: ast.Add, ast.Div: ast.Mult, ast.FloorDiv: ast.Mult, ast.Mod: ast.Mult}


@dataclass
class Slip:
    line: int
    kind: str
    was: str
    now: str
    text: str

    def apply(self):
        return self.text


def _changes(node):
    """[(kind, function that makes the change in a copy of the node, or None to leave a statement out)]"""
    out = []
    if isinstance(node, ast.Compare):
        for k, op in enumerate(node.ops):
            if type(op) in COMPARE:
                out.append(("comparison", lambda n, k=k: n.ops.__setitem__(k, COMPARE[type(n.ops[k])]())))
    elif isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in ARITHMETIC:
        text = isinstance(node, ast.BinOp) and any(isinstance(x, (ast.JoinedStr, ast.List)) or isinstance(x, ast.Constant) and isinstance(x.value, str)
                                                   for x in (node.left, node.right))
        if not text:
            out.append(("arithmetic", lambda n: setattr(n, "op", ARITHMETIC[type(n.op)]())))
    elif isinstance(node, ast.BoolOp):
        out.append(("and, or", lambda n: setattr(n, "op", ast.Or() if isinstance(n.op, ast.And) else ast.And())))
    elif isinstance(node, ast.Constant) and type(node.value) is bool:
        out.append(("yes, no", lambda n: setattr(n, "value", not n.value)))
    elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
        out.append(("number", lambda n: setattr(n, "value", n.value + 1)))
        out.append(("number", lambda n: setattr(n, "value", n.value - 1)))
    if isinstance(node, (ast.If, ast.IfExp)):
        for v in (True, False):
            out.append((f"condition always {'' if v else 'un'}true", lambda n, v=v: setattr(n, "test", ast.Constant(v))))
    if isinstance(node, (ast.Assign, ast.AugAssign, ast.Expr, ast.Continue, ast.Break)):
        doc = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        if not doc:
            out.append(("left out", None))
    return out


def slips(text):
    """Every change, in the order of the program; those inside messages and docstrings are left alone."""
    tree, lines, out = ast.parse(text), text.splitlines(), []
    skip = {id(x) for n in ast.walk(tree) if isinstance(n, (ast.JoinedStr, ast.arguments)) for x in ast.walk(n) if x is not n}
    order = list(ast.walk(tree))
    for index, node in enumerate(order):
        if id(node) in skip or not hasattr(node, "lineno"):
            continue
        for kind, change in _changes(node):
            new = copy.deepcopy(tree)
            twin = list(ast.walk(new))[index]
            if change:
                change(twin)
            else:
                twin_index = {id(x): x for x in ast.walk(new)}
                for parent in twin_index.values():
                    for field in ("body", "orelse", "finalbody"):
                        body = getattr(parent, field, None)
                        if isinstance(body, list):
                            for k, x in enumerate(body):
                                if x is twin:
                                    body[k] = ast.copy_location(ast.Pass(), twin)
            now = ast.unparse(new)
            if now != ast.unparse(tree):
                out.append(Slip(node.lineno, kind, lines[node.lineno - 1].strip(), _first(ast.unparse(tree), now), now))
    return sorted(out, key=lambda s: s.line)


def _first(a, b):
    a, b = a.splitlines(), b.splitlines()
    return next((y.strip() for x, y in zip(a, b) if x != y), "")
