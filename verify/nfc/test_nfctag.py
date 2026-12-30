"""The chip as an NFC tag that says what a device has said"""

import os
import random
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import nfctag  # noqa: E402
import phone  # noqa: E402
from reader import Reader, Wrong, crc, frame, pauses, url  # noqa: E402

UID = bytes(nfctag.UID)


def pair(seed=1, change=(), answer=nfctag.ANSWER, **k):
    t = nfctag.Tag(change=change, answer=answer)
    r = Reader(t, nfctag.FIELD, nfctag.LOAD, seed=seed, **k)
    r.rest(100)
    return t, r


def reads(r):
    return r.find() == UID and url(r.message()) == nfctag.SITE + "#0000"


@pytest.mark.parametrize("i", range(14))
def test_a_device_speaks_and_the_phone_shows_it(i):
    t, right, _ = phone.quiet("test", i)
    assert right and all(0 <= x <= 400 for x in t.phone.err) and set(t.phone.waits) == {9}


@pytest.mark.parametrize("i", [314, 447])
def test_two_fast_data_wires(i):
    """42 and 48 ns. Such devices were sometimes misheard, one bit on the second data wire, until the listener took both wires early"""
    t, right, _ = phone.quiet("two wires", i)
    assert right and t.p.family == "sync2" and phone.check(t.p, t.lesson).word == "proved"


@pytest.mark.parametrize("i", (0,))
def test_never_half_a_message(i):
    _, right, news = phone.busy("bz", i)
    assert right and news > 1


def test_and_without_the_guard_there_is():
    """the control: a message put into the tag at once, also between two questions of the phone"""
    _, right, _ = phone.busy("bz", 4, [("        shri r1, 9\n        beq  heard", "        cmpi r1, 0\n        beq  heard")])
    assert not right


def test_when_it_must_be_silent():
    t, r = pair()
    ask = lambda *d: r.ask(bytes(d) + crc(d), wait=None)
    assert r.find() == UID and len(r.pages(4)) == 16
    assert r.ask(bytes([0x30, 4, 0, 0]), wait=None) is None and ask(0x30, 4) is None         # wrong checksum, and then it is not chosen any more
    assert r.find() == UID
    bits = frame(bytes([0x30, 4]) + crc([0x30, 4]))
    bits[9] ^= 1                                                                            # wrong parity of the first byte
    assert r.run(r.send(bits) + 3e6) == []
    assert r.find() == UID and ask(0x60) is None and ask(0x30, 4) is None                   # a command it does not know
    assert r.find() == UID and ask(0x30, 200) is None                                       # a page it does not have
    assert r.find() == UID
    r.halt()
    assert r.find() is None and r.find(wake=True) == UID                                    # asleep
    r.halt()
    assert r.ask([0x52], short=True) and ask(0x93, 0x70, 1, 2, 3, 4, 4) is None and r.find() is None    # another card is chosen: asleep again
    r.off.append((t.ns, t.ns + 2e6))
    r.rest(3000)
    assert r.find() == UID                                                                  # the field was gone


@pytest.mark.parametrize("own", (0, 0.5, 1))
@pytest.mark.parametrize("width", (1400, 4600))
def test_edges_and_its_own_load(width, own):
    """how long the detector sees a pause (2060 to 2990 ns on the air), and whether the chip hears its own answer"""
    assert reads(pair(width=width, own=own)[1])


def test_noise_before_the_phone():
    for seed in range(4):
        t, r = pair(seed)
        rnd, at = random.Random(seed), t.ns
        for _ in range(400):
            at += rnd.choice((300, 3000, 9000, 12000, 30000)) * rnd.random()
            long = rnd.choice((100, 2500, 20000)) * rnd.random()
            r.off.append((at, at + long))
            at += long
        r.run(at + 100e3)
        assert reads(r)


@pytest.mark.parametrize("old, new", (("jmp  !doorbell send", "jmp  send"), ("x 143", "x 142"), ("x 143", "x 144")))
def test_the_reader_is_strict(old, new):
    """controls: an answer that does not look at the last bit, one that comes two ticks early, or late"""
    assert nfctag.ANSWER.count(old) == 1
    with pytest.raises(Wrong):
        pair(answer=nfctag.ANSWER.replace(old, new))[1].find()


def test_the_readers_signal_by_sigrok(tmp_path):
    """an outside judge of the reader's half: sigrok's Miller decoder"""
    rnd, wave, want = random.Random(5), bytearray(b"\1" * 1000), []
    for n in (1, 2, 4, 9):
        bits = frame(bytes(rnd.randrange(256) for _ in range(n)), short=n == 1)
        w = bytearray(b"\1" * round((len(bits) + 6) * 1e7 / 106000))
        for p in pauses(bits):
            a = round(p * 1e7 / 106000)
            w[a:a + 25] = bytes(25)
        wave += w
        want.append("".join(map(str, bits)))
    (tmp_path / "w").write_bytes(wave)
    got = subprocess.run(["sigrok-cli", "-I", "binary:numchannels=1:samplerate=10000000", "-i", str(tmp_path / "w"), "-P", "miller:data=0", "-A", "miller=bitstring"],
                         capture_output=True, text=True).stdout
    assert [re.sub(r"[^01]", "", x.split(":", 1)[1]) for x in got.splitlines()] == want




DEAF = [("        bne  put\naway:", "        b    put\naway:"), ("        in   r1, RX0\n        bne  gone\n", "        in   r1, RX0\n        b    gone\n")]


def test_a_phone_pulled_away():
    """Between a question and its answer. The control is the program as it was: it waited for the end of a pause that did not come, was deaf until
    the next phone, and told that one an old message"""
    from pulled import pulled
    for i in (0, 4, 9):
        assert pulled("pull", i, True)[0]
        right, got, said, _ = pulled("pull", i, True, change=DEAF)
        assert not right and got == said[0]


@pytest.mark.parametrize("i", (0, 7))
def test_rubbish_first(i):
    from rubbish import run
    assert run("rub", i)[0]
