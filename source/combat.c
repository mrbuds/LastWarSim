/* SPDX-License-Identifier: MIT. Copyright (c) 2026 mrbuds (see LICENSE)
 *
 * LastWarSim: battle engine. It plays one prepared battle, against a monster or between players.
 *
 * Input: a list of doubles, read in order by `lire`; the Python code in engine.zip (natif) prepares it. Output: HP, damage dealt and taken, time of death of each slot, duration, damage by skill and, on request, every hit.
 * Build: zig cc -target wasm32-wasi -O2 -std=gnu99 -ffp-contract=off -mexec-model=reactor -s -Wl,--export=combat,--export=malloc,--export=free,--strip-all -o combat.wasm combat.c
 * No fast math and no contraction: results must not depend on the compiler. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

/* Where the rules come from: comments marked "Wiki:" name a page and a section of the combat wiki, https://github.com/mrbuds/lw_wiki/blob/main/
 * for example Formulas.md#4-base-hit. Every page and section named here exists there.
 *
 * Slots: 1-5 our heroes, 6-10 enemy heroes, 11 our drone, 12 the enemy drone, 13 our Overlord, 14 the enemy Overlord. Times are in ms.
 * Without dice, every random choice is replaced by its average or by taking turns, so that two runs give the same battle. */

#define FORMAT 10
#define SUMMON_FALL 1000.0                              /* ms from Carlie's fall to Pebble's arrival, when no second Tactics was cast before. Wiki: Heroes.md#carlie */
#define SLOTS 15
#define STATS 64
#define MAXBUFF 400
#define MAXPAIRS 4
#define MAXTARGETS 40
#define MAXVOLLEYS 48
#define FOREVER 1e9
#define ROW 9
#define SAME 0.001
#define K1 2.5
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

enum { ATT_UP, ATT_DOWN, DMG, DMG1, DMG2, LESS, LESS1, LESS2, DEF_UP, DEF_DOWN, CUT, CUT1, CUT2, MORE, MORE1, MORE2, RES, RES1, RES2, SH, SH1, SH2, SH3, CRIT, CRITX, CRITRES, CRITXRES,
       NORMALS, COUNTERS, AUTO, FURY, FAST_N, FAST_T, ATT_BASE, CUT3, CUT6, VERSUS };
enum { HIT, VALUE, TICK, DEPARTURE, RESET, ECHO, GIFT, CALL, AURA, DISPEL };
enum { SILENCE, SHIELD, GUARD };
enum { PVP, SEASON, CODEBOSS };                        /* damage formula: between players, against a monster, against a Code Boss */

typedef struct { double a, b, c; } Key;                 /* what identifies an effect: (buff, caster, stack) */
typedef struct { Key key; double end, since; int dies, n, stat[MAXPAIRS]; double value[MAXPAIRS]; } Buff;
typedef struct { int count, fresh; double from, until, sum[STATS]; Buff *at; } Slot;
typedef struct { double id, value, lasts; int stat, cap, debuff, dies, stack; } Layer;      /* effect applied one stack at a time */
typedef struct { double id; int dies, n, stat[MAXPAIRS]; double value[MAXPAIRS], cap; int layers; } Mark;
typedef struct { double id, lasts, part, block, speed; int kind, wide, front, other, ours, cap, turn; } Apply;
typedef struct { int skill, magic, worn, every, count, wide; double coef, delay, needs; } Follow;       /* `wide`: hits every target of its rule; `every`: one shot out of so many; `needs`: only while the caster has this effect */
typedef struct { int every, apply, counter; } Every;
typedef struct {
    int caster, normal, energy, rule, place, other, wide, cast, count, silent, shells, resettable, stun, early, disturbs, needle, charge, echo, blast, twice, planes, dot, dot_slot, dot_cap, grant,
        everyone, salvo, basic, aim, aplace, aother, awide, legacy, hits, taunt, taunt_count, taunt_front, tactic, mark, nweak, nself, ncast, nnormal, nfollow, turn, casts, chances, bounce, dispel, dispel_step, dispel_most, ward, wards, per_layer;
    double id, gap, speed, delay, base, rank, stun_chance, stun_lasts, gain, dot_share, dot_every, dot_lasts, taunt_lasts, mean, quick, carry, total, heavy, roof, dispel_delay, breaks, ward_lasts, lead, immune[SLOTS];
    Layer *weak, *self; Every *on_cast, *on_normal; Follow *follow;
} Skill;
typedef struct { double when, coef, period; int skill, magic; } Cast;
typedef struct { double lands, when, coef, value; int64_t serial; int caster, target, kind, skill, magic, n; } Event;
typedef struct { double lands, sent, end, id; int who, cap, debuff, dies, layers, strongest, n, stat[MAXPAIRS], ntargets, target[8], flies; double value[MAXPAIRS], away[8]; } Made;
typedef struct { double when, amount, end; int who, bare, n, target[8], flies; double away[8]; } Grant;
typedef struct { double amount, end, id; int who; } Soak;
typedef struct { double when, lasts, speed, delay; int giver, state, n, holder[8]; } Opening;
typedef struct { double from, until; int state, n, holder[8]; } Window;
typedef struct { double next, period; int leader, count, arm; } Assault;
typedef struct { int who, tactic, skill, magic, stat, debuff, dies, done; double coef, less, id, value, away[SLOTS], frozen[STATS]; } Summon;      /* Carlie's Pebble. Wiki: Heroes.md#carlie */
typedef struct { int owner, count, computed, aimed, aim[MAXTARGETS]; double attack, value[SLOTS], id, amount, lasts; int stat, dies; } Volley;
typedef struct { double end[64]; int64_t serial[64]; int n; } Charges;
typedef struct {
    int slots[6], present, lord, layer_cap, leader, follower, counters, dom, layered, nopen, open, nwindow, planes;
    double follow_from, follow_until, ratio, counter_gap, pool, last, need, rest, burst, hunted_at, crits, layer_gain, layer_max; int hunted_by, hunt, hits, hunt_turn;
    Opening *opening; Window *window;
} Camp;
/* One unit's fixed stats between players, for physical [0] and energy [1] damage. Wiki: Formulas.md#1-attack, Formulas.md#2-defense
 *   Attack or Defense = share x (scaled x (up + battle buffs) + flat): `share` = troops sent / capacity (the "One Against Ten" card cancels part of what is missing: Morale-and-Troops.md#incomplete-squads), `up` = 1 + lineup bonus, `flat` = exclusive weapon and Overlord.
 *   Ours: bonus - less - less1 = damage bonuses (Formulas.md#5-damage-bonuses); softened, counter = m and g of Formulas.md#7-type-counter.
 *   Theirs: cut, cut1 = reductions; more, more1 = increased damage taken; res, res1 = gear resistance; shield, by_type = the dividing "Damage Reduction" (Formulas.md#6-reductions); held = counter resistance. */
typedef struct { double flat, scaled, up, share, unit, bonus, less, less1, softened, counter; int ok; } Ours;
typedef struct { double flat, scaled, up, share, unit, cut, cut1, more, more1, res, res1, shield, by_type, held; int ok; } Theirs;

typedef struct {                                        /* one unit in a fight against a monster; all doubles, read in one block */
    double att_ok, base, flat, form, bonus[2], less, less1[2], ignored, share, team, held, counter, param;           /* one of our heroes hits */
    double def, raw, cut, cut1[2], more, more1, by_type[4], res, res1[2], shield, boss[4];                           /* a monster is hit */
    double m_ok, m_att, m_form, m_bonus, m_bonus1[2], m_less, m_less1[2];                                            /* a monster hits */
    double v_ok, v_scaled, v_flat, v_form, v_up, v_share, v_cut, v_cut1[2], v_cut3, v_cut6, v_more, v_more1[2], v_res, v_res1[2], v_shield, v_type, v_held, v_reverse;      /* one of our units is hit */
} Pve;

typedef struct {
    const double *in; int left, bad;
    int order[SLOTS], nunits, here[SLOTS], type[SLOTS];             /* type: 0 Overlord or unknown (see `known`), 1 Tank, 2 Missile, 3 Aircraft */
    int known[SLOTS], layered[SLOTS], breaker[SLOTS], arm_skill[SLOTS], normal[SLOTS], normal_magic[SLOTS], vortex[SLOTS], owner500960[SLOTS];
    double base50007[SLOTS], hp[SLOTS], top[SLOTS], phase[SLOTS], base_attack[SLOTS], crit[SLOTS], critx[SLOTS], critres[SLOTS], critxres[SLOTS], normal_coef[SLOTS], vortex_value, arm_coef, arm_speed;
    Ours ours[SLOTS][2]; Theirs theirs[SLOTS][2]; Pve pve[SLOTS];
    int rules, both, awake, immortal, boss_type, plays[SLOTS]; double power, mult[SLOTS][2], alone[SLOTS], morale[SLOTS], card[SLOTS], *log; int nlog, rlog; double dot_total[SLOTS]; int dot_hits[SLOTS];
    double between[SLOTS][SLOTS], aim[SLOTS][SLOTS];
    double factor[2], limit, layer_bonus, layer_cap_all, blast_at, blast_delay, blast_part, echo_delay, assault_lasts, charged_cap, drone_period, distract, disturb_hit, disturb_tactic, reset_delay, surge_lasts;
    int blast_wide, vortex_stat, vortex_dies, layer_dies, arm_every, breaker_every, near_ok[2];
    Layer haste; Mark arm[2]; double arm_buff_lasts[2];
    Slot slot[SLOTS]; Camp camp[2];
    int nslot, nskill, ncast, nmade, made, ngrant, grant, nassault, nvolley, nsurge, surge, ndue, nmark, napply, ntaunt[SLOTS], nstack, nlayers;
    Skill *skill; Cast *queue; Made *mades; Grant *grants; Assault *assaults; Summon *summons; int nsummon; Volley *volleys; double *surges; Cast *due; Mark *marks; Apply *applies; Layer *taunts[SLOTS]; Mark *taunt_marks[SLOTS];
    int nclear; double *clear, *tier;                               /* hero buffs that Fiona can dispel, and their order: 0 first. Wiki: Heroes.md#fiona */
    double *stacks; int *layers, *nlayer; double *mark_layers; Charges *charges; int *turns; int *counters;
    Event *heap; int nheap, room; int64_t serial;
    double clock, wake, next_volley, drone_flight; int in_flight;
    int dead[SLOTS], ndead; double died[SLOTS], dealt[SLOTS], taken[SLOTS];
    Soak *soak[SLOTS]; int nsoak[SLOTS], rsoak[SLOTS];
    double since[SLOTS], stunned[SLOTS], silenced[SLOTS], disturbed[SLOTS], ward[SLOTS], guard[SLOTS][8]; int nguard[SLOTS];
    double taunt_until[SLOTS], last_counter[SLOTS][2], crits[SLOTS], amp[SLOTS], carry[SLOTS], raise[SLOTS], raise_until[SLOTS]; int taunted_by[SLOTS], taunts_done[SLOTS], last_target[SLOTS], turn_echo[SLOTS], turn_blast[SLOTS], turn_strong[SLOTS];
    int dice; uint32_t mt[624]; int mti;
    void *owned[4096]; int nowned;
} Fight;

/* ---- tools --------------------------------------------------------------------------------------------------------------------------------------------------------- */
static void *grab(Fight *f, size_t n, size_t size) {
    void *p = calloc(n ? n : 1, size);
    if (!p || f->nowned >= 4096) { free(p); f->bad = 2; return calloc(n ? n : 1, size); }
    f->owned[f->nowned++] = p;
    return p;
}
static double lire(Fight *f) { if (f->left <= 0) { f->bad = 1; return 0; } f->left--; return *f->in++; }
static int entier(Fight *f) { return (int)lire(f); }
static int taille(Fight *f, int max) { int n = entier(f); if (n < 0 || n > max) { f->bad = 3; return 0; } return n; }
static int mine(int i) { return i <= 5 || i == 11 || i == 13; }
/* Slots 1, 2 and the Overlord are the front row. Wiki: Combat-Timeline.md#positions */
static int front(int i) { return i == 1 || i == 2 || i == 6 || i == 7 || i == 13 || i == 14; }
static int lord(int i) { return i == 13 || i == 14; }
static double least(double a, double b) { return b < a ? b : a; }           /* min and max, keeping the first one when equal */
static double most(double a, double b) { return b > a ? b : a; }
static int in(const int *list, int n, int x) { for (int k = 0; k < n; k++) if (list[k] == x) return 1; return 0; }

typedef struct { double hi, lo; } Sum;                  /* compensated sum, same as Python's sum() since 3.12 */
static void add(Sum *s, double x) {
    double t = s->hi + x;
    if (fabs(s->hi) >= fabs(x)) s->lo += (s->hi - t) + x; else s->lo += (x - t) + s->hi;
    s->hi = t;
}
static double value(Sum s) { return s.lo && isfinite(s.lo) ? s.hi + s.lo : s.hi; }

static double round6(double x) {                        /* round(x, 6), only used to compare */
    double scaled = x * 1e6, near = nearbyint(scaled), off = fabs(scaled - near);
    if (fabs(scaled) < 1e14 && fabs(off - 0.5) > 1e-2) return near / 1e6;
    char text[400];
#ifdef __MINGW32__
    __mingw_snprintf(text, sizeof text, "%.6f", x);
#else
    snprintf(text, sizeof text, "%.6f", x);
#endif
    return strtod(text, NULL);
}

