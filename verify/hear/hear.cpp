// Does a listening program hear every message that a device may send?
//
// The sender may choose every bit, shift every edge by up to `jitter`, be off by a constant speed, and begin at any moment, also between two
// clocks. The program runs in a copy of our model of the bit-engine, clock by clock. A node of the search is the engine and the sender together,
// with all times counted from now on, so that a situation that was there before is recognised whenever it comes back. What is found for one
// message therefore holds for any number of them.
//
// Fails if a bit is taken wrongly, too early or twice, or if some are missing when the next message may begin.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_map>
#include <vector>
using std::vector;
typedef int32_t i32;
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint64_t u64;
static const int U = 1024;                                      // parts of a clock

enum { ASYNC, NRZ, MANCH, PWM, PPM, SYNC, SYNC2 };
struct Setup {
  int family, idle, width, size, run, polarity, first;
  double pulse, period, zero, one, mark, delay, jitter;         // clocks
  int flip, restart, wrap_top, wrap_bot, div_int, div_frac, half, dpll, dpll_lane, n;
  u16 code[64];
} P;
static const int REST = 3;                                       // periods of rest that a device leaves between two messages
static double scale = 1;                                        // of all times: the sender's speed
static i32 J, EPS, STEP;

struct Eng { u16 div; u8 pc, delay, x, frac, before, pad; };
struct Edge { i32 at; u8 wires, level; u16 pad; };              // from the base on
struct Node {
  u64 bits;                                                     // chosen and not yet taken, at their places
  Eng e;
  i32 base, rest;                                               // the message's time 0, and when the next one may begin, from now on
  Edge edge[2][3];
  u8 waiting[2], taken, chosen, ones, last, run, wires, gap, done, pad[6];
};
static_assert(sizeof(Node) == 8 + 8 + 8 + 48 + 16, "no holes");

static const char *why = nullptr;

// One clock of the engine, as in model/engine.py, for the instructions that listeners use. Returns 0, or 1 if a bit was taken, in `*got`
static int clock_(Eng &e, int wires, int *got) {
  int tick = e.div <= 1, resync = 0, in = 0;
  u16 w = P.code[e.pc];
  int op = w >> 13, next = e.pc == P.wrap_top ? P.wrap_bot : (e.pc + 1) & 63;
  if (e.delay) {
    if (tick) e.delay--;
  } else if (op == 1) {
    int src = w & 15, lane = w >> 4 & 3, pol = w >> 7 & 1, now = wires >> lane & 1, was = e.before >> lane & 1;
    if (src > 1) { why = "unknown WAIT"; return -1; }
    if (now == pol && (src == 0 || now != was)) { resync = w >> 6 & 1; e.delay = w >> 8 & 7; e.pc = next; }
  } else if (tick) {
    if (op == 0) {
      int c = w >> 8 & 15, yes;
      if (c == 0) yes = 1;
      else if (c == 1) { yes = e.x != 0; if (e.x) e.x--; }
      else if (c == 3) yes = wires >> (w >> 6 & 3) & 1;
      else { why = "unknown JMP"; return -1; }
      e.pc = (yes ^ (w >> 12 & 1)) ? w & 63 : next;
    } else if (op == 5) {
      if (w >> 10 & 7) { why = "unknown LD"; return -1; }
      e.x = w & 255; e.pc = next;
    } else if (op == 3) {
      if (w & 0x30) { why = "unknown IN"; return -1; }
      in = 1; *got = wires >> (w >> 6 & 3) & 1;
      e.delay = w >> 8 & 7; e.pc = next;
    } else if (op == 7 || (op == 6 && (w >> 4 & 15) == 7)) {
      e.delay = w >> 8 & 7; e.pc = next;
    } else { why = "unknown instruction"; return -1; }
  }
  int whole = P.div_int ? P.div_int : 1, again = P.half ? whole >> 1 : whole;
  int edge = P.dpll && ((wires ^ e.before) >> P.dpll_lane & 1);
  if (resync) { e.div = again; e.frac = 0; }
  else if (edge) { e.div = tick ? (P.half ? whole + again : whole) : again; e.frac = 0; }
  else if (tick) { int f = e.frac + P.div_frac; e.div = whole + (f >> 8); e.frac = f & 255; }
  else e.div--;
  e.before = wires;
  return in;
}

