"""A child of a fork gets a copy of its parent's model, but not the threads that Verilator made for it. When the garbage collector
of the child threw the copy away, the child waited for those threads for ever, now and then, and with it the whole program."""
import multiprocessing

from lib.sim import Sim

V = "module fork_counter (input wire clk, input wire rst_n, output reg [7:0] n); always @(posedge clk) n <= rst_n ? n + 8'd1 : 8'd0; endmodule\n"
kept = {}


def drop():
    kept.clear()                                        # as the garbage collector may do at any moment
    return True


def test_a_forked_child_may_drop_its_parents_model(tmp_path):
    (tmp_path / "fork_counter.v").write_text(V)
    kept["model"] = Sim([str(tmp_path / "fork_counter.v")], "fork_counter")
    with multiprocessing.get_context("fork").Pool(1) as pool:
        assert pool.apply_async(drop).get(timeout=20)
    s = kept["model"]
    s.rst_n = 0
    s.clocks(2)
    s.rst_n = 1
    s.clocks(5)
    assert s.n == 5                                     # the parent's own model still runs