/* ---- dice: the same numbers as Python's random.Random -------------------------------------------------------------------------------------------------------------- */
static uint32_t bits32(Fight *f) {
    uint32_t y, *mt = f->mt;
    if (f->mti >= 624) {
        int k;
        for (k = 0; k < 624; k++) {
            y = (mt[k] & 0x80000000U) | (mt[(k + 1) % 624] & 0x7fffffffU);
            mt[k] = mt[(k + 397) % 624] ^ (y >> 1) ^ ((y & 1U) ? 0x9908b0dfU : 0U);
        }
        f->mti = 0;
    }
    y = mt[f->mti++];
    y ^= y >> 11; y ^= (y << 7) & 0x9d2c5680U; y ^= (y << 15) & 0xefc60000U; y ^= y >> 18;
    return y;
}
static double uniform(Fight *f) { uint32_t a = bits32(f) >> 5, b = bits32(f) >> 6; return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0); }
static int below(Fight *f, int n) {
    int k = 0, r; while (n >> k) k++;
    do r = (int)(bits32(f) >> (32 - k)); while (r >= n);
    return r;
}
static void sample(Fight *f, const int *from, int n, int k, int *out) {            /* n <= 21: Python's "pool" version */
    int pool[MAXTARGETS];
    memcpy(pool, from, n * sizeof(int));
    for (int i = 0; i < k; i++) { int j = below(f, n - i); out[i] = pool[j]; pool[j] = pool[n - i - 1]; }
}

/* ---- active effects ------------------------------------------------------------------------------------------------------------------------------------------------ */
static Buff *find(Slot *s, Key k) {
    for (int i = 0; i < s->count; i++) if (s->at[i].key.a == k.a && s->at[i].key.b == k.b && s->at[i].key.c == k.c) return &s->at[i];
    return NULL;
}
static Key key(double a, double b, double c) { Key k = {a, b, c}; return k; }
static double *line(Fight *f) {                         /* one line of the battle log; NULL when it isn't asked for or is full */
    f->nlog++;
    return f->log && f->nlog <= f->rlog ? &f->log[(f->nlog - 1) * ROW] : NULL;
}
static void posed(Fight *f, int unit, const Buff *b, double end) {
    for (int i = 0; f->log && i < b->n; i++) {
        double *row = line(f);
        if (row) { row[0] = 4; row[1] = f->clock; row[2] = unit; row[3] = b->key.a; row[4] = b->key.b; row[5] = b->stat[i]; row[6] = b->value[i]; row[7] = end; row[8] = b->key.c; }
    }
}
/* Casting the same buff again restarts it instead of adding up: it has the same key. Wiki: Heroes.md#rules-for-every-hero */
static void put(Fight *f, int unit, Key k, int n, const int *stat, const double *val, double scale, double end, int dies) {
    Slot *s = &f->slot[unit]; Buff *b = find(s, k);
    if (!b) { if (s->count >= MAXBUFF) { f->bad = 4; return; } b = &s->at[s->count++]; b->key = k; }
    b->end = end; b->since = f->clock; b->dies = dies; b->n = n; s->fresh = 0;
    for (int i = 0; i < n; i++) { b->stat[i] = stat[i]; b->value[i] = val[i] * scale; }
    posed(f, unit, b, end);
}
static void drop(Slot *s, Buff *b) { int i = (int)(b - s->at); memmove(b, b + 1, (s->count - i - 1) * sizeof(Buff)); s->count--; s->fresh = 0; }
/* Sum of the effects active on a unit at `now`, kept until the next one starts or ends. */
static const double *totals(Fight *f, int unit, double now) {
    Slot *s = &f->slot[unit];
    if (s->fresh && s->from <= now && now < s->until) return s->sum;
    Sum sum[STATS]; memset(sum, 0, sizeof sum);
    s->from = -INFINITY; s->until = INFINITY; s->fresh = 1;
    for (int i = 0; i < s->count; i++) {
        Buff *b = &s->at[i];
        if (b->end > now) { if (b->end < s->until) s->until = b->end; for (int k = 0; k < b->n; k++) if (b->stat[k] >= 0) add(&sum[b->stat[k]], b->value[k]); }
        else if (b->end > s->from) s->from = b->end;
    }
    for (int k = 0; k < STATS; k++) s->sum[k] = value(sum[k]);
    return s->sum;
}
static double total(Fight *f, int unit, int stat, double now) { return stat < 0 ? 0.0 : totals(f, unit, now)[stat]; }

static void vortex(Fight *f, int hero) {
    put(f, hero, key(501740, hero, -1), 1, &f->vortex_stat, &f->vortex_value, f->vortex[hero], f->vortex[hero] ? FOREVER : 0, f->vortex_dies);
}

/* ---- stun, Overwhelm, Disruption ----------------------------------------------------------------------------------------------------------------------------------- */
/* A stun blocks everything; Overwhelm (`silenced`) blocks auto attacks only. Wiki: Combat-Timeline.md#control-effects */
static int blocks(Fight *f, int u, int normal, double now) { return (f->since[u] <= now && now < f->stunned[u]) || (normal && f->silenced[u] > now); }
static int stunned(Fight *f, int u, double now) { return blocks(f, u, 0, now + SAME); }
/* Tesla Barrier: cancels one control effect, then disappears. Wiki: Heroes.md#stetmann */
static int warded(Fight *f, int u, double now) { if (f->ward[u] <= now) return 0; f->ward[u] = 0; return 1; }
static void stun(Fight *f, int u, double now, double lasts) { if (warded(f, u, now)) return; if (f->stunned[u] <= now) f->since[u] = now; f->stunned[u] = now + lasts; }
/* Disruption cancels the next stat buff received, then disappears. Wiki: Heroes.md#status-effects */
static int cancels(Fight *f, int u, int debuff, double now) { if (f->disturbed[u] <= now || debuff) return 0; f->disturbed[u] = 0; return 1; }
static int chance(Fight *f, Skill *s, double part) {
    if (f->dice) return uniform(f) < part;
    double before = s->chances * part + f->phase[s->caster];
    s->chances++;
    return (int)(before + part) > (int)before;
}
static int one_of(Fight *f, const int *group, int n, int turn) { return f->dice ? group[below(f, n)] : group[turn % n]; }

static int alive(Fight *f, int side, int *out) {        /* units still standing on this side (1: ours), in slot order */
    int n = 0;
    for (int k = 0; k < 6; k++) { int i = f->camp[side].slots[k]; if (f->here[i] && !f->dead[i]) out[n++] = i; }
    return n;
}
static int mixed(Fight *f, const int *group, int n, int caster, int turn, int *out) {
    if (f->dice) { sample(f, group, n, n, out); return n; }
    int line[2][MAXTARGETS], m[2] = {0, 0}, all[MAXTARGETS], c = 0;
    for (int k = 0; k < n; k++) { int w = front(group[k]); line[w][m[w]++] = group[k]; }
    if (m[0] && m[1]) {
        int a = 0, b = 0;                               /* front and back row evenly mixed; the back row first when equal */
        while (a < m[0] || b < m[1]) {
            double ka = a < m[0] ? (a + 0.5) / m[0] : INFINITY, kb = b < m[1] ? (b + 0.5) / m[1] : INFINITY;
            all[c++] = ka <= kb ? line[0][a++] : line[1][b++];
        }
    } else { memcpy(all, group, n * sizeof(int)); }
    int start = n ? (turn + (caster <= 10 ? caster % 5 : 0)) % n : 0;
    for (int k = 0; k < n; k++) out[k] = all[(start + k) % n];
    return n;
}
/* Flight time = distance / (1.25 x speed). Wiki: Formulas.md#14-cooldowns-and-flight-time */
static double flight(Fight *f, int a, int b, double speed) { return 1000.0 * f->between[a][b] / (1.25 * speed); }
/* Auto attacks take the closest enemy; ties go to the lowest slot, except for slot 2, which takes the outside one. Wiki: Combat-Timeline.md#positions */
static int nearest(Fight *f, int caster, const int *foes, int n) {
    double close = INFINITY; int best = 0;
    for (int k = 0; k < n; k++) if (f->aim[caster][foes[k]] < close) close = f->aim[caster][foes[k]];
    for (int k = 0; k < n; k++) if (f->aim[caster][foes[k]] - close < 0.01 && (!best || ((caster == 2 || caster == 7) ? foes[k] > best : foes[k] < best))) best = foes[k];
    return best;
}
/* A group skill lands on everyone at once, timed on one random target. Wiki: Combat-Timeline.md#flight-time */
static double arrival(Fight *f, double speed, double delay, int caster, const int *to, int n) {
    if (!speed) return delay;
    if (f->dice) return flight(f, caster, to[below(f, n)], speed);
    Sum s = {0, 0};
    for (int k = 0; k < n; k++) add(&s, flight(f, caster, to[k], speed));
    return value(s) / n;
}

/* ---- damage of one hit --------------------------------------------------------------------------------------------------------------------------------------------- */
static const int BEATEN_BY[4] = {0, 3, 1, 2};           /* Tank is countered by Aircraft, Missile by Tank, Aircraft by Missile. Wiki: Types-and-Lineup.md#counters */
/* The parts of a hit between players: Attack, Defense, and `rest` = B x T x C, damage bonuses, reductions (0.25 at least) and type counter.
 * The Overlord loses its x1.75 against players. Wiki: Formulas.md#5-damage-bonuses, Formulas.md#6-reductions, Formulas.md#7-type-counter, PvP.md#what-changes-in-pvp */
static int terms(Fight *f, int caster, int target, int magic, double now, double *attack, double *defence, double *rest) {
    int m = f->type[caster], v = f->type[target];
    if (!f->known[caster] || !f->known[target]) return 0;
    Ours *o = &f->ours[caster][magic]; Theirs *t = &f->theirs[target][magic];
    if (!o->ok || !t->ok) return 0;
    const double *a = totals(f, caster, now), *b = totals(f, target, now);
    int one = magic ? 1 : 0;
    double up = o->up + a[ATT_UP] - (lord(caster) ? 0.0 : a[ATT_DOWN]);
    *attack = ((o->scaled + f->base50007[caster] * (lord(caster) ? 0.0 : a[ATT_BASE])) * up + o->flat) * o->share;      /* Carlie's second strike and Pebble: 15% of the hero's base Attack less. Wiki: Heroes.md#carlie, Formulas.md#1-attack */
    up = t->up + b[DEF_UP] - (lord(target) ? 0.0 : b[DEF_DOWN]);
    *defence = (t->scaled * up + t->flat) * t->share;
    double gift = a[DMG] + (mine(caster) ? a[VERSUS] : 0.0);        /* same for damage bonuses "against monsters" given during the battle */
    double bonus = o->bonus + gift + a[DMG1 + one] - (o->less + a[LESS]) - (o->less1 + a[LESS1 + one]);
    double cut = b[CUT] + (mine(target) ? b[CUT3] : 0.0);           /* hero trials only (0 elsewhere): reduction "from monsters" given during the battle, Elsa's Armor Boost. Wiki: PvP.md#what-changes-in-pvp */
    double taken = most(1 - (t->cut + cut) - (t->cut1 + b[CUT1 + one]) + (t->more + b[MORE]) + (t->more1 + b[MORE1 + one]), 0.25);
    double resist = most(1 - (t->res + b[RES]) - (t->res1 + b[RES1 + one]), 0.0);
    resist /= 1 + (t->shield + b[SH]) + (v ? t->by_type + b[SH + v] : 0.0);
    double out = most(bonus, 1.0) * taken * resist * (lord(caster) ? 1 / 1.75 : 1.0);
    if (m && BEATEN_BY[m] == v) out *= 0.8 + o->softened - t->held;
    else if (v && BEATEN_BY[v] == m) out *= 1.0 + o->counter;
    *rest = out;
    return 1;
}
/* A² / (A + 2.5 D) x coefficient x the rest. Wiki: Formulas.md#4-base-hit, Damage-Formula.md#attack-against-defense */
static double formula(double attack, double defence, double coef, double rest) { return attack * attack / (attack + K1 * defence) * coef * rest; }
/* One of our heroes on a monster: the same hit, with the monster's simpler Defense and its own resistances.
 * VERSUS: "against monsters" bonus given during the battle (SSR Sarah's Machine Gun Symphony).
 * Wiki: Formulas.md#4-base-hit, Formulas.md#2-defense (monster), Formulas.md#5-damage-bonuses */
static double report(Fight *f, int caster, int target, double coef, int one, double part, double now) {
    Pve *o = &f->pve[caster], *t = &f->pve[target]; int m = f->type[caster], v = f->type[target];
    if (!o->att_ok) return 0.0;
    const double *a = totals(f, caster, now), *b = totals(f, target, now);
    double attack = (o->base + f->base50007[caster] * (caster == 13 ? 0.0 : a[ATT_BASE])) * (o->form + a[ATT_UP] - (caster == 13 ? 0.0 : a[ATT_DOWN])) + o->flat;
    attack *= o->share * part;
    double defence = t->def * (1 + b[DEF_UP] - b[DEF_DOWN]);
    double bonus = o->bonus[one] + a[DMG] + a[DMG1 + one] + a[VERSUS] - (o->less + a[LESS]) - (o->less1[one] + a[LESS1 + one]) - o->ignored;
    double taken = most(1 - (t->cut + b[CUT]) - (t->cut1[one] + b[CUT1 + one]) + (t->more + b[MORE]) + t->by_type[m], 0.25);
    double resist = (1 - (t->res + b[RES])) * (1 - (t->res1[one] + b[RES1 + one]));
    double out = attack * attack / (attack + defence) * coef * most(bonus, 1.0) * taken * resist / (1 + (t->shield + b[SH])) * o->team;
    if (m && v) { if (BEATEN_BY[m] == v) out *= 0.8 + o->held; else if (BEATEN_BY[v] == m) out *= 1.0 + o->counter; }
    return out;
}
/* A monster (or its drone, `with` = its Attack) on one of our units. Reductions "from monsters" (v_cut3, v_cut6) only count here,
 * and in hero trials, where natif/__init__.py adds the first one to the plain reduction. Wiki: PvP.md#what-changes-in-pvp
 * Wiki: Formulas.md#4-base-hit, Formulas.md#6-reductions */
