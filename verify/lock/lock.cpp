// One chip that is taught, instruction by instruction, with one accident in each run.
//
// Only the byte-engine is here, and of the rest what it can see: words that engine 0 has heard, the checksum unit's verdict, and the memory of engine 1.
// Input: the image, a signed lesson that the chip has learned, forged lessons. Output: for each accident what is in engine 1 afterwards.
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <random>
#include <vector>
typedef uint16_t u16;
typedef std::vector<u16> Words;
static const int GAP = 64;                                      // instructions between two words from the wire

struct Chip {
  u16 mem[512], r[8], reg[256], store[128];
  int pc, Z, Cy, Neg, on, mark, fed, wait, t;
  int n; u16 rx[4];
  bool run[4];
};
struct Fault { int kind = 0, t = -1, a = 0, b = 0; };             // 1 an instruction is left out, 2 a bit of it is wrong once, 3 a bit of a register
static const Words *lesson;

static u16 csr_read(Chip &c, int a, bool side) {
  int e = a >> 5, o = a & 31;
  if (a < 0x80) {
    if (o == 0) return c.run[e];
    if (o == 11) return e ? c.run[e] << 4 : 16 | c.mark << 3 | (c.n > 0) << 5 | c.n << 11;
    if (o == 13) { if (e || !c.n) return 0; u16 v = c.rx[0]; if (side) { c.n--; memmove(c.rx, c.rx + 1, 6); } return v; }
    return c.reg[a];
  }
  if (a == 0x95 || a == 0x96) return c.fed < (int)lesson->size() ? 0x1234 : 0;      // everybody can work out this checksum
  if (a == 0xB0 || a == 0xB1) return 0;                         // (the host is silent)
  return c.reg[a];
}
static void csr_write(Chip &c, int a, u16 v) {
  int e = a >> 5, o = a & 31;
  if (a < 0x80 && o == 0) c.run[e] = v & 1;
  else if (a == 14) c.mark &= ~(v >> 3 & 1);
  else if (a == 0x80) { if (v & 0x200) c.on = 0; if (v & 0x400) c.pc = 0; }
  else c.reg[a] = v;
}
static u16 load(Chip &c, u16 a) {
  if (a < 0x4000) return c.mem[a & 511];
  if (a < 0x8000) return a < 0x4080 && !c.run[a >> 5 & 3] ? c.store[a & 127] : 0;
  return a < 0xC000 ? csr_read(c, a & 255, true) : 0;
}
static void save(Chip &c, u16 a, u16 v) {
  if (a < 0x4000) c.mem[a & 511] = v;
  else if (a < 0x8000) { if (a < 0x4080) c.store[a & 127] = v; }
  else if (a < 0xC000) csr_write(c, a & 255, v);
}
static void begin(Chip &c) { c.mark = 1; c.fed = 0; c.wait = GAP; c.t = 0; }
static void step(Chip &c, const Fault &f) {
  if (c.fed < (int)lesson->size() && --c.wait == 0) { if (c.n < 4) c.rx[c.n++] = (*lesson)[c.fed]; c.fed++; c.wait = GAP; }
  bool hit = f.t == c.t++;
  if (!c.on) return;
  u16 w = c.mem[c.pc & 511];
  if (hit && f.kind == 1) { c.pc = c.pc + 1 & 511; return; }
  if (hit && f.kind == 2) w ^= 1 << f.b;
  if (hit && f.kind == 3) { if (f.a) c.r[f.a] ^= 1 << f.b; else if (f.b == 0) c.Z ^= 1; else if (f.b == 1) c.Cy ^= 1; else if (f.b == 2) c.Neg ^= 1; }
  int op = w >> 12, d = w >> 9 & 7, s = w >> 6 & 7, imm6 = (w & 63) - ((w & 32) << 1), imm8 = w & 255, next = c.pc + 1 & 511, res = 0;
  bool set = false, zn = false; u16 a = c.r[d], b = c.r[s];
  switch (op) {
  case 0: switch (w & 7) {
    case 0: res = a + b; c.Cy = res >> 16 & 1; break;
    case 1: res = a - b; c.Cy = a < b; break;
    case 2: res = a & b; break; case 3: res = a | b; break; case 4: res = a ^ b; break;
    case 5: res = a << (b & 15); break; case 6: res = a >> (b & 15); break; case 7: res = b; }
    set = zn = true; break;
  case 1: res = b + (u16)imm6; c.Cy = res >> 16 & 1; set = zn = true; break;
  case 2: res = imm8; set = true; break;
  case 3: res = imm8 << 8 | (a & 255); set = true; break;
  case 4: res = load(c, b + imm6); set = zn = true; break;
  case 5: save(c, b + imm6, a); break;
  case 6: res = csr_read(c, imm8, true); set = zn = true; break;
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
static Words words() { int n, v; if (scanf("%d", &n) != 1) n = 0; Words w(n); for (auto &x : w) { if (scanf("%d", &v) != 1) v = 0; x = v; } return w; }

int main(int argc, char **argv) {
  int head, some, seed;                                         // words before the program in a lesson; pairs of accidents to try
  if (scanf("%d %d %d", &head, &some, &seed) != 3) return 2;
  Words image = words(), good = words();
  int k; if (scanf("%d", &k) != 1) return 2;
  std::vector<Words> forged; for (int i = 0; i < k; i++) forged.push_back(words());
  auto holds = [&](Chip &c, const Words &w) { int n = w[0] & 255, same = 0; for (int i = 0; i < n; i++) same += c.store[32 + i] == w[head + i]; return same * 4 >= n * 3; };
  Chip c; memset(&c, 0, sizeof c); memcpy(c.mem, image.data(), 2 * image.size()); c.on = 1;
  Fault none;
  auto span = [&](const Words &w) { return (int)w.size() * GAP + 22 * 14 * ((int)w.size() / 2 + 1) * 2 + 1500; };
  lesson = &good; for (int i = 0; i < 300; i++) step(c, none);
  begin(c); while (c.t < span(good)) step(c, none);
  if (!holds(c, good)) { printf("the right lesson was not learned\n"); return 1; }
  std::mt19937 dice(seed);
  Chip old = c;
  // o: the forged program is in engine 1; g: something else has changed there or at the pins
  auto verdict = [&](Chip &e, const Words &w) { return holds(e, w) ? 'o' : memcmp(e.store + 32, old.store + 32, 64) || memcmp(e.reg + 32, old.reg + 32, 64) || memcmp(e.reg + 0x80, old.reg + 0x80, 32) ? 'g' : '-'; };
  auto finish = [&](Chip e, const Fault &f, const Words &w) { int z = span(w); while (e.t < z) step(e, f); return verdict(e, w); };
  for (int i = 0; i < k; i++) {
    const Words &w = forged[i]; lesson = &w;
    Chip s = old; begin(s);
    if (finish(s, none, w) != '-') { printf("%d taken without an accident\n", i); return 1; }
    for (int bit = 0; bit < 16 * (int)image.size(); bit++) {      // a bit of the memory, before the lesson
      Chip e = s; e.mem[bit >> 4] ^= 1 << (bit & 15);
      char v = finish(e, none, w); if (v != '-') printf("%c mem %d %d %d %d\n", v, i, 0, bit >> 4, bit & 15);
    }
    long runs[4] = {0, 0, 0, 0};
    int z = span(w); std::vector<Chip> line;
    for (Chip e = s; e.t < z; step(e, none)) {
      if (some) line.push_back(e);
      auto one = [&](int kind, int a, int b) { Fault f; f.kind = kind; f.t = e.t; f.a = a; f.b = b; runs[kind]++;
        char v = finish(e, f, w); if (v != '-') printf("%c %s %d %d %d %d\n", v, kind == 1 ? "skip" : kind == 2 ? "word" : "reg", i, e.t, e.pc, kind == 3 ? a * 16 + b : b); };
      one(1, 0, 0);
      if (argc > 1) continue;                                    // (only the instructions left out)
      for (int b = 0; b < 16; b++) one(2, 0, b);
      for (int a = 0; a < 8; a++) for (int b = 0; b < (a ? 16 : 3); b++) one(3, a, b);
    }
    for (int j = 0; j < some; j++) {                              // two instructions left out
      int t1 = dice() % line.size(), t2 = dice() % line.size(); if (t1 > t2) std::swap(t1, t2);
      Chip e = line[t1]; Fault f; f.kind = 1; f.t = t1; while (e.t < t2) step(e, f);
      f.t = t2; char v = finish(e, f, w); if (v != '-') printf("%c two %d %d %d %d\n", v, i, t1, line[t1].pc, line[t2].pc);
    }
    printf("runs %d %d %ld %ld %ld %d\n", i, 16 * (int)image.size(), runs[1], runs[2], runs[3], some);
  }
  printf("end\n");
}
