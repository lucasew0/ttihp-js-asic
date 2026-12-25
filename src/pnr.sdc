# Constraints for placement and routing only; sign-off uses the plain ones of the flow.
# The memories need their inputs stable for longer after the clock edge than a flip-flop does, and routing
# took 0.1 ns too much of that at the fast corner. Ask for 0.2 ns more there (0.25 ns is the flow's default).
source $::env(SCRIPTS_DIR)/base.sdc
set_clock_uncertainty -hold 0.45 [get_pins {sram/A_CLK u_lab.trace_sram/A_CLK}]
