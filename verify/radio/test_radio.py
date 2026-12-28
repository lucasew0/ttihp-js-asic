"""LoRa from a pin: the signal measured, and read by an independent receiver if LORA_PYTHON names one (judge.py)"""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import study  # noqa: E402  (first: it sets the paths)
import air  # noqa: E402
import radio  # noqa: E402
from air import Sender, coded, heard, noisy, perfect, receive, receive_far  # noqa: E402
from radio import LONGEST, R, slope  # noqa: E402


@pytest.fixture(scope="module")
def sent():
    r = random.Random(1)
    out = []
    for f0, sf in ((3.9e6, 7), (8.1e6, 7), (7.9e6, 8)):
        data = bytes(r.randrange(256) for _ in range(11))
        chip = Sender(f0, sf=sf)
        edges = chip.send(data)
        n = len(coded(data, sf))
        out.append((f0, sf, data, edges, chip.read(R.SRAM_BASE + chip.labels["SYM"], n)))
    return out


def test_coding(sent):
    """Whitening, checksum, header, Hamming code, interleaving, Gray code: as a second version in Python has it"""
    for _, sf, data, _, places in sent:
        assert places == [v * 61440 >> sf for v in coded(data, sf)]


def test_every_symbol_is_where_it_should_be(sent):
    """In place to an eighth of a step, all by the same shift, and as strong as from a perfect sender"""
    for f0, sf, data, edges, _ in sent:
        want, n = coded(data, sf), 1 << sf
        got, best = heard(receive(edges, f0), sf), heard(perfect(data, sf), sf)
        off = [(g - w + n / 2) % n - n / 2 for (g, _), w in zip(got, want)]
        middle = sorted(off)[len(off) // 2]
        assert abs(middle) < 1 and max(abs(x - middle) for x in off) <= 0.125
        assert all(g[1] > 0.95 * b[1] for g, b in zip(got, best[:len(want)]))


def test_longest_message():
    data = bytes(range(LONGEST))
    chip = Sender(3.9e6)
    edges = chip.send(data)
    assert all(abs((g - w + 64) % 128 - 64) < 1 for (g, _), w in zip(heard(receive(edges, 3.9e6)), coded(data)))
    assert chip.read(R.SRAM_BASE + chip.labels["SYM"], len(coded(data))) == [v * 480 for v in coded(data)]


def test_a_whole_clock_within_the_sweep():
    with pytest.raises(AssertionError):
        slope(6e6)


@pytest.mark.skipif(not study.PYTHON, reason="LORA_PYTHON is not set")
def test_independent_receiver(sent):
    for f0, sf, data, edges, _ in sent:
        near, (far, strong) = receive(edges, f0, 5000), receive_far(edges, 900e6 + f0, 0.3e-9, 50e-12)
        assert study.judge(sf, [noisy(near, 0), noisy(far, 0)]) == [data] * 2 and 0.001 < strong < 0.01


@pytest.mark.skipif(not study.PYTHON, reason="LORA_PYTHON is not set")
def test_control(monkeypatch):
    """Without a moment of its own for each jump in the chirp some messages are lost, even without noise. Shown without fetch
    ahead: with it a jump comes about a third as late, and none is lost"""
    monkeypatch.setattr(air, "FAST", False)
    monkeypatch.setattr(radio, "STEP", 200)
    monkeypatch.setattr(radio, "NEAR", 520)
    runs = [study.one((7, 1000 + i, "moment")) for i in range(12)]
    got = study.judge(7, [noisy(x, 20) for _, x, _ in runs])
    assert 0 < sum(g != run[0] for g, run in zip(got, runs))
