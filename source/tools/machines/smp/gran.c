/*
 * GRAN: added machine of the Model:Cycles (OS 1.13), a granular player of the track's sample. Written for Modded
 * Cycles (MIT, see the end of this comment). It plays the sample SMP's loader put in the track's slot (smp.c:
 * smp_slot, loaded from the preset browser or from the sound's "SMP" name, notes/74 §8).
 *
 * Voice contract (as tools/machines/ubersaw/ubersaw.c): update(pmod, v, p) then render(out, v), once per block of
 * 32 frames at 48 kHz. p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, byte +0x24
 * DECAY; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the previous one (the note starts at
 * v+0x38); out: 32 x int32 Q31. A silent voice renders exact zeros.
 *
 * Knobs:
 *   PITCH   grain pitch (64 = as recorded); the trig note too, note 60 (C4) = as recorded
 *   COLOR   Position: where the grains are taken, 0 = the beginning .. 127 = near the end; live while a note sounds
 *   SHAPE   Size: grain length, 5 ms .. 500 ms (exponential)
 *   SWEEP   Density: 0 = a grain every 4 lengths (gaps) .. 127 = four overlapping (up to 8 grains at once)
 *   CONTOUR Spray: random scatter around Position, up to +-1/4 of the sample
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 * A trig restarts the scan at Position and the first grain at once; the grains keep coming while the note sounds.
 * Position also follows the knob while the note sounds (23/11/2026, asked by a Techno Edition user, notes/126): each
 * block takes the new grains at Position + what Scan has moved since the trig; the grains already playing finish.
 *
 * Extra parameters (hold MACHINES + PITCH / DECAY / COLOR / SHAPE: 8.8 words at p + 0x30..0x36, default 0):
 *   0 Spread      random pitch per grain, up to +-12 semitones
 *   1 Window      0 = Hann (smooth) .. 127 = sharp edges (ramps of 1/64 of the grain)
 *   2 Scan        0 = the position stays; up = it moves forward through the sample, up to 2 x real time (wraps)
 *   3 Reverse     share of grains played backwards, 0 = none .. 127 = all
 *
 * Sound: each grain reads the sample with a 16.16 step and linear interpolation, under a window (two half-Hann ramps
 * and a flat top, linear across the block); the grains are summed with a gain of 1 / sqrt(overlap) and a soft
 * knee (linear to 0.75, flat at 1.0).
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef signed char s8;
typedef unsigned char u8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#define GRAN_TABLES
#include "smp_tables.h"

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x47524e31                       /* 'GRN1' */
#define IDLE_LEVEL  (1 << 14)                        /* amplitude envelope under -102 dB: silent voice */
#define NG          8                                /* grains at once, at most */

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))

struct slot {                                        /* smp.c */
	const s16 *pcm;
	volatile s32 n;
	u32 hash;
	u32 fail;
};
extern struct slot smp_slot[6];
const struct slot *smp_src(s32 t, s32 trig);        /* smp.c */

#define TRACK_OF(v) (((u32)(v) - CYC_VOICE0) / CYC_VSTRIDE)
#define AMP_ENV(v)  ((void (*)(char *))0x400a9252)(v)
#define VCA(o, v)   ((void (*)(s32 *, char *))0x400a9430)(o, v)
#define PUNCH(o, v) ((void (*)(s32 *, char *))0x400a967a)(o, v)
#define LUT_DECAY   ((const s32 *)0x4011d84c)        /* DECAY -> multiplier per block (the one of TONE) */

/* a x b, Q31, floor: the EMAC in signed fractional mode (MACSR 0xa0); ACC0 is left empty */
#ifdef __mcoldfire__
static inline s32 qm(s32 a, s32 b)
{
	s32 r;
	__asm__ volatile("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=d"(r) : "d"(a), "d"(b));
	return r;
}
#else
static inline s32 qm(s32 a, s32 b)
{
	long long x = ((long long)a * b) >> 31;
	return x > 0x7fffffffLL ? 0x7fffffff : (x < -0x80000000LL ? (s32)0x80000000 : (s32)x);
}
#endif

struct grain {
	s32 ip;                                          /* position: ip + fp / 65536 samples */
	u32 fp;
	u32 ii, fi;                                      /* step, 16.16 */
	s32 dir;                                         /* +1 forward, -1 backward */
	s32 age, len, ramp;                              /* len 0: free */
	s32 delay;                                       /* samples of this block before it starts */
};

struct track {
	struct grain g[NG];
	s32 head;                                        /* where the next grains are taken (samples) */
	s32 soff, hq;                                    /* how far Scan has moved from Position (samples), its fraction */
	s32 wait;                                        /* samples until the next grain */
	u32 seed;
	/* settings of the block */
	s32 note, tune, pos, size, dens, spray, trig;
	s32 x_spread, x_win, x_scan, x_rev;
};

