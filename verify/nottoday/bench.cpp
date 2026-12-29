// NOT TODAY: the chip between a computer and a device, and a hand that breaks the device at any chosen moment.
//
//   bench IMAGE SCRIPT key=value...       see campaign.py for the files
//
// The chip runs once up to each moment of the kill list; there the process forks, the child breaks the device
// and carries on to the end of the script. One line per run on stdout:
//   kill clock kind | what the computer saw | the device's registers | power cycles, clocks, longest stretch, SAVES
#include HEADER
#include "verilated.h"
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <string>
#include <vector>
#include <sys/wait.h>
#include <unistd.h>
using std::string; using std::vector;
typedef long long ll;

static std::map<string, ll> opt;
static ll O(const char *k, ll d) { auto i = opt.find(k); return i == opt.end() ? d : i->second; }

static uint32_t mix(uint32_t x) { x ^= x >> 16; x *= 0x7feb352d; x ^= x >> 15; x *= 0x846ca68b; return x ^ x >> 16; }
static uint32_t hash(uint32_t a, uint32_t b) { return mix(mix(a + 0x9e3779b9) ^ b * 0x01000193u); }

// ---- an open-drain wire: falls at once, rises slowly
struct Wire { bool level = true; int up = 0, slow = 18;
  void drive(bool low) { if (low) { level = false; up = 0; } else if (!level && ++up >= slow) level = true; } };