static double monster(Fight *f, int caster, int target, double with, double coef, int one, double part, double now) {
    static const Pve nobody;
    const Pve *o = with ? &nobody : &f->pve[caster], *t = &f->pve[target]; int m = with ? 0 : f->type[caster], v = f->type[target];
    if ((!with && !o->m_ok) || !t->v_ok) return 0.0;
    const double *a = totals(f, caster, now), *b = totals(f, target, now); Sum cuts = {0, 0};
    double attack = with ? part * with * (1 + 0.0 + a[ATT_BASE]) * (1 + 0.0 + a[ATT_UP] - a[ATT_DOWN]) : part * f->base50007[caster] * (o->m_att + a[ATT_BASE]) * (o->m_form + a[ATT_UP] - a[ATT_DOWN]);
    double defence = K1 * (t->v_scaled * (t->v_form + (t->v_up + b[DEF_UP]) - b[DEF_DOWN]) + t->v_flat) * t->v_share;
    double bonus = 1 + (o->m_bonus + a[DMG]) + (o->m_bonus1[one] + a[DMG1 + one]) - (o->m_less + a[LESS]) - (o->m_less1[one] + a[LESS1 + one]);
    add(&cuts, t->v_cut + b[CUT]); add(&cuts, t->v_cut1[one] + b[CUT1 + one]); add(&cuts, t->v_cut3 + b[CUT3]); add(&cuts, t->v_cut6 + b[CUT6]);
    double taken = most(1 - value(cuts) + (t->v_more + b[MORE]) + (t->v_more1[one] + b[MORE1 + one]), 0.25);
    double resist = most(1 - (t->v_res + b[RES]) - (t->v_res1[one] + b[RES1 + one]), 0.0) / (1 + (t->v_shield + b[SH]) + (v ? t->v_type + b[SH + v] : 0.0));
    double out = attack * attack / (attack + defence) * coef * most(bonus, 1.0) * taken * resist;         /* debuffs cancel damage bonuses, but never go below 100%. Wiki: Formulas.md#5-damage-bonuses */
    if (m && BEATEN_BY[m] == v) out *= 0.8 - t->v_held; else if (v && BEATEN_BY[v] == m) out *= 1.0 - t->v_reverse;       /* Wiki: Formulas.md#7-type-counter */
    return out;
}
/* One of our heroes on a part of a Code Boss. `power` is morale. Wiki: Formulas.md#17-special-modes, Code-Boss.md#the-basics */
static double codeboss(Fight *f, int caster, int target, double coef, int one, double part, double now) {
    Pve *o = &f->pve[caster], *t = &f->pve[target]; int m = f->type[caster];
    if (!o->att_ok) return 0.0;
    const double *a = totals(f, caster, now), *b = totals(f, target, now);
    double attack = (o->base * (o->form + a[ATT_UP] - a[ATT_DOWN]) + o->flat) * part, extra = a[DMG] + a[DMG1 + one] + a[VERSUS], taken = t->boss[m] + b[MORE] - t->cut;
    attack *= attack / (attack + t->raw * o->param);
    double out = f->power * attack * coef * (o->bonus[one] + extra) * taken;
    if (m && BEATEN_BY[m] == f->boss_type) out *= 0.8;
    if (m && BEATEN_BY[f->boss_type] == m) out *= 1.0 + o->counter;
    return out;
}
/* A hit before morale, season resistance and critical; `part`: share of the Attack that is used. Wiki: Formulas.md#4-base-hit */
static double strike(Fight *f, int caster, int target, double coef, int magic, double part, double now) {
    double attack, defence, rest;
    if (f->rules == PVP) return terms(f, caster, target, magic, now, &attack, &defence, &rest) ? formula(attack * part, defence, coef, rest) : 0.0;
    if (!mine(caster)) return monster(f, caster, target, 0.0, coef, magic ? 1 : 0, part, now);
    return f->rules == SEASON ? report(f, caster, target, coef, magic ? 1 : 0, part, now) : codeboss(f, caster, target, coef, magic ? 1 : 0, part, now);
}
static double burn(Fight *f, Skill *s, int target, double coef, int magic) {       /* one tick of damage over time compared with the hit that applied it: close to x with no Defense, x² with a lot. Wiki: Formulas.md#10-damage-over-time */
    double whole = strike(f, s->caster, target, coef, magic, 1.0, f->clock);
    return whole ? strike(f, s->caster, target, coef, magic, s->dot_share, f->clock) / whole : 0.0;
}
/* Current Attack of a unit, bonuses included, before the target's Defense: the ceiling of Devastation Shells, and Stetmann's damage to shields. Wiki: Formulas.md#1-attack, Heroes.md#morrison, Heroes.md#stetmann */
static double might(Fight *f, int caster, int target, int magic, double now) {
    double attack, defence, rest; const double *a = totals(f, caster, now); Pve *o = &f->pve[caster];
    if (f->rules == PVP) return terms(f, caster, target, magic, now, &attack, &defence, &rest) ? attack : 0.0;
    if (!mine(caster)) return f->base50007[caster] * (o->m_att + a[ATT_BASE]) * (o->m_form + a[ATT_UP] - a[ATT_DOWN]);
    return ((o->base + f->base50007[caster] * a[ATT_BASE]) * (o->form + a[ATT_UP] - a[ATT_DOWN]) + o->flat) * o->share;
}
static double armour(Fight *f, int caster, int unit, double now) { double a, d, r; return terms(f, caster, unit, 0, now, &a, &d, &r) ? d : 0.0; }

/* ---- hits in flight ------------------------------------------------------------------------------------------------------------------------------------------------ */
static int sooner(const Event *a, const Event *b) {
    if (a->lands != b->lands) return a->lands < b->lands;
    if (a->caster != b->caster) return a->caster < b->caster;
    if (a->target != b->target) return a->target < b->target;
    return a->serial < b->serial;
}
static Event *push(Fight *f, double lands, int caster, int target, int kind) {      /* to be filled before calling `rise` */
    if (f->nheap >= f->room) {
        Event *more = realloc(f->heap, 2 * f->room * sizeof(Event));
        if (!more) { f->bad = 2; return &f->heap[0]; }
        f->heap = more; f->room *= 2;
    }
    Event *e = &f->heap[f->nheap]; memset(e, 0, sizeof *e);
    e->lands = lands; e->caster = caster; e->target = target; e->kind = kind; e->serial = ++f->serial;
    return e;
}
static void rise(Fight *f) {
    int i = f->nheap++; Event e = f->heap[i];
    while (i) { int up = (i - 1) / 2; if (!sooner(&e, &f->heap[up])) break; f->heap[i] = f->heap[up]; i = up; }
    f->heap[i] = e;
}
static Event pop(Fight *f) {
    Event top = f->heap[0], e = f->heap[--f->nheap]; int i = 0, n = f->nheap;
    for (;;) {
        int c = 2 * i + 1; if (c >= n) break;
        if (c + 1 < n && sooner(&f->heap[c + 1], &f->heap[c])) c++;
        if (!sooner(&f->heap[c], &e)) break;
        f->heap[i] = f->heap[c]; i = c;
    }
    f->heap[i] = e;
    return top;
}
static int first_cast(Fight *f) {                       /* the next skill to fire: earliest, then by unit, then by skill. Wiki: Combat-Timeline.md#cooldowns */
    int best = -1;
    for (int k = 0; k < f->ncast; k++) {
        if (best < 0) { best = k; continue; }
        Cast *a = &f->queue[k], *b = &f->queue[best]; Skill *x = &f->skill[a->skill], *y = &f->skill[b->skill];
        if (a->when != b->when ? a->when < b->when : x->caster != y->caster ? x->caster < y->caster : x->id < y->id) best = k;
    }
    return best;
}

/* ---- stacks -------------------------------------------------------------------------------------------------------------------------------------------------------- */
/* At the maximum number of stacks, a new one replaces the oldest. Wiki: Heroes.md#rules-for-every-hero */
static int oldest(double *ends, int cap) { int at = 0; for (int k = 1; k < cap; k++) if (ends[k] < ends[at]) at = k; return at; }
static void stack(Fight *f, int unit, Layer *w, int giver, double now) {
    if (cancels(f, unit, w->debuff, now)) return;
    double *ends = &f->stacks[(w->stack * SLOTS + unit) * 32]; int at = oldest(ends, w->cap);
    ends[at] = w->lasts >= 0 ? now + w->lasts : FOREVER;
    put(f, unit, key(w->id, giver, at), 1, &w->stat, &w->value, 1.0, ends[at], w->dies);
}
static void self_buff(Fight *f, Skill *s, double at) {
    for (int k = 0; k < s->nself; k++) {
        Layer *w = &s->self[k];
        if (cancels(f, s->caster, w->debuff, at)) continue;
        double *ends = &f->stacks[(w->stack * SLOTS + s->caster) * 32]; int index = oldest(ends, w->cap);
        ends[index] = at + w->lasts;
        put(f, s->caster, key(w->id, 1000 + index, -1), 1, &w->stat, &w->value, 1.0, at + w->lasts, w->dies);
    }
}
/* Stacks that last until the end of the battle (Fury, Weakness Detection). Wiki: Heroes.md#status-effects */
static void mark(Fight *f, int caster, int target, Mark *m) {
    double *layers = &f->mark_layers[m->layers * SLOTS + target];
    *layers = least(*layers + 1.0, m->cap);
    put(f, target, key(m->id, caster, -1), m->n, m->stat, m->value, *layers, FOREVER, m->dies);
}
static void deliver(Fight *f, double when, Skill *s, int target, double coef, int magic, double lands, int n) {
    Event *e = push(f, lands, s->caster, target, HIT);
    e->when = when; e->skill = (int)(s - f->skill); e->coef = coef; e->magic = magic; e->n = n;
    rise(f);
    double *row = line(f);
    if (row) { row[0] = 0; row[1] = when; row[2] = s->caster; row[3] = s->id; row[4] = target; }
    if (s->planes < 0) self_buff(f, s, when);
    else if (n <= 0) for (int k = 0; k < s->planes; k++) self_buff(f, s, when);
}
/* One stack of damage over time: its value is locked now, the first tick comes one period later, and a full target refuses it. Wiki: Damage-Formula.md#damage-over-time, Game-Text-Errors.md#what-the-game-doesnt-tell-you */
static void ignite(Fight *f, Skill *s, int target, double landed, double hit) {
    Charges *c = &f->charges[s->dot_slot * SLOTS + target]; int n = 0;
    for (int k = 0; k < c->n; k++) if (c->end[k] > landed) { c->end[n] = c->end[k]; n++; }
    c->n = n;
    if (n >= s->dot_cap) return;
    f->serial++;
    c->end[c->n++] = landed + s->dot_lasts;
    double last = least(landed + s->dot_lasts, f->limit);
    for (double tick = landed + s->dot_every; tick <= last; tick += s->dot_every) { Event *e = push(f, tick, s->caster, target, TICK); e->value = hit; rise(f); }
}

/* ---- what heroes put on others ------------------------------------------------------------------------------------------------------------------------------------- */
static void apply(Fight *f, int caster, Apply *a, double now) {
    int found[8], up[8], n = 0, all[8], m = alive(f, a->ours ? mine(caster) : !mine(caster), all);
    for (int k = 0; k < m; k++) if ((a->ours && a->kind != SHIELD) || !lord(all[k])) up[n++] = all[k];
    if (!n) return;
    int fr[8], nf = 0, re[8], nr = 0;
    for (int k = 0; k < n; k++) if (front(up[k])) fr[nf++] = up[k]; else re[nr++] = up[k];
    if (a->kind == SILENCE) {
        int *row = a->front ? (nf ? fr : re) : (nr ? re : fr), count = a->front ? (nf ? nf : nr) : (nr ? nr : nf), c = 0;
        double worth[8], best = 0;
        for (int k = 0; k < count; k++) { worth[k] = round6(armour(f, caster, row[k], now)); if (!k || (a->other == 8 ? worth[k] < best : worth[k] > best)) best = worth[k]; }
        int turn = f->turns[a->turn]++;
        for (int k = 0; k < count; k++) if (worth[k] == best) found[c++] = row[k];
        int chosen = one_of(f, found, c, turn);
        if (!warded(f, chosen, now)) f->silenced[chosen] = most(f->silenced[chosen], now + a->lasts);
        return;
    }
    int c = 0;
    if (a->other == 2) {
        double low = 0; int best = 0;
        for (int k = 0; k < n; k++) { double part = f->hp[up[k]] / most(f->top[up[k]], 1.0); if (!best || part < low || (part == low && up[k] < best)) { low = part; best = up[k]; } }
        found[c++] = best;
    } else {
        int turn = f->turns[a->turn]++;
        if (f->dice && a->kind == GUARD) {                          /* at random, front row and Overlord first */
            int mixed[8];
            if (nf) { sample(f, fr, nf, nf, mixed); memcpy(fr, mixed, nf * sizeof(int)); }
            if (nr) { sample(f, re, nr, nr, mixed); memcpy(re, mixed, nr * sizeof(int)); }
            turn = 0;
        }
        for (int k = 0; k < nf && c < a->wide; k++) found[c++] = fr[(turn + k) % nf];
        for (int k = 0; k < nr && c < a->wide; k++) found[c++] = re[(turn + k) % nr];
    }
    double away = 0;                                                /* the flight is measured to ONE random ally among those chosen; everyone gets it at that moment. Wiki: Combat-Timeline.md#flight-time */
    if (a->speed && c) {
        if (f->dice) away = flight(f, caster, found[below(f, c)], a->speed);
        else { for (int k = 0; k < c; k++) away += flight(f, caster, found[k], a->speed); away /= c; }
    }
    for (int k = 0; k < c; k++) { Event *e = push(f, now + away, caster, found[k], GIFT); e->skill = (int)(a - f->applies); rise(f); }
}
static void given(Fight *f, const Event *e) {                      /* Mitigation (Murphy, 3 stacks at most) or small shield (Lucius) reaching its ally. Wiki: Heroes.md#status-effects, Formulas.md#13-shields */
    Apply *a = &f->applies[e->skill]; int u = e->target, caster = e->caster;
    if (a->kind == SHIELD) {
        int k = 0;
        for (int i = 0; i < f->nsoak[u]; i++) if (!(f->soak[u][i].who == caster && f->soak[u][i].id == a->id)) f->soak[u][k++] = f->soak[u][i];
        f->nsoak[u] = k;
        if (k >= f->rsoak[u]) { f->bad = 5; return; }
        Soak s = {a->part * f->top[caster], f->clock + a->lasts, a->id, caster};
        f->soak[u][f->nsoak[u]++] = s;
        return;
    }
    double *g = f->guard[u]; int *ng = &f->nguard[u];
    if (*ng >= a->cap) { memmove(g, g + 1, (*ng - 1) * sizeof(double)); (*ng)--; }
    g[(*ng)++] = a->block;
}
static void on_cast(Fight *f, Skill *s, double now) {
    s->casts++;
    for (int k = 0; k < s->ncast; k++) if (s->casts % s->on_cast[k].every == 0) apply(f, s->caster, &f->applies[s->on_cast[k].apply], now);
}
/* "every n auto attacks": Mitigation leaves with the shot, Overwhelm on impact. Wiki: Heroes.md#murphy, Heroes.md#williams */
static void normal_done(Fight *f, Skill *s, double now, int fired) {
    for (int k = 0; k < s->nnormal; k++) { Every *e = &s->on_normal[k]; if ((f->applies[e->apply].kind == GUARD) == fired && ++f->counters[e->counter] % e->every == 0) apply(f, s->caster, &f->applies[e->apply], now); }
}
/* Stuns that start when the skill is fired, before it lands (Schuyler); otherwise she may leave a Disruption. Wiki: Heroes.md#schuyler */
static void shocked(Fight *f, Skill *s, int target, double now) {
    if (!s->stun || !s->early || lord(target)) return;
    if (chance(f, s, s->stun_chance)) stun(f, target, now, s->stun_lasts);
    else if (s->disturbs) f->disturbed[target] = now + f->disturb_tactic;
}

