// What does the byte-engine do at each place of its program? Clocks a simulated chip and looks, after each clock, at the engine's registers in the simulator's
// memory. The chip notices nothing of it.
#include <cstdint>
#include <cstring>
extern "C" {
struct Place {                          // one instruction. Python reads this as it is
    uint64_t n, taken, last;            // how often, how often the jump was taken (or a wait was over at once), clock of the last time
    uint64_t gap;                       // longest time between two visits, in clocks
    uint32_t word;                      // the instruction
    uint16_t lo, hi, ones, zeros;       // the value it writes: range, bits that were ever 1, bits that were ever 0. Of a `waitev`: how many clocks it waited
    uint16_t from, to, dummy[2];        // the address it uses
};
struct Alarm { uint64_t when; uint32_t place, kind, value, other; };
enum { REACHED, JUMP, ORDER, BITS, RANGE, ADDRESS, LATE, WAIT };
struct Wait { uint32_t place, caller, n, never, lo, hi; };            // a `waitev`, and from where the subroutine was called in which it is
struct Known { Place at[512]; uint8_t pairs[1024][1024]; };
struct Observer {
    void *model; void (*tick)(void *);
    uint8_t *state; uint16_t *pc, *ram, *r[8];
    uint32_t nout; uint32_t (*out[16])(void *);
    uint64_t now, since; uint32_t place, wait, last;
    Place at[512];
    uint8_t pairs[1024][1024];          // decision after decision: place * 2 + taken
    uint32_t nwaits; Wait waits[512];
    Known *known; uint32_t few, count; Alarm alarm[256];                // what was never so before, in the order in which it happened
};
void *observer(void *model, void *tick) { auto o = new Observer(); std::memset(static_cast<void *>(o), 0, sizeof *o); o->model = model; o->tick = reinterpret_cast<void (*)(void *)>(tick); o->last = ~0u; return o; }
void drop(void *p) { delete static_cast<Observer *>(p)->known; delete static_cast<Observer *>(p); }
void where(void *p, uint8_t *state, uint16_t *pc, uint16_t *ram) { auto o = static_cast<Observer *>(p); o->state = state; o->pc = pc; o->ram = ram; }
void reg(void *p, int i, uint16_t *a) { static_cast<Observer *>(p)->r[i] = a; }
void output(void *p, void *get) { auto o = static_cast<Observer *>(p); o->out[o->nout++] = reinterpret_cast<uint32_t (*)(void *)>(get); }
void *places(void *p) { return static_cast<Observer *>(p)->at; }
void *pairs(void *p) { return static_cast<Observer *>(p)->pairs; }
void jump(void *p) { auto o = static_cast<Observer *>(p); o->last = ~0u; o->wait = 0; o->since = 0; for (auto &a : o->at) a.last = 0; }     // the bench went back in time

void know(void *p, const void *at, const void *pairs, uint32_t few) {
    auto o = static_cast<Observer *>(p);
    if (!o->known) o->known = new Known;
    std::memcpy(static_cast<void *>(o->known->at), at, sizeof o->known->at); std::memcpy(o->known->pairs, pairs, sizeof o->known->pairs);
    o->few = few;
}
uint32_t waits(void *p) { return static_cast<Observer *>(p)->nwaits; }
void waits_over(void *p) { static_cast<Observer *>(p)->nwaits = 0; }
void *wait_list(void *p) { return static_cast<Observer *>(p)->waits; }
uint32_t alarms(void *p) { auto o = static_cast<Observer *>(p); return o->count; }
void *alarm_list(void *p) { return static_cast<Observer *>(p)->alarm; }
void quietly(void *p) { static_cast<Observer *>(p)->count = 0; }
static void say(Observer *o, uint32_t place, uint32_t kind, uint32_t value, uint32_t other) {
    for (uint32_t i = 0; i < o->count; i++) if (o->alarm[i].place == place && o->alarm[i].kind == kind && (kind != ORDER || (o->alarm[i].value == value && o->alarm[i].other == other))) return;
    if (o->count < 256) o->alarm[o->count++] = {o->now, place, kind, value, other};
}
static void wrote(Observer *o, Place &a, uint16_t v) {
    if (o->known) {
        uint32_t i = &a - o->at; const Place &k = o->known->at[i];
        uint16_t fresh = (v & ~k.ones) | (~v & ~k.zeros);
        if (k.n >= o->few && (k.ones | k.zeros)) {
            if (fresh) say(o, i, BITS, v, fresh);
            else if (v < k.lo || v > k.hi) say(o, i, RANGE, v, k.lo | k.hi << 16);
        }
    }

    if (v < a.lo || !(a.ones | a.zeros)) a.lo = v;
    if (v > a.hi) a.hi = v;
    a.ones |= v; a.zeros |= ~v;
}
void one(void *p) {
    auto o = static_cast<Observer *>(p);
    uint8_t s = *o->state;
    o->now++;
    if (s == 2) {                                               // executes
        uint32_t at = (*o->pc - 1) & 511, w = o->ram[at], op = w >> 12, rd = w >> 9 & 7, rs = w >> 6 & 7;
        uint16_t vs = rs ? *o->r[rs] : 0, vd = rd ? *o->r[rd] : 0, next = *o->pc;
        if ((o->ram[0] & 0xFE00) == 0x9E00) at = (at - o->ram[0]) & 511;             // counted from where the program begins, for tables before it differ in length
        o->place = at;
        Place &a = o->at[at];
        if (a.word != w && !a.n) a.word = w;
        a.n++;
        const Place *k = o->known ? &o->known->at[at] : nullptr;
        if (k && !k->n) say(o, at, REACHED, 0, 0);
        if (a.last && o->now - a.last > a.gap) a.gap = o->now - a.last;
        if (k && k->n >= o->few && k->gap && a.last && (o->now - a.last) * 20 > k->gap * 21) say(o, at, LATE, o->now - a.last, k->gap);
        a.last = o->now;
        if (op == 4 || op == 5) {
            uint16_t t = vs + ((w & 63) ^ 32) - 32;
            if (t < a.from || a.n == 1) a.from = t;
            if (t > a.to) a.to = t;
            if (k && k->n >= o->few && (t < k->from || t > k->to)) say(o, at, ADDRESS, t, k->from | k->to << 16);
        }
        if (op == 5 || op == 7) wrote(o, a, vd);
        o->tick(o->model);
        if (op == 8 && (w >> 8 & 15)) {
            bool taken = *o->pc != next || !(w & 255);
            a.taken += taken;
            uint32_t d = at * 2 + taken;
            if (k && k->n >= o->few && (taken ? !k->taken : k->taken == k->n)) say(o, at, JUMP, taken, 0);
            else if (k && k->n && o->last != ~0u && o->known->at[o->last >> 1].n >= o->few && !o->known->pairs[o->last][d]) say(o, at, ORDER, d, o->last);
            if (o->last != ~0u && o->pairs[o->last][d] < 255) o->pairs[o->last][d]++;
            o->last = d;
        }
        if (op == 11) o->since = o->now;
        if (op == 10) wrote(o, a, (o->ram[0] & 0xFE00) == 0x9E00 ? (*o->pc - o->ram[0]) & 511 : *o->pc);           // where a subroutine goes back to
        if (rd && (op < 4 || op == 13 || op == 14)) wrote(o, a, *o->r[rd]);
        o->wait = rd && (op == 4 || op == 6) ? rd : 0;
        return;
    }
    o->tick(o->model);
    if (s == 5 && *o->state == 0 && o->since) {                 // how long did it wait? At once: what it waits for had happened before it came
        uint64_t t = o->now - o->since - 1; o->since = 0;
        Place &a = o->at[o->place];
        if (o->known) { const Place &k = o->known->at[o->place]; if (k.n >= o->few && k.hi && t < k.lo) say(o, o->place, WAIT, t, k.lo); }
        if (t > 65535) t = 65535;
        uint32_t from = (*o->r[7] - ((o->ram[0] & 0xFE00) == 0x9E00 ? o->ram[0] : 0)) & 511, i = 0;
        while (i < o->nwaits && (o->waits[i].place != o->place || o->waits[i].caller != from)) i++;
        if (i == o->nwaits && i < 512) o->waits[o->nwaits++] = {o->place, from, 0, 0, 65535, 0};
        if (i < 512) { Wait &w = o->waits[i]; w.n++; w.never += t == 0; if (t < w.lo) w.lo = t; if (t > w.hi) w.hi = t; }
        if (!(a.ones | a.zeros) || t < a.lo) a.lo = t;
        if (t > a.hi) a.hi = t;
        a.ones |= t; a.zeros |= ~t; a.taken += t == 0;
    }
    if (s == 4 && *o->state == 0 && o->wait) { wrote(o, o->at[o->place], *o->r[o->wait]); o->wait = 0; }
}
void many(void *p, uint32_t n) { while (n--) one(p); }
uint32_t quiet(void *p, uint32_t n) {                           // as in the simulator's own library
    auto o = static_cast<Observer *>(p);
    uint32_t was[16], k = 0;
    for (uint32_t i = 0; i < o->nout; i++) was[i] = o->out[i](o->model);
    while (k < n) {
        one(p); k++;
        for (uint32_t i = 0; i < o->nout; i++) if (was[i] != o->out[i](o->model)) return k;
    }
    return k;
}
}
