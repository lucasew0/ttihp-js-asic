"""A queue shared by the feeder and the host, and a queue that somebody else fills at the wrong moment.

    cd test; PYTHONPATH=../verify/feeder COCOTB_TEST_MODULES=shared make"""

import random

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, Timer

from braavos_host import R, reset  # first: it knows where the assembler is
from braavos.bitasm import assemble

FEED = R.glob(0xC0)
RUN, ENDLESS, FROM_RX = 0x80, 0x08, 0x04
COPY = ".wrap_target\npull block\nld x 15\nb: out l0 tsr\nin l0\njmp x-- b\npush block\n.wrap"


def engine(dut, e):
    return dut.user_project.g_eng[e].u_eng


def access(dut, we, addr, word=0):
    """One bus access of the host port, on a chosen clock."""
    h = dut.user_project.u_host
    h.bus_req.value, h.bus_we.value, h.bus_spec.value = 1, we, 0
    h.bus_addr.value, h.bus_wdata.value = addr, word


@cocotb.test()
async def test_shared_queues(dut):
    """Host and feeder both write one TX queue and both read one RX queue: no word is lost or seen twice.
    The host looks at the queue on the clock of its access; if it looks earlier, the feeder may get there first."""
    h, rng, top = await reset(dut), random.Random(5), dut.user_project
    await h.setup_engine(0, assemble(COPY), 3, shift=R.shift_cfg(16, 16, autopull=False, autopush=False),
                         lanecfg=R.lane_cfg({0: {"oe"}}), lanein0=R.LOOP_UO(0))
    await h.write(R.glob(R.G_PINSEL + R.uo(0)), R.pinsel(0, 0))
    await h.write(0, [0x1000 + i for i in range(64)])
    await h.write(FEED + 1, [0, 0])
    await h.write(FEED + 5, [128, 0])
    await h.write(R.glob(R.G_CTRL), 1)
    await h.write(FEED + 4, RUN | ENDLESS | FROM_RX | 5 << 4)
    await h.write(FEED, RUN | ENDLESS | 5 << 4)
    q, pushed, popped, stored, sent = engine(dut, 0), [], [], [], 0
    for _ in range(60000):
        await FallingEdge(dut.clk)
        pops = False
        if rng.random() < .3:
            if rng.random() < .5 and int(q.u_txf.cnt.value) < 4:
                access(dut, 1, R.eng(0, R.E_TXFIFO), 0x8000 + sent)
                sent += 1
            elif int(q.u_rxf.cnt.value) > 0:
                access(dut, 0, R.eng(0, R.E_RXFIFO))
                pops = True
        await Timer(2, "ns")
        if int(q.u_txf.do_push.value):
            pushed.append(int(q.u_txf.wdata.value))
        if int(q.u_rxf.do_pop.value):
            popped.append((int(q.u_rxf.rdata.value), pops))
        if int(top.f_req.value) and int(top.f_we.value) and int(top.f_addr.value) < 512:
            stored.append(int(top.f_wdata.value))
    first = next(w for w in pushed if w < 0x8000)                     # the feeder began before we looked
    pushed = list(range(0x1000, first)) + pushed
    fed, host = [w for w in pushed if w < 0x8000], [w for w in pushed if w >= 0x8000]
    assert len(fed) > 100 and fed == [0x1000 + i % 64 for i in range(len(fed))]
    assert len(host) > 100 and host == [0x8000 + i for i in range(sent)]
    out = [w for w, _ in popped]
    assert out == pushed[:len(out)] and len(pushed) - len(out) <= 10
    taken = [w for w, by_host in popped if not by_host]
    assert len(stored) > 100 and stored == taken[:len(stored)] and len(taken) - len(stored) <= 1


@cocotb.test()
async def test_a_full_queue_holds_nobody_up(dut):
    """Queue 0 stands still. Whenever its last place is taken, channel 1 goes on feeding engine 1."""
    for late in [None] + list(range(1, 11)):
        h = await reset(dut)
        await h.write(0, list(range(64)))
        await h.write(FEED + 1, [0, 3])
        await h.write(FEED + 5, [0, 0])
        await h.write(FEED, RUN)                                      # three words into queue 0
        await ClockCycles(dut.clk, 60)
        await h.setup_engine(1, assemble(".wrap_target\npull block\n.wrap"), 20)
        await h.write(R.glob(R.G_CTRL), 2)
        await h.write(FEED + 4, RUN | ENDLESS | 1)
        await h.write(FEED + 1, [0, 40])
        await FallingEdge(dut.clk)
        access(dut, 1, FEED, RUN)
        if late:
            await ClockCycles(dut.clk, late, FallingEdge)
            access(dut, 1, R.eng(0, R.E_TXFIFO), 0x55)
        await ClockCycles(dut.clk, 200)
        words = 0
        for _ in range(2000):
            await FallingEdge(dut.clk)
            words += int(engine(dut, 1).u_txf.do_push.value)
        assert words >= 99, f"channel 1 moved {words} words in 2000 clocks, queue 0 was filled {late} clocks after the start"
