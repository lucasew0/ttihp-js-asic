"""Idea 136 CADENCE -- the bit-engine's fractional clock divider, verified from the RTL.

Several protocol ideas on this chip (120 fine, 127 spin, 129 esc, 133 wink, 135 chime)
lean on one small piece of the bit-engine: the FRACTIONAL CLOCK DIVIDER that paces every
`tick` (one coded bit / half-cell / carrier step). The claim they all rest on is

    the N-th tick happens at, on average, N * (div + frac/256) chip clocks,
    with NO long-run drift and the edge never more than ONE clock off the ideal grid.

That is the whole reason a 48 kHz S/PDIF half-cell (idea 135) comes out at EXACTLY the right
rate and a 38 kHz IR carrier (idea 133) is a true 38.000 kHz -- and the reason the 129/133
"clock taken for the wrong rate" fault shows up. prove/ already compares div_cnt and frac_acc
with the golden model every clock; what is new here is what those numbers MEAN -- the rate and
the jitter. beat.py (adopted from a review) proves that in one claim, for every setting and
for ever; this module is the readable model of the recurrence plus a simulation cross-check.

The divider (braavos_bit_engine.v, the sequential block) is a textbook PHASE ACCUMULATOR:

    reg [15:0] div_cnt;  reg [7:0] frac_acc;          // div_i = div or 1 if div==0
    tick = (div_cnt <= 1);
    on a tick:  {carry,frac_acc} = frac_acc + frac;   div_cnt = div_i + carry;
    otherwise:  div_cnt = div_cnt - 1;

So the interval between ticks is `div_i` clocks, plus one extra clock whenever the 8-bit
fraction accumulator carries. Over 256 ticks the accumulator carries EXACTLY `frac` times
(it has summed 256*frac), so 256 ticks span exactly 256*div_i + frac clocks -- the long-run
rate is div_i + frac/256 with ZERO error, and the cumulative time never leaves a one-clock
band around the ideal line (for every fraction at every DIV_INT the manual allows; the lone
exception DIV_INT 65535 with a fraction, where div_cnt wraps, is far above that limit and is
caught by beat.py). That is an exact identity, shown below on a faithful model and confirmed
tick-for-tick against the RTL in SIMULATION (Verilator) -- beat.py is the guarantee.

This module has three parts:
  * MODEL  -- model_intervals(): the accumulator recurrence, in Python, exactly as the RTL.
  * IDENTITY-- cum_deviation()/long_run_exact(): T(k) = k*div_i + floor(k*frac/256), from which
              |T(k) - ideal| < 1 clock (always) and T(256n) is exact (no drift).
  * SIM    -- measure(): run the bit-engine in Verilator and read back its tick times, to
              confirm the model is what the RTL does -- for the chip and for any src directory.

These CHECKS are a cross-check, not the guarantee: they try a handful of settings, skip the
first ticks and never write a running engine, so 7 of the 12 planted faults in test_beat.py
slip past them -- which is exactly why beat.py (the one-claim SMT proof) is needed.

No chip change: this is a verification idea.  Credit: the phase-accumulator / fractional
(NCO) divider, as in the RP2040 PIO clock divider and countless DDS designs.
"""

import os
import shutil
import tempfile


# --------------------------------------------------------------------------- MODEL
def model_intervals(div, frac, n, drop_carry=False):
    """The tick intervals (clocks between one tick and the next) the divider produces, as a
    faithful transcription of the RTL recurrence. `drop_carry` is a BROKEN divider that forgets
    the fraction carry (reloads to div_i always) -- the control that must drift.

    The accumulator starts at 0 (the value `do_start` loads), so the first interval is div_i.
    """
    div_i = div if div else 1
    acc = 0
    out = []
    for _ in range(n):
        s = acc + frac
        carry = s >> 8
        acc = s & 0xFF
        out.append(div_i + (0 if drop_carry else carry))
    return out


def model_state_intervals(div, frac, n):
    """Same intervals, produced by stepping the literal div_cnt/frac_acc registers clock by
    clock (not the closed form) -- a second, independent witness that the closed form is the
    recurrence. Returns the interval list."""
    div_i = div if div else 1
    div_cnt = 1          # do_start loads div_cnt<=1, frac_acc<=0
    frac_acc = 0
    intervals = []
    since = 0
    # run until we have n tick intervals
    steps = 0
    limit = n * (div_i + 2) + 16
    while len(intervals) < n and steps < limit:
        steps += 1
        tick = div_cnt <= 1
        if tick:
            if since:
                intervals.append(since)
            since = 1
            s = frac_acc + frac
            frac_acc = s & 0xFF
            div_cnt = div_i + (s >> 8)
        else:
            since += 1
            div_cnt -= 1
    return intervals[:n]