static struct track trk[6];

/* for the sample screen (smp_view.c, notes/91): the grains of track t (start of each, -1 = free) in g[NG]; returns the
 * scan position, -1 when the voice is silent */
s32 gran_peek(s32 t, s32 *g)
{
	const struct track *tr = &trk[t];
	s32 k, live = 0;
	for (k = 0; k < NG; k++) {
		g[k] = tr->g[k].len ? tr->g[k].ip : -1;
		live |= tr->g[k].len;
	}
	return live ? tr->head : -1;
}

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }
static inline u32 rnd(struct track *t) { return t->seed = t->seed * 1664525u + 1013904223u; }

/* semitones << 16 from the recorded pitch (clamped to -48 .. +36) -> step, 16.16 (as smp.c) */
static u32 step_of(s32 rel)
{
	s32 s, o, n, j, f;
	rel = clamp(rel, -(48 << 16), (36 << 16) - 1) + (48 << 16);
	s = rel >> 16;
	o = s / 12;
	n = s - o * 12;
	j = (rel >> 10) & 63;
	f = SMP_FRAC[j] + qm(SMP_FRAC[j + 1] - SMP_FRAC[j], (rel & 1023) << 21);
	return (u32)qm(SMP_NOTE[n], f) >> (17 - o);
}

/* the window at age a of a grain of length len with ramps of r samples, Q15 */
static s32 win(s32 a, s32 len, s32 r)
{
	if (a <= 0 || a >= len)
		return 0;
	if (a < r)
		return GRAN_HANN[(a << 6) / r];
	if (a > len - r)
		return GRAN_HANN[((len - a) << 6) / r];
	return GRAN_HANN[64];
}

void gran_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {                     /* 1st note on this machine */
		int k;
		for (k = 0; k < NG; k++)
			tr->g[k].len = 0;
		if (!tr->seed)
			tr->seed = 0x9e3779b9u * (TRACK_OF(v) + 1);
		V32(MARK_OFF) = MARK;
	}
	/* the OS's amplitude chain, set like TONE (0x400aa7b8) */
	dec = clamp((s8)p[0x24], 0, 127);
	V32(0x250) = LUT_DECAY[dec];
	if (V32(0x38)) {
		V32(0x274) = V32(0x278) = 0x012c0f26;
		V32(0x280) = V32(0x284) = 0x001f7c5c;
		V32(0x290) = V32(0x294) = 0x7fffffff;
		V32(0x27c) = 0x82581e4b;
		V32(0x288) = 0x803ef8b8;
		if (P16(0x1e)) {                           /* PUNCH on: the OS's punch, as TONE (0x400aa8d8); was always off */
			V32(0x29c) = 0x20000000; V32(0x2a0) = 0x60000000; V32(0x2a4) = 0x20000000;
			V32(0x48) = 1;
		} else {
			V32(0x29c) = 0x7fffffff; V32(0x2a0) = 0x20000000; V32(0x2a4) = 0x20000000;
			V32(0x48) = 0;
		}
	}
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = ((s32)P16(0x14) << 8) - (64 << 16);
	tr->pos = clamp(P16(0x16) >> 8, 0, 127);
	tr->size = clamp(P16(0x18) >> 8, 0, 127);
	tr->dens = clamp(P16(0x1a) >> 8, 0, 127);
	tr->spray = clamp(P16(0x1c) >> 8, 0, 127);
	tr->trig = V32(0x38) != 0;
	tr->x_spread = clamp(P16(0x30) >> 8, 0, 127);
	tr->x_win = clamp(P16(0x32) >> 8, 0, 127);
	tr->x_scan = clamp(P16(0x34) >> 8, 0, 127);
	tr->x_rev = clamp(P16(0x36) >> 8, 0, 127);
}

/* a new grain, starting after `delay` samples of this block */
static void spawn(struct track *tr, s32 n, s32 len, s32 ramp, s32 delay)
{
	struct grain *g = 0;
	s32 k, c, sp, rel, half;
	u32 inc;

	for (k = 0; k < NG; k++)
		if (!tr->g[k].len) {
			g = &tr->g[k];
			break;
		}
	if (!g)
		return;                                      /* all 8 busy: this one is skipped */
	sp = (s32)(((u32)n * (u32)tr->spray) >> 9);      /* +- n/4 at 127 */
	c = tr->head;
	if (sp)
		c += 2 * qm((s32)(rnd(tr) >> 1), sp) - sp;
	rel = tr->note - (60 << 16) + tr->tune;
	if (tr->x_spread)
		rel += qm((s32)rnd(tr), (tr->x_spread * 12 << 16) / 127);
	inc = step_of(rel);
	g->ii = inc >> 16;
	g->fi = inc & 0xffff;
	g->dir = tr->x_rev && (s32)(rnd(tr) >> 25) < tr->x_rev ? -1 : 1;
	half = (s32)(((u32)len * (inc >> 8)) >> 9);      /* half the samples the grain reads */
	g->ip = clamp(g->dir > 0 ? c - half : c + half, 0, n - 1);
	g->fp = 0;
	g->age = 0;
	g->len = len;
	g->ramp = ramp;
	g->delay = delay;
}

