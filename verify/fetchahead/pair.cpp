// usage: pair SEED PROGRAMS CLOCKS [slow]. slow: fetching ahead is off, and both must do the same on every clock.
// Prints one line of totals, or the first difference and exits 1.
#include "Vpair.h"
#include "verilated.h"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <random>
double sc_time_stamp() { return 0; }
typedef std::array<unsigned, 8> Row;  // kind + 5 words of state, or kind + address/data
int main(int argc, char **argv) {
  unsigned long seed = strtoul(argv[1], 0, 0); int programs = atoi(argv[2]), clocks = atoi(argv[3]);
  std::mt19937_64 R(seed); auto rnd = [&](unsigned n) { return (unsigned)(R() % n); };
  bool slow = argc > 4; Vpair d; d.fast = !slow; long n0 = 0, n1 = 0, compared = 0, patched = 0, taken = 0;
  auto tick = [&] { d.clk = 0; d.eval(); d.clk = 1; d.eval(); };
  for (int p = 0; p < programs; p++) {
    d.rst = 1; d.run0 = d.run1 = 0; d.stall0 = d.stall1 = 0; d.load = 1;
    int style = rnd(3);
    for (int a = 0; a < 512; a++) {
      unsigned w = rnd(65536); if (style && a < 32 && !rnd(3)) w = 0x5000 | rnd(4096); if (a > 31 && style && !rnd(8)) w = 0x9000 | rnd(32); unsigned op = w >> 12;
      if (style && op == 5) w = (w & 0xE00) | (rnd(4) ? rnd(7) << 6 | rnd(64) : ((a + rnd(5)) & 31));  // stores into the code just ahead
      if (style && op == 8 && rnd(2)) w = 0x8000 | rnd(7) << 8 | ((rnd(24) - 12) & 255);     // short branches
      if (style == 2 && op == 10) w = 0x9000 | rnd(8) << 9 | rnd(512);
      if (op == 15 && rnd(4)) w = 0xF000;
      d.la = a; d.ld = w; tick();
    }
    d.load = 0; tick(); d.rst = 0;
    unsigned s0 = rnd(3) * 30, s1 = rnd(3) * 30, stop = rnd(2) ? 0 : 3;
    std::deque<Row> q0, q1; int off0 = 2, off1 = 2;
    for (int t = 0; t < clocks; t++) {
      d.clk = 0;
      d.stall0 = rnd(100) < s0; d.stall1 = rnd(100) < s1;
      if (off0) off0--; else if (rnd(100) < stop) off0 = 1 + rnd(12);
      if (off1) off1--; else if (rnd(100) < stop) off1 = 1 + rnd(12);
      if (slow && d.h0) off0 = 2 + rnd(5); else if (d.h0) off0 = 1 + rnd(6);
      if (d.h1) off1 = 1 + rnd(6);
      d.run0 = !off0; d.run1 = !off1;
      d.ev0 = rnd(4) ? 0 : rnd(256); d.ev1 = rnd(4) ? 0 : rnd(256);
      if (slow) { d.stall1 = d.stall0; off1 = off0; d.run1 = d.run0; d.ev1 = d.ev0; }
      d.eval();
      if (slow && d.apart) { printf("APART seed %lu program %d clock %d\n", seed, p, t); return 1; }
      if (d.put0) q0.push_back({1, d.w0}); if (d.put1) q1.push_back({1, d.w1});
      if (d.ran0) { n0++; q0.push_back({2, d.was0[0], d.was0[1], d.was0[2], d.was0[3], d.was0[4]}); }
      if (d.ran1) { n1++; q1.push_back({2, d.was1[0], d.was1[1], d.was1[2], d.was1[3], d.was1[4]}); }
      while (!q0.empty() && !q1.empty()) {
        if (q0.front() != q1.front()) {
          printf("DIFFER seed %lu program %d clock %d after %ld\n", seed, p, t, compared);
          for (auto &q : {q0.front(), q1.front()}) { for (unsigned x : q) printf(" %08x", x); printf("\n"); }
          return 1;
        }
        compared++; if (q0.front()[0] == 1 && q0.front()[1] >> 30 == 0) patched++;
        q0.pop_front(); q1.pop_front();
      }
      d.clk = 1; d.eval();
    }
  }
  printf("same: %ld steps compared, %ld stores to memory; instructions run old %ld new %ld (%.2f times)\n", compared, patched, n0, n1, (double)n1 / n0);
}