/* ---- targets ------------------------------------------------------------------------------------------------------------------------------------------------------- */
typedef struct { int n, at[MAXTARGETS]; } Group;
static int strongest(Fight *f, int caster, int side) {      /* "highest Attack" means Attack at the start of battle; ties are broken at random. Wiki: Heroes.md#rules-for-every-hero */
    int up[8], n = 0, best[8], c = 0; double top = 0; Camp *camp = &f->camp[side];
    for (int k = 0; k < 5; k++) { int i = camp->slots[k]; if (f->here[i] && !f->dead[i]) { up[n++] = i; if (n == 1 || f->base_attack[i] > top) top = f->base_attack[i]; } }
    if (!n) return caster;
    int turn = f->turn_strong[caster]++;
    for (int k = 0; k < n; k++) if (f->base_attack[up[k]] == top) best[c++] = up[k];
    return one_of(f, best, c, turn);
}
/* Targets of each volley of a skill, from its targeting rule: all, front or back row first, random, lowest HP percentage, highest Attack, opposite, closest. Wiki: Heroes.md#who-aims-at-whom */
static int volleys(Fight *f, Skill *s, const int *foes, int n, int extra, int only, Group *out) {
    int near = nearest(f, s->caster, foes, n), fr[8], nf = 0, re[8], nr = 0, count = only ? only : (s->cast > 1 ? s->cast : 1) + extra, tmp[MAXTARGETS];
    if (count > MAXVOLLEYS || s->wide > MAXTARGETS) { f->bad = 6; return 0; }
    for (int k = 0; k < n; k++) if (front(foes[k])) fr[nf++] = foes[k]; else re[nr++] = foes[k];
    for (int v = 0; v < count; v++) {
        Group *g = &out[v]; int turn = s->turn++; g->n = 0;
        if (s->other == 2) {
            int heroes[8], h = 0, low[8], c = 0; double part[8], best = 0;
            for (int k = 0; k < n; k++) if (!lord(foes[k])) heroes[h++] = foes[k];
            if (!h) { memcpy(heroes, foes, n * sizeof(int)); h = n; }
            for (int k = 0; k < h; k++) { part[k] = round6(f->hp[heroes[k]] / most(f->top[heroes[k]], 1.0)); if (!k || part[k] < best) best = part[k]; }
            for (int k = 0; k < h; k++) if (part[k] == best) low[c++] = heroes[k];
            mixed(f, low, c, s->caster, turn, tmp); g->at[g->n++] = tmp[0];
        } else if (s->other == 11) {                          /* the enemy with the most HP left. Wiki: Heroes.md#morrison */
            int best = foes[0];
            for (int k = 1; k < n; k++) if (lord(best) || (!lord(foes[k]) && f->hp[foes[k]] > f->hp[best])) best = foes[k];
            g->at[g->n++] = best;
        } else if (s->other == 6) { int best = strongest(f, s->caster, !mine(s->caster)); g->at[g->n++] = in(foes, n, best) ? best : near; }
        else if (s->place == 0) { memcpy(g->at, foes, n * sizeof(int)); g->n = n; }
        else if (s->place == 5 || s->place == 6) {
            int first = s->place == 5 ? nf > 0 : nr == 0;
            memcpy(g->at, first ? fr : re, (first ? nf : nr) * sizeof(int)); g->n = first ? nf : nr;
        } else if (s->place == 9 || s->place == 10) {
            int several = s->cast > 1, t = several && !f->dice ? turn / s->wide : turn, c = 0;
            if (s->place == 9) { c += mixed(f, fr, nf, s->caster, t, tmp); c += mixed(f, re, nr, s->caster, t, tmp + c); }
            else { c += mixed(f, re, nr, s->caster, t, tmp); c += mixed(f, fr, nf, s->caster, t, tmp + c); }
            if (c > s->wide) c = s->wide;
            if (several) g->at[g->n++] = one_of(f, tmp, c, turn); else { memcpy(g->at, tmp, c * sizeof(int)); g->n = c; }
        } else if (s->place == 4) { mixed(f, foes, n, s->caster, turn, g->at); g->n = n < s->wide ? n : s->wide; }
        else if (s->place == 14) {
            while (g->n < s->wide) { mixed(f, foes, n, s->caster, turn, tmp); for (int k = 0; k < n && g->n < s->wide; k++) g->at[g->n++] = tmp[k]; }
        } else {
            int c = s->caster, faced = c == 13 ? 14 : c == 14 ? 13 : c <= 5 ? c + 5 : c - 5;
            g->at[g->n++] = s->place == 12 && in(foes, n, faced) ? faced : near;
        }
    }
    return count;
}
static double travel(Fight *f, Skill *s, Group *g, const int *foes, int n) {
    int whole = g->n == n;
    for (int k = 0; whole && k < n; k++) whole = in(g->at, g->n, foes[k]);
    return arrival(f, s->speed, s->delay, s->caster, g->at, whole ? g->n : 1);
}

/* ---- effects with a fixed date ------------------------------------------------------------------------------------------------------------------------------------- */
static void pose(Fight *f, Made *m, int at) {
    int list[1], *to = m->target, n = m->ntargets;
    if (m->strongest) { list[0] = strongest(f, m->who, mine(m->who)); to = list; n = 1; }
    for (int t = 0; t < n; t++) {
        int unit = to[t];
        if (cancels(f, unit, m->debuff, f->clock)) continue;
        if (m->cap <= 1) { put(f, unit, key(m->id, m->who, -1), m->n, m->stat, m->value, 1.0, m->end, m->dies); continue; }
        int *keys = &f->layers[(m->layers * SLOTS + unit) * 32], *count = &f->nlayer[m->layers * SLOTS + unit], keep[32], k = 0;
        Slot *s = &f->slot[unit];
        for (int i = 0; i < *count; i++) { Buff *b = find(s, key(m->id, m->who, keys[i])); if (b && b->end > f->clock) keep[k++] = keys[i]; }
        int from = k > m->cap - 1 ? k - (m->cap - 1) : 0;
        for (int i = 0; i < from; i++) { Buff *b = find(s, key(m->id, m->who, keep[i])); if (b) { posed(f, unit, b, 0); drop(s, b); } }
        *count = 0;
        for (int i = from; i < k; i++) keys[(*count)++] = keep[i];
        keys[(*count)++] = at;
        put(f, unit, key(m->id, m->who, at), m->n, m->stat, m->value, 1.0, m->end, m->dies);
    }
}
static int due_first(Fight *f) {
    int best = 0;
    for (int k = 1; k < f->ndue; k++) {
        Cast *a = &f->due[k], *b = &f->due[best]; Skill *x = &f->skill[a->skill], *y = &f->skill[b->skill];
        if (a->when != b->when ? a->when < b->when : x->caster != y->caster ? x->caster < y->caster : x->id < y->id) best = k;
    }
    return best;
}
/* Drone chip effect in flight: time to one random standing unit (`flies` 2: the drone itself counts, with no delay); the average without dice. Wiki: Combat-Timeline.md#combat-drone */
static double chip_flight(Fight *f, const int *to, int n, const double *away, int flies) {
    double seen[9], sum = 0; int k = 0;
    for (int i = 0; i < n; i++) if (!f->dead[to[i]]) { seen[k++] = away[i]; sum += away[i]; }
    if (flies == 2) seen[k++] = 0;
    return !k ? 0 : f->dice ? seen[below(f, k)] : sum / k;
}
static double drone_next(Fight *f) { return f->in_flight ? f->next_volley : f->next_volley - f->drone_flight; }
/* One drone shot: no critical, no morale, x0.8 against Aircraft. Wiki: Formulas.md#12-drone */
static double drone_shot(Fight *f, Volley *v, int spot, double now) {
    if (v->computed == 2) {                             /* our drone on a monster */
        Pve *t = &f->pve[spot]; const double *b = totals(f, spot, now); double attack = v->attack, defence = t->def * (1 + b[DEF_UP] - b[DEF_DOWN]);
        double taken = most(1 - (t->cut + b[CUT]) - (t->cut1[0] + b[CUT1]) + (t->more + b[MORE]) + (t->more1 + b[MORE1]), 0.25) * most(1 - (t->res + b[RES]) - (t->res1[0] + b[RES1]), 0.0) / (1 + (t->shield + b[SH]));
        return attack * attack / (attack + defence) * v->value[0] * taken * (f->type[spot] == 3 ? 0.8 : 1.0);
    }
    if (v->computed == 3) {                             /* a monster's drone on our units */
        double out = monster(f, 12, spot, v->attack, v->value[0], 0, 1.0, now);
        out *= 1 - totals(f, spot, now)[AUTO];
        return f->type[spot] == 3 ? out * (0.8 - f->pve[spot].v_held) : out;
    }
    Theirs *t = &f->theirs[spot][0];
    int kind = f->type[spot];
    if (!f->near_ok[v->owner == 11] || !f->known[spot] || !t->ok) return 0.0;
    const double *b = totals(f, spot, now);
    double up = t->up + b[DEF_UP] - (lord(spot) ? 0.0 : b[DEF_DOWN]), defence = (t->scaled * up + t->flat) * t->share, attack = v->attack;
    double taken = most(1 - (t->cut + b[CUT]) - (t->cut1 + b[CUT1]) + (t->more + b[MORE]) + (t->more1 + b[MORE1]), 0.25);
    double resist = most(1 - (t->res + b[RES]) - (t->res1 + b[RES1]), 0.0) / (1 + (t->shield + b[SH]) + (kind ? t->by_type + b[SH + kind] : 0.0));
    double counter = kind == 3 ? 0.80 - t->held : 1.0;
    return attack * attack / (attack + K1 * defence) * v->value[0] * taken * resist * counter * (1 - b[AUTO]);
}
/* Everything whose date is known in advance, in this order when dates are equal: stuns of season vehicles, support casts, buffs, counterattack windows (Adam), focus orders (Marshall),
 * drone shots, shields. A support whose caster is stunned at launch is lost. Wiki: Combat-Timeline.md#control-effects, Combat-Timeline.md#combat-drone, Combat-Timeline.md#shields */
static void scheduled(Fight *f) {
    double clock = f->clock;
    while (f->surge < f->nsurge && f->surges[2 * f->surge] <= clock) {
        double when = f->surges[2 * f->surge]; int who = (int)f->surges[2 * f->surge + 1], up[8], heroes[8], h = 0, rear[8], r = 0; f->surge++;
        int n = alive(f, !mine(who), up);
        for (int k = 0; k < n; k++) if (!lord(up[k])) { heroes[h++] = up[k]; if (!front(up[k])) rear[r++] = up[k]; }
        int *row = r ? rear : heroes, count = r ? r : h;
        if (count && !f->dead[who] && !blocks(f, who, 0, when)) stun(f, f->dice ? row[below(f, count)] : row[(int)(f->phase[who] * count)], when, f->surge_lasts);
    }
    while (f->ndue) {
        Cast *d = &f->due[due_first(f)]; double when = d->when; Skill *s = &f->skill[d->skill];
        if (when > clock) break;
        d->when = when + d->period;
        if (!f->dead[s->caster] && !blocks(f, s->caster, 0, when)) on_cast(f, s, when);
    }
    while (f->made < f->nmade && f->mades[f->made].lands <= clock) {
        Made *m = &f->mades[f->made];
        if (m->flies) {                                     /* just launched: put back in the list at its time of arrival */
            Made sent = *m; int k = f->made; double away = chip_flight(f, m->target, m->ntargets, m->away, m->flies);
            sent.flies = 0; sent.lands += away; sent.end += away;
            for (; k + 1 < f->nmade && f->mades[k + 1].lands < sent.lands; k++) f->mades[k] = f->mades[k + 1];
            f->mades[k] = sent;
            continue;
        }
        if (!f->dead[m->who] && !stunned(f, m->who, m->sent)) pose(f, m, f->made);
        f->made++;
    }
    for (int side = 1; side >= 0; side--) {
        Camp *c = &f->camp[side];
        while (c->open < c->nopen && c->opening[c->open].when + SAME <= clock) {
            Opening *o = &c->opening[c->open++]; int up[8], n = 0;
            for (int k = 0; k < o->n; k++) if (f->here[o->holder[k]] && !f->dead[o->holder[k]]) up[n++] = o->holder[k];
            if (f->dead[o->giver] || !n || stunned(f, o->giver, o->when)) continue;
            Window *w = &c->window[c->nwindow++];
            w->from = o->when + arrival(f, o->speed, o->delay, o->giver, up, n); w->until = w->from + o->lasts; w->state = o->state; w->n = o->n;
            memcpy(w->holder, o->holder, sizeof o->holder);
        }
    }
    for (int a = 0; a < f->nassault; a++) {
        Assault *z = &f->assaults[a];
        for (; z->next <= clock; z->next += z->period) {
            int leader = z->leader; Camp *c = &f->camp[mine(leader)];
            if (f->dead[leader] || stunned(f, leader, clock)) continue;
            int best = strongest(f, leader, mine(leader));
            c->leader = best != leader ? leader : 0; c->follower = best; c->follow_from = z->next; c->follow_until = z->next + f->assault_lasts;
            if (++z->count % f->arm_every == 0 && z->arm) {
                for (int k = 0; k < 2; k++) put(f, best, key(f->arm[k].id, leader, -1), 1, f->arm[k].stat, f->arm[k].value, 1.0, z->next + f->arm_buff_lasts[k], f->arm[k].dies);
                push(f, z->next + f->reset_delay, best, 0, RESET); rise(f);
            }
        }
    }
    while (f->nvolley && drone_next(f) <= clock) {          /* the drone aims, then `drone_flight` later hits those still standing */
        for (int v = 0; v < f->nvolley && f->in_flight; v++) {
            Volley *z = &f->volleys[v];
            for (int k = 0; k < z->aimed; k++) {
                int spot = z->aim[k];
                if (f->dead[spot]) continue;
                double amount = z->computed ? drone_shot(f, z, spot, clock) * f->factor[z->owner == 11] : z->value[spot];
                if (amount) { Event *e = push(f, clock, z->owner, spot, VALUE); e->value = amount; rise(f); }
                put(f, spot, key(z->id, z->owner, -1), 1, &z->stat, &z->amount, 1.0, f->next_volley + z->lasts, z->dies);
            }
        }
        if (f->in_flight) { f->in_flight = 0; f->next_volley += f->drone_period; continue; }
        for (int v = 0; v < f->nvolley; v++) {
            Volley *z = &f->volleys[v]; int up[8], n = alive(f, z->owner != 11, up), fr[8], nf = 0, re[8], nr = 0, order[MAXTARGETS], c = 0;
            for (int k = 0; k < n; k++) if (up[k] == 13 && !f->both && !(z->owner == 12 && f->awake)) continue; else if (front(up[k])) fr[nf++] = up[k]; else re[nr++] = up[k];
            int turn = (int)floor(f->next_volley / f->drone_period) % (nr ? nr : 1);
            if (f->dice) for (int i = nr - 1; i > 0; i--) { int j = below(f, i + 1), t = re[i]; re[i] = re[j]; re[j] = t; }
            if (z->owner == 12 && f->awake) c = mixed(f, fr, nf, 12, (int)floor(f->next_volley / f->drone_period), order); else for (int k = 0; k < nf; k++) order[c++] = fr[k];
            for (int k = 0; k < nr; k++) order[c++] = re[(turn + k) % nr];
            z->aimed = 0; for (int k = 0; k < c && k < z->count; k++) z->aim[z->aimed++] = order[k];
        }
        f->in_flight = 1;
    }
    for (; f->grant < f->ngrant && f->grants[f->grant].when + SAME <= clock; f->grant++) {
        Grant *g = &f->grants[f->grant];
        if (g->flies) {
            Grant sent = *g; int k = f->grant; double away = chip_flight(f, g->target, g->n, g->away, g->flies);
            sent.flies = 0; sent.when += away; sent.end += away;
            for (; k + 1 < f->ngrant && f->grants[k + 1].when < sent.when; k++) f->grants[k] = f->grants[k + 1];
            f->grants[k] = sent;
            f->grant--;
            continue;
        }
        if (f->dead[g->who] || stunned(f, g->who, g->when)) continue;
        for (int k = 0; k < g->n; k++) {
            int u = g->target[k], bare = 1;
            if (f->dead[u]) continue;
            if (g->bare) { for (int i = 0; i < f->nsoak[u]; i++) if (f->soak[u][i].end > g->when && f->soak[u][i].amount > 0) bare = 0; if (!bare) continue; }
            if (f->nsoak[u] >= f->rsoak[u]) { f->bad = 5; return; }
            Soak s = {g->amount, g->end, 0, g->who};
            f->soak[u][f->nsoak[u]++] = s;
            if (g->bare) break;
        }
    }
}
static double next_scheduled(Fight *f) {
    double t = INFINITY;
    for (int k = 0; k < f->nassault; k++) t = least(t, f->assaults[k].next);
    if (f->surge < f->nsurge) t = least(t, f->surges[2 * f->surge]);
    for (int k = 0; k < f->ndue; k++) t = least(t, f->due[k].when);
    if (f->made < f->nmade) t = least(t, f->mades[f->made].lands);
    for (int k = 0; k < 2; k++) if (f->camp[k].open < f->camp[k].nopen) t = least(t, f->camp[k].opening[f->camp[k].open].when + SAME);
    if (f->nvolley) t = least(t, drone_next(f));
    if (f->grant < f->ngrant) t = least(t, f->grants[f->grant].when + SAME);
    return t;
}

/* ---- summon (Pebble) ----------------------------------------------------------------------------------------------------------------------------------------------- */
/* Pebble arrives once per battle: at Carlie's second Tactics, or SUMMON_FALL after her fall. It hits the enemy with the highest Attack. Wiki: Heroes.md#carlie */
static void call(Fight *f, Summon *p) {
    int foes[8], n = alive(f, !mine(p->who), foes);
    p->done = 1;
    if (!n) return;
    memcpy(p->frozen, totals(f, p->who, f->clock), sizeof p->frozen);       /* its hero's effects, frozen at this instant */
    p->frozen[DMG] -= p->less; p->frozen[VERSUS] = 0.0;                                              /* the hero's damage bonuses it doesn't have */
    int best = strongest(f, p->who, !mine(p->who)), target = in(foes, n, best) ? best : foes[0];
    deliver(f, f->clock, &f->skill[p->skill], target, p->coef, p->magic, f->clock + p->away[target], 1);
    double lasts = 0;
    if (f->dice) lasts = p->away[foes[below(f, n)]]; else { for (int k = 0; k < n; k++) lasts += p->away[foes[k]]; lasts /= n; }
    Event *e = push(f, f->clock + lasts, p->who, 0, AURA); e->skill = (int)(p - f->summons); rise(f);
}
static void aura(Fight *f, Summon *p) {
    int foes[8], n = alive(f, !mine(p->who), foes);
    for (int k = 0; k < n; k++) if (!cancels(f, foes[k], p->debuff, f->clock)) put(f, foes[k], key(p->id, p->who, -1), 1, &p->stat, &p->value, 1.0, FOREVER, p->dies);
}
static Summon *summoned(Fight *f, const Event *e) {
    for (int k = 0; e->kind == HIT && k < f->nsummon; k++) if (f->summons[k].skill == e->skill) return &f->summons[k];
    return NULL;
}

/* ---- a hit lands --------------------------------------------------------------------------------------------------------------------------------------------------- */
/* Furious Hunt: the Overlord strikes after enough allied criticals, with a minimum rest between two. Wiki: Overlord.md#what-each-skill-does, Formulas.md#11-overlord */
static void hunt(Fight *f, int caster, double expected, Skill *by) {
    Camp *c = &f->camp[mine(caster)];
    if (c->need <= 0 || c->hunt < 0 || (c->hunted_by == caster && c->hunted_at == f->clock)) return;
    if (by->twice) expected *= 2;
    c->pool += expected;
    if (c->pool < c->need) return;
    c->pool = fmod(expected, 1.0) ? c->pool - c->need : 0.0;
    c->hunted_at = f->clock; c->hunted_by = caster;
    if (f->clock - c->last < c->rest) return;
    c->last = f->clock;
    int foes[8], n = alive(f, !mine(caster), foes);
    for (int k = 0; n && k < c->hits; k++) {
        int target = one_of(f, foes, n, c->hunt_turn); c->hunt_turn++;
        deliver(f, f->clock, &f->skill[c->hunt], target, c->burst, 0, f->clock + flight(f, c->lord, target, 20.0), 1);
    }
}
/* Season resistance and morale, between 1 and 2. Between players, morale is unit against unit: each one's own card raises its hits and lowers those it takes. Elsewhere `morale` is 0: it is already in `mult`.
 * Wiki: Formulas.md#9-morale, Formulas.md#16-season-resistance, Morale-and-Troops.md#morale */
static double edge(const Fight *f, int caster, int target) {
    double plain = f->mult[caster][target == 14];
    return f->morale[caster] ? plain * least(most(f->morale[caster] / f->card[target], 1.0), 2.0) : plain;
}
/* One hit on impact, with the buffs active at that moment: formula, critical, morale and resistance, Mitigation, damage-over-time bonus, then what the hit leaves behind.
 * Wiki: Heroes.md#rules-for-every-hero, Formulas.md#8-critical-hits, Heroes.md#status-effects */
static double hit(Fight *f, const Event *e, Summon *by) {
    Skill *s = &f->skill[e->skill]; int caster = e->caster, target = e->target, n = e->n, normal = s->normal, magic = s->energy || (e->magic && (f->both || mine(caster)));
    double clock = f->clock, val;
    if (f->immortal && !mine(caster)) return 0.0;
    if (by) {                                               /* the summon hits with its hero's frozen effects, and without morale */
        Slot *own = &f->slot[caster];
        memcpy(own->sum, by->frozen, sizeof own->sum); own->from = -INFINITY; own->until = INFINITY; own->fresh = 1;
    }
    if (s->heavy) {                                         /* Devastation Shell: a share of the target's current HP, no reduction, no critical, but limited by the caster's Attack. Wiki: Heroes.md#morrison */
        val = least(s->heavy * f->hp[target], s->roof * might(f, caster, target, magic, clock));
        for (int k = 0; k < s->nweak; k++) stack(f, target, &s->weak[k], caster, clock);
        s->hits++; s->total += val;
        double *row = line(f);
        if (row) { row[0] = f->plays[caster] ? 2 : 1; row[1] = e->when; row[2] = caster; row[3] = s->id; row[4] = target; row[5] = row[6] = val; }
        return val;
    }
    val = strike(f, caster, target, e->coef, magic, 1.0, clock);
    if (by && f->rules == CODEBOSS) val /= f->power;
    if (!val) { if (by) f->slot[caster].fresh = 0; return 0.0; }
    double plain = val, ratio = by ? f->alone[caster] : edge(f, caster, target);
    const double *a = totals(f, caster, clock), *b = totals(f, target, clock);
    double rate = least(most(f->crit[caster] - f->critres[target] + a[CRIT] - b[CRITRES], 0.0), 1.0);
    if (f->dice) rate = uniform(f) < rate ? 1.0 : 0.0;
    val *= 1.0 + rate * (f->critx[caster] + a[CRITX] - b[CRITXRES] - f->critxres[target] - 1.0);
    val *= ratio;
    if (by) f->slot[caster].fresh = 0;
    double burning = plain, share = 1.0;
    /* Auto attacks and counterattacks: the attacker's own bonus or malus and what the target takes more or less from them add up. Wiki: Formulas.md#auto-attacks-and-counterattacks */
    if (normal || n < 0) share = 1 + (n < 0 ? a[COUNTERS] : a[NORMALS]) - b[AUTO];
    if (normal && n >= 0) {
        if ((f->both || !mine(caster)) && f->nguard[target]) { share *= f->guard[target][0]; memmove(f->guard[target], f->guard[target] + 1, --f->nguard[target] * sizeof(double)); }
        if (f->both || mine(caster)) normal_done(f, s, clock, 0);
    }
    val *= share; plain *= share;
    if (s->needle && chance(f, s, f->distract)) f->disturbed[target] = clock + f->disturb_hit;
    if (s->stun && !s->early) stun(f, target, clock, s->stun_lasts);
    share = 1.0;
    if (s->charge >= 0) {                                   /* EM Induction: more damage per stack already on the target. Wiki: Heroes.md#tesla */
        Charges *c = &f->charges[s->charge * SLOTS + target]; int up = 0;
        for (int k = 0; k < c->n; k++) up += c->end[k] > clock;
        share = 1.0 + least(s->gain * up, f->charged_cap);
    }
    val *= share; plain *= share; burning *= share;
    s->hits++; s->total += val;
    double *row = line(f);
    if (row) { row[0] = f->plays[caster] ? 2 : 1; row[1] = e->when; row[2] = caster; row[3] = s->id; row[4] = target; row[5] = val; row[6] = plain * ratio; row[7] = rate; }
    if (f->vortex[caster] && n >= 0 && normal) { f->vortex[caster]--; vortex(f, caster); }
    if (s->mark >= 0 && n <= 0) mark(f, caster, target, &f->marks[s->mark]);
    for (int k = 0; k < s->nweak; k++) stack(f, target, &s->weak[k], caster, clock);
    if (!f->plays[caster] || by) return val;
    if (s->dot) {
        double part = burn(f, s, target, e->coef, magic);
        for (int k = 0; k < s->grant; k++) ignite(f, s, target, clock, burning * ratio * part * (1.0 - total(f, target, FURY, clock)));
        if (normal && s->echo) { Event *x = push(f, clock + f->echo_delay, caster, target, ECHO); x->skill = e->skill; x->coef = e->coef; x->magic = magic; rise(f); }
    }
    Camp *c = &f->camp[mine(caster)];
    /* Lethal Fireworks: from 4 stacks, each rocket splashes 3 other enemies. Wiki: Heroes.md#kimberly */
    if (s->blast && f->amp[caster] >= f->blast_at) {
        int near[8], m = 0, struck[8], wide;
        for (int k = 0; k < f->nunits; k++) { int i = f->order[k]; if (mine(i) != mine(caster) && !f->dead[i] && i != target && !lord(i)) near[m++] = i; }
        int turn = f->turn_blast[caster]++;
        wide = f->blast_wide < m ? f->blast_wide : m;
        if (f->dice) sample(f, near, m, wide, struck); else for (int k = 0; k < wide; k++) struck[k] = near[(turn + k) % m];
        for (int k = 0; k < wide; k++) { Event *x = push(f, clock + f->blast_delay, caster, struck[k], VALUE); x->value = val * f->blast_part; rise(f); }
    }
    if (rate && normal) {
        if (f->layered[caster]) {
            int stat = DMG2; f->crits[caster] += rate;
            f->amp[caster] = most(f->amp[caster], least(f->amp[caster] + rate, c->layer_cap + (clock < f->raise_until[caster] ? f->raise[caster] : 0.0)));      /* Energy Amplification; the limit is higher during the first 20 s of an awakened Kimberly. Wiki: Heroes.md#kimberly-priceless-resolve */
            double up = f->layer_bonus * f->amp[caster];
            put(f, caster, key(500940, caster, -1), 1, &stat, &up, 1.0, FOREVER, f->layer_dies);
        } else if (lord(caster) && c->dom) {
            int stat = DMG; c->crits += rate;
            double up = c->layer_gain * least(c->layer_max, c->crits);
            put(f, caster, key(-1, 800005, -1), 1, &stat, &up, 1.0, FOREVER, 0);
        }
    }
    if (rate && f->here[c->lord] && !f->dead[c->lord]) hunt(f, caster, rate, s);
    return val;
}
/* EM Induction: each auto attack also adds one stack to another enemy of the back row. Wiki: Heroes.md#tesla */
static void echo(Fight *f, const Event *e) {
    int up[8], rear[8], r = 0, caster = e->caster, n = alive(f, !mine(caster), up); Skill *s = &f->skill[e->skill];
    for (int k = 0; k < n; k++) if (!lord(up[k]) && !front(up[k]) && up[k] != e->target) rear[r++] = up[k];
    if (f->dead[caster] || !r) return;
    int turn = f->turn_echo[caster]++, target = one_of(f, rear, r, turn);
    double plain = strike(f, caster, target, e->coef, e->magic, 1.0, f->clock);
    if (plain) ignite(f, s, target, f->clock, plain * edge(f, caster, target) * burn(f, s, target, e->coef, e->magic) * (1.0 - total(f, target, FURY, f->clock)));
}
/* A counterattack, while Adam's window is open, at most once per second. With 4 or 5 stars and no weapon, Adam gets two such states, one for himself and one for the front row:
 * in the front row he holds both, each with its own one second, so one hit can be answered twice. A stunned hero doesn't answer, an Overwhelmed one does. Every sixth one fires the Armor Break Counter. Wiki: Heroes.md#adam, Combat-Timeline.md#control-effects */
