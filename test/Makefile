# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = project.v braavos_host_spi.v braavos_bit_engine.v braavos_halfedge.v braavos_fifo.v braavos_crc.v braavos_feeder.v braavos_byte_engine.v braavos_store.v sram_bb.v

# Behavioural model of the IHP SRAM macro (RTL and gate level simulation).
# SIM also skips the macro's blackbox declaration in src/sram_bb.v.
SRAM_MODEL = $(PWD)/sram_model/RM_IHPSG13_1P_512x16_c2_bm_bist.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
ifneq ($(DELAYS),)

# make DELAYS=DIR/slow.sdf [CLOCK_HIGH=55]: gates with the delays of their layout, see delays.py
export GATES = yes
export CLOCK_HIGH SDF_DELAYS = 1
SIM_BUILD				= sim_build/delays
COMPILE_ARGS += -DSIM -DGL_TEST -DSDF -gspecify -Ttyp
COCOTB_PLUSARGS += +sdf=$(abspath $(DELAYS)) -sdf-warn
VERILOG_SOURCES += $(dir $(DELAYS))cells.v $(dir $(DELAYS))netlist.v

else

VERILOG_SOURCES += $(SRAM_MODEL)
COMPILE_ARGS += -DFUNCTIONAL -DSIM

endif

ifneq ($(DELAYS),)
else ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
# Cell models for the PDK in $(PDK) (ihp-sg13cmos5l or ihp-sg13g2), e.g. sg13cmos5l_stdcell.v
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
# Newer PDK versions ship the UDP (user-defined primitive) models in a separate file
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

# make UNSURE=8000 [UNSURE_SEED=2]: input changes in the last 8000 ps before a clock edge are seen
# at random one clock late, as with real synchronisers and unequal pad delays
ifneq ($(UNSURE),)
COMPILE_ARGS += -DUNSURE=$(UNSURE) -DUNSURE_SEED=$(or $(UNSURE_SEED),1)
endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix.
# The bus tests are long, so gate level runs only the basic ones and one short test for each later part unless asked.
ifneq ($(GATES),yes)
COCOTB_TEST_MODULES ?= test,test_half,test_half_in,test_parts,test_stuffing,test_usb_ls,test_eth10,test_shaky_eth,test_two_memories,test_can,test_jtag,test_swd,test_ps2,test_guard,test_slow_divider
else
COCOTB_TEST_MODULES ?= test,test_half,test_half_in,test_parts
endif

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim
