// A ring of chips, instruction by instruction, fast enough to turn over EVERY bit of the program at many moments.
//
// What is left out: the work of engines 1 and 2 (no messages come), and the shape of the wires: a message of engine 0 arrives word by word at the
// right time. The byte-engine runs the very words of the image, and what arrives is written into the memory of the next chip.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
typedef uint16_t u16;
typedef int64_t i64;
static int N = 3, FIXED, VARS, PULL, BEGIN;
static const int BITS = 12;                                     // clocks of a bit on the wires between two chips

struct Chip {
  u16 mem[512], r[8], reg[256], store[128];
  int pc, Z, Cy, Neg, on, bell[4], begun;
  bool run[4];
  std::vector<u16> tx, rx;                                      // the queues of engine 0
  u16 words[10]; int got; i64 next; bool sending;
  i64 now;
  void start() { memset(this->mem, 0, sizeof mem); memset(r, 0, sizeof r); memset(reg, 0, sizeof reg); memset(store, 0, sizeof store);
    pc = Z = Cy = Neg = on = 0; begun = 0; memset(bell, 0, sizeof bell); memset(run, 0, sizeof run); tx.clear(); rx.clear(); got = 0; next = 0; sending = false; now = 0; }
};
static std::vector<Chip> ring;

static u16 csr_read(Chip &c, int a, bool side) {
  int e = a >> 5, o = a & 31;
  if (a < 0x80) {
    if (o == 0) return c.run[e];
    if (o == 11) return c.bell[e] << 7 | (e ? c.run[e] << 4 : c.run[0] << 4 | !c.rx.empty() << 5 | (c.tx.size() > 3) << 6 | c.tx.size() << 8 | c.rx.size() << 11);
    if (o == 13) { if (e || c.rx.empty()) return 0; u16 v = c.rx[0]; if (side) c.rx.erase(c.rx.begin()); return v; }
    if (o >= 1 && o <= 10) return c.reg[a];
    return 0;
  }
  if (a == 0x80) return c.run[0] | c.run[1] << 1 | c.run[2] << 2 | c.run[3] << 3 | c.on << 8;
  if (a == 0x81) return 0xC401;
  return c.reg[a];
}
static void go(Chip &c, int e) {
  c.run[e] = true;
  if (c.store[32 * e] == PULL) { if (!e) c.tx.clear(); return; }
  if (!e) { c.got = 0; c.sending = true; c.next = c.now + 16 * BITS; }
}
static void csr_write(Chip &c, int a, u16 v) {
  int e = a >> 5, o = a & 31;
  if (a < 0x80) {
    if (o == 0) { if (v & 1) go(c, e); else { c.run[e] = false; if (!e) c.sending = false; } }
    else if (o == 12) { if (!e && c.tx.size() < 4) c.tx.push_back(v); }
    else if (o == 14) c.bell[e] = (c.bell[e] | v >> 8 & 1) & ~(v >> 9 & 1);
    else c.reg[a] = v;
  } else if (a == 0x80) {
    for (int k = 0; k < 4; k++) { if (v >> k & 1) go(c, k); if (v >> (4 + k) & 1) { c.run[k] = false; if (!k) c.sending = false; } }
    if (v & 0x100) c.on = 1;
    if (v & 0x200) c.on = 0;
    if (v & 0x400) c.pc = 0;
  } else if (a != 0x81) c.reg[a] = v;
}
static u16 load(Chip &c, u16 a, bool side) {
  if (a < 0x4000) return c.mem[a & 511];
  if (a < 0x8000) return a < 0x4080 && !c.run[a >> 5 & 3] ? c.store[a & 127] : 0;
  return a < 0xC000 ? csr_read(c, a & 255, side) : 0;
}
static void save(Chip &c, u16 a, u16 v) {
  if (a < 0x4000) c.mem[a & 511] = v;
  else if (a < 0x8000) { if (a < 0x4080) c.store[a & 127] = v; }
  else if (a < 0xC000) csr_write(c, a & 255, v);
}
static void hand(Chip &c, Chip &to) {                           // what engine 0 has done until now
  while (c.sending && c.next <= c.now) {
    if (c.tx.empty()) { c.next = c.now + BITS; return; }
    u16 w = c.tx[0]; c.tx.erase(c.tx.begin());
    c.words[c.got++] = w;
    int cmd = c.words[0] & 255;
    if (c.got > 2 && cmd == 2) { to.now = to.now > c.now ? to.now : to.now; save(to, c.words[1] + c.got - 3, w); }
    c.next += 16 * BITS;
    if (c.got == 10) {
      c.sending = false; c.run[0] = false;
      u16 a = c.words[1], back = 0;
      if (cmd == 3) back = load(to, a + 6, a + 6 == a) << 8 | load(to, a + 7, false) >> 8;
      if (c.rx.size() < 4) c.rx.push_back(back);
    }
  }
}
static void step(Chip &c) {
  if (!c.on) { c.now += 64; return; }
  u16 w = c.mem[c.pc & 511];
  int op = w >> 12, d = w >> 9 & 7, s = w >> 6 & 7, imm6 = (w & 63) - ((w & 32) << 1), imm8 = w & 255, next = c.pc + 1 & 511, res = 0;
  c.begun += c.pc == BEGIN;
  bool set = false, zn = false; u16 a = c.r[d], b = c.r[s];
  c.now += 4;
  switch (op) {
  case 0: switch (w & 7) {
    case 0: res = a + b; c.Cy = res >> 16 & 1; break;
    case 1: res = a - b; c.Cy = a < b; break;
    case 2: res = a & b; break; case 3: res = a | b; break; case 4: res = a ^ b; break;
    case 5: res = b & 15 ? a << (b & 15) : a; break; case 6: res = a >> (b & 15); break; case 7: res = b; }
    set = zn = true; break;
  case 1: res = b + (u16)imm6; c.Cy = res >> 16 & 1; set = zn = true; break;
  case 2: res = imm8; set = true; break;
  case 3: res = imm8 << 8 | (a & 255); set = true; break;
  case 4: res = load(c, b + imm6, true); set = zn = true; c.now += 2; break;
  case 5: save(c, b + imm6, a); break;
  case 6: res = csr_read(c, imm8, true); set = zn = true; c.now += 2; break;
  case 7: csr_write(c, imm8, a); break;
  case 8: { int k = w >> 8 & 15; bool y = k == 0 ? true : k == 1 ? c.Z : k == 2 ? !c.Z : k == 3 ? c.Cy : k == 4 ? !c.Cy : k == 5 ? c.Neg : k == 6 ? !c.Neg : false;
    if (y) next = next + (int8_t)imm8 & 511; break; }
  case 9: res = next; set = true; next = w & 511; break;
  case 10: next = b & 511; break;
  case 11: break;                                               // (nobody uses it)
  case 12: res = a - imm8; c.Cy = a < imm8; zn = true; break;
  case 13: res = a & imm8; set = zn = true; break;
  case 14: res = w >> 4 & 1 ? a >> (w & 15) : a << (w & 15); set = zn = true; break;
  case 15: if (w & 1) c.on = 0;
  }
  res &= 0xFFFF;
  if (zn) { c.Z = !res; c.Neg = res >> 15; }
  if (set && d) c.r[d] = res;
  c.pc = next;
}
static void until(i64 t) {
  for (;;) {
    int k = 0;
    for (int i = 1; i < N; i++) if (ring[i].now < ring[k].now) k = i;
    if (ring[k].now >= t) return;
    step(ring[k]);
    hand(ring[k], ring[(k + 1) % N]);
  }
}

