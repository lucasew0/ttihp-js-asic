import glob
import random
import shutil

import adapter
import browser
import desk
import kernel
import plug
import pytest
import trials
from desk import Desk, partner, usb
from made_up import Protocol
from typist import unfinished


def test_fixed_packets_need_no_stuffed_bit_at_their_end():
    assert not any(map(unfinished, adapter.every_packet()))
    words, _, slots = adapter.image()
    assert len(words) == 511 and slots == 6


@pytest.mark.parametrize("part", range(4))
def test_devices(part):
    """All eight kinds, one adapter that is plugged in once. Every tenth acknowledgement gets lost"""
    d = Desk(seed=f"test/{part}")
    d.lose = 0.1
    d.plug_in()
    slow = []
    for i in range(part, 32, 4):
        p = Protocol("adapter", i)
        out = desk.visit(d, p, random.Random(i))
        if out != [None] * 3:                                   # too fast for its driver, also when a host has loaded it and no USB is there?
            loaded = plug.visit(plug.Loaded(), p, random.Random(i), 20)
            assert p.pulse < 50 and loaded.count(None) < 15, (p.name, out)
            slow.append(p.name)
    assert len(slow) <= 1, slow


@pytest.mark.parametrize("kind,i", [(k, i) for k in ("rush", "torrent", "rubbish") for i in range(4)])
def test_hard(kind, i):
    p, wrong, n, _ = trials.trial(kind, "adapter", 2 * i + 1)
    assert not wrong and n, p.name


@pytest.mark.parametrize("i,job", [(0, "words"), (1, "words"), (3, "words"), (5, "frame"), (6, "read")])
def test_every_moment(i, job):
    p, wrong, n, _ = trials.trial("moment", "adapter", i, more=dict(only=(job,), step=2500))
    assert not wrong and n > 50, p.name


@pytest.mark.parametrize("i", range(3))
def test_the_next_device_comes_in_the_middle_of_a_message(i):
    p, wrong, n, _ = trials.trial("swap", "adapter", i)
    assert not wrong and n, p.name


@pytest.mark.parametrize("split", (False, True))
def test_a_slow_computer_sends_the_driver(split, monkeypatch):
    """Three milliseconds between two reports. Control: WRITE and LIMIT in two reports, and in between the chip repairs one of them by itself. (Linux found that)"""
    load, names = adapter.Talk.load, adapter.image()[1]

    def apart(self, count, first=0):
        w = load(self, count, first)
        i = w.index((names["WRITE"], 0))
        assert w[i + 1] == (names["LIMIT"], 0) and i % 2 == 0
        return w[:i] + [adapter.NOTHING, w[i], w[i + 1], adapter.NOTHING] + w[i + 2:]
    if split:
        monkeypatch.setattr(adapter.Talk, "load", apart)
    d = Desk(seed="slow")
    d.lag = 3 * desk.MS
    d.plug_in()
    out = [desk.visit(d, Protocol("adapter", i), random.Random(i)) for i in range(0, 8)]
    assert sum("nobody has said" in str(x) for x in out) > 3 if split else out == [[None] * 3] * 8, out


def test_a_driver_that_hangs_can_be_replaced(monkeypatch):
    """Nobody asks, so the answer waits for ever. Control: a driver as ordinary reports, for which the chip says "not yet" for ever too"""
    r, d = random.Random(1), Desk(seed="hangs")
    d.plug_in()
    for _ in range(2):
        s = desk.Session(d, Protocol("adapter", 7))
        s.say(s.lesson.send(s.p.message(r)))
        assert desk.visit(d, Protocol("adapter", 0), r) == [None] * 3
    s = desk.Session(d, Protocol("adapter", 7))
    s.say(s.lesson.send(s.p.message(r)))
    write = Desk.write_report
    monkeypatch.setattr(Desk, "write_report", lambda d, data, now=False: write(d, data))
    with pytest.raises(desk.Trouble, match="never ready"):
        desk.Session(d, Protocol("adapter", 7))


def test_the_computer_has_a_bad_clock():
    for wave in (dict(ppm=15000, jitter_ns=20), dict(ppm=-15000, jitter_ns=20)):
        p, wrong, n, _ = trials.trial("rubbish", "adapter", 2, **wave)
        assert not wrong and n, wave


def stubborn(n):
    """Reports whose packet would have to end with a stuffed bit"""
    r, out = random.Random("stubborn"), []
    while len(out) < n:
        x = bytes(r.getrandbits(8) for _ in range(7)) + bytes([r.getrandbits(7)])
        if unfinished(usb.data("DATA1", x)):
            out.append(x)
    return out


def ask_for(reports, program=adapter.PROGRAM):
    """Put these into the chip's memory and ask for them. -> what came"""
    d = Desk(program, seed="ask")
    d.plug_in()
    names, out = adapter.image()[1], []
    d.names = names
    for x in reports:
        v = [int.from_bytes(x[i:i + 2], "little") for i in range(0, 8, 2)]
        for w in adapter.reports([(names["RING"] + i, a) for i, a in enumerate(v)] + [(names["PEEK"], 2 * names["RING"])]):
            d.write_report(w, now=True)
        out.append(d.read(partner.request(0xA1, 1, 0x0300, 0, 8)))
    return out


def test_no_packet_ends_with_a_stuffed_bit():
    xs = stubborn(12)
    assert ask_for(xs) == [x[:7] + bytes([x[7] | 0x80]) for x in xs]
    quiet = [bytes(range(k, k + 8)) for k in range(12)]
    assert not any(unfinished(usb.data("DATA1", x)) for x in quiet) and ask_for(quiet) == quiet


def test_without_salt_the_computer_sees_a_damaged_packet():
    with pytest.raises(AssertionError):
        ask_for(stubborn(1), adapter.program_without("salt"))


@pytest.mark.parametrize("idea", ["once", "busy"])
def test_an_idea_is_missing(idea):
    bad = 0
    for i in (1, 3, 5, 7, 9, 11):
        bad += bool(trials.trial("rush", "adapter", i, without=idea, lose=0.3)[1])
        assert not trials.trial("rush", "adapter", i, lose=0.3)[1]
    assert bad >= (4 if idea == "once" else 1)


@pytest.mark.skipif(not glob.glob(f"{kernel.bench.KERNEL}/boot/vmlinuz-*"), reason="get the kernel first: linux/fetch.sh")
@pytest.mark.parametrize("i", [2, 11, 15])
def test_a_real_linux(i):
    p, wrong, _ = kernel.trial("adapter", i)
    assert not wrong, p.name


@pytest.mark.skipif(not shutil.which("node"), reason="needs node with Playwright")
@pytest.mark.parametrize("i", [3, 9])
def test_the_web_page(i):
    p, wrong = browser.trial("adapter", i)
    assert not wrong, p.name