static void counter(Fight *f, int hero, int attacker, int state) {
    Camp *c = &f->camp[mine(hero)]; double clock = f->clock; int open = 0;
    if (clock - f->last_counter[hero][state] < c->counter_gap) return;
    for (int k = 0; k < c->nwindow && !open; k++) open = c->window[k].state == state && c->window[k].from <= clock && clock < c->window[k].until && in(c->window[k].holder, c->window[k].n, hero);
    if (!open || f->dead[hero] || f->dead[attacker] || blocks(f, hero, 0, clock)) return;
    Skill *s = &f->skill[f->normal[hero]];
    f->last_counter[hero][state] = clock;
    for (int k = 0, shots = 1 + (int)total(f, hero, s->shells, clock); k < shots; k++)
        deliver(f, clock, s, attacker, f->normal_coef[hero] * c->ratio, f->normal_magic[hero], clock + flight(f, hero, attacker, 20.0), -1);
    if (++c->counters < f->breaker_every) return;
    c->counters = 0;
    int foes[8], n = alive(f, !mine(hero), foes);
    for (int k = 0; n && k < 6; k++) {
        int i = c->slots[k];
        if (!f->here[i] || f->arm_skill[i] < 0 || f->dead[i] || stunned(f, i, clock)) continue;
        int target = nearest(f, i, foes, n);
        deliver(f, clock, &f->skill[f->arm_skill[i]], target, f->arm_coef, 0, clock + flight(f, i, target, f->arm_speed), 1);
    }
}
/* Skills that fire one shot after another choose each target when that shot leaves. Wiki: Combat-Timeline.md#flight-time */
static void depart(Fight *f, const Event *e) {
    Skill *s = &f->skill[e->skill]; int foes[8], n = alive(f, !mine(e->caster), foes); Group g[1];
    if (f->dead[e->caster] || !n || !volleys(f, s, foes, n, 0, 1, g)) return;
    double lands = f->clock + travel(f, s, g, foes, n);
    for (int k = 0; k < g->n; k++) { deliver(f, e->when, s, g->at[k], e->coef, e->magic, lands, e->n + k); shocked(f, s, g->at[k], f->clock); }
}
/* Vortex Resonance: the lightning leaves 1 ms after it lands, towards another random enemy, and goes on even if its target fell on the way. Wiki: Heroes.md#tesla-vortex-resonance */
static void bounce(Fight *f, const Event *e) {
    Skill *s = &f->skill[e->skill]; int foes[8], others[8], m = 0, n = alive(f, !mine(e->caster), foes);
    for (int k = 0; k < n; k++) if (foes[k] != e->target) others[m++] = foes[k];
    if (!m) return;
    int next = one_of(f, others, m, s->turn); s->turn++;
    deliver(f, e->when, s, next, e->coef, e->magic, f->clock + 1.0 + flight(f, e->target, next, s->speed), e->n + 1);
}
/* Atomic Blast with Fiona's exclusive weapon: removes attribute buffs given by enemy heroes, at random, one stack at a time: first those that protect against physical damage, last those that protect against energy damage; one more for every `dispel_step` stacks of damage over time on the enemies. Wiki: Heroes.md#fiona */
static void dispel(Fight *f, const Event *e) {
    Skill *s = &f->skill[e->skill]; int foes[8], n = alive(f, !mine(e->caster), foes), count = s->dispel, burning = 0;
    if (f->dead[e->caster]) return;
    if (s->dispel_step) {
        for (int k = 0; k < n; k++) for (int j = 0; j < f->nslot; j++) { Charges *c = &f->charges[j * SLOTS + foes[k]]; for (int i = 0; i < c->n; i++) burning += c->end[i] > f->clock; }
        burning /= s->dispel_step;
        count += burning < s->dispel_most ? burning : s->dispel_most;
    }
    for (; count > 0; count--) {
        int m = 0, who[256], at[256]; double first = INFINITY;
        for (int k = 0; k < n; k++) {
            Slot *slot = &f->slot[foes[k]];
            for (int i = 0; i < slot->count; i++) {
                Buff *b = &slot->at[i]; double tier = INFINITY;
                if (b->end <= f->clock) continue;
                for (int j = 0; j < f->nclear; j++) if (f->clear[j] == b->key.a) { tier = f->tier[j]; break; }
                if (tier == INFINITY || tier > first) continue;
                if (tier < first) { first = tier; m = 0; }
                if (m < 256) { who[m] = foes[k]; at[m++] = i; }
            }
        }
        if (!m) return;
        int pick = f->dice ? below(f, m) : s->turn++ % m, unit = who[pick]; Slot *slot = &f->slot[unit]; Buff *b = &slot->at[at[pick]];
        if (b->key.a == 500940 && f->amp[unit] > 1) {           /* all stacks in one line: takes one */
            f->amp[unit] -= 1; b->value[0] = f->layer_bonus * f->amp[unit]; slot->fresh = 0; posed(f, unit, b, b->end);
            continue;
        }
        if (b->key.a == 500940) f->amp[unit] = 0;
        posed(f, unit, b, 0); drop(slot, b);
    }
}
/* What is left of `amount` after the shields of a unit. Wiki: Combat-Timeline.md#shields, Formulas.md#13-shields */
static double absorb(Fight *f, int target, double amount) {
    int m = f->nsoak[target], order[256];
    for (int k = 0; k < m; k++) { int i = k; while (i && f->soak[target][order[i - 1]].end > f->soak[target][k].end) { order[i] = order[i - 1]; i--; } order[i] = k; }
    for (int k = 0; k < m; k++) {
        Soak *s = &f->soak[target][order[k]];
        if (s->end <= f->clock || amount <= 0 || s->amount <= 0) continue;
        double used = least(s->amount, amount);
        s->amount -= used; amount -= used;
        if (s->amount <= 0 && f->breaker[s->who]) { Layer w = f->haste; w.stack += s->who; stack(f, target, &w, s->who, f->clock); }
    }
    return amount;
}
/* Stetmann with his exclusive weapon: just before the hit, a shielded target takes an extra 100% of his Attack, on the shield only: no Defense, reduction or critical. Wiki: Heroes.md#stetmann */
static void shatter(Fight *f, const Event *e) {
    Skill *s = &f->skill[e->skill]; double raw = s->breaks * might(f, e->caster, e->target, s->energy, f->clock), done = raw - absorb(f, e->target, raw), *row = f->log && done > 0 ? line(f) : NULL;
    if (row) { row[0] = 3; row[1] = f->clock; row[2] = e->caster; row[3] = s->id; row[4] = e->target; row[5] = done; row[6] = e->n < 0; }
    f->dealt[e->caster] += done;
}
/* The next event. A hit is lost if its target or its shooter has fallen; damage over time goes on. Shields absorb first, the one closest to expiring before the others, and count as damage dealt; the excess
 * of a killing hit doesn't. Wiki: Combat-Timeline.md#flight-time, Combat-Timeline.md#shields, Combat-Timeline.md#damage-in-the-battle-report */
static void land(Fight *f) {
    Event e = pop(f); int caster = e.caster, target = e.target; double clock = f->clock, val = e.value;
    if (e.kind == DEPARTURE) { depart(f, &e); return; }
    if (e.kind == RESET) {
        for (int k = 0; k < f->ncast; k++) { Skill *s = &f->skill[f->queue[k].skill]; if (s->caster == caster && s->resettable && f->queue[k].when > clock) f->queue[k].when = clock + s->rank; }
        return;
    }
    if (e.kind == ECHO) { echo(f, &e); return; }
    if (e.kind == CALL) { call(f, &f->summons[e.skill]); return; }
    if (e.kind == AURA) { aura(f, &f->summons[e.skill]); return; }
    if (e.kind == DISPEL) { dispel(f, &e); return; }
    if (e.kind == HIT && f->skill[e.skill].bounce > e.n && e.n >= 0 && !(f->dead[caster] && f->died[caster] <= clock - 1)) bounce(f, &e);
    if (f->dead[target]) return;
    Summon *by = summoned(f, &e);
    if (!by && e.kind != TICK && f->dead[caster] && f->died[caster] <= clock - 1) return;
    if (e.kind == GIFT) { given(f, &e); return; }
    if (e.kind == HIT && f->skill[e.skill].breaks && f->nsoak[target]) shatter(f, &e);
    if (e.kind == HIT) val = hit(f, &e, by);
    if (e.kind == TICK) { f->dot_hits[caster]++; f->dot_total[caster] += val; }
    double soaked = val, *row = f->log && val ? line(f) : NULL;
    if (row) { row[0] = 3; row[1] = clock; row[2] = caster; row[3] = e.kind == HIT ? f->skill[e.skill].id : e.kind == TICK ? 0 : -1; row[4] = target; row[5] = val; row[6] = e.kind == HIT && e.n < 0; }
    if (f->nsoak[target]) soaked = absorb(f, target, soaked);
    f->hp[target] -= soaked; f->taken[target] += soaked;
    f->dealt[caster] += val - most(-f->hp[target], 0.0);
    if (f->hp[target] <= 0) {
        f->dead[target] = 1; f->died[target] = clock; f->ndead++;
        for (int u = 1; u < SLOTS; u++) for (int k = 0; k < f->slot[u].count;) { Buff *b = &f->slot[u].at[k]; if (b->dies && b->key.b == target) { posed(f, u, b, 0); drop(&f->slot[u], b); } else k++; }
        for (int k = 0; k < f->nsummon; k++) if (f->summons[k].who == target && !f->summons[k].done) { f->summons[k].done = 1; Event *x = push(f, clock + SUMMON_FALL, target, 0, CALL); x->skill = k; rise(f); }
        return;
    }
    if (e.kind != TICK && !by && f->camp[mine(target)].nwindow && f->here[caster] && f->normal[target] >= 0 && mine(target) != mine(caster) && (f->both || f->awake || !lord(caster)) && !(f->both && e.kind == HIT && e.n < 0)) for (int k = 0; k < 2; k++) counter(f, target, caster, k);
}

