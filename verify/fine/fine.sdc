# LibreLane: PNR_SDC_FILE and SIGNOFF_SDC_FILE = a copy of its own base.sdc with this line at the end.
# The pin that is looked at later on purpose: no time to keep, the program measures the steps.
set_false_path -through [get_pins {*u_delay.part*/X}]
