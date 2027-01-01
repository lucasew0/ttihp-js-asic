"""Idea 124: is every field's Meaning in docs/registers.md true on the chip? Extends 122 (which checked the
reset, the access kind and the read-back, not what the Meaning column says the field does). No chip change."""
import os, sys
sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)),
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "../fields"),
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "../fuzz"),
                os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]