static i32 at(double nominal) { return (i32)std::lround(nominal * scale * U); }
static void add(Node &s, int group, double t, int wires, int level) {
  if (s.waiting[group] >= 3) { fprintf(stderr, "too many edges\n"); exit(2); }
  s.edge[group][s.waiting[group]++] = Edge{at(t), (u8)wires, (u8)level, 0};
}
static int bits_a_step() { return P.family == SYNC2 ? 2 : 1; }

// The sender chooses the next bit (or two), and what that puts on the wires. False if it may not choose this
static bool choose(Node &s, int v) {
  int i = s.chosen, a = 1 - P.idle;
  double T = P.period, f = P.pulse;
  switch (P.family) {
  case ASYNC: case NRZ:
    if (P.family == NRZ) {
      if (v == s.last && s.run == P.run) return false;
      s.run = v == s.last ? s.run + 1 : 1;
    }
    if (v != s.last) add(s, 0, (1 + i) * T, 1, v);
    s.last = v;
    break;
  case MANCH: {
    if (i == 0 && v == 0) return false;
    int h = v ^ P.polarity;
    if (1 - h != s.last) add(s, 0, 2 * i * f, 1, 1 - h);
    add(s, 0, (2 * i + 1) * f, 1, h);
    s.last = h;
    break; }
  case PWM:
    add(s, 0, i * T, 1, a);
    add(s, 0, i * T + (v ? P.one : P.zero), 1, P.idle);
    break;
  case PPM: {
    double t = (i + 1) * P.mark + s.ones * P.one + (i - s.ones) * P.zero + (v ? P.one : P.zero);
    s.ones += v;
    add(s, 0, t, 1, a);
    add(s, 0, t + P.mark, 1, P.idle);
    break; }
  default: {
    double t = i / bits_a_step() * 2 * f;
    int level = v & 1 | (v >> 1) << 2;                          // data on W0, the second data wire is W2
    if ((s.last ^ level) & 5) add(s, 1, t + (P.first ? 0 : f) + P.delay, 5, level);
    s.last = level;
    add(s, 0, t + f, 2, a << 1);
    add(s, 0, t + 2 * f, 2, P.idle << 1); }
  }
  for (int k = 0; k < bits_a_step(); k++) s.bits |= (u64)(v >> k & 1) << s.chosen++;
  return true;
}
static void end_(Node &s) {
  s.done = 1;
  if (P.family == ASYNC || P.family == NRZ) { if (s.last != P.idle) add(s, 0, (1 + P.size) * P.period, 1, P.idle); }
  if (P.family == MANCH && s.last != P.idle) add(s, 0, 2 * P.size * P.pulse, 1, P.idle);
}
static double length(const Node &s) {                           // from the base to where a next message may begin
  double t;
  switch (P.family) {
  case ASYNC: return (P.width + 2) * P.period;
  case NRZ: t = (1 + P.size) * P.period; break;
  case MANCH: t = 2 * P.size * P.pulse; break;
  case PWM: t = P.size * P.period; break;
  case PPM: t = (P.size + 1) * P.mark + s.ones * P.one + (P.size - s.ones) * P.zero; break;
  default: t = P.size / bits_a_step() * 2 * P.pulse;
  }
  return t + REST * P.period;
}

struct Hash { size_t operator()(const Node &n) const { u64 h = 1469598103934665603ull; const u64 *p = (const u64 *)&n;
  for (size_t i = 0; i < sizeof(Node) / 8; i++) { h ^= p[i]; h *= 0x9E3779B97F4A7C15ull; h ^= h >> 29; } return h; } };
struct Same { bool operator()(const Node &a, const Node &b) const { return !memcmp(&a, &b, sizeof a); } };

static vector<Node> nodes;
static vector<int> from, clocks;                                // the node before, and clocks since then
static std::unordered_map<Node, int, Hash, Same> seen;
static size_t MOST = 3000000;

