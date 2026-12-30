// What the page may do with the two Verilated models: `Vone`, the chip alone, and `Vtwo`, two chips on the wires of verify/cable/cable.v.
#include "Vone.h"
#include "Vtwo.h"
#include "verilated.h"

extern "C" {
void *one_make() { Verilated::randReset(0); return new Vone; }
void one_drop(void *p) { delete static_cast<Vone *>(p); }

// Half a clock: the levels of the inputs, then the clock at `clk`. Returns uo, uio and uio's output enables, eight bits each
uint32_t one_edge(void *p, uint32_t ui, uint32_t uio, uint32_t rst_n, uint32_t clk) {
  auto m = static_cast<Vone *>(p);
  m->ena = 1; m->ui_in = ui; m->uio_in = uio; m->rst_n = rst_n; m->clk = clk;
  m->eval();
  return m->uo_out | m->uio_out << 8 | m->uio_oe << 16;
}

void *two_make() { Verilated::randReset(0); return new Vtwo; }
void two_drop(void *p) { delete static_cast<Vtwo *>(p); }
void two_wires(void *p, uint32_t net_a, uint32_t net_b, uint32_t rate, uint32_t stuck) {
  auto m = static_cast<Vtwo *>(p);
  m->net_a = net_a; m->net_b = net_b; m->rate = rate; m->stuck = stuck;
}
// Which chip has no power: 1 the first one, 2 the other
void two_power(void *p, uint32_t off) { static_cast<Vtwo *>(p)->off = off; }
// `n` whole clocks. Every change of the four wires goes to `log` as (clocks so far) * 16 + levels; returns how many there were, `most` at most
uint32_t two_run(void *p, uint32_t n, uint32_t rst_n, uint32_t ui_a, uint32_t ui_b, uint32_t *log, uint32_t most) {
  auto m = static_cast<Vtwo *>(p);
  uint32_t k = 0, last = m->level;
  m->rst_n = rst_n; m->ui_a = ui_a; m->ui_b = ui_b; m->hold_b = 0; m->noise = 0; m->spike = 0;
  for (uint32_t i = 0; i < n; i++) {
    m->clk = 1; m->eval(); m->clk = 0; m->eval();
    if (m->level != last) { last = m->level; if (k < most) log[k++] = i << 4 | last; }
  }
  return k;
}
uint32_t two_out(void *p) { auto m = static_cast<Vtwo *>(p); return m->uo_a | m->uo_b << 8 | m->level << 16; }
}