/* ---- targets of skills without a PvP targeting rule: Code Bosses and old monster skills ---------------------------------------------------------------------------- */
static int spread(Fight *f, Skill *s, const int *foes, int n, int count, int *out) {
    int c = 0, near = nearest(f, s->caster, foes, n);
    if (s->everyone) { memcpy(out, foes, n * sizeof(int)); return n; }
    if (count > MAXTARGETS) { f->bad = 6; return 0; }
    if (f->plays[s->caster] && s->aim) {
        if (s->aother == 2 && count == 1) {
            double low = 0; int best = 0;
            for (int pass = 0; pass < 2 && !best; pass++) for (int k = 0; k < n; k++) {
                if (!pass && lord(foes[k])) continue;
                double part = f->hp[foes[k]] / most(f->top[foes[k]], 1.0);
                if (!best || part < low || (part == low && foes[k] < best)) { low = part; best = foes[k]; }
            }
            out[0] = best; return 1;
        }
        if (s->aplace == 3 && count == 1) { out[0] = near; return 1; }
        if (s->aplace == 4 || s->aplace == 14) { for (; c < count; c++) out[c] = foes[(s->turn + c) % n]; s->turn += count; return c; }
        if (s->aplace == 9 || s->aplace == 10) {
            int fr[8], nf = 0, re[8], nr = 0, order[16], turn = s->turn++, m = 0, wide = s->awide > 1 ? s->awide : 1;
            for (int k = 0; k < n; k++) { int i = foes[k]; if (front(i) || (!f->both && i < 8)) fr[nf++] = i; if (!front(i) && (f->both || i >= 8)) re[nr++] = i; }
            for (int half = 0; half < 2; half++) { int first = (s->aplace == 9) == !half, *g = first ? fr : re, size = first ? nf : nr; for (int k = 0; k < size; k++) order[m++] = g[(turn + k) % size]; }
            if (m > wide) m = wide;
            for (; c < count; c++) out[c] = order[c % m];
            return c;
        }
    }
    if (count == 1) { out[0] = near; return 1; }
    for (; c < count; c++) out[c] = foes[(c * 7 + 3) % n];
    return c;
}
static void follow_up(Fight *f, Skill *s, double when, const int *foes, int n);
static void launch_spread(Fight *f, Skill *s, double when, const int *foes, int n, int count, double coef, int magic) {
    int caster = s->caster, aimed[MAXTARGETS], m = spread(f, s, foes, n, count, aimed), single = count == 1 && !s->everyone, by = f->taunted_by[caster], whole = m == n && n > 1; Camp *c = &f->camp[mine(caster)];
    if ((f->both || !mine(caster)) && by && f->taunt_until[caster] > when && in(foes, n, by) && single && s->normal) { aimed[0] = by; m = 1; }
    if (single && c->leader && caster == c->follower && c->follow_from <= when && when < c->follow_until && s->basic && in(foes, n, f->last_target[c->leader])) { aimed[0] = f->last_target[c->leader]; m = 1; }
    if (single && c->leader && caster == c->leader && m) f->last_target[caster] = aimed[0];
    for (int k = 0; whole && k < n; k++) whole = in(aimed, m, foes[k]);
    double together = whole && f->plays[caster] && !s->salvo ? flight(f, caster, nearest(f, caster, foes, n), 20.0) : 0.0;
    for (int k = 0; k < m; k++) {
        deliver(f, when, s, aimed[k], coef, magic, when + (together ? together : flight(f, caster, aimed[k], 20.0)) / s->quick + k * s->gap, k);
        shocked(f, s, aimed[k], when);
    }
    follow_up(f, s, when, foes, n);
}

/* ---- one cast ------------------------------------------------------------------------------------------------------------------------------------------------------ */
/* One skill fires, then waits for its cooldown: base / (1 + cooldown speed), or attack speed for auto attacks. A stunned caster loses this cast. McGregor's taunt and Marshall's order redirect auto attacks only,
 * and the order wins. Wiki: Formulas.md#14-cooldowns-and-flight-time, Combat-Timeline.md#control-effects, Heroes.md#who-aims-at-whom */
static int cast(Fight *f, int at) {
    Cast *q = &f->queue[at]; double when = q->when; Skill *s = &f->skill[q->skill]; int caster = s->caster, foes[8], n, magic = q->magic; double coef = q->coef;
    double faster = most(1 + s->base + total(f, caster, s->normal ? FAST_N : FAST_T, when), 0.25);
    q->when = when + q->period * (1 + s->base) / faster;
    if (f->dead[caster]) return 1;
    n = alive(f, !mine(caster), foes);
    if (!n) return 0;
    if (blocks(f, caster, s->normal, when)) return 1;
    on_cast(f, s, when);
    int second = -1;
    for (int k = 0; k < f->nsummon; k++) if (&f->skill[f->summons[k].tactic] == s && s->casts == 2 && !f->summons[k].done) second = k;
    if (second >= 0) call(f, &f->summons[second]);
    if (s->normal) normal_done(f, s, when, 1);
    if (s->taunt) {
        int turned = ++f->taunts_done[caster], first[8], a = 0, others[8], o = 0, struck[16], c = 0;
        for (int k = 0; k < n; k++) if (front(foes[k]) == s->taunt_front) first[a++] = foes[k]; else others[o++] = foes[k];
        int turn = f->dice ? below(f, o ? o : 1) : turned % (o ? o : 1);
        for (int k = 0; k < a; k++) struck[c++] = first[k];
        for (int k = 0; k < o; k++) struck[c++] = others[(turn + k) % o];
        for (int k = 0; k < c && k < s->taunt_count; k++) {
            int part = struck[k];
            if (when < s->immune[part] && !warded(f, part, when)) { f->taunted_by[part] = caster; f->taunt_until[part] = when + s->taunt_lasts; }
            for (int i = 0; i < f->ntaunt[caster]; i++) { Mark *m = &f->taunt_marks[caster][i]; put(f, part, key(m->id, caster, -1), m->n, m->stat, m->value, 1.0, when + m->cap, m->dies); }
            if (s->tactic >= 0) mark(f, caster, part, &f->marks[s->tactic]);
        }
    }
    if (s->dispel) { Event *e = push(f, when + s->dispel_delay, caster, 0, DISPEL); e->skill = q->skill; rise(f); }
    if (s->silent) return 1;
    int extra = 0, fired = s->count; Camp *c = &f->camp[mine(caster)];
    if (s->mean) {
        s->carry += s->mean; fired = (int)s->carry; s->carry -= fired;
        if (!fired) return 1;
    }
    if (s->per_layer) { s->carry += s->per_layer * f->amp[caster]; extra = (int)(s->carry + SAME); s->carry -= extra; }      /* Priceless Resolve: more rockets per stack. Wiki: Heroes.md#kimberly-priceless-resolve */
    else if (f->layered[caster] && fired > 1) {
        f->carry[caster] += f->amp[caster] + least(f->crits[caster], f->layer_cap_all);
        extra = (int)f->carry[caster]; f->carry[caster] -= extra;
    }
    if (s->legacy) { launch_spread(f, s, when, foes, n, fired + extra, coef, magic); return 1; }
    int shells = (int)total(f, caster, s->shells, when);
    Group g[MAXVOLLEYS];
    int count = volleys(f, s, foes, n, extra + shells, 0, g);
    if (f->bad || count < 1) { if (!f->bad) f->bad = 7; return 0; }
    if (s->normal) {
        int by = f->taunted_by[caster];
        if (c->leader && caster == c->follower && c->follow_from <= when && when < c->follow_until && in(foes, n, f->last_target[c->leader])) { count = 1; g[0].n = 1; g[0].at[0] = f->last_target[c->leader]; }
        else if (by && in(foes, n, by) && f->taunt_until[caster] > when) for (int k = 0; k < count; k++) { g[k].n = 1; g[k].at[0] = by; }
        f->last_target[caster] = g[0].at[0];
    } else if (s->gap && count > 1) {
        for (int k = 1; k < count; k++) { Event *e = push(f, when + s->lead + k * s->gap, caster, 0, DEPARTURE); e->when = when; e->skill = (int)(s - f->skill); e->coef = coef; e->magic = magic; e->n = k; rise(f); }
        count = 1;
    }
    for (int v = 0; v < count; v++) {
        double lands = when + travel(f, s, &g[v], foes, n) + v * s->gap;
        for (int k = 0; k < g[v].n; k++) { deliver(f, when, s, g[v].at[k], coef, magic, lands, v + k); shocked(f, s, g[v].at[k], when); }
    }
    follow_up(f, s, when, foes, n);
    return 1;
}
static void follow_up(Fight *f, Skill *s, double when, const int *foes, int n) {
    if (s->ward && ++s->wards % s->ward == 0) f->ward[s->caster] = when + s->ward_lasts;
    int caster = s->caster;
    /* Shots that go with this one, such as the missiles of an awakened DVA in flight. Wiki: Heroes.md#dva-starred-ace */
    for (int k = 0; k < s->nfollow; k++) {
        Follow *w = &s->follow[k]; Skill *x = &f->skill[w->skill]; int rear;
        if (w->needs) { Slot *own = &f->slot[caster]; int held = 0; for (int i = 0; i < own->count; i++) held |= own->at[i].key.a == w->needs && own->at[i].end > when; if (!held) continue; }
        if (++w->count % w->every) continue;
        if (w->worn >= 0) {
            int up[8], best = 0, m = 0, list[8], tmp[MAXTARGETS];
            for (int i = 0; i < n; i++) { Charges *h = &f->charges[w->worn * SLOTS + foes[i]]; up[i] = 0; for (int j = 0; j < h->n; j++) up[i] += h->end[j] > when; if (up[i] > best) best = up[i]; }
            for (int i = 0; i < n; i++) if (up[i] == best) list[m++] = foes[i];
            mixed(f, list, m, caster, x->turn, tmp); x->turn++; rear = tmp[0];
        } else if (w->wide) {
            Group g[1]; if (!volleys(f, x, foes, n, 0, 1, g)) return;
            double lands = when + travel(f, x, g, foes, n) + w->delay;
            for (int i = 0; i < g->n; i++) deliver(f, when, x, g->at[i], w->coef, w->magic, lands, i);
            continue;
        } else if (x->rule) { Group one[1]; if (!volleys(f, x, foes, n, 0, 1, one)) return; rear = one->at[0]; }
        else { rear = foes[n - 1]; for (int i = n - 1; i >= 0; i--) if (!lord(foes[i])) { rear = foes[i]; break; } }
        deliver(f, when, x, rear, w->coef, w->magic, when + flight(f, caster, rear, 20.0) + w->delay, 0);
    }
}
/* The battle stops the instant the last unit of one side falls. Wiki: Combat-Timeline.md#end-of-the-battle */
static int wiped(Fight *f) {
    for (int side = 0; side < 2; side++) { int all = 1; for (int k = 0; k < 6; k++) { int i = f->camp[side].slots[k]; if (f->here[i] && !f->dead[i]) all = 0; } if (all) return 1; }
    return 0;
}