static bool keep(const Node &s, int parent, int n) {
  auto r = seen.emplace(s, (int)nodes.size());
  if (r.second) { nodes.push_back(s); from.push_back(parent); clocks.push_back(n); }
  return true;
}
// Choices that cost no time: bits, as long as nobody knows what comes next on the wires
static void spread(Node s, vector<Node> &out) {
  bool wants = !s.gap && !s.done && (P.family >= SYNC ? s.waiting[0] <= 1 : s.waiting[0] == 0);
  if (!wants) { out.push_back(s); return; }
  if (s.chosen >= P.size) { end_(s); out.push_back(s); return; }
  for (int v = 0; v < 1 << bits_a_step(); v++) { Node t = s; if (choose(t, v)) spread(t, out); }
}
static void begin(const Node &s, vector<Node> &out) {           // a first edge is seen in this clock
  Node t = s;
  t.gap = t.done = t.taken = t.chosen = t.ones = t.run = 0; t.bits = 0; t.rest = 0; t.waiting[0] = t.waiting[1] = 0; memset(t.edge, 0, sizeof t.edge);
  t.last = P.idle;
  if (P.family == ASYNC || P.family == NRZ) { t.last = 1 - P.idle; t.run = 1; }
  if (P.family >= SYNC) t.last = s.wires & 5;
  if (P.family == ASYNC || P.family == NRZ) add(t, 0, 0, 1, 1 - P.idle);
  if (P.family == PPM) { add(t, 0, 0, 1, 1 - P.idle); add(t, 0, P.mark, 1, P.idle); }
  vector<Node> all;
  if (t.waiting[0]) all.push_back(t); else spread(t, all);
  for (Node &u : all) {
    // the first edge that is seen: now. Its true moment is within the last clock, its proper one up to J away from that
    int g = u.waiting[1] && u.edge[1][0].at < u.edge[0][0].at;
    i32 first = u.edge[g][0].at;
    for (i32 b = -U - J - first + STEP / 2; b < J - first + STEP; b += STEP) {
      if (b < s.rest - STEP) continue;
      Node w = u;
      w.base = b;
      out.push_back(w);
    }
  }
}
static void take(Node &s, int g) {
  Edge d = s.edge[g][0];
  s.wires = s.wires & ~d.wires | d.level;
  s.edge[g][0] = s.edge[g][1]; s.edge[g][1] = s.edge[g][2]; s.edge[g][2] = Edge{0, 0, 0, 0};
  s.waiting[g]--;
}

static int bad = -1; static const char *what = ""; static int late;

// All the edges that may be seen in the clock that comes now, in every combination
static void edges(Node s, int g, vector<Node> &out) {
  if (g == 2) { spread(s, out); return; }
  if (s.waiting[g]) {
    i32 t = s.base + s.edge[g][0].at;
    bool may = t - J - EPS <= 0, must = t + J + EPS <= 0;       // seen now if it was in the last clock
    if (may) { Node u = s; take(u, g); vector<Node> v; spread(u, v); for (Node &x : v) edges(x, g, out); }
    if (must) return;
  }
  edges(s, g + 1, out);
}
static bool free_(const Node &s) {                               // nothing to choose in the clock that comes
  if (s.gap) return s.rest > J + U + STEP;
  for (int g = 0; g < 2; g++) if (s.waiting[g] && s.base + s.edge[g][0].at - J - EPS <= 0) return false;
  return !(!s.done && s.waiting[0] == 0);
}
// After the choices: the clock itself. 0 fine, 1 failed
static int run(Node &s) {
  int got, r = clock_(s.e, s.wires, &got);
  if (r < 0) { what = why; return 1; }
  if (r && !(s.taken >= P.size && P.restart)) {                 // (who starts the program anew throws away what came after the last bit)
    if (s.taken >= P.size) { what = "a bit too many"; return 1; }
    if (s.taken >= s.chosen) { what = "a bit too early"; return 1; }
    if ((got ^ P.flip) != (int)(s.bits >> s.taken & 1)) {
      static char text[60];
      snprintf(text, sizeof text, "bit %d is %d, not %d", s.taken, (int)(s.bits >> s.taken & 1), got ^ P.flip); what = text; return 1; }
    s.bits &= ~(1ull << s.taken); s.taken++;
  }
  if (!s.gap && s.done && !s.waiting[0] && !s.waiting[1]) {
    s.gap = 1; s.rest = s.base + at(length(s)); s.base = 0; s.ones = s.last = s.run = 0;
  }
  if (s.gap == 1 && s.taken == P.size && P.restart) { u8 b = s.e.before; memset(&s.e, 0, sizeof s.e); s.e.div = 1; s.e.before = b; s.gap = 2; }
  if (s.gap) s.rest = std::max(s.rest - U, -J - U - STEP - at(3 * P.pulse)); else s.base -= U;
  return 0;
}

