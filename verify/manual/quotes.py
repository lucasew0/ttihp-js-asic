"""Every statement of a document belongs to a test that quotes it. The numbers of a statement stand in braces: the test gets them as they are in the document now and works with
them, so a number that is changed there, or was wrong from the beginning, makes its test fail.

    @says("architecture", "[{15}:{13}] op")        a test for this statement
    leave("architecture", "Status: draft", why)     nothing to test here, and why

What nobody quotes is found by `left_over`."""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.environ.get("MANUAL") or os.path.join(HERE, "../../docs")     # MANUAL: the docs directory of another version of the chip
NUMBER = re.compile(r"0x[0-9A-Fa-f]+|(?:(?<=\dx)|(?<!\w)(?<!\d\.))\d+(?:\.\d+)?")
CLAIMS, LEFT = [], []                                               # (document, quote, test) and (document, quote, why)


def plain(text):
    return " ".join(text.split())


def read(name):
    return plain(open(os.path.join(DOCS, name + ".md")).read())


def value(s):
    return int(s, 16) if s.startswith("0x") else float(s) if "." in s else int(s)


def _pattern(quote):
    quote = plain(quote)
    out, at, bare = "", 0, re.sub(r"\{[^{}]*\}", lambda m: "~" * len(m[0]), quote)
    for m in NUMBER.finditer(quote):
        assert bare[m.start()] == "~", f"put the number {m[0]} in braces: ...{quote[max(0, m.start() - 30):m.end() + 10]}..."
    for m in re.finditer(r"\{([^{}]*)\}", quote):
        assert NUMBER.fullmatch(m[1]), f"not a number: {m[0]}"
        out += re.escape(quote[at:m.start()]) + r"(0x[0-9A-Fa-f]+|\d+(?:\.\d+)?)"
        at = m.end()
    return re.compile(out + re.escape(quote[at:]))


def says(doc, *quotes):
    def keep(f):
        at = next((i for i, c in enumerate(CLAIMS) if c[2] is f), len(CLAIMS))      # of two decorators the upper one comes first
        CLAIMS[at:at] = [(doc, q, f) for q in quotes]
        return f
    return keep


def leave(doc, quote, why):
    LEFT.append((doc, quote, why))


def find(text, quote, strict=True):
    found = list((_pattern(quote) if strict else re.compile(re.escape(plain(quote)))).finditer(text))
    assert len(found) == 1, f"{len(found)} times in the document: {quote}"
    return found[0]


def tests(doc=None):
    """[(test, its quotes)], in the order of the file"""
    out = {}
    for d, q, f in CLAIMS:
        if doc in (None, d):
            out.setdefault(f, []).append((d, q))
    return list(out.items())


def run(f, quotes, texts=None):
    """One test with the numbers that its statements have in the documents"""
    texts = texts or {}
    numbers = [value(g) for d, q in quotes for g in find(texts.get(d) or read(d), q).groups()]
    return f(*numbers)


def left_over(doc):
    """What no quote covers: [text]"""
    text = read(doc)
    seen = bytearray(len(text))
    for d, q, f in CLAIMS + LEFT:
        if d == doc:
            m = find(text, q, callable(f))
            seen[m.start():m.end()] = b"\1" * (m.end() - m.start())
    out = []
    for m in re.finditer(b"\0+", bytes(seen)):
        piece = text[m.start():m.end()]
        if re.search(r"\w", piece):
            out.append(piece.strip())
    return out
