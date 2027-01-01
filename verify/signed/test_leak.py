"""A finding about the signed-driver lock: its power can give the key away. No chip change — a model, on the
same round keys the chip uses.

The signature is a SPECK32/64 chained checksum (CBC-MAC) that starts from 0, 0. A chip that computes one
draws a little more or less current as its state turns over, and a first-order model of that — the Hamming
weight of the state after each step — lets a correlation attack read the first round key, because the attacker
knows the first words of a lesson and so knows the cipher's input (Kocher and others 1999; Brier, Clavier and
Olivier 2004). No real chip was measured.

A secret start value (an IV) was considered as a repair and does NOT close the leak: the first thing that
happens to the start is an XOR with a word the attacker knows, exactly as AES whitens with its key in the first
step, so the start leaks in the same way and can be learned first — after which it is the known start again.
The secret start only makes the attack one step longer. The practical defence is to bound how many traces an
attacker can take (the lock already pauses ~0.1 s after a wrong signature; going deaf after a handful of tries
until the host reloads the chip would bound it), and the full fix is masking. This test states the finding and
its limit; it searches for no key (it works with the known correct byte) and recovers nothing."""

import numpy as np
import pytest
from signed import round_keys  # noqa: E402  (conftest sets the paths)

HW = np.bitwise_count(np.arange(65536, dtype=np.uint16)).astype(float)
FLOOR = 0.20     # a correlation this small is noise
STRONG = 0.50    # a correlation this large singles a value out


def _ror(x, n):
    return (x >> n | x << (16 - n)) & 0xFFFF


def _corr(h, t):
    h = h - h.mean()
    t = t - t.mean()
    return abs((h @ t) / (np.sqrt((h ** 2).sum()) * np.sqrt((t ** 2).sum()) + 1e-9))


def _first_round_x(words, keys, iv=(0, 0)):
    """The activity model: Hamming weight of the first round output over one block of each message."""
    a = np.asarray(words)
    x = (np.full(len(a), iv[0], dtype=np.int64) ^ a[:, 0]) & 0xFFFF
    y = (np.full(len(a), iv[1], dtype=np.int64) ^ a[:, 1]) & 0xFFFF
    x = ((x >> 7 | x << 9) + y & 0xFFFF) ^ keys[0]
    return HW[x]


def _leak_signal(key, n=2000, seed=0):
    """How strongly the trace correlates with the model for the correct low byte of the first round key,
    on the chip's 0, 0 start (what the attacker, who knows the first word, can build)."""
    rng = np.random.default_rng(seed)
    ks = round_keys(key)
    words = rng.integers(0, 65536, size=(n, 2))
    trace = _first_round_x(words, ks)
    s = (_ror(words[:, 0], 7) + words[:, 1]) & 0xFFFF
    model = HW[(s ^ ks[0]) & 0xFF]
    return _corr(model, trace)


KEYS = [[int(v) for v in np.random.default_rng(s).integers(0, 65536, 4)] for s in range(6)]


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_the_key_leaks_from_the_zero_start(i, key):
    """The finding: with the lock's 0, 0 start the first round key stands out of the modelled power."""
    assert _leak_signal(key, seed=i) > STRONG


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_control_an_unrelated_model_is_at_the_noise_floor(i, key):
    """Control that can fail: a model built from numbers unrelated to the trace correlates at the noise
    floor, so the detector is not simply always firing."""
    rng = np.random.default_rng(500 + i)
    ks = round_keys(key)
    words = rng.integers(0, 65536, size=(2000, 2))
    trace = _first_round_x(words, ks)
    junk = HW[rng.integers(0, 256, 2000)]
    assert _corr(junk, trace) < FLOOR


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_a_secret_start_does_not_close_it(i, key):
    """The limit of the secret-start idea: the start is XORed with a word the attacker knows, so it leaks in
    the same way and can be learned first. Asked with the known correct start, not by searching for it."""
    rng = np.random.default_rng(100 + i)
    words, start = rng.integers(0, 65536, size=(2000, 2)), rng.integers(0, 65536, 2)
    for k in (0, 1):
        assert _corr(HW[(words[:, k] ^ start[k]) & 0xFF], HW[words[:, k] ^ start[k]]) > STRONG