// ---- the device: 128 registers at one address that count up, or one of the odd ones
enum { REGS = 0, BANKS = 1, BARE = 2, MOTION = 3 };
enum { NONE = 0, POWER = 1, AMNESIA = 2, SDA_LOW = 3, SCL_LOW = 4, STUBBORN = 5, DEAF = 6, LATCHUP = 7, KINDS = 8 };
struct Device {
  int type, addr, creg; uint32_t seed; bool counts; ll boot, amnesia_boot; int resetreg, resetval;
  uint8_t reg[512]; int bank = 0; bool open_ = false;
  // bus
  bool ps = true, pc = true, sda = false, scl = false; int bit = 0, sh = 0, state = 0; bool rd = false, first = false; int ptr = 0;
  int out = 0; int hold = 0; bool nextsda = false; int nack_from = -1; int stretch = 0, stretching = 0;
  // health
  int sick = NONE; int cycles = 0, need = 1; bool powered = false; ll alive_at = -1; ll dark = 0; ll reads = 0;
  ll busy_until = 0, busy = 0;
  // MOTION behaves like a common motion sensor: it wakes up asleep (6B = 40) and then measures nothing but zeros
  uint8_t def(int i) { if (type == MOTION) return i == 0x6B ? 0x40 : i == 0x75 ? 0x68 : 0; return hash(seed, i) >> 3; }
  void init() { pending = false; for (int i = 0; i < 512; i++) reg[i] = def(i); ptr = 0; bank = 0; open_ = false; state = 0; sda = scl = false; hold = 0; stretching = 0; busy_until = 0; }
  // registers from 0x40 on are measurements: they depend on every setting
  uint8_t look(int i) {
    if (type == MOTION) { if (i < 0x3B || i > 0x48) return reg[i]; if (reg[0x6B] & 0x40) return 0;
      return hash(hash(hash(hash(seed, reg[0x19]), reg[0x1A]), reg[0x1B]), reg[0x1C] * 256 + i); } if (type != REGS || i < 0x40) return reg[i];
    uint32_t h = seed; for (int k = 0; k < 0x40; k++) h = hash(h, reg[k]); return hash(h, i); }
  void store(int v, ll now) {
    if (type == REGS || type == MOTION) { if (type == MOTION ? (ptr < 0x3B || ptr > 0x48) && ptr != 0x75 : ptr < 0x40) reg[ptr] = v; if (ptr == resetreg && v == resetval) { pending = true; return; } ptr = (ptr + 1) & 127; }
    else if (type == BANKS) { // 0: bank select, 1: key, 2..15 settings of the bank, and only after the right key
      if (ptr == 0) bank = v & 7; else if (ptr == 1) open_ = v == 0x5A; else if (ptr >= 0x70) reg[128 + ptr] = v; else if (open_ && ptr < 16) reg[bank * 16 + ptr] = v;
      ptr = (ptr + 1) & 127; }
    else { reg[0] = v; } }
  uint8_t give() { uint8_t v;
    if (type == REGS || type == MOTION) v = look(ptr); else if (type == BANKS) v = ptr == 0 ? bank : ptr == 1 ? open_ : ptr < 16 ? reg[bank * 16 + ptr] : ptr >= 0x70 ? reg[128 + ptr] : hash(seed, ptr);
    else v = hash(reg[0], bit * 0 + reads++ % 2);
    ptr = (ptr + 1) & 127; return v; }
  bool acks(int n) { return nack_from < 0 || n < nack_from; }
  int count = 0; bool pending = false;       // its own reset command: acknowledged, then carried out
  void clock(bool s, bool c, bool power, ll now) {
    // power: off counts only when nothing feeds the device through its bus lines
    if (!power && !s && !c) dark++; else dark = 0;
    if (!power) { sda = scl = false; if (sick != SDA_LOW && sick != SCL_LOW) alive_at = -1; if (dark > 600) { sda = scl = false; } }
    if (dark == 600) { cycles++; powered = false; if (sick && --need <= 0) sick = NONE; }
    if (power && !powered) { powered = true; init(); alive_at = now + boot; if (sick) alive_at = -1; }
    if (sick == SDA_LOW) { sda = power; ps = s; pc = c; return; }
    if (sick == SCL_LOW) { scl = power; ps = s; pc = c; return; }
    if (sick || alive_at < 0 || now < alive_at) { sda = scl = false; ps = s; pc = c; state = 0; return; }
    if (hold && !--hold) sda = nextsda;
    if (stretching && !--stretching) scl = false;
    if (ps && !s && c && pc) { state = 1; bit = 0; sh = 0; first = true; rd = false; hold = 0; sda = false; }        // START
    else if (!ps && s && c && pc) { if (state > 1 && !rd && busy && count) busy_until = now + busy; state = 0; hold = 0; sda = false; }  // STOP
    else if (state && !pc && c) { if (state != 3) { if (bit < 8) sh = sh << 1 | s; } if (state == 3 && bit == 8) { if (s) state = 0; } bit++; }
    else if (state && pc && !c) {
      if (stretch) { scl = true; stretching = stretch; }
      if (state == 3) { if (bit == 9) { bit = 0; out = give(); } nextsda = bit < 8 && !(out >> (7 - bit) & 1); hold = 8; }
      else if (bit == 8) { bool ok;
        if (state == 1) { ok = sh >> 1 == addr && now >= busy_until; rd = sh & 1; count = 0; if (!ok) { state = 0; return; } }
        else { ok = acks(count + 1); if (ok) { if (first && type != BARE) { ptr = sh & 127; first = false; } else store(sh, now); count++; } if (!ok) { state = 0; return; } }
        nextsda = true; hold = 8; }
      else if (bit == 9) { if (pending) { init(); alive_at = now + amnesia_boot; return; } bit = 0; sh = 0; nextsda = false; hold = 8; state = rd ? 3 : 2; if (rd) { out = give(); nextsda = !(out >> 7); } }
    }
    ps = s; pc = c;
  }
  void kill(int kind, int n, ll now) { sick = NONE; need = n;
    switch (kind) {
      case POWER: case STUBBORN: case SDA_LOW: case SCL_LOW: sick = kind; if (kind == STUBBORN) need = 3; init(); break;
      case AMNESIA: init(); alive_at = now + amnesia_boot; break;      // a dip of the supply: back in a moment, all forgotten
      case DEAF: sick = kind; state = 0; sda = false; break;           // hangs, but keeps what it knew
      case LATCHUP: sick = SDA_LOW; need = 2; init(); break; } }
};

