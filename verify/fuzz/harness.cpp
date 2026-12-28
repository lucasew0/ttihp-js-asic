// Verilated module behind a small C interface: write input ports, clock, read output ports.
#include HEADER
#include "verilated.h"
#include <cstdint>
#include <cstdlib>
extern "C" {
// Storage that nothing resets (FIFO words, program stores, SRAM) starts at 0, as in the golden model.
// That every control register is reset is proved in prove/, and gate-level simulation starts at random.
// VERIFY_POWERUP = seed: everything that has no value of its own starts at random (finished gates, see gates/).
void *make() { auto c = new VerilatedContext; const char *r = getenv("VERIFY_POWERUP"); c->randReset(r ? 2 : 0);
  if (r) c->randSeed(atoi(r)); auto m = new MODEL{c}; m->clk = 0; m->eval(); return m; }
void destroy(void *p) { auto m = static_cast<MODEL *>(p); auto c = m->contextp(); delete m; delete c; }
void settle(void *p) { static_cast<MODEL *>(p)->eval(); }
void clock_(void *p) { auto m = static_cast<MODEL *>(p); m->clk = 1; m->eval(); m->clk = 0; m->eval(); }
PORTS
}
