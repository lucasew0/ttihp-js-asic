"""Second opinion: run a waveform through the protocol decoders of the sigrok project.

sigrok is a logic analyser suite whose USB and CAN decoders were written by other people for
real captures. `apt install sigrok-cli` provides it; `available()` is False without it."""

import os
import re
import shutil
import subprocess
import tempfile


def available():
    return shutil.which("sigrok-cli") is not None


def _write_vcd(path, wave, names, end_ns):
    with open(path, "w") as f:
        f.write("$timescale 1 ns $end\n$scope module bus $end\n")
        for i, n in enumerate(names):
            f.write(f"$var wire 1 {chr(33 + i)} {n} $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        for t, v in wave:
            v = v if isinstance(v, tuple) else (v,)
            f.write(f"#{round(t)}\n" + "".join(f"{b}{chr(33 + i)}\n" for i, b in enumerate(v)))
        f.write(f"#{round(end_ns)}\n")


def _run(wave, names, stack, annotation, idle, samplerate):
    # One idle stretch before and after; downsampled so that the decoder sees a usual capture rate
    t0 = wave[0][0]
    lead = 20000
    shifted = [(0, idle)] + [(t - t0 + lead, v) for t, v in wave]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "bus.vcd")
        _write_vcd(path, shifted, names, shifted[-1][0] + 50000)
        r = subprocess.run(["sigrok-cli", "-i", path, "-I", f"vcd:downsample={round(1e9 / samplerate)}",
                            "-P", stack, "-A", annotation],
                           capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return [line.split(": ", 1)[1] for line in r.stdout.splitlines() if ": " in line]


def usb_packets(wave):
    """sigrok's one-line summary of each low-speed packet, e.g. 'SETUP ADDR 0 EP 0'."""
    return _run(wave, ["dp", "dm"], "usb_signalling:signalling=low-speed:dp=dp:dm=dm,usb_packet",
                "usb_packet", (0, 1), 50e6)


def can_fields(wave, bitrate):
    """All of sigrok's CAN annotations for the capture."""
    return _run(wave, ["can"], f"can:can_rx=can:nominal_bitrate={bitrate}:sample_point=75", "can", 1, 50e6)


def jtag_scans(wave):
    """sigrok's IR and DR scans from a (tck, tms, tdi, tdo) waveform: [(kind, "TDI" or "TDO", value, width)]."""
    lines = _run(wave, ["tck", "tms", "tdi", "tdo"], "jtag:tck=tck:tms=tms:tdi=tdi:tdo=tdo",
                 "jtag=bitstring-tdi:bitstring-tdo", (0, 1, 1, 1), 20e6)
    found = [re.match(r"(IR|DR) (TDI|TDO): [01]* \(0x([0-9a-f]+)\), (\d+) bits", s) for s in lines]
    return [(m[1], m[2], int(m[3], 16), int(m[4])) for m in found if m]


def swd_items(wave):
    """sigrok's SWD annotations for a (swclk, swdio) waveform."""
    return _run(wave, ["swclk", "swdio"], "swd:swclk=swclk:swdio=swdio", "swd", (0, 1), 20e6)


def ps2_items(wave):
    """sigrok's PS/2 fields for one frame from a device. It reports a frame at the clock after its last."""
    t = wave[-1][0] + 40000
    return _run(wave + [(t, (0, 1)), (t + 40000, (1, 1))], ["clk", "data"], "ps2:clk=clk:data=data",
                "ps2=fields", (1, 1), 1e6)
