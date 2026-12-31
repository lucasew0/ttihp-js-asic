"""Chips that load and heal each other"""

import random
from concurrent.futures import ThreadPoolExecutor

import copies
import heal
import kin
import mutant
import pytest
import walk
from row import Row, pair


def row(count, i, seed="test"):
    b = Row(count, pair(seed, i))
    b.load()
    return b


def well(b, r):
    return [v is None for v in b.talk(range(b.count), r).values()]


def test_every_part_has_its_sum():
    for i in range(20):
        hear, say, a, b, answers = pair("sums", i)
        code, names = kin.image(a, b, [b.send(x) for x in answers])
        for k in range(names["PARTS"]):
            spot = names["SUM0"] - k
            assert kin.weigh(code[32 * k:32 * k + 32]) == code[spot] and spot // 32 != k, k
        assert len(code) + kin.PART + len(kin.VARS) <= 512


def test_a_computer_loads_one_and_four_more_wake_up_one_after_the_other():
    b, r, seen = row(5, 0), random.Random(0), []
    for _ in range(12):
        b.clock(100000 * copies.SLOW)
        seen.append(sum(well(b, r)))
    assert seen[0] == 1 and seen[-1] == 5 and seen == sorted(seen), seen


def test_without_the_first_nobody_wakes_up():
    b = Row(3, pair("test", 1))
    b.clock(700000)
    assert not any(well(b, random.Random(1)))


@pytest.mark.parametrize("i", range(3))
def test_copies_of_copies_speak_as_well(i):
    _, out = copies.born("test", i)
    assert not any(any(x) for x in out), out


def test_two_of_three_swapped_for_blank_ones():
    when, others = copies.swap("test", 2)
    assert when and others == 0


def test_a_chip_with_other_words_in_it_becomes_like_the_rest():
    """Unplugged, loaded by hand with half of the program changed, plugged in again"""
    b, r = row(3, 3), random.Random(3)
    b.clock(600000)
    b.sim.closed = 1
    b.clock(200000)
    b.sim.closed = 0                    # the computer has the first chip for a moment
    b.write(0, [w ^ r.getrandbits(16) for w in b.code[:200]])
    b.sim.closed = 1
    b.clock(1000000)
    assert all(well(b, r))
    b.sim.closed = 0
    b.clock(50)                         # (the chip has to see that the ring's message is over)
    assert b.read(0, len(b.code)) == b.code


# Each of these did harm for ever at some time while the program was written
SPOTS = [("sram.mem[1]", 0), ("sram.mem[169]", 14), ("g_store[0].u_store.g_word[1].word", 1), ("g_eng[0].u_eng.u_txf.mem2", 6),
         ("g_eng[1].u_eng.rx_cnt", 1), ("g_eng[1].u_eng.cfg_div_int", 12), ("u_be.pc", 2)]


@pytest.fixture(scope="module")
def ring():
    return heal.Patient("test", 0)


@pytest.mark.parametrize("spot,bit", SPOTS)
def test_a_flipped_bit_heals(ring, spot, bit):
    r = random.Random(f"{spot} {bit}")
    assert ring.trial(spot, bit, r.randrange(150000), r)[0] in ("healed", "right")


def test_alone_it_does_not():
    p, r = heal.Patient("test", 0, "alone"), random.Random(5)
    assert p.trial("sram.mem[30]", 3, 100, r, most=5)[0] == "never"


def test_who_hands_on_unchecked_words_keeps_the_mistake(ring):
    """The same bit in a ring without the rule and in one with it. The quick model had said so"""
    r, p = random.Random(6), heal.Patient("test", 0, "trust")
    for late in (0, 50000):
        assert p.trial("sram.mem[30]", 4, late, r, most=6)[0] == "never"
        assert ring.trial("sram.mem[30]", 4, late, r)[0] in ("healed", "right")


def test_no_mistake_copies_itself():
    """Every bit of the words that check and copy. With one look instead of two, switching it off is a mutation that lives on"""
    def alive(what):
        code, names = mutant.an_image(**what)
        return mutant.survivors(code, names, 16 * names["part"], 16 * names["burst"], 3)

    with ThreadPoolExecutor(2) as pool:
        one, two = pool.map(alive, ({"once": True}, {}))
    assert len(one) > 12 and len(two) < 4, (one, two)


def test_every_order_of_events():
    for n in range(2, 7):
        assert not walk.forever(n, True) and not walk.lost(n, True)
        assert walk.lost(n, False) and bool(walk.forever(n, False)) == (n > 2)


def test_every_chip_has_its_own_clock():
    """0.2 and 0.4 % slower than the first: ten times as far apart as crystals are. With a third of the clocks missing the judge does complain"""
    assert not any(any(x) for x in copies.born("test", 0, skip=500)[1])
    first, second, _ = copies.born("test", 0, skip=48)[1]
    assert not any(first) and any(second)