int main(int argc, char **argv) {                               // image words from standard input
  int first, last, moments, rounds, seed;
  if (scanf("%d %d %d %d %d %d %d %d %d %d", &N, &FIXED, &VARS, &PULL, &BEGIN, &first, &last, &moments, &rounds, &seed) != 10) return 2;
  std::vector<u16> image(FIXED);
  for (auto &w : image) { int v; if (scanf("%d", &v) != 1) return 2; w = v; }
  ring.resize(N);
  for (auto &c : ring) c.start();
  memcpy(ring[0].mem, image.data(), 2 * FIXED);
  ring[0].on = 1;
  auto well = [&](int k) { return !memcmp(ring[k].mem, image.data(), 2 * FIXED); };
  i64 t = 3000000;
  until(t);
  for (int k = 0; k < N; k++) if (!well(k) || !ring[k].on) { printf("chip %d never came to life\n", k); return 1; }
  std::vector<u16> beats(N);
  srand(seed);
  const i64 ROUND = 130000;
  std::vector<std::vector<Chip>> begin;                         // where the chips are in their rounds, compared with each other, is different at every moment
  auto fresh = ring;
  for (int m = 0; m < moments; m++) {
    ring = fresh;
    if (m) for (auto &c : ring) c.now += rand() % ROUND;
    until(t + 4 * ROUND);
    begin.push_back(ring);
  }
  t += 4 * ROUND;
  printf("alive\n");
  for (int bit = first; bit < last; bit++) for (int m = 0; m < moments; m++) {
    ring = begin[m];
    i64 when = t + (rand() % 1000) * ROUND / 1000;
    until(when);
    ring[1].mem[bit >> 4] ^= 1 << (bit & 15);
    int healed = -1;
    for (int r = 1; r <= rounds && healed < 0; r++) {
      for (int k = 0; k < N; k++) { beats[k] = ring[k].mem[VARS + 6]; ring[k].begun = 0; }
      until(when + r * ROUND);
      bool ok = true;
      for (int k = 0; k < N; k++) ok = ok && well(k) && ring[k].on && ring[k].mem[VARS + 6] != beats[k] && !ring[k].begun;
      if (ok) healed = r;
    }
    if (healed < 0) {
      int hurt = 0; for (int k = 0; k < N; k++) hurt += !well(k);
      printf("%d %d %d %d %d\n", bit >> 4, bit & 15, m, hurt, ring[0].mem[bit >> 4]);
      }
  }
  printf("end\n");
}
