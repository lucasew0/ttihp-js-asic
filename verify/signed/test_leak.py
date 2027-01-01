"""A property the signed lock has to keep: its power must not hand over the key.

The signature is a SPECK32/64 CBC-MAC. A model of the chip's switching (the Hamming weight of the state that
changes each clock) lets a correlation attack read the first round key out of a few hundred traces WHEN the
MAC starts from 0, 0 and the attacker knows the first words of the lesson. Starting it from a secret IV
(`signed.CHIP_IV`, loaded with the key and never put on the wire) takes that known input away.

The test measures, on the algorithm (the same round keys the chip uses), how strongly the first round output
correlates with the model for the CORRECT low byte of the first round key. Knowing the key, the defender asks
only "is the leak there?"; it searches for no key and peels off no round, so it is a property test, not an
extractor. With the secret IV the correlation sits at the noise floor (the key does not leak); two controls
that can fail show the leak it removes: the old 0, 0 start, and a secret start the attacker happens to know
(so it is the secrecy that protects, not merely a non-zero constant)."""

import numpy as np
import pytest
from signed import CHIP_IV, round_keys  # noqa: E402  (conftest sets the paths)

HW = np.bitwise_count(np.arange(65536, dtype=np.uint16)).astype(float)
FLOOR = 0.20     # a correlation this small is noise: the byte does not leak
STRONG = 0.50    # a correlation this large singles the byte out: it leaks


def _ror(x, n):
    return (x >> n | x << (16 - n)) & 0xFFFF


def _first_round_x(words, keys, iv):
    """The activity model: Hamming weight of the first round output over one block of each message."""
    a = np.asarray(words)
    x = (np.full(len(a), iv[0], dtype=np.int64) ^ a[:, 0]) & 0xFFFF
    y = (np.full(len(a), iv[1], dtype=np.int64) ^ a[:, 1]) & 0xFFFF
    x = ((x >> 7 | x << 9) + y & 0xFFFF) ^ keys[0]
    return HW[x]


def _corr(h, t):
    h = h - h.mean()
    t = t - t.mean()
    return abs((h @ t) / (np.sqrt((h ** 2).sum()) * np.sqrt((t ** 2).sum()) + 1e-9))


def _leak_signal(key, iv_real, attacker_knows_iv, n=2000, seed=0):
    """How strongly the trace correlates with the model for the correct low byte of the first round key."""
    rng = np.random.default_rng(seed)
    ks = round_keys(key)
    words = rng.integers(0, 65536, size=(n, 2))
    trace = _first_round_x(words, ks, iv_real)
    iv_seen = iv_real if attacker_knows_iv else (0, 0)             # secret start: the attacker has to guess 0
    s = (_ror((words[:, 0] ^ iv_seen[0]) & 0xFFFF, 7) + ((words[:, 1] ^ iv_seen[1]) & 0xFFFF)) & 0xFFFF
    model = HW[(s ^ ks[0]) & 0xFF]                                # the model at the known correct byte
    return _corr(model, trace)


KEYS = [[int(v) for v in np.random.default_rng(s).integers(0, 65536, 4)] for s in range(6)]


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_a_secret_start_hides_the_key(i, key):
    """With the secret IV the attacker can not know, the first round byte sits at the noise floor."""
    assert _leak_signal(key, CHIP_IV, False, seed=i) < FLOOR


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_control_the_old_zero_start_leaks_it(i, key):
    """Before the repair the MAC started from 0, 0: the byte leaks (so this test can fail)."""
    assert _leak_signal(key, [0, 0], False, seed=i) > STRONG


@pytest.mark.parametrize("i,key", list(enumerate(KEYS)))
def test_control_a_known_start_leaks_it(i, key):
    """A secret start only helps while it stays secret: known, the byte leaks again."""
    assert _leak_signal(key, CHIP_IV, True, seed=i) > STRONG
