// Runs the circuit that faults.py writes in place of the line "// CIRCUIT".  faults VECTORS FAULTS OUT [SEED of the power-up contents, 0: zeros] [PINS]
// Compiled with -DSLOW an output is not stuck but late: "1" (0: "0") in FAULTS means that it becomes 0 (1) a whole clock too late.
// With PINS (uo, and uio times 256) only these pins count, and uio_in is what the vectors say also where the chip drives.
#include <immintrin.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <utility>
#include <vector>
typedef uint64_t V __attribute__((vector_size(64)));            // one bit for each of 512 chips
static const V ZERO = {}, ONE = ~ZERO;
#ifdef SLOW
#define HELD(o) now[o]                                          // what a latch or the memory holds, whatever its output says
#define FAULT(x, o) late(x, o)
#else
#define HELD(o) v[o]
#define FAULT(x, o) ((x) & A[o]) | B[o]
#endif
// CIRCUIT
static uint8_t dirty[NC], faulty[NC];
static uint16_t mem[512][512];
static V next_[NF];

static inline bool any(V x) { return _mm512_test_epi64_mask((__m512i)x, (__m512i)x); }
static inline V all(int b) { return b ? ONE : ZERO; }
static inline V get(int b) { return b >= 0 ? v[b] : b == -1 ? ONE : ZERO; }
static inline V stuck(V x, int b) { return FAULT(x, b); }
static inline void put(int b, V x) { if (b >= 0) v[b] = x; }
#define MARK(table, k) for (int z = table##_s[k]; z < table##_s[(k) + 1]; z++) dirty[table##_t[z]] = 1

static void settle(int chunks, bool every) {
  MARK(near_pin, 0);
  for (int k = 0; k < chunks; k++) {
    if (!dirty[k] && !every) continue;
    dirty[k] = 0;
    if (any((faulty[k] ? bad : good)[k]())) { MARK(near_gate, k); if (every) dirty[k] = 1; }
  }
}

static void spread(V x, int bit, uint16_t *to) {
  for (int w = 0; w < 8; w++)
    for (uint64_t q = x[w]; q; q &= q - 1) to[w * 64 + __builtin_ctzll(q)] |= 1 << bit;
}

static void ram() {
  V on = get(A_MEN[0]), wr = get(A_WEN[0]), rd = get(A_REN[0]) & on, q[16] = {};
#ifndef SLOW
  if (!any(on)) return;
#endif
  static uint16_t addr[512], data[512], mask[512];
  memset(addr, 0, sizeof addr); memset(data, 0, sizeof data); memset(mask, 0, sizeof mask);
  for (int i = 0; i < 9; i++) spread(get(A_ADDR[i]), i, addr);
  for (int i = 0; i < 16 && any(wr); i++) { spread(get(A_DIN[i]), i, data); spread(get(A_BM[i]), i, mask); }
  for (int l = 0; l < 512; l++) {
    int w = l >> 6; uint64_t b = 1ull << (l & 63);
    if (!(on[w] & b)) continue;
    uint16_t &m = mem[l][addr[l]], old = m;
    if (wr[w] & b) m = (data[l] & mask[l]) | (m & ~mask[l]);
    if (rd[w] & b) for (int i = 0; i < 16; i++) if (old >> i & 1) q[i][w] |= b;
  }
  for (int i = 0; i < 16; i++) if (int o = A_DOUT[i]; o >= 0) v[o] = stuck((HELD(o) & ~rd) | (q[i] & rd), o);
  MARK(near_ram, 0);
}

static void edge() {
  for (int k = 0; k < NF; k++) next_[k] = get(flop[k][0]) & get(flop[k][3]);
  ram();
  for (int k = 0; k < NF; k++) {
    int q = flop[k][1]; V n = stuck(next_[k], q);
#ifdef SLOW
    was[q] = next_[k];
#endif
   
    if (any(n ^ v[q])) { v[q] = n; MARK(near_flop, k); }
  }
}

struct Clock { uint8_t ui, outside, flag, uo, out, oe; };        // as record.py writes them
static int first(const int *p, const int *en) { int r = 0; for (int i = 0; i < 8; i++) r |= (get(p[i])[0] & (en ? get(en[i])[0] : 1) & 1) << i; return r; }