// ---- the computer: an ordinary I2C controller that allows clock stretching
struct Op { int what, arg; };     // 0 sda, 1 scl, 2 wait for scl high, 3 delay, 4 sample ack of write, 5 sample data bit, 6 note, 7 gap: idle clocks
struct Txn { char kind; int addr; vector<int> data; int n; };   // w addr bytes | r addr n | p pause | . stop
struct Host {
  vector<Txn> script; size_t at = 0, inbyte = 0; std::deque<Op> q; bool sda = false, scl = false; int half = 75; ll delay = 0, stall = 0, longest = 0, total = 0;
  string log; int sh = 0; bool done = false; int phase = 0; bool lost = false;
  uint32_t rude = 0; bool ended = false, begun = false;     // some controllers end a reading, or begin anew, inside its last clock
  void put(int a, int b) { q.push_back({a, b}); }
  void start() { put(0, 0); put(3, half / 2); put(1, 0); put(2, 0); put(3, half); put(0, 1); put(3, half); put(1, 1); put(3, half / 3); }
  void bitout(int b) { put(0, !b); put(3, half * 2 / 3); put(1, 0); put(2, 0); put(3, half); }
  void byteout(int v) { for (int i = 7; i >= 0; i--) { bitout(v >> i & 1); put(1, 1); put(3, half / 3); }
    bitout(1); put(4, 0); put(1, 1); put(3, half / 3); }
  void bytein(bool ack) { for (int i = 7; i >= 0; i--) { bitout(1); put(5, i); put(1, 1); put(3, half / 3); } bitout(!ack); put(1, 1); put(3, half / 3); }
  void lastbyte() {      // acknowledged, and the STOP in the same clock; or not acknowledged, and the next START in the same clock
    bool end = at + 1 < script.size() && script[at + 1].kind == '.', more = at + 1 < script.size() && strchr("rw", script[at + 1].kind);
    if (!rude || !(end || more) || hash(rude, at) & 1) { bytein(false); return; }
    for (int i = 7; i >= 0; i--) { bitout(1); put(5, i); put(1, 1); put(3, half / 3); }
    if (end) { put(0, 1); put(3, half * 2 / 3); put(1, 0); put(2, 0); put(3, half); put(0, 0); put(3, half * 2); ended = true; }
    else { put(0, 0); put(3, half * 2 / 3); put(1, 0); put(2, 0); put(3, half); put(0, 1); put(3, half); put(1, 1); put(3, half / 3); begun = true; } }
  void stop() { put(0, 1); put(3, half * 2 / 3); put(1, 0); put(2, 0); put(3, half); put(0, 0); put(3, half * 2); }
  void more() {
    if (at >= script.size()) { done = true; return; }
    Txn &t = script[at];
    if (t.kind == '.') { if (!ended) stop(); ended = false; log += "."; at++; phase = 0; return; }
    if (t.kind == 'p') { put(7, t.n); at++; return; }
    if (phase == 0) { if (!begun) start(); begun = false; log += t.kind; byteout(t.addr << 1 | (t.kind == 'r')); phase = 1; inbyte = 0; return; }
    if (lost) { lost = false; stop(); log += "."; while (at < script.size() && script[at].kind != '.') at++; at++; phase = 0; return; }   // refused: STOP
    if (t.kind == 'w' && inbyte < t.data.size()) { byteout(t.data[inbyte++]); return; }
    if (t.kind == 'r' && (int)inbyte < t.n) { if ((int)++inbyte < t.n) bytein(true); else lastbyte(); return; }
    at++; phase = 0; }
  void clock(bool s, bool c) {
    total++;
    if (delay > 0) { delay--; return; }
    while (!done) {
      if (q.empty()) { more(); continue; }
      Op o = q.front();
      if (o.what == 2) { if (!c) { if (!scl) { stall++; if (stall > longest) longest = stall; } return; } stall = 0; q.pop_front(); continue; }
      q.pop_front();
      switch (o.what) {
        case 0: sda = o.arg; break;
        case 1: scl = o.arg; if (!o.arg) { delay = 1; return; } break;
        case 3: delay = o.arg; return;
        case 7: delay = o.arg; return;
        case 4: log += s ? "!" : "+"; if (s) lost = true; break;
        case 5: sh = sh << 1 | s; if (o.arg == 0) { char b[4]; sprintf(b, "%02x", sh & 255); log += b; sh = 0; } break; } } }
};

