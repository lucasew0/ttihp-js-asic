// Verilated module behind a small C interface: write input ports, clock, read output ports.
#include HEADER
#include "verilated.h"
#include <cstdint>
extern "C" {
// Storage that nothing resets (FIFO words, program stores, SRAM) starts at 0, as in the golden model.
// That every control register is reset is proved in prove/, and gate-level simulation starts at random.
void *make() { auto c = new VerilatedContext; c->randReset(0); auto m = new MODEL{c}; m->clk = 0; m->eval(); return m; }
void destroy(void *p) { delete static_cast<MODEL *>(p); }
void settle(void *p) { static_cast<MODEL *>(p)->eval(); }
void clock_(void *p) { auto m = static_cast<MODEL *>(p); m->clk = 1; m->eval(); m->clk = 0; m->eval(); }
PORTS
}