int main(int n_arg, char **arg) {
  std::vector<Clock> clocks; std::vector<std::pair<int, int>> faults;
  FILE *f = fopen(arg[1], "rb"); for (Clock c; fread(&c, 6, 1, f) == 1;) clocks.push_back(c); fclose(f);
  f = fopen(arg[2], "r"); for (int a, b; fscanf(f, "%d %d", &a, &b) == 2;) faults.push_back({a, b}); fclose(f);
  int kinds = 2; for (auto &c : clocks) if (c.flag >> 1 > kinds) kinds = c.flag >> 1;
  FILE *out = fopen(arg[3], "w"); unsigned seed = n_arg > 4 ? atoi(arg[4]) : 0, pins = n_arg > 5 ? atoi(arg[5]) : 0;
  for (size_t at = 0; at < faults.size(); at += 511) {
    int n = faults.size() - at < 511 ? faults.size() - at : 511;
    srand(seed);
    for (int b = 0; b < NB; b++) { A[b] = ONE; B[b] = ZERO; v[b] = all(seed && (rand() >> 7 & 1)); }
    for (int a = 0; a < 512; a++) { int x = seed ? rand() : 0; for (int l = 0; l < 512; l++) mem[l][a] = x; }
#ifdef SLOW
    memcpy(now, v, sizeof v); memcpy(was, v, sizeof v);
#endif
    memset(dirty, 1, sizeof dirty); memset(faulty, 0, sizeof faulty);
    for (int l = 1; l <= n; l++) {
      auto [b, x] = faults[at + l - 1];
      if (x) B[b][l >> 6] |= 1ull << (l & 63); else A[b][l >> 6] &= ~(1ull << (l & 63));
      if (b >= NF && (b - NF) / 64 < NC) faulty[(b - NF) / 64] = 1;
    }
    static long when[512][128]; memset(when, -1, sizeof when);
    int since = 0; bool told = false;
    for (size_t t = 0; t < clocks.size(); t++) {
      const Clock &c = clocks[t]; V wrong = ZERO;
      since = c.flag & 1 ? since + 1 : 0;
      for (int i = 0; i < 8; i++) {
        V o = get(p_uio_out[i]), e = get(p_uio_oe[i]), u = get(p_uo_out[i]); o &= e;
        put(p_uio_in[i], pins ? all(c.outside >> i & 1) : o | (all(c.outside >> i & 1) & ~e)); put(p_ui_in[i], all(c.ui >> i & 1));
        if (!pins || pins >> 8 >> i & 1) wrong |= (o ^ all(o[0] & 1)) | (e ^ all(e[0] & 1));
        if (!pins || pins >> i & 1) wrong |= u ^ all(u[0] & 1);
      }
      put(p_rst_n[0], all(c.flag & 1)); put(p_ena[0], ONE);
      if (since >= 4) {                                         // the reset has come through
        if (!told && (first(p_uo_out, 0) != c.uo || first(p_uio_out, p_uio_oe) != c.out || first(p_uio_oe, 0) != c.oe)) {
          fprintf(stderr, "the whole chip differs from the Verilog on clock %zu\n", t); told = true;
        }
        V miso = get(p_uo_out[7]); miso ^= all(miso[0] & 1);
        int how = c.flag >> 1;
        if (any(wrong)) for (int l = 1; l <= n; l++) {
          if (when[l][0] < 0 && wrong[l >> 6] >> (l & 63) & 1) when[l][0] = t;
          if (how && when[l][how] < 0 && miso[l >> 6] >> (l & 63) & 1) when[l][how] = t;
        }
      }
      settle(NC, false); edge();
#ifdef SLOW
      for (int l = 1; l <= n; l++) if (int b = faults[at + l - 1].first; b >= NF && any(was[b] ^ now[b])) { was[b] = now[b]; if ((b - NF) / 64 < NC) dirty[(b - NF) / 64] = 1; }
#endif
      put(p_clk[0], ONE); settle(HIGH, true); put(p_clk[0], ZERO); settle(NC, false);
    }
    for (int l = 1; l <= n; l++) {
      fprintf(out, "%d %d", faults[at + l - 1].first, faults[at + l - 1].second);
      for (int k = 0; k <= kinds; k++) fprintf(out, " %ld", when[l][k]);
      fprintf(out, "\n");
    }
  }
  fclose(out);
}