struct Bench {
  VerilatedContext *ctx; MODEL *m; Wire hs, hc, ds, dc; Device dev; Host host; ll now = 0, skipped = 0; bool power = false, on = false;
  ll quiet = 0; uint32_t was = 0; FILE *trace = nullptr; bool ready = false; ll lastkill = -1;
  void step(uint8_t ui) {
    m->ui_in = ui;
    m->uio_in = 0xF0 | hs.level | hc.level << 1 | ds.level << 2 | dc.level << 3;
    m->clk = 1; m->eval(); m->clk = 0; m->eval();
    uint8_t low = m->uio_oe & ~m->uio_out;
    power = m->uo_out & 1;
    if (direct) {       // no chip: the computer and the device on one bus, the power always on
      power = true; hs.drive(host.sda | dev.sda); hc.drive(host.scl | dev.scl); ds = hs; dc = hc; }
    else { hs.drive((low & 1) | host.sda); hc.drive((low >> 1 & 1) | host.scl);
    ds.drive((low >> 2 & 1) | dev.sda); dc.drive((low >> 3 & 1) | dev.scl); }
    now++;
    dev.clock(ds.level, dc.level, power, now + skipped);
    if (on) host.clock(hs.level, hc.level);
    uint32_t is = hs.level | hc.level << 1 | ds.level << 2 | dc.level << 3 | power << 4 | host.sda << 5 | host.scl << 6 | dev.sda << 7 | dev.scl << 8;
    if (is != was) { quiet = 0; was = is; if (trace) fprintf(trace, "%lld %03x\n", now + skipped, is); } else quiet++;
    // Nothing has moved for a while, so the chip counts timer rounds: let the timer jump to its end, and time with it.
    if (quiet > 1500 && jump) { uint16_t t = m->rootp->TOP__DOT__timer;
      if (t > 400 && t < 0xF000 && (host.stall > 0 || host.delay > 0x10000 || host.done)) { ll d = 0xFF00 - t; m->rootp->TOP__DOT__timer = 0xFF00; skipped += d; if (host.delay) host.delay -= d;
        if (host.stall) { host.stall += d; if (host.stall > host.longest) host.longest = host.stall; } if (dev.dark && dev.dark < 600) dev.dark = 599; } }
  }
  bool jump = true, direct = false;
  uint8_t spi = 0x40;
  void clocks(int n) { while (n--) step(spi); }
  int xfer(const vector<int> &b) { int v = 0; spi &= ~0x40; clocks(5);
    for (int x : b) for (int i = 7; i >= 0; i--) { spi = (spi & ~0x20) | (x >> i & 1) << 5; clocks(5); v = v << 1 | m->uo_out >> 7; spi |= 0x80; clocks(5); spi &= ~0x80; }
    clocks(5); spi |= 0x40; clocks(5); return v; }
  void write(int a, const vector<int> &w) { vector<int> b = {2, a >> 8, a & 255}; for (int x : w) { b.push_back(x >> 8); b.push_back(x & 255); } xfer(b); }
  int read(int a) { return xfer({3, a >> 8, a & 255, 0, 0, 0}) & 0xFFFF; }
};

