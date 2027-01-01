// Verilated module behind a small C interface: write input ports, clock, read output ports.
#include HEADER
#include ROOT
#include "verilated.h"
#include <cstdint>
#include <cstdlib>
#include <cstring>
extern "C" {
// Storage that nothing resets (FIFO words, program stores, SRAM) starts at 0, as in the golden model.
// That every control register is reset is proved in prove/, and gate-level simulation starts at random.
// VERIFY_POWERUP = seed: everything that has no value of its own starts at random (finished gates, see gates/netlist.py).
void *make() { auto c = new VerilatedContext; const char *r = getenv("VERIFY_POWERUP"); c->randReset(r ? 2 : 0);
  if (r) c->randSeed(atoi(r)); auto m = new MODEL{c}; m->clk = 0; m->eval(); return m; }
void destroy(void *p) { auto m = static_cast<MODEL *>(p); auto c = m->contextp(); delete m; delete c; }
void settle(void *p) { static_cast<MODEL *>(p)->eval(); }
void clock_(void *p) { auto m = static_cast<MODEL *>(p); m->clk = 1; m->eval(); m->clk = 0; m->eval(); }
void edge(void *p, uint32_t level) { auto m = static_cast<MODEL *>(p); m->clk = level; m->eval(); }
void clocks(void *p, uint32_t n) { while (n--) clock_(p); }
// Snapshots go back into the model they came from: its state is one flat struct with no memory of its own.
uint32_t state_size(void *p) { return sizeof(*static_cast<MODEL *>(p)->rootp); }
void state_get(void *p, void *to) { auto r = static_cast<MODEL *>(p)->rootp; std::memcpy(to, static_cast<void *>(r), sizeof(*r)); }
void state_put(void *p, const void *from) { auto r = static_cast<MODEL *>(p)->rootp; std::memcpy(static_cast<void *>(r), from, sizeof(*r)); }
PORTS
}
