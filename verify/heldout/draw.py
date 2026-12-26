"""Which protocols: every sigrok decoder that reads pins, minus those this chip already had firmware for, in an
order that nobody chose (the hash of the frozen chip's commit and the name). A round takes the next dozen.

The idea of using sigrok's list as a held-out set, and the list of its 45, are conboy's (github.com/conboy/vernier)."""

import hashlib

FROZEN = "baf694d"          # v0.1-merged: Verilog, instruction set and assembler as they were before the draw
POOL = """ac97 am230x aud avr_pdi cec dali dcf77 dmx512 dsi em4100 em4305 flexray gpib graycode i2s iec ieee488 ir_nec ir_rc5
ir_rc6 lpc maple_bus mcs48 mdio microwire miller morse ook parallel pwm qi rc_encode sda2506 sdcard_sd seven_segment signature
st7735 stepper_motor swim t55xx tdm_audio tlc5620 usb_power_delivery wiegand z80""".split()
ORDER = sorted(POOL, key=lambda n: hashlib.sha256((FROZEN + n).encode()).hexdigest())

if __name__ == "__main__":
    for i in range(0, len(ORDER), 12):
        print(f"round {i // 12 + 1}:", *ORDER[i:i + 12])