/* ---- reading the input --------------------------------------------------------------------------------------------------------------------------------------------- */
static int pairs(Fight *f, int *stat, double *val) { int n = taille(f, MAXPAIRS); for (int k = 0; k < n; k++) { stat[k] = entier(f); val[k] = lire(f); if (stat[k] >= STATS) f->bad = 8; } return n; }
static int places(Fight *f, int *to) { int n = taille(f, 8); for (int k = 0; k < n; k++) { to[k] = entier(f); if (to[k] < 1 || to[k] >= SLOTS) { f->bad = 9; to[k] = 1; } } return n; }
static Layer layer(Fight *f) {
    Layer w; w.id = lire(f); w.stat = entier(f); w.value = lire(f); w.lasts = lire(f); w.cap = entier(f); w.debuff = entier(f); w.dies = entier(f); w.stack = entier(f);
    if (w.cap < 1 || w.cap > 32) f->bad = 10;
    return w;
}
static Mark marker(Fight *f) { Mark m; m.id = lire(f); m.dies = entier(f); m.cap = lire(f); m.layers = entier(f); m.n = pairs(f, m.stat, m.value); return m; }
static void load(Fight *f) {
    if (entier(f) != FORMAT) { f->bad = 11; return; }
    f->rules = entier(f); f->both = f->rules == PVP; f->awake = entier(f); f->immortal = entier(f); f->boss_type = entier(f); f->power = lire(f);
    f->nunits = taille(f, 12);
    for (int i = 0; i < SLOTS; i++) { f->normal[i] = f->arm_skill[i] = -1; f->last_counter[i][0] = f->last_counter[i][1] = -1e9; f->slot[i].at = grab(f, MAXBUFF, sizeof(Buff)); f->rsoak[i] = 256; }
    for (int k = 0; k < f->nunits; k++) {
        int i = entier(f); if (i < 1 || i >= SLOTS) { f->bad = 9; return; }
        f->order[k] = i; f->here[i] = 1; f->plays[i] = entier(f); f->base50007[i] = lire(f); f->mult[i][0] = lire(f); f->mult[i][1] = lire(f); f->alone[i] = lire(f); f->known[i] = entier(f); f->type[i] = entier(f); f->hp[i] = lire(f); f->top[i] = lire(f); f->phase[i] = lire(f); f->base_attack[i] = lire(f);
        f->crit[i] = lire(f); f->critx[i] = lire(f); f->critres[i] = lire(f); f->critxres[i] = lire(f);
        f->layered[i] = entier(f); f->breaker[i] = entier(f); f->arm_skill[i] = entier(f); f->normal[i] = entier(f); f->normal_coef[i] = lire(f); f->normal_magic[i] = entier(f); f->vortex[i] = entier(f); f->morale[i] = lire(f); f->card[i] = lire(f); f->raise[i] = lire(f); f->raise_until[i] = lire(f);
        f->soak[i] = grab(f, 256, sizeof(Soak));
        for (int m = 0; m < 2; m++) {
            Ours *o = &f->ours[i][m]; Theirs *t = &f->theirs[i][m];
            if ((o->ok = entier(f))) { double *p = &o->flat; for (int j = 0; j < 10; j++) p[j] = lire(f); }
            if ((t->ok = entier(f))) { double *p = &t->flat; for (int j = 0; j < 14; j++) p[j] = lire(f); }
        }
        if (!f->both) { double *p = (double *)&f->pve[i]; for (size_t j = 0; j < sizeof(Pve) / sizeof(double); j++) p[j] = lire(f); }
        for (int n = taille(f, 32); n > 0; n--) { double stat = lire(f), id = lire(f); int s = (int)stat; double v = lire(f); put(f, i, key(-2, i, id), 1, &s, &v, 1.0, FOREVER, 0); }
    }
    for (int a = 1; a < SLOTS; a++) for (int b = 1; b < SLOTS; b++) if (f->here[a] && f->here[b]) { f->between[a][b] = lire(f); f->aim[a][b] = lire(f); }
    double *numbers[] = {&f->factor[0], &f->factor[1], &f->limit, &f->layer_bonus, &f->layer_cap_all, &f->blast_at, &f->blast_delay, &f->blast_part, &f->echo_delay,
                         &f->assault_lasts, &f->charged_cap, &f->drone_period, &f->distract, &f->disturb_hit, &f->disturb_tactic, &f->reset_delay, &f->surge_lasts, &f->vortex_value, &f->arm_coef, &f->arm_speed};
    for (size_t k = 0; k < sizeof numbers / sizeof *numbers; k++) *numbers[k] = lire(f);
    int *whole[] = {&f->blast_wide, &f->vortex_stat, &f->vortex_dies, &f->layer_dies, &f->arm_every, &f->breaker_every, &f->near_ok[0], &f->near_ok[1]};
    for (size_t k = 0; k < sizeof whole / sizeof *whole; k++) *whole[k] = entier(f);
    for (int k = 0; k < f->nunits; k++) if (f->vortex[f->order[k]]) vortex(f, f->order[k]);
    f->haste = layer(f);
    f->nclear = taille(f, 500); f->clear = grab(f, f->nclear, sizeof(double)); f->tier = grab(f, f->nclear, sizeof(double)); for (int k = 0; k < f->nclear; k++) { f->clear[k] = lire(f); f->tier[k] = lire(f); }
    for (int k = 0; k < 2; k++) { f->arm[k] = marker(f); f->arm_buff_lasts[k] = f->arm[k].cap; }
    for (int side = 0; side < 2; side++) {
        Camp *c = &f->camp[side];
        for (int k = 0; k < 6; k++) c->slots[k] = k == 5 ? (side ? 13 : 14) : (side ? 1 : 6) + k;
        c->lord = c->slots[5]; c->last = -1e9;
        c->layer_cap = entier(f); c->ratio = lire(f); c->counter_gap = lire(f); c->need = lire(f); c->rest = lire(f); c->burst = lire(f); c->hunt = entier(f); c->hits = entier(f);
        c->dom = entier(f); c->layer_gain = lire(f); c->layer_max = lire(f);
        c->nopen = taille(f, 5000); c->opening = grab(f, c->nopen, sizeof(Opening)); c->window = grab(f, c->nopen, sizeof(Window));
        for (int k = 0; k < c->nopen; k++) { Opening *o = &c->opening[k]; o->when = lire(f); o->lasts = lire(f); o->giver = entier(f); o->state = entier(f) & 1; o->speed = lire(f); o->delay = lire(f); o->n = places(f, o->holder); }
    }
    f->nstack = taille(f, 2000); f->nlayers = taille(f, 500); int marks = taille(f, 500), slots = f->nslot = taille(f, 100), turns = taille(f, 1000), counters = taille(f, 1000);
    f->stacks = grab(f, f->nstack * SLOTS * 32, sizeof(double)); f->layers = grab(f, f->nlayers * SLOTS * 32, sizeof(int)); f->nlayer = grab(f, f->nlayers * SLOTS, sizeof(int));
    f->mark_layers = grab(f, marks * SLOTS, sizeof(double)); f->charges = grab(f, slots * SLOTS, sizeof(Charges)); f->turns = grab(f, turns, sizeof(int)); f->counters = grab(f, counters, sizeof(int));
    f->nmark = taille(f, 500); f->marks = grab(f, f->nmark, sizeof(Mark)); for (int k = 0; k < f->nmark; k++) f->marks[k] = marker(f);
    f->napply = taille(f, 500); f->applies = grab(f, f->napply, sizeof(Apply));
    for (int k = 0; k < f->napply; k++) {
        Apply *a = &f->applies[k]; a->id = lire(f); a->kind = entier(f); a->wide = entier(f); a->front = entier(f); a->other = entier(f); a->ours = entier(f); a->lasts = lire(f); a->part = lire(f);
        a->cap = entier(f); a->block = lire(f); a->speed = lire(f); a->turn = entier(f); if (a->cap < 1 || a->cap > 8) f->bad = 10;
    }
    for (int n = taille(f, 12); n > 0; n--) { int i = entier(f); if (i < 1 || i >= SLOTS) { f->bad = 9; return; } f->ntaunt[i] = taille(f, 32); f->taunt_marks[i] = grab(f, f->ntaunt[i], sizeof(Mark)); for (int k = 0; k < f->ntaunt[i]; k++) f->taunt_marks[i][k] = marker(f); }
    f->nskill = taille(f, 1000); f->skill = grab(f, f->nskill, sizeof(Skill));
    for (int k = 0; k < f->nskill && !f->bad; k++) {
        Skill *s = &f->skill[k];
        double *d[] = {&s->id, &s->gap, &s->speed, &s->delay, &s->base, &s->rank, &s->stun_chance, &s->stun_lasts, &s->gain, &s->dot_share, &s->dot_every, &s->dot_lasts, &s->taunt_lasts, &s->mean, &s->quick, &s->heavy, &s->roof, &s->dispel_delay, &s->breaks, &s->ward_lasts, &s->lead};
        int *w[] = {&s->caster, &s->normal, &s->energy, &s->rule, &s->place, &s->other, &s->wide, &s->cast, &s->count, &s->silent, &s->shells, &s->resettable, &s->stun, &s->early, &s->disturbs, &s->needle, &s->charge,
                    &s->echo, &s->blast, &s->twice, &s->planes, &s->dot, &s->dot_slot, &s->dot_cap, &s->grant, &s->everyone, &s->salvo, &s->basic, &s->aim, &s->aplace, &s->aother, &s->awide, &s->legacy, &s->taunt, &s->taunt_count, &s->taunt_front, &s->tactic, &s->mark, &s->bounce, &s->dispel, &s->dispel_step, &s->dispel_most, &s->ward, &s->per_layer};
        for (size_t j = 0; j < sizeof d / sizeof *d; j++) *d[j] = lire(f);
        for (size_t j = 0; j < sizeof w / sizeof *w; j++) *w[j] = entier(f);
        if (s->dot && (s->dot_cap > 64 || s->dot_every <= 0)) f->bad = 10;
        if (s->taunt) for (int i = 1; i < SLOTS; i++) s->immune[i] = lire(f);
        s->nweak = taille(f, 64); s->weak = grab(f, s->nweak, sizeof(Layer)); for (int j = 0; j < s->nweak; j++) s->weak[j] = layer(f);
        s->nself = taille(f, 64); s->self = grab(f, s->nself, sizeof(Layer)); for (int j = 0; j < s->nself; j++) s->self[j] = layer(f);
        s->ncast = taille(f, 64); s->on_cast = grab(f, s->ncast, sizeof(Every)); for (int j = 0; j < s->ncast; j++) { s->on_cast[j].every = entier(f); s->on_cast[j].apply = entier(f); }
        s->nnormal = taille(f, 64); s->on_normal = grab(f, s->nnormal, sizeof(Every)); for (int j = 0; j < s->nnormal; j++) { Every *e = &s->on_normal[j]; e->every = entier(f); e->apply = entier(f); e->counter = entier(f); }
        s->nfollow = taille(f, 64); s->follow = grab(f, s->nfollow, sizeof(Follow)); for (int j = 0; j < s->nfollow; j++) { Follow *w2 = &s->follow[j]; w2->skill = entier(f); w2->coef = lire(f); w2->magic = entier(f); w2->worn = entier(f); w2->every = entier(f); w2->delay = lire(f); w2->needs = lire(f); w2->wide = entier(f); if (w2->every < 1) f->bad = 10; }
    }
    f->ncast = taille(f, 1000); f->queue = grab(f, f->ncast, sizeof(Cast));
    for (int k = 0; k < f->ncast; k++) { Cast *q = &f->queue[k]; q->when = lire(f); q->skill = entier(f); q->coef = lire(f); q->magic = entier(f); q->period = lire(f); }
    f->ndue = taille(f, 200); f->due = grab(f, f->ndue, sizeof(Cast));
    for (int k = 0; k < f->ndue; k++) { f->due[k].when = lire(f); f->due[k].skill = entier(f); f->due[k].period = lire(f); }
    f->nsurge = taille(f, 50); f->surges = grab(f, f->nsurge * 2, sizeof(double)); for (int k = 0; k < 2 * f->nsurge; k++) f->surges[k] = lire(f);
    f->nassault = taille(f, 12); f->assaults = grab(f, f->nassault, sizeof(Assault));
    for (int k = 0; k < f->nassault; k++) { Assault *a = &f->assaults[k]; a->next = lire(f); a->period = lire(f); a->leader = entier(f); a->arm = entier(f); }
    f->nsummon = taille(f, 12); f->summons = grab(f, f->nsummon, sizeof(Summon));
    for (int k = 0; k < f->nsummon; k++) {
        Summon *p = &f->summons[k]; p->who = entier(f); p->tactic = entier(f); p->skill = entier(f); p->magic = entier(f); p->coef = lire(f); p->less = lire(f);
        p->id = lire(f); p->stat = entier(f); p->value = lire(f); p->debuff = entier(f); p->dies = entier(f);
        for (int i = 1; i < SLOTS; i++) p->away[i] = lire(f);
        if (p->who < 1 || p->who >= SLOTS || p->tactic < 0 || p->tactic >= f->nskill || p->skill < 0 || p->skill >= f->nskill || p->stat < 0 || p->stat >= STATS) { f->bad = 9; return; }
    }
    f->next_volley = lire(f); f->drone_flight = lire(f); f->nvolley = taille(f, 8); f->volleys = grab(f, f->nvolley, sizeof(Volley));
    for (int k = 0; k < f->nvolley; k++) {
        Volley *v = &f->volleys[k]; v->owner = entier(f); v->count = entier(f); v->id = lire(f); v->stat = entier(f); v->amount = lire(f); v->lasts = lire(f); v->dies = entier(f); v->computed = entier(f);
        if (v->computed) { v->attack = lire(f); v->value[0] = lire(f); } else for (int i = 1; i < SLOTS; i++) v->value[i] = lire(f);
    }
    f->nmade = taille(f, 20000); f->mades = grab(f, f->nmade, sizeof(Made));
    for (int k = 0; k < f->nmade; k++) {
        Made *m = &f->mades[k]; m->lands = lire(f); m->sent = lire(f); m->end = lire(f); m->id = lire(f); m->who = entier(f); m->cap = entier(f); m->debuff = entier(f); m->dies = entier(f); m->layers = entier(f);
        m->strongest = entier(f); m->n = pairs(f, m->stat, m->value); m->ntargets = places(f, m->target);
        if ((m->flies = entier(f))) for (int t = 0; t < m->ntargets; t++) m->away[t] = lire(f);
        if (m->cap > 32) f->bad = 10;
    }
    f->ngrant = taille(f, 20000); f->grants = grab(f, f->ngrant, sizeof(Grant));
    for (int k = 0; k < f->ngrant; k++) { Grant *g = &f->grants[k]; g->when = lire(f); g->amount = lire(f); g->end = lire(f); g->who = entier(f); g->bare = entier(f); g->n = places(f, g->target);
        if ((g->flies = entier(f))) for (int t = 0; t < g->n; t++) g->away[t] = lire(f); }
    f->dice = entier(f);
    if (f->dice) { f->mti = entier(f); for (int k = 0; k < 624; k++) f->mt[k] = (uint32_t)lire(f); }
    if (f->left) f->bad = 12;
}

/* Returns 0 and fills `out`: duration, then for each slot 1 to 14: HP, damage dealt, damage taken, time of death (-1: standing); number of log lines (even when the log was too short);
 * damage over time of each slot 0 to 14 (ticks, damage); then (hits, damage) of each skill, in input order.
 * `log` (optional): ROW numbers per line, `lines` lines at most. Kind 0, a shot: departure, caster, skill, target; kind 1 (monster) or 2, a hit that landed: the same, value, value without
 * critical, critical chance; kind 3, what reaches HP or shields: time, caster, skill (0 damage over time, -1 splash or drone), target, damage before shields, counterattack; kind 4, an effect: time,
 * unit, effect, caster, stat, value, end (0: removed), stack. Any other value returned: battle refused. */
EXPORT int combat(const double *in, int count, double *out, int size, double *log, int lines) {
    Fight *f = calloc(1, sizeof(Fight)); int bad;
    if (!f) return 2;
    f->in = in; f->left = count; f->log = log; f->rlog = lines; f->room = 1024; f->heap = malloc(f->room * sizeof(Event)); f->wake = -INFINITY;
    if (!f->heap) f->bad = 2; else load(f);
    while (!f->bad && (f->ncast || f->nheap)) {
        int next = first_cast(f); double when = next >= 0 ? f->queue[next].when : INFINITY, lands = f->nheap ? f->heap[0].lands : INFINITY;
        f->clock = least(least(when, lands), f->nvolley ? drone_next(f) : INFINITY);
        if (f->clock >= f->wake) { scheduled(f); f->wake = next_scheduled(f); }
        if (f->clock > f->limit || f->clock == INFINITY) break;
        if (f->nheap && f->heap[0].lands <= f->clock) { int fallen = f->ndead; land(f); if (f->ndead > fallen && wiped(f)) break; }
        else if (when <= f->clock && !cast(f, next)) break;
    }
    bad = f->bad;
    if (!bad && size < 58 + 2 * SLOTS + 2 * f->nskill) bad = 13;
    if (!bad) {
        out[57] = f->nlog;
        for (int i = 0; i < SLOTS; i++) { out[58 + 2 * i] = f->dot_hits[i]; out[59 + 2 * i] = f->dot_total[i]; }
        for (int k = 0; k < f->nskill; k++) { out[58 + 2 * SLOTS + 2 * k] = f->skill[k].hits; out[59 + 2 * SLOTS + 2 * k] = f->skill[k].total; }
    }
    out[0] = f->clock;
    for (int i = 1; i < SLOTS; i++) { double *o = &out[4 * i - 3]; o[0] = f->hp[i]; o[1] = f->dealt[i]; o[2] = f->taken[i]; o[3] = f->dead[i] ? f->died[i] : -1; }
    for (int k = 0; k < f->nowned; k++) free(f->owned[k]);
    free(f->heap); free(f);
    return bad;
}
