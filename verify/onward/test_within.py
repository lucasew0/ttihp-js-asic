"""The bounded proof, and six ways to stop an engine for good. The first three pass every lemma of onward.py, which is handed a
grant and an answer on every clock."""

import os
import shutil
import subprocess

import pytest

import onward
import within
from lib.rtl import Rtl

HERE = os.path.dirname(os.path.abspath(__file__))
ORIG = open(os.path.join(within.SRC, onward.FILE)).read()
STOPS = {
    "an addition waits for a word nobody asked for": ("          state <= S_FETCH;\n          if (wr_en", "          state <= op == 4'd0 ? S_FWAIT : S_FETCH;\n          if (wr_en"),
    "a store waits for an answer, and a store gets none": ("bus_we ? S_FETCH : S_MWAIT", "S_MWAIT"),
    "a load forgets to ask for the bus": ("4'd4: begin bus_req <= 1'b1;", "4'd4: begin bus_req <= 1'b0;"),
    "a fetched word is thrown away and asked for again": ("            state <= S_EXEC;", "            state <= bus_rdata[15:12] == 4'd15 ? S_FETCH : S_EXEC;"),
    "an addition runs for ever": ("          state <= S_FETCH;\n          if (wr_en", "          state <= op == 4'd0 ? S_EXEC : S_FETCH;\n          if (wr_en"),
    "a WAITEV does not see event 0": ("(events & i8) != 8'd0", "(events & i8 & 8'hFE) != 8'd0"),
}


def planted(tmp_path, what):
    old, new = STOPS[what]
    assert ORIG.count(old) == 1, what
    return read(tmp_path, ORIG.replace(old, new))


def test_the_arbiter_is_as_assumed():
    within.arbiter()


@pytest.mark.parametrize("old, new", [
    ("be_gnt = be_req & ~h_req;", "be_gnt = be_req;"),                              # the engine doesn't wait for the host
    ("rd1 <= b_req & ~b_we; rd2 <= rd1;", "rd1 <= b_req; rd2 <= rd1;"),             # a store is answered too
    ("rd_by_be1 <= b_by_be;", "rd_by_be1 <= h_req;"),                               # the host's answers go to the engine and its own to the host
])
def test_another_arbiter_is_noticed(tmp_path, old, new):
    shutil.copytree(within.SRC, tmp_path / "src")
    text = (tmp_path / "src" / "project.v").read_text()
    assert text.count(old) == 1
    (tmp_path / "src" / "project.v").write_text(text.replace(old, new))
    assert not within.holds(within.arbiter, str(tmp_path / "src"))


def test_the_host_leaves_time_between_two_requests():
    within.host()


def test_the_usual_states_stay_usual():
    within.kept(within.load())


def test_an_instruction_within_the_bound():
    within.within(within.load())


def test_the_bound_is_the_smallest_and_needs_the_host_to_pause():
    assert not within.holds(within.within, within.load(), within.BOUND - 1)
    assert not within.holds(within.within, within.load(), apart=1)


# The same on the engine of `asleep`, where a clock that is held back at the wrong moment stops it: each line of `live` once left out.
GATES = ("(state == S_FETCH  && (bus_req || (run && !hlt)))", "(state == S_FWAIT  && bus_rvalid)", "state == S_EXEC\n", "(state == S_MEM    && bus_gnt)",
         "(state == S_MWAIT  && bus_rvalid)", "(state != S_FETCH && state != S_FWAIT && state != S_MEM && state != S_MWAIT && (events & i8) != 8'd0)")


@pytest.fixture(scope="module")
def asleep(tmp_path_factory):
    tree = tmp_path_factory.mktemp("asleep")
    shutil.copytree(os.path.join(HERE, "../../src"), tree / "src")
    subprocess.run(["patch", "-p1", "-s", "-i", os.path.join(HERE, "../asleep/asleep.patch")], cwd=tree, check=True)
    return (tree / "src" / onward.FILE).read_text()


def read(tmp_path, text):
    (tmp_path / onward.FILE).write_text(text)
    return Rtl([str(tmp_path / onward.FILE)], onward.TOP)


def test_with_the_clocks_held_back_it_goes_on_as_well(tmp_path, asleep):
    r = read(tmp_path, asleep)
    onward.prove_all(r)
    within.kept(r)
    within.within(r)


@pytest.mark.parametrize("gate", range(len(GATES)))
def test_a_clock_held_back_at_the_wrong_moment_is_noticed(tmp_path, asleep, gate):
    assert asleep.count(GATES[gate]) == 1
    r = read(tmp_path, asleep.replace(GATES[gate], "1'b0" + "\n" * GATES[gate].endswith("\n")))
    assert not (within.holds(within.kept, r) and within.holds(within.within, r))


@pytest.mark.parametrize("what", STOPS)
def test_a_stopped_engine_is_noticed(tmp_path, what):
    r = planted(tmp_path, what)
    assert not (within.holds(within.kept, r) and within.holds(within.within, r))