int main(int argc, char **argv) {
  vector<std::pair<int, vector<int>>> image; char line[65536];
  for (int i = 3; i < argc; i++) { char *e = strchr(argv[i], '='); *e = 0; opt[argv[i]] = strtoll(e + 1, 0, 0); }
  FILE *f = fopen(argv[1], "r"); while (fgets(line, sizeof line, f)) { vector<int> w; for (char *t = strtok(line, " \n"); t; t = strtok(0, " \n")) w.push_back(strtol(t, 0, 16)); int a = w[0]; w.erase(w.begin()); image.push_back({a, w}); } fclose(f);
  Bench b; b.ctx = new VerilatedContext; b.ctx->randReset(0); b.m = new MODEL{b.ctx};
  vector<std::pair<ll, int>> kills; vector<vector<ll>> extra;
  f = fopen(argv[2], "r"); while (fgets(line, sizeof line, f)) { char *t = strtok(line, " \n"); if (!t) continue; char k = t[0];
    if (k == 'K') { ll c = atoll(strtok(0, " \n")); int kind = atoi(strtok(0, " \n")); kills.push_back({c, kind}); vector<ll> x; while ((t = strtok(0, " \n"))) x.push_back(atoll(t)); extra.push_back(x); continue; }
    Txn x{k, 0, {}, 0}; if (k != '.' && k != 'p') x.addr = strtol(strtok(0, " \n"), 0, 16);
    if (k == 'w') while ((t = strtok(0, " \n"))) x.data.push_back(strtol(t, 0, 16)); if (k == 'r' || k == 'p') x.n = atoi(strtok(0, " \n"));
    b.host.script.push_back(x); } fclose(f);
  Device &d = b.dev; d.type = O("type", 0); d.addr = O("addr", 0x68); d.seed = O("seed", 1); d.boot = O("boot", 20000); d.amnesia_boot = O("dip", 0);
  d.nack_from = O("nack", -1); d.stretch = O("stretch", 0); d.busy = O("busy", 0); d.resetreg = O("resetreg", -1); d.resetval = O("resetval", 0); d.init();
  b.host.half = O("half", 75); b.host.rude = O("rude", 0); b.jump = O("jump", 1); int slow = O("rise", 18); b.hs.slow = b.hc.slow = b.ds.slow = b.dc.slow = slow;
  ll limit = O("limit", 60000000), tail = O("tail", 3000);
  if (O("trace", 0)) b.trace = fopen("/tmp/nt.trace", "w");
  b.m->ena = 1; b.m->rst_n = 0; b.clocks(10); b.m->rst_n = 1; b.clocks(5);
  for (auto &w : image) b.write(w.first, w.second);
  ll t0 = b.now; while (!(b.read(0x80B1) & 0x80)) if (b.now - t0 > limit) { printf("never ready\n"); return 1; }
  if (O("direct", 0)) { b.direct = true; b.clocks(O("boot", 20000) + 100); }
  b.on = true; ll begin = b.now + b.skipped; int procs = O("procs", 1), running = 0; size_t k = 0; bool child = false; ll killat = -1; int kind = 0; vector<ll> again; int saves0 = d.cycles; ll t_end = -1; size_t a = 0;
  ll last = -1, endpause = O("endpause", 0), left = -1;
  fflush(stdout);
  while (true) {
    ll t = b.now + b.skipped - begin;
    while (!child && k < kills.size() && t >= kills[k].first) {
      if (running >= procs) { wait(0); running--; }
      if (!fork()) { child = true; if (b.trace) { b.trace = fopen("/tmp/nt.child", "w"); b.was = ~0u; } killat = t; kind = kills[k].second; again = extra[k]; last = t; for (size_t i = 0; i < again.size(); i += 2) last = std::max(last, t + again[i]); d.kill(kind, 1, b.now + b.skipped); b.lastkill = t; break; }
      running++; k++; }
    if (child && a + 1 < again.size() && t >= killat + again[a]) { d.kill(again[a + 1], 1, b.now + b.skipped); a += 2; }
    if (b.host.done && left < 0) { t_end = t; left = endpause; }
    if (left >= 0 && (b.skipped + b.now - begin) - std::max(t_end, last) >= endpause) break;
    if (t > limit) break;
    b.step(b.spi); }
  b.clocks(tail); if (!child) while (running--) wait(0);
  string regs; char x[8]; for (int i = 0; i < (d.type == BANKS ? 128 : d.type == BARE ? 1 : d.type == MOTION ? 0x70 : 64); i++) { if (d.type == BANKS && i % 16 < 2) continue; sprintf(x, "%02x", d.reg[i]); regs += x; }
  if (O("regsraw", 0)) printf("%d ", d.bank);
  string out = std::to_string(killat) + " " + std::to_string(kind) + " | " + b.host.log + (b.host.done ? "" : " HANGS") + " | " + regs + " | " + std::to_string(d.cycles - saves0) + " " + std::to_string(t_end) + " " + std::to_string(b.host.longest) + " " + std::to_string(b.read(O("saves", 17))) + "\n";
  if (::write(1, out.data(), out.size()) < 0) return 1;
  if (b.trace) fclose(b.trace);
  _exit(0);
}