static int search(double speed) {
  scale = speed; nodes.clear(); from.clear(); clocks.clear(); seen.clear(); bad = -1; what = "";
  Node s; memset(&s, 0, sizeof s);
  s.e.div = 1; s.gap = 1; s.taken = s.chosen = P.size;
  s.wires = P.family >= SYNC ? P.idle << 1 : P.idle;
  s.e.before = s.wires; s.rest = 1 << 28;
  for (int i = 0; i < 6000; i++) { int g; if (clock_(s.e, s.wires, &g)) { what = why ? why : "takes a bit at rest"; return 1; } }
  s.rest = 0;
  keep(s, -1, 0);
  vector<Node> out;
  for (size_t i = 0; i < nodes.size(); i++) {
    if (nodes.size() > MOST) { what = "too many situations"; return 2; }
    out.clear();
    Node n = nodes[i];
    if (n.gap) {
      if (n.rest <= J + U && n.taken != P.size) { bad = i; what = "bits missing"; late = 0; return 1; }
      if (n.rest <= J + STEP) { vector<Node> v; begin(n, v); for (Node &x : v) { take(x, x.waiting[1] && x.edge[1][0].at < x.edge[0][0].at); vector<Node> y; spread(x, y); out.insert(out.end(), y.begin(), y.end()); } }
      out.push_back(n);
    } else edges(n, 0, out);
    for (Node &x : out) {
      int k = 1;
      if (run(x)) { bad = i; late = k; nodes.push_back(x); from.push_back(i); clocks.push_back(k); return 1; }
      while (free_(x)) { k++; if (run(x)) { bad = i; late = k; nodes.push_back(x); from.push_back(i); clocks.push_back(k); return 1; }
        if (k > 1 << 22) { what = "stands still"; return 2; } }
      keep(x, i, k);
    }
  }
  return 0;
}

static void show(int last) {                                      // how the search got there
  vector<int> path;
  for (int i = last; i >= 0; i = from[i]) path.push_back(i);
  std::reverse(path.begin(), path.end());
  for (int i : path) { const Node &s = nodes[i];
    printf("%d %d %d %d %d %d %d %d %d %d\n", clocks[i], s.wires, s.taken, s.chosen, s.gap, s.e.pc, s.e.delay, s.e.x, s.e.div, s.e.frac); }
}

int main(int argc, char **argv) {
  double lo, hi; int speeds, probe;
  if (scanf("%d %d %d %d %d %d %d", &P.family, &P.idle, &P.width, &P.size, &P.run, &P.polarity, &P.first) != 7) return 2;
  if (scanf("%lf %lf %lf %lf %lf %lf %lf", &P.pulse, &P.period, &P.zero, &P.one, &P.mark, &P.delay, &P.jitter) != 7) return 2;
  if (scanf("%d %d %d %d %d %d %d %d %d %d", &P.flip, &P.restart, &P.wrap_top, &P.wrap_bot, &P.div_int, &P.div_frac, &P.half, &P.dpll, &P.dpll_lane, &P.n) != 10) return 2;
  for (int i = 0; i < 64; i++) P.code[i] = 0xE000;
  for (int i = 0; i < P.n; i++) { int w; if (scanf("%d", &w) != 1) return 2; P.code[i] = w; }
  if (scanf("%lf %lf %d %d", &lo, &hi, &speeds, &probe) != 4) return 2;
  if (P.family == ASYNC) P.size = P.width;
  J = (i32)std::lround(P.jitter * U);
  STEP = std::max(U / 8, J / 8); EPS = STEP / 2;
  size_t most = 0, sum = 0;
  vector<int> order;                                            // the ends first, then what is between
  for (int k = 0; k < speeds; k++) order.push_back(k % 2 ? speeds - 1 - k / 2 : k / 2);
  for (int k : order) {
    double off = speeds > 1 ? lo + (hi - lo) * k / (speeds - 1) : lo;
    int r = search(1 / (1 + off));
    most = std::max(most, nodes.size()); sum += nodes.size();
    if (r) {
      printf("%s|%s|%.4f|%zu\n", r == 1 ? "refuted" : "unknown", what, off, sum);
      if (r == 1 && bad >= 0) show(late ? (int)nodes.size() - 1 : bad);
      return 0;
    }
  }
  printf("proved||%.4f|%zu\n", speeds > 1 ? lo + (hi - lo) * order.back() / (speeds - 1) : lo, sum);
  if (probe) { srand(probe); show(((u64)rand() << 16 ^ rand()) % nodes.size()); }     // any situation, to be compared with the golden model
}
