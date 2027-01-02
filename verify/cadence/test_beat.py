"""The proof of beat.py, and mistakes it has to notice. Most of them keep every setting right that a simulation is likely to try."""

import os

import beat
import pytest


def test_the_divider_keeps_its_beat():
    assert beat.noticed_by(beat.load()) == []


def test_the_one_setting_that_goes_round():
    """DIV_INT 65535 with a fraction: 65535 + 1 doesn't fit"""
    assert beat.noticed_by(beat.load(), whole=True) == ["every clock", "never stands at zero"]


RELOAD, KEEP = "div_cnt <= div_i + {15'd0, frac_sum[8]};", "frac_acc <= frac_sum[7:0];"
START = "div_cnt <= 16'd1; frac_acc <= 8'd0;\n        tx_cnt"
MISTAKES = {
    "the carry is lost": (RELOAD, "div_cnt <= div_i;"),
    "always a clock too long": (RELOAD, "div_cnt <= div_i + 16'd1;"),
    "the fraction isn't kept": (KEEP, "frac_acc <= 8'd0;"),
    "the carry is lost above 255": (RELOAD, "div_cnt <= div_i + {15'd0, frac_sum[8] && div_i[15:8] == 8'd0};"),
    "one fraction of 256 is wrong": (RELOAD, "div_cnt <= div_i + {15'd0, frac_sum[8] && cfg_div_frac != 8'd77};"),
    "the carry comes one tick late": (RELOAD, "div_cnt <= div_i + {15'd0, frac_acc[7] && !frac_sum[7]};"),
    "the fraction is lost while the host writes": (KEEP, "frac_acc <= csr_we ? 8'd0 : frac_sum[7:0];"),
    "a clock is lost while the host writes": ("div_cnt <= div_cnt - 16'd1;", "div_cnt <= csr_we ? div_cnt : div_cnt - 16'd1;"),
    "a start keeps the old fraction": (START, START.replace("frac_acc <= 8'd0;", "")),
    "a start keeps the old count": (START, START.replace("div_cnt <= 16'd1;", "")),
    "zero means two": ("(cfg_div_int == 16'd0) ? 16'd1", "(cfg_div_int == 16'd0) ? 16'd2"),
    "the tick comes at two": ("run && (div_cnt <= 16'd1)", "run && (div_cnt <= 16'd2)"),
}


@pytest.mark.parametrize("name", MISTAKES)
def test_a_mistake_is_noticed(name, tmp_path):
    old, new = MISTAKES[name]
    text = open(os.path.join(beat.SRC, beat.FILE)).read()
    assert text.count(old) == 1
    (tmp_path / beat.FILE).write_text(text.replace(old, new))
    assert beat.noticed_by(beat.load(tmp_path))


def test_a_harmless_change_is_not(tmp_path):
    text = open(os.path.join(beat.SRC, beat.FILE)).read()
    (tmp_path / beat.FILE).write_text(text.replace(RELOAD, "div_cnt <= frac_sum[8] ? div_i + 16'd1 : div_i;"))
    assert beat.noticed_by(beat.load(tmp_path)) == []
