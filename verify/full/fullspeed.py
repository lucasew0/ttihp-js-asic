"""The wires of full-speed USB (12 Mbit/s): the model of slow USB in test/protocols/usb_ls.py with the numbers of the faster one.

Pairs are (D+, D-) as there. At full speed the bus rests with D+ high. USB 2.0, tables 7-9 and 7-10, and 7.1.18 for how soon a device answers."""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../test")]
import protocols  # noqa: E402

_spec = importlib.util.spec_from_file_location("protocols.usb_fs", os.path.join(os.path.dirname(protocols.__file__), "usb_ls.py"))
usb = importlib.util.module_from_spec(_spec)
sys.modules["protocols.usb_fs"] = usb
_spec.loader.exec_module(usb)

usb.BIT_NS = BIT = 1e9 / 12e6
usb.J, usb.K = (1, 0), (0, 1)
usb.EOP_SE0_NS = (160, 175)
usb.JITTER_NEXT_NS = 18.5                                       # what a receiver has to stand
usb.JITTER_PAIR_NS = 18.5
usb.RATE_TOLERANCE = 0.0025
usb.TURNAROUND_BITS = (2.0, 6.5)                                # a device with a socket; 7.5 with a cable of its own
