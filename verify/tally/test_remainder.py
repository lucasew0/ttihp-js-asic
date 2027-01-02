"""The unit's clocks and its arithmetic, 21 planted faults, and the search put to work on real messages."""

import os
import random

import pytest
import z3

import remainder
from tally import FILE, SRC, _step_rtl, load

ORIG = open(os.path.join(SRC, FILE)).read()
F = {"the tap listens to engine 0 whatever CFG says": ("rx_v[eng]    : tx_v[eng]", "rx_v[eng]    : tx_v[0]"),
 "the tap's bit comes from the other direction": ("dir_rx ? rx_bit[eng]  : tx_bit[eng]", "dir_rx ? tx_bit[eng]  : rx_bit[eng]"),
 "a switched-off tap counts all the same": ("tap_v   <= tap_en & (", "tap_v   <= (1'b1 | tap_en) & ("),
 "a feed bit is lost when the tap has a bit": ("(feed_cnt != 4'd0) & ~tap_v;", "(feed_cnt != 4'd0);"),
 "an idle unit steps when VALUE is 1": ("tap_v || feed_go || search)", "tap_v || feed_go || search || crc == 32'd1)"),
 "a feed beside a start is counted": ("if (feed_go) begin", "if (feed_go & ~tap_ini) begin"),
 "FEED takes seven bits": ("feed_cnt <= 4'd8; end", "feed_cnt <= 4'd7; end"),
 "FEED turns the byte's top bit": ("feed_sr <= csr_wdata[7:0];", "feed_sr <= csr_wdata[7:0] ^ 8'h80;"),
 "POLY's high half goes to the low one too": ("3'd2: poly[31:16] <= csr_wdata;", "3'd2: poly <= {csr_wdata, csr_wdata};"),
 "VALUE reads back shifted": ("3'd6: csr_rdata = crc[31:16];", "3'd6: csr_rdata = crc[30:15];"),
 "the search counts two places a clock": ("left <= left - 14'd1;", "left <= left - 14'd2;"),
 "the search goes on over a find": ("& (crc != init);", "& (crc[7:0] != init[7:0]);"),
 "the search feeds ones": ("feed_bit & ~search", "feed_bit | search"),
 "the search looks at a byte that was being fed": ("tap_v ? tap_bit : feed_bit & ~search", "tap_v ? tap_bit : feed_bit"),
 "VALUE doesn't end an old search": ("crc[15:0] <= csr_wdata; left <= 14'd0; end", "crc[15:0] <= csr_wdata; end"),
 "busy comes back late": ("{(feed_cnt != 4'd0), 3'd0, cfg}", "{(feed_cnt > 4'd1), 3'd0, cfg}"),
 "width 32 keeps 31 bits": ("32'hFFFF_FFFF", "32'h7FFF_FFFF"), "the feedback comes from one place lower": ("fb   = c[top] ^ bitv", "fb   = c[top - 5'd1] ^ bitv"),
 "reflected mode misses POLY's lowest bit": ("step = ({1'b0, c[31:1]} ^ (fb ? pol : 32'd0))", "step = ({1'b0, c[31:1]} ^ (fb ? pol & ~32'd1 : 32'd0))"),
 "a register of zeros takes in nothing": ("fb   = c[0] ^ bitv;", "fb   = c[0] ^ (bitv & (c != 32'd0));"),
 "a start forgets the width": ("crc <= init & mask;", "crc <= init;")}


@pytest.mark.parametrize("claim", remainder.CLAIMS)
def test_proved(claim):
    remainder.CLAIMS[claim]()


@pytest.mark.parametrize("fault", F)
def test_planted(fault, tmp_path):
    old, new = F[fault]
    if ORIG.count(old) != 1:
        pytest.skip("this chip says it in other words")
    (tmp_path / FILE).write_text(ORIG.replace(old, new))
    assert remainder.noticed_by(str(tmp_path))


def run(r, st, clocks, **ins):
    for _ in range(clocks):
        st = _step_rtl(r, st, **{"rst": 0, **ins})
    return st


@pytest.mark.parametrize("seed", range(6))
def test_the_search_finds_the_flipped_bit(seed):
    """as the head of braavos_crc.v tells it, over the unit's own port"""
    g = random.Random(f"tally{seed}")
    width, poly, refl = g.choice(((16, 0x1021, 0), (16, 0x8408, 1), (24, 0x5D6DCB, 0), (32, 0xEDB88320, 1)))
    data = [g.randrange(256) for _ in range(4)]
    n, place = 8 * len(data), g.randint(1, 8 * len(data))
    bad = list(data)
    bad[(place - 1) // 8] ^= 1 << ((place - 1) % 8 if refl else 7 - (place - 1) % 8)
    r = load()
    zero = {k: z3.BitVecVal(0, v.size()) for k, v in r.state.items()}
    write = lambda st, a, v: run(r, st, 1, csr_we=1, csr_addr=a, csr_wdata=v)
    read = lambda st, a: z3.simplify(r.subst(r.outputs["csr_rdata"], {**{k: 0 for k in r.inputs}, "csr_addr": a, **st})).as_long()
    conf = width - 1 | refl << 5 | refl << 10
    base = write(write(write(zero, 0, conf), 1, poly & 0xFFFF), 2, poly >> 16)

    def total(message):
        st = base
        for b in message:
            st = run(r, write(st, 7, b), 8)
            assert not read(st, 0) >> 15
        return read(st, 5) | read(st, 6) << 16

    damage = total(data) ^ total(bad)
    last = total([0x80 if refl else 1])                                           # what a flip of the last bit does
    st = write(write(write(write(base, 0, conf | 1 << 11), 3, damage & 0xFFFF), 4, damage >> 16), 5, last & 0xFFFF)
    st = run(r, write(write(st, 6, last >> 16), 7, n), n + 1)
    assert read(st, 7) == place


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
