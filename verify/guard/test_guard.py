"""A fence around the program and a watchdog for the byte-engine (guard.patch)"""

import os
import random
import subprocess
import sys

import accidents
import fence_bits
import proofs
import pytest
import spiked
import tumble
from braavos.byteasm import assemble
from design import CHIP, TOP
from guard import BANK, BARKED, DOG, DOG_SLEEP, FENCE, HIGH, REFUSED, UNSOUND, Guard, GuardChip
from lib.board import Board, R
from lib.prove import run_jobs
from prove import top

GUARD, UPPER = R.glob(FENCE), R.glob(HIGH)


def test_proofs():
    top.load(proofs.OLD, top.MEMORIES), top.load(proofs.SRC, top.MEMORIES), top.load(proofs.SRC, top.BLOCKS + top.MEMORIES)
    assert run_jobs(proofs.jobs())


@pytest.mark.parametrize("i", (2, 7, 10, 18))
def test_random_programs(i):
    wrong, barks, refused = tumble.trial(f"t105/{i}")
    assert wrong is None and barks and refused


class Wide(Guard):                                                  # planted mistakes: the upper end isn't shut; nobody notes that it was started again
    def bus(self, host, byte):
        self.high, keep = 0, self.high
        b = super().bus(host, byte)
        self.high = keep
        return b


class Never(Guard):
    def clock(self, *a):
        self.barked, keep = 0, self.barked
        super().clock(*a)
        self.barked = keep


@pytest.mark.parametrize("wrong", [Wide, Never, None])
def test_control_random_programs(wrong):
    class Bad(GuardChip):
        def reset(self):
            super().reset()
            self.glue = wrong(**vars(self.glue))
    from model.chip import Chip
    assert any(tumble.trial(f"t105/{i}", model=Bad if wrong else Chip)[0] for i in (8, 0, 1, 2, 7, 10, 18))


def board(text, guard=0, high=0):
    b = Board(CHIP, TOP, uio_in=0xFF, ena=1)
    b.write(0, assemble(text)[0])
    b.write(UPPER, high)
    b.write(GUARD, guard)
    b.write(R.glob(R.G_CTRL), 0x500)
    return b


def test_the_fence_by_hand():
    """A program that writes 0xAAAA everywhere: to the whole memory from the top down, to the bit-engines' programs, and to the fence itself"""
    text = """        li   r1, 0xAAAA
        ldi  r0, 0
        out  r0, 0xB6
        out  r0, 0xB7
        li   r2, 0x4000
        ldi  r4, 128
bank:   st   r1, [r2+0]
        addi r2, r2, 1
        addi r4, r4, -1
        bne  bank
        li   r2, 511
        li   r4, 480
all:    st   r1, [r2+0]
        addi r2, r2, -1
        addi r4, r4, -1
        bne  all
        halt"""
    for low, high, bank in ((0, 0, 0), (40, 0, BANK), (100, 57, 0), (511, 0, BANK), (32, 480, BANK), (0, 511, 0)):
        b = board(text, low | bank, high)
        b.clock(30_000)
        got = b.read(0, 512)
        assert [i for i, w in enumerate(got) if w == 0xAAAA] == list(range(max(low, 32), 512 - high)), (low, high)
        assert all((w == 0xAAAA) == (not bank) for w in b.read(R.BANK_BASE, 128))
        assert b.read(GUARD) == low | bank | (REFUSED if low > 32 or high or bank else 0) and b.read(UPPER) == high
        b.write(GUARD, 0)                                               # the host opens it, and clears what was noted
        b.write(5, 0xBEEF)
        assert (b.read(GUARD), b.read(5)) == (0, 0xBEEF)


COUNT = "        ld   r1, [r0+30]\n        addi r1, r1, 1\n        st   r1, [r0+30]\n"


@pytest.mark.parametrize("name, body, guard, again", [
    ("goes in circles", "l: b l", DOG, True), ("halts", "halt", DOG, True), ("sets the timer for ever", "l: out r0, 0xB8\n b l", DOG, True),
    ("switches itself off", "li r1, 0x200\n out r1, 0x80\n l: b l", DOG, True), ("sleeps for ever", "waitev 0", DOG | DOG_SLEEP, True),
    ("sleeps, and that is fine", "waitev 0", DOG, False), ("gives signs of life", "l: out r0, 0xB6\n b l", DOG, False), ("is woken by the timer", "l: waitev 0x80\n b l", DOG | DOG_SLEEP, False),
    ("goes in circles, no watchdog", "l: b l", 0, False), ("halts, no watchdog", "halt", 0, False)])
def test_the_watchdog_by_hand(name, body, guard, again):
    b = board(COUNT + body, guard)
    b.write(30, 0)
    b.write(R.glob(R.G_CTRL), 0x500)
    b.clock(131_072 + 500)
    assert (b.read(30) > 1 if again else b.read(30) == 1) and bool(b.read(GUARD) & BARKED) == again
    b.write(R.glob(R.G_CTRL), 0x200)                                    # the host can always stop it
    b.clock(100)
    n = b.read(30)
    b.clock(140_000)
    assert b.read(30) == n and not b.read(R.glob(R.BE_STAT)) & 0x200


def test_messages_that_overwrote_a_program():
    addresses = random.Random(105).sample([a for a in range(128) if a not in spiked.spike.DEVICES], 24)
    without, fenced = spiked.attacks(0, addresses), spiked.attacks(spiked.C.DEVICES | BANK, addresses)
    assert sum(c > 0 for c, _, _ in without) >= 5 and any(not w for _, w, _ in without)
    assert all(c == 0 and w for c, w, _ in fenced) and sum(r for *_, r in fenced) >= 5


KILLS = [("u_be.pc", 6, 9301), ("u_be.pc", 7, 6680), ("u_be.hlt", 0, 3781), ("u_be.pc", 8, 2328)]


def test_accidents_that_killed_it():
    without, guarded = (accidents.bench("crowd", on) for on in (False, True))
    assert [without.trial(*k)[0] for k in KILLS] == ["dead"] * len(KILLS)
    assert [guarded.trial(*k)[0] for k in KILLS] == ["healed"] * len(KILLS)


def test_a_bit_of_the_fence_itself():
    """Found by another thread of ours: without the parity bits these three locked the program out of its own variables"""
    b = accidents.bench("crowd", True)
    accidents.here = b
    for job in (("low", 8, 6178), ("low", 6, 2559), ("high", 8, 12232)):
        _, result, guard = fence_bits.one(job)
        assert result[0] == "right" and int(guard, 16) & UNSOUND, (job, result, guard)


def test_specification():
    r = subprocess.run([sys.executable, "-m", "braavos.spec", "--check"], cwd=os.path.join(os.environ["VERIFY_SRC"], "../sw"), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([sys.executable, "-c", "from braavos import regs as R; print(R.GUARD, R.GUARD_HIGH, R.GUARD_BANK | R.GUARD_DOG | R.GUARD_WAKE, R.GUARD_UNSOUND | R.GUARD_BARKED | R.GUARD_REFUSED)"],
                       cwd=os.path.join(os.environ["VERIFY_SRC"], "../sw"), capture_output=True, text=True)
    assert r.stdout.split() == [str(x) for x in (FENCE, HIGH, BANK | DOG | DOG_SLEEP, UNSOUND | BARKED | REFUSED)], r.stdout + r.stderr
