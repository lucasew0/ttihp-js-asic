"""Every instruction of a bit-engine is finished after a bounded number of ticks, unless it rests where it may; and the
proof notices a chip that stops for another reason."""

import os

import pytest
import z3

from finishes import FILE, SRC, claims, load, noticed_by
from lib.prove import Counterexample, valid

ORIG = open(os.path.join(SRC, FILE)).read()

# name -> (old, new): stops that nobody asked for
STOPS = {
    "a WAIT whose condition holds stays": ("            dly_n = {2'd0, dly};\n            pc_n  = next_pc_seq;", "            dly_n = {2'd0, dly};\n            pc_n  = pc;"),
    "OUT never goes on": ("                    pc_n     = next_pc_seq;\n                  end\n                end\n                if (cfg_ss[2])",
                          "                    pc_n     = pc;\n                  end\n                end\n                if (cfg_ss[2])"),
    "OUT of a level never goes on": ("2'd2: begin lane_n[a_lane] = 1'b1; dly_n = {2'd0, dly}; pc_n = next_pc_seq; end",
                                     "2'd2: begin lane_n[a_lane] = 1'b1; dly_n = {2'd0, dly}; pc_n = pc; end"),
    "the first half of a Manchester bit for ever": ("phase_n = 1'b1;\n                  dly_n", "phase_n = 1'b0;\n                  dly_n"),
    "IN never leaves the second half": ("err_n = 1'b1;\n              phase_n = 1'b0;", "err_n = 1'b1;\n              phase_n = 1'b1;"),
    "a stuffed bit for ever, either level": ("else           tx_run_n = (line_bit == tx_last) ? tx_run + 4'd1 : 4'd1;",
                                             "else           tx_run_n = (line_bit == tx_last) ? tx_run + 4'd1 : tx_run;"),
    "a stuffed bit that is a 1 is thrown away for ever": ("if (ones_only) rx_run_n = b ? rx_run + 4'd1 : 4'd0;",
                                                          "if (ones_only) rx_run_n = b ? (is_stuff ? rx_run : rx_run + 4'd1) : 4'd0;"),
    "OUT doesn't see that the queue has data": ("if (need_load && txf_empty) begin", "if (need_load) begin"),
    "IN waits when the queue is full": ("            pc_n = next_pc_seq;\n          end else if (is_stuff && rx_timed_n) begin",
                                        "            pc_n = (autopush && new_cnt == rx_thr && rxf_full) ? pc : next_pc_seq;\n"
                                        "          end else if (is_stuff && rx_timed_n) begin"),
    "WAIT for a low level": ("4'd0:    wait_true = (lin[w_lane] == w_pol);", "4'd0:    wait_true = (lin[w_lane] & w_pol);"),
    "WAIT for a reflex": ("4'd4:    wait_true = (rflx_hit == w_pol);", "4'd4:    wait_true = (rflx_hit & w_pol & ~err);"),
    "JMP that isn't taken": ("pc_n = jmp_taken ? instr[5:0] : next_pc_seq;", "pc_n = jmp_taken ? instr[5:0] : pc;"),
    "a bad Manchester bit switches the engine off": ("if (man_s0 == lin[a_lane]) err_n = 1'b1;",
                                                     "if (man_s0 == lin[a_lane]) begin err_n = 1'b1; run_n = 1'b0; end"),
    "IRQ switches the engine off": ("4'd2: irq_n = 1'b1;", "4'd2: begin irq_n = 1'b1; run_n = 1'b0; end"),
    "edges count without clock recovery": ("wire        dpll_edge = dpll_en && ", "wire        dpll_edge = "),
    "the delay starts again at every edge": ("      if (dly_cnt != 5'd0) dly_n = dly_cnt - 5'd1;",
                                             "      if (dly_cnt != 5'd0 && !dpll_edge) dly_n = dly_cnt - 5'd1;"),
}


def chip_with(stop, where):
    old, new = STOPS[stop]
    if ORIG.count(old) != 1:
        pytest.skip("this chip has other words there")
    (where / FILE).write_text(ORIG.replace(old, new))
    return load(str(where))


@pytest.fixture(scope="module")
def chip():
    return load()


@pytest.mark.parametrize("name", list(claims(load())))
def test_every_instruction_is_finished(name, chip):
    valid(*claims(chip)[name])


@pytest.mark.parametrize("stop", list(STOPS))
def test_a_stop_that_nobody_asked_for_is_noticed(stop, tmp_path):
    assert noticed_by(chip_with(stop, tmp_path))


def without(chip, name, cut):
    """The claim `name` without its assumption number `cut`."""
    claim, assume = claims(chip)[name]
    return claim, assume[:cut] + (assume[cut + 1:] if cut + 1 else [])


def test_the_two_exceptions_are_real(chip):
    """Stuffing after one bit of either level never ends, and edges hold up the tick of a clock recovery."""
    for name, cut in (("closer: one pass less", -4), ("closer: the tick comes, and the delay runs out", -1)):
        with pytest.raises(Counterexample):
            valid(*without(chip, name, cut))


def test_the_longest_tick_is_the_one_of_the_manual(chip):
    """DIV_INT 43690, and on a chip that reads its pins on half clocks 32766 with HALF_IN."""
    name = next(n for n in claims(chip) if n.startswith("a new tick"))
    for longest in ((32766, 32767) if "cfg_hin" in chip.state else (43690, 43691)):
        if longest in (32766, 43690):
            valid(*claims(chip, longest)[name])
        else:
            with pytest.raises(Counterexample):
                valid(*claims(chip, longest)[name])


def test_a_delay_of_three_at_eight_clocks_a_bit_takes_32_clocks(chip):
    """Delay 3 and divider 8: not 3 + 8 clocks, but 8 + 3 * 8. Clock by clock, out of the chip's own equations."""
    s, n = chip.state, chip.next
    zero = {**{v: 0 for v in chip.inputs}}
    now = {"run": 1, "pc": 1, "dly_cnt": 3, "div_cnt": 8, "cfg_div_int": 8, "cfg_wrap_top": 63}
    now = {k: now.get(k, 0) for k in s}
    zero["instr"] = 0x8010                                                             # set l0=0
    clocks = 0
    while now["pc"] == 1:
        now = {k: z3.simplify(z3.substitute(n[k], *[(v, z3.BitVecVal(now[j], v.size())) for j, v in s.items()],
                                            *[(v, z3.BitVecVal(zero[j], v.size())) for j, v in chip.inputs.items()])).as_long() for k in s}
        clocks += 1
        assert clocks <= 32
    assert clocks == 32 and now["pc"] == 2
