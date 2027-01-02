"""The latches are the flip-flops, proved; then faults in them, all refused. Most pass keeper.py, whose bench holds the inputs still
for a whole clock and reads only while nobody writes."""

import pytest

import always
import keeper

FAULTS = {
    **keeper.FAULTS,
    "the data register is open while the clock is high": ("    if (we) begin waddr_q <= waddr; wdata_q <= wdata; end\n  end",
                                                          "    if (we) waddr_q <= waddr;\n  end\n  always @* if (clk & we_q) wdata_q = wdata;"),
    "the registers take the falling edge": ("always @(posedge clk)", "always @(negedge clk)"),
    "a gate without its latch": ("if (!clk) en_l = en;", "en_l = en;"),
    "a gate whose latch is open at the wrong time": ("if (!clk) en_l = en;", "if (clk) en_l = en;"),
    "the data is not held": ("if (!clk) wdata_l = wdata_q;", "wdata_l = wdata_q;"),
    "one word refuses one value": (".en(we_q & (waddr_q == w))", ".en(we_q & (waddr_q == w) & !(w == 31 & wdata_q == 16'hffff))"),
    "two gates open, for one pair of writes": (".en(we_q & (waddr_q == w))", ".en(we_q & (waddr_q == w | (w == 31 & waddr_q == 0 & we & waddr == 31)))"),
    "a read goes wrong while the same word is written": ("assign rdata = mem[raddr];", "assign rdata = mem[raddr] ^ {15'b0, we_q & we & (waddr_q == raddr) & (waddr == raddr)};"),
}


def planted(tmp_path, old, new):
    with open(keeper.SRC) as f:
        text = f.read()
    assert text.count(old) == 1
    (tmp_path / always.FILE).write_text(text.replace(old, new))
    return str(tmp_path)


def test_the_latches_do_what_the_registers_do_at_every_moment():
    assert always.prove() == ["settles", "starts", "same", "fills", "reads", "gates"]


@pytest.mark.parametrize("name", FAULTS)
def test_a_fault_is_refused(name, tmp_path):
    with pytest.raises(always.Counterexample):
        always.prove(planted(tmp_path, *FAULTS[name]))


def test_a_change_that_does_no_harm_is_not_refused(tmp_path):
    """the address register may move while nobody writes: no gate opens then"""
    assert len(always.prove(planted(tmp_path, "if (we) begin waddr_q <= waddr; wdata_q <= wdata; end", "if (we) wdata_q <= wdata; waddr_q <= waddr;"))) == 6


def test_keeper_lets_some_of_these_pass():
    """why the proof is needed: run with every sequence of test_store, and not one read differs"""
    from test_store import fingerprint
    ops = fingerprint() + [op for seed in range(6) for op in keeper.traffic(seed)]
    passed = [n for n in FAULTS if not keeper.run(ops, change=FAULTS[n])]
    assert passed == ["the data register is open while the clock is high", "the registers take the falling edge", "one word refuses one value",
                      "two gates open, for one pair of writes", "a read goes wrong while the same word is written"]