# --------------------------------------------------------------------------- PROOF
def cum_deviation(div, frac, n):
    """Max |T(k) - k*(div_i+frac/256)| over k=0..n, where T(k) is the cumulative clocks of the
    first k model intervals. The identity T(k) = k*div_i + floor(k*frac/256) makes this the
    sawtooth floor(x)-x, so the answer is < 1 clock for every divider and every k."""
    div_i = div if div else 1
    ideal_step = div_i + frac / 256.0
    t = 0
    worst = 0.0
    for k, iv in enumerate(model_intervals(div, frac, n), start=1):
        t += iv
        # closed form check: T(k) must equal k*div_i + floor(k*frac/256)
        assert t == k * div_i + (k * frac) // 256, (div, frac, k, t)
        worst = max(worst, abs(t - k * ideal_step))
    return worst


def long_run_exact(div, frac):
    """True iff 256 ticks span EXACTLY 256*div_i + frac clocks (zero long-run rate error)."""
    div_i = div if div else 1
    return sum(model_intervals(div, frac, 256)) == 256 * div_i + frac


def ideal_ticks(rate_hz, clock_hz=60_000_000):
    """The divider settings for a target tick rate, and the rate actually produced.
    tick256 = round(clock*256/rate); div = tick256>>8, frac = tick256&255.  Returns
    (div, frac, produced_hz, ppm_error)."""
    tick256 = round(clock_hz * 256 / rate_hz)
    div, frac = tick256 >> 8, tick256 & 0xFF
    produced = clock_hz / (div + frac / 256.0) if (div or frac) else 0.0
    ppm = (produced - rate_hz) / rate_hz * 1e6
    return div, frac, produced, ppm


# --------------------------------------------------------------------------- SIMULATION
def _chip_files(src):
    """The chip's Verilog file list built against an arbitrary src directory (mirrors
    fuzz/design.py's CHIP, with the fast SRAM model)."""
    here = os.path.dirname(os.path.abspath(__file__))
    fuzz = os.path.join(here, "..", "fuzz")
    named = ("project.v", "braavos_bit_engine.v", "braavos_fifo.v", "braavos_byte_engine.v",
             "braavos_crc.v", "braavos_host_spi.v", "braavos_store.v")
    files = [os.path.join(src, f) for f in named]
    files.append(os.path.join(fuzz, "sram_fast.v"))
    files += [os.path.join(src, f) for f in sorted(os.listdir(src))
              if f.endswith(".v") and f != "sram_bb.v" and os.path.join(src, f) not in files]
    return files


def mutated_src(replacements):
    """Copy the chip src to a fresh temp dir and apply (old,new) edits to braavos_bit_engine.v.
    Returns the dir (the caller removes it).  Used to build a BROKEN divider for a control."""
    base = os.environ.get("VERIFY_SRC") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
    base = os.path.abspath(base)
    d = tempfile.mkdtemp(prefix="cadence_src_")
    for f in os.listdir(base):
        if f.endswith(".v"):
            shutil.copy(os.path.join(base, f), os.path.join(d, f))
    path = os.path.join(d, "braavos_bit_engine.v")
    text = open(path).read()
    for old, new in replacements:
        if old not in text:
            shutil.rmtree(d, ignore_errors=True)
            raise AssertionError("divider text not found: " + old)
        text = text.replace(old, new, 1)
    open(path, "w").write(text)
    return d


# a bit-engine program that flips lane 0 on every single tick, so lane edges ARE the ticks
_TOGGLE = ".wrap_target\n        set l0=1\n        set l0=0\n.wrap\n"


def measure(div, frac, clocks=40000, src=None):
    """Run the bit-engine in Verilator with the divider set to (div,frac) and return the measured tick
    intervals (clocks between lane-0 edges).  `src` picks a chip source directory; None = the
    chip under test."""
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, ".."), os.path.join(here, "..", "fuzz")):
        p = os.path.abspath(p)
        if p not in sys.path:
            sys.path.insert(0, p)
    from lib.board import Board          # adds ROOT/sw to sys.path, so braavos imports next
    from braavos import regs as R
    from braavos.bitasm import assemble as basm

    if src is None:
        from design import CHIP, TOP
    else:
        from design import TOP
        CHIP = _chip_files(src)

    b = Board(CHIP, TOP, ena=1)
    b.setup_engine(0, basm(_TOGGLE), div=div, frac=frac,
                   shift=R.shift_cfg(0, 0, False, False, False, False),
                   lanecfg=R.lane_cfg({0: {"oe"}}))
    b.write(R.eng(0, R.E_PC), [0])
    b.write(R.glob(R.G_PINSEL) + 0, [R.pinsel(0, 0)])
    b.write(R.glob(R.G_CTRL), [0x1])
    sim = b.sim
    edges = []
    prev = None
    end = b.n + clocks
    while b.n < end:
        b.n += sim.quiet(end - b.n)
        v = (sim.uio_out >> 0 & 1) if (sim.uio_oe >> 0 & 1) else None
        if v is not None and v != prev:
            edges.append(b.n)
            prev = v
    return [edges[i + 1] - edges[i] for i in range(len(edges) - 1)]


def steady(intervals, skip=4):
    """Drop the first few intervals (engine start-up) so the comparison is steady-state."""
    return intervals[skip:]
