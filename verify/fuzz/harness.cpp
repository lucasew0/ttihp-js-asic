// Verilated module behind a small C interface: write input ports, clock, read output ports.
#include HEADER
#include ROOT
#include "verilated.h"
#include <cstdint>
#include <cstring>
#include <array>
#include <set>
#include <cstdlib>
extern "C" {
// Storage that nothing resets (FIFO words, program stores, SRAM) starts at 0, as in the golden model.
// That every control register is reset is proved in prove/, and gate-level simulation starts at random.
// With POWERUP=1, 2, 3 ... in the environment it starts at random here as well, each number another time (powerup/).
void *make() { auto c = new VerilatedContext; c->threads(1); const char *r = std::getenv("POWERUP");
  if (r) { c->randReset(2); c->randSeed(std::atoi(r)); } else c->randReset(0); auto m = new MODEL{c}; m->clk = 0; m->eval(); return m; }
// What powerup/watch.v reports: each different thing once, until it is asked for
static std::set<std::array<int, 3>> unwritten_;
void unwritten(int what, int addr, int pc) { unwritten_.insert({what, addr, pc}); }
int unwritten_take(int *to) { if (unwritten_.empty()) return 0; auto i = unwritten_.begin(); std::memcpy(to, i->data(), 12); unwritten_.erase(i); return 1; }
void destroy(void *p) { auto m = static_cast<MODEL *>(p); auto c = m->contextp(); delete m; delete c; }
void settle(void *p) { static_cast<MODEL *>(p)->eval(); }
void clock_(void *p) { auto m = static_cast<MODEL *>(p); m->clk = 1; m->eval(); m->clk = 0; m->eval(); }
void clocks(void *p, uint32_t n) { while (n--) clock_(p); }
// Snapshots go back into the model they came from: its state is one flat struct with no memory of its own.
uint32_t state_size(void *p) { return sizeof(*static_cast<MODEL *>(p)->rootp); }
void state_get(void *p, void *to) { auto r = static_cast<MODEL *>(p)->rootp; std::memcpy(to, static_cast<void *>(r), sizeof(*r)); }
void state_put(void *p, const void *from) { auto r = static_cast<MODEL *>(p)->rootp; std::memcpy(static_cast<void *>(r), from, sizeof(*r)); }
PORTS
}