void gran_render(s32 *out, char *v)
{
	s32 idx = TRACK_OF(v);
	struct track *tr = &trk[idx];
	const struct slot *sl = smp_src(idx, tr->trig);  /* the track's slot, or the preview's (notes/130) */
	const s16 *pcm = sl->pcm;
	s32 n = sl->n;
	s32 acc[32], len, iv, ramp, ov, gain, k;
	int m;

	if (!n || (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < IDLE_LEVEL && mag(V32(0x234)) < IDLE_LEVEL)) {
		for (m = 0; m < 32; m++)                     /* silent voice: not computed */
			out[m] = 0;
		for (k = 0; k < NG; k++)
			tr->g[k].len = 0;
		return;
	}
	len = GRAN_LEN[tr->size];
	if (len > n)
		len = n > 2 ? n : 2;
	iv = (len * 4 * 127) / (127 + tr->dens * 15);    /* 4 lengths .. a quarter of one */
	if (iv < 8)
		iv = 8;
	ramp = (len * (64 - (tr->x_win * 62) / 127)) >> 7;
	if (ramp < 1)
		ramp = 1;
	if (tr->trig) {
		tr->soff = 0;
		tr->hq = 0;
		tr->wait = 0;
		for (k = 0; k < NG; k++)
			tr->g[k].len = 0;
	}
	if (tr->soff >= n)                               /* the slot changed under the note */
		tr->soff = 0;
	tr->head = (s32)(((u32)n * (u32)tr->pos) >> 7) + tr->soff;  /* Position, live (< n), + Scan (< n) */
	if (tr->head >= n)
		tr->head -= n;
	while (tr->wait < 32) {                          /* the grains that start in this block */
		spawn(tr, n, len, ramp, tr->wait);
		tr->wait += iv;
	}
	tr->wait -= 32;
	for (m = 0; m < 32; m++)
		acc[m] = 0;
	for (k = 0; k < NG; k++) {
		struct grain *g = &tr->g[k];
		s32 m0, cnt, w, dw, ip;
		if (!g->len)
			continue;
		m0 = g->delay;
		g->delay = 0;
		cnt = 32 - m0;
		w = win(g->age, g->len, g->ramp) << 8;       /* Q23, linear across the block */
		dw = ((win(g->age + cnt, g->len, g->ramp) << 8) - w) / cnt;
		ip = g->ip;
		for (m = m0; m < 32; m++) {
			s32 a = pcm[ip], b = ip + 1 < n ? pcm[ip + 1] : a, y;
			y = a + (((b - a) * (s32)(g->fp >> 2)) >> 14);
			acc[m] += (y * (w >> 8)) >> 15;
			w += dw;
			if (g->dir > 0) {
				g->fp += g->fi;
				ip += (s32)g->ii + (s32)(g->fp >> 16);
				g->fp &= 0xffff;
			} else {
				u32 f = g->fp - g->fi;
				ip -= (s32)g->ii + (f > 0xffff ? 1 : 0);
				g->fp = f & 0xffff;
			}
			if (ip < 0 || ip >= n || ++g->age >= g->len) {
				g->len = 0;                          /* ended (or ran off the sample) */
				break;
			}
		}
		g->ip = ip;
	}
	if (tr->x_scan) {                                /* the position moves on: up to 2 x real time */
		tr->hq += 32 * ((tr->x_scan * 512) / 127);
		tr->soff += tr->hq >> 8;
		tr->hq &= 255;
		if (tr->soff >= n)
			tr->soff -= n;
	}
	ov = (len + iv - 1) / iv;
	gain = GRAN_GAIN[ov > 8 ? 8 : (ov < 1 ? 1 : ov)];
	for (m = 0; m < 32; m++) {                       /* 1 / sqrt(overlap), then y = a - (a - 0.75)^2 up to 1.25 */
		s32 y = ((acc[m] >> 3) * gain) >> 12, a = y < 0 ? -y : y;
		if (a > 24576) {
			s32 e = a - 24576;
			a = e >= 16384 ? 32767 : a - ((e * e) >> 15);
			if (a > 32767)
				a = 32767;
		}
		out[m] = (y < 0 ? -a : a) << 16;
	}

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
