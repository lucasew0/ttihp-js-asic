// The Verilated chip behind a small C interface for bench.py. Time goes in half clocks.
#include "Vtt_um_lucasew0_braavos.h"
#include "verilated.h"
#include <cstdint>
typedef Vtt_um_lucasew0_braavos Chip;
extern "C" {
void *make() { auto c = new VerilatedContext; c->randReset(0); auto m = new Chip{c};
  m->clk = 0; m->rst_n = 0; m->ena = 1; m->ui_in = 0x40; m->uio_in = 0xFF; m->eval(); return m; }
void destroy(void *p) { auto m = static_cast<Chip *>(p); auto c = m->contextp(); delete m; delete c; }
void inputs(void *p, uint32_t rst_n, uint32_t ui, uint32_t uio) { auto m = static_cast<Chip *>(p); m->rst_n = rst_n; m->ui_in = ui; m->uio_in = uio; }
uint32_t outputs(void *p) { auto m = static_cast<Chip *>(p); return m->uo_out | m->uio_out << 8 | m->uio_oe << 16; }
// Up to n half clocks, and stop after the one that changed an output. Returns how many were done.
uint32_t run(void *p, uint32_t n) { auto m = static_cast<Chip *>(p); uint32_t was = outputs(p), k = 0;
  while (k < n) { m->clk = !m->clk; m->eval(); k++; if (outputs(p) != was) break; } return k; }
}
