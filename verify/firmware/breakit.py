"""python firmware/breakit.py [-nN] [protocol ...]: one small mistake at a time in the protocol programs. Which ones do the tests not notice?

First the tests in which the chip talks to other people's cores (cores/test_cores.py), then, for what those let through, the more demanding
ones in demand.py. Every program they load, for a bit engine or the byte-engine, is changed in one instruction at a time. A mistake that
no test notices is either harmless or a hole in the tests."""

import collections
import contextlib
import io
import multiprocessing
import os
import random
import signal
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../events"), os.path.join(HERE, "../cores"), os.path.join(HERE, "../fuzz"), os.path.join(HERE, "../sensor")]
sys.path[:0] = [os.path.join(HERE, "../../sw"), os.path.join(HERE, "../../test")]

import braavos.bitasm as bitasm  # noqa: E402
import braavos.byteasm as byteasm  # noqa: E402

loaded = []                             # (kind, text) of each program that the current test has assembled
wanted = [None]                         # (kind, text, place, new word)
plain_bits, plain_bytes = bitasm.assemble, byteasm.assemble


def bits(text, origin=0):
    p = plain_bits(text, origin)
    loaded.append(("bit", text, tuple(p.words)))
    if wanted[0] and wanted[0][:2] == ("bit", text):
        p.words[wanted[0][2]] = wanted[0][3]
    return p


def bytes_(text, origin=0, consts=None):
    code, labels = plain_bytes(text, origin, consts)
    loaded.append(("byte", text, tuple(code)))
    if wanted[0] and wanted[0][:2] == ("byte", text):
        code[wanted[0][2]] = wanted[0][3]
    return code, labels


bitasm.assemble, byteasm.assemble = bits, bytes_                                    # before the tests are imported

import test_cores as cores  # noqa: E402
import demand  # noqa: E402
import mistakes  # noqa: E402
import test_sensor  # noqa: E402

def sensor():
    assert test_sensor.traffic("a", 200, n=40) == test_sensor.traffic("b", 700, n=40) == 0


demand.TESTS["sensor"] = sensor
cores.I2C_CONTROLLER = demand.programs.I2C_CONTROLLER                                # the repaired one
TESTS = dict(uart=lambda: cores.test_uart(64), spi_controller=cores.test_spi_controller, spi_target=cores.test_spi_target,
             i2c_target=cores.test_i2c_target, i2c_controller=cores.test_i2c_controller, can=cores.test_can, usb=cores.test_usb,
             jtag=lambda: cores.test_jtag(3), swd=lambda: cores.test_swd(5000), ps2=cores.test_ps2_keyboard, sensor=test_sensor.test_adxl345)
LIMIT = 150                             # seconds; the slowest test (PS/2, a slow protocol) takes 60
NOP = plain_bytes("nop")[0][0]


def bit_changes(words):
    """Those of events/mistakes.py for jumps and counters; for what touches a line, each lane by itself."""
    for at, w in enumerate(words):
        op, lanes = w >> 13, [i for i in range(4) if w >> 4 + i & 1]
        if op in (0, 5):
            yield from ((at, what, v) for _, what, v in mistakes.changes([w]))
            continue
        out = [("left out", 0xE000)]
        if op == 1:
            out += [("other level", w ^ 0x80)]
            if w & 15 < 2:
                out += [("other lane", w ^ 0x10), ("level for edge" if w & 1 else "edge for level", w ^ 1)]
            if w & 0x40:
                out += [("no resync", w ^ 0x40)]
        elif op in (2, 3):
            out += [("other lane", w ^ 0x40)]
            if op == 2 and w >> 4 & 3 in (1, 2):
                out += [("other level", w ^ 0x30)]
        elif op == 4:
            out += [(f"other level on l{i}", w ^ 1 << i) for i in lanes] + [(f"without l{i}", w & ~(0x10 << i)) for i in lanes if len(lanes) > 1]
        for what, v in out:
            if v != w:
                yield at, what, v


def byte_changes(words):
    for at, w in enumerate(words):
        out = [("left out", NOP)]
        if w >> 12 in IMMEDIATE:
            out += [("number one more", w & 0xFF00 | w + 1 & 0xFF), ("number one less", w & 0xFF00 | w - 1 & 0xFF)]
        for what, v in out:
            if v != w:
                yield at, what, v


IMMEDIATE = {plain_bytes(t)[0][0] >> 12 for t in ("ldi r1, 1", "out r1, 1", "in r1, 1", "b 0", "cmpi r1, 1", "andi r1, 1", "waitev 1") if t != "b 0"}


def noticed(job):
    """0: nobody notices, 1: the test with the other core, 2: only the demanding one."""
    name, wanted[0] = job[0], job[1]
    for by, tests in ((1, TESTS), (2, demand.TESTS)):
        signal.alarm(LIMIT)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                tests.get(name, lambda: None)()
        except Exception:               # a failed assertion, or the test bench gives up
            return job, by
        finally:
            signal.alarm(0)
    return job, 0


def too_long(*_):
    raise TimeoutError


def show(kind, text, at, v):
    if kind == "bit":
        lines = [line.split(";")[0].strip() for line in text.splitlines()]
        lines = [x for x in lines if x and not x.startswith(".") and not x.endswith(":")]
        return lines[at] if at < len(lines) else "?"
    return f"word {at}"


def jobs(name, share=1.0):
    loaded.clear()
    wanted[0] = None
    with contextlib.redirect_stdout(io.StringIO()):
        TESTS[name]()
        demand.TESTS.get(name, lambda: None)()
    out = []
    for (kind, text), words in {x[:2]: x[2] for x in loaded}.items():
        for at, what, v in (bit_changes if kind == "bit" else byte_changes)(words):
            out.append((name, (kind, text, at, v), what))
    return out


if __name__ == "__main__":
    most = next((int(a[2:]) for a in sys.argv[1:] if a.startswith("-n")), 10 ** 9)      # -n60: at most 60 of each kind, drawn at random
    names = [a for a in sys.argv[1:] if a[0] != "-"] or list(TESTS)
    everything = []
    for n in names:
        for kind in ("bit", "byte"):
            some = [j for j in jobs(n) if j[1][0] == kind]
            random.Random(1).shuffle(some)
            everything += some[:most]
    signal.signal(signal.SIGALRM, too_long)
    count = collections.Counter()
    with multiprocessing.Pool(4) as pool:
        for (name, (kind, text, at, v), what), by in pool.imap_unordered(noticed, everything):
            count[name, kind, by] += 1
            if not by:
                print(name, kind, at, what, show(kind, text, at, v), text.strip().splitlines()[0][:50], sep=" | ", flush=True)
    for name in names:
        for kind in ("bit", "byte"):
            none, first, second = (count[name, kind, by] for by in range(3))
            if none + first + second:
                print(f"{name}, {kind} engine: {none + first + second} mistakes, {first} noticed at first, {first + second} now")
