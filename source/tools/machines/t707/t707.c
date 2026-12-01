/*
 * 707: TR-707 style percussion for the Model:Cycles (OS 1.13), one machine whose SHAPE picks the part at each trig:
 *   SHAPE 0 CB (cowbell), 1 TB (tambourine), 2 CP (hand clap), 3 RS (rim shot), 4 CR (crash), 5 RD (ride).
 * m_reilly's request of 19/11/2026: the parts of the TR-707 that the 909, 808 and 606 machines lack (cowbell,
 * tambourine, clap), plus its rim shot and cymbals.
 * Written from scratch for Modded Cycles (MIT, see LICENSE), from the published descriptions of the TR-707 (sounds
 * played from 8-bit samples at about 25 kHz, cymbals 6-bit): no 707 sample, no code from elsewhere. Every part is
 * synthesised; the 707's grain comes from running the parts at 24 kHz and rounding them to 8 bits (cymbals 6 bits)
 * before a linear interpolation back to 48 kHz. Integer maths only, one Q31 product per mac.l, as ../t606/t606.c.
 *
 * Contract of the voice loop: update(pmod, v, p), then render(out, v), once per block of 32 frames at 48 kHz.
 * p = track parameters (8.8 words: +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR,
 * +0x1e PUNCH, +0x22 FINE, byte +0x24 DECAY); pmod >> 16 = trig note (60 = as set); v + 0x38: trig (note starts);
 * out: 32 x int32 (Q31). A silent voice renders exact zeros.
 *
 * Each part has its own voice on every track: a part keeps ringing (with the knobs of its trig) when another part
 * is hit, as on the 707; the knobs follow live on the part hit last.
 * Common: PITCH tunes the part (64 = as designed, +-2 octaves) with FINE (+-2 semitones) and the trig note; DECAY
 * scales its decay (64 = as designed, 0 = /6, 127 = x6); PUNCH = accent (+3 dB). COLOR = Tone, SWEEP = Snap,
 * CONTOUR = Spread:
 *   CB  two squares (562 Hz and x1.5, polyBLEP) through a band-pass (1.9 kHz) with some of their low-pass, a 45 ms
 *       body and a 4 ms snap. Tone: band-pass +-1 octave; Snap: snap level; Spread: interval (x1.28 .. x1.76).
 *   TB  a shake of three noise bursts (1, 0.6, 0.35) through a high-pass (5 kHz, the shaker) and the jingles: two
 *       band-passes (6.3 and 8.9 kHz, Q 5) rung by each burst, 70 ms. Tone: jingle pitch +-1/2 octave; Snap:
 *       shaker level; Spread: burst spacing 3 .. 25 ms.
 *   CP  three short noise bursts (2.5 ms) and a tail (60 ms) through two band-passes (1.2 and 2.6 kHz). Tone:
 *       band-passes +-1 octave; Snap: tail level; Spread: burst spacing 4 .. 18 ms.
 *   RS  two sines (500 Hz, 1.7 kHz) dying in 7 and 4 ms, a noise click, a soft clip. Tone: drive into the clip;
 *       Snap: click level; Spread: upper sine x0.7 .. x1.4.
 *   CR  six squares of our own (340 Hz x 1, 1.41, 1.73, 2.09, 2.52, 3.11) and noise, a high-pass (4.4 kHz) and a
 *       band (2.8 kHz), 330 ms with a 20 ms splash, 6 bits. Tone: high-pass +-1 octave; Snap: noise in the metal;
 *       Spread: spread of the six squares (x0.5 .. x2).
 *   RD  the same metal: a bell (band-pass 3.9 kHz, Q 4, 140 ms) over a wash (high-pass, 380 ms), 6 bits. Tone:
 *       high-pass +-1 octave; Snap: bell <-> wash; Spread: as CR.
 *
 */
/*
 * Extra knobs (MACHINES + PITCH / DECAY / COLOR / SHAPE = 8.8 words at p + 0x30, +0x32, +0x34, +0x36, 0..127,
 * default 0; every extra at 0 leaves the part as above, gated):
 *   0 Drift (../t8/xrel.h): +-25 cents and +-1 dB per hit.
 *   1 Long Decay: the DECAY factor x 2^(LONG / 32), at most x50 (as the 606).
 *   2 not used.
 *   3 Accent Level: 0..64 plain hits up to the accent, 64..127 every hit up to +6 dB into a full-scale clip.
 */
#include <stdint.h>
#include "t707.h"
#include "t707_tables.h"

typedef int32_t s32;
typedef uint32_t u32;
typedef int16_t s16;
typedef signed char s8;

#ifndef CYC_VOICE0
#define CYC_VOICE0  0x42308828
#endif
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x54373037                       /* 'T707': the voice is initialised */
#define TRIG_NOTE0  60
#define FULL        0x7fffffff
#define QUIET       0x8000                           /* about -96 dB: below, a part is silent */
#define ACC_OFF     0x5a7ed197                       /* no accent: -3 dB */
#define FS2         24000                            /* the parts' rate */
/* output gains (x 64, Q31), found by test_t707.py: defaults peak near -4 dBFS, accent near -1 dBFS */
#ifndef G_CB
#define G_CB 0x0daa94cc
#define G_TB 0x166cfc0b
#define G_CP 0x1dc2d421
#define G_RS 0x055a8f45
#define G_CR 0x21f8c8a8
#define G_RD 0x35539746
#endif

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))
#define XK(j)       knob(P16(0x30 + 2 * (j)))            /* extra knob j, 0..127 */

enum { V_CB, V_TB, V_CP, V_RS, V_CR, V_RD, V_N };

/* Q31 x Q31 -> Q31, floor (the voice loop leaves the EMAC in signed fractional mode, MACSR = 0xa0) */
#if defined(__mcoldfire__)
static inline s32 qm(s32 a, s32 b)
{
	s32 r;
	__asm__("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=r"(r) : "r"(a), "r"(b));
	return r;
}
#else
static inline s32 qm(s32 a, s32 b)
{
	return (s32)(((int64_t)a * b) >> 31);
}
#endif

static inline s32 sat(s32 x, s32 lim) { return x > lim ? lim : (x < -lim ? -lim : x); }
static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline s32 knob(s32 x) { return clamp(x >> 8, 0, 127); }     /* 8.8 -> 0..127 */

/* 2^(x / 65536) in Q16, for x in Q16 between -16 and +14 */
static u32 exp2q16(s32 x)
{
	const s32 i = x >> 16;
	const u32 f = (u32)x & 0xffff, j = f >> 10;
	const u32 t = exp2_frac[j] + (((exp2_frac[j + 1] - exp2_frac[j]) * (f & 1023)) >> 10);
	return i >= 0 ? t << (i > 14 ? 14 : i) : t >> (-i > 31 ? 31 : -i);
}

#include "../t8/xdrum.h"
#include "../t8/xrel.h"

/* one-pole decay with time constant n samples (24 kHz), as a Q31 multiplier (1 - 1/n) */
static inline s32 rate(u32 n) { return FULL - (s32)(FULL / (n < 2 ? 2 : n)); }

/* time constant of ms milliseconds at 24 kHz, scaled by d (Q16, at most 50 x 65536) */
static inline u32 ms_k(u32 ms, u32 d) { return (ms * 24u * (d >> 6)) >> 10; }

/* frequency f Hz (x 2^(oct / 65536)) as a 24 kHz phase increment */
static inline u32 inc_of(u32 f, u32 r) { return (((f << 16) / FS2) * (r >> 4)) << 4; }

/* svf_g index of f Hz, +- the knob x 0..127 moving it by span (in steps of 1/18 octave) around 64 */
static inline s32 fidx(s32 base, s32 x, s32 span) { return base + (x - 64) * span / 64; }

/* sin(2 pi ph / 2^32), Q31 */
static inline s32 sine(u32 ph)
{
	const u32 i = ph >> 24;
	const s32 a = sine_t[i], b = sine_t[i + 1];
	return (a << 16) + (b - a) * (s32)((ph >> 8) & 0xffff);
}

/* --- state-variable filter (topology-preserving) at 24 kHz, g in Q12 ------------------------------------------- */
struct svf { s32 a1, a2, a3, k, ic1, ic2; };          /* coefficients Q30 (k Q30, < 2), state Q31 */

static __attribute__((noinline)) void svf_set(struct svf *f, s32 s, s32 k_q12)   /* s: index of svf_g; k = 1/Q */
{
	const u32 g = svf_g[clamp(s, 0, SVF_N - 1)];
	const u32 den = 4096 + ((g * (g + (u32)k_q12)) >> 12);           /* 1 + g (g + k), Q12 */
	const s32 a1 = (s32)(((1u << 30) / den) << 12);                   /* Q30 */
	f->a1 = a1;
	f->a2 = (s32)(g * (u32)(a1 >> 12));
	f->a3 = (s32)(g * (u32)(f->a2 >> 12));
	f->k = k_q12 << 18;
}

/* one sample; returns the band-pass, *lp = low-pass; high-pass = x - k bp - lp */
static inline s32 svf_tick(struct svf *f, s32 x, s32 *lp)
{
	const s32 v3 = x - f->ic2;
	const s32 v1 = (qm(f->a1, f->ic1) + qm(f->a2, v3)) << 1;
	const s32 v2 = f->ic2 + ((qm(f->a2, f->ic1) + qm(f->a3, v3)) << 1);
	f->ic1 = 2 * v1 - f->ic1;
	f->ic2 = 2 * v2 - f->ic2;
	*lp = v2;
	return v1;
}

/* band-pass at unity gain at its centre (k bp) */
static inline s32 svf_bp(struct svf *f, s32 x)
{
	s32 lp;
	return qm(f->k, svf_tick(f, x, &lp)) << 1;
}

static inline s32 svf_hp(struct svf *f, s32 x)
{
	s32 lp;
	const s32 bp = svf_tick(f, x, &lp);
	return x - (qm(f->k, bp) << 1) - lp;
}

/* --- one part --------------------------------------------------------------------------------------------------- */
struct part {
	s32 live;
	u32 ph[6], inc[6];                /* oscillators (CB: two squares; RS: two sines; CR, RD: six squares) */
	u32 rng;
	struct svf f1, f2, f3;
	s32 e1, r1, e2, r2, e3, r3;       /* envelopes */
	s32 l1, l2, l3;                   /* levels */
	s32 cnt, gap, burst;              /* TB / CP: samples to the next burst, spacing, bursts left */
	s32 gain;                         /* output gain (x 16) */
	s32 prev;                         /* last 24 kHz sample (interpolation) */
	s32 mask, hold, hcnt, hlen;       /* rounding (bits), sample hold (rate) */
};

struct track {
	s32 cur;                          /* the part hit last (knobs follow), -1: none */
	struct part pt[V_N];
	s32 xgain;                        /* extra: Accent Level output gain (Q31); 0 = off */
	struct xrel xr;
};

static struct track t707_tracks[6];

static inline struct track *track_of(const char *v) { return &t707_tracks[((u32)v - CYC_VOICE0) / CYC_VSTRIDE]; }

static void track_clear(struct track *t, u32 seed)
{
	char *b = (char *)t;
	unsigned k;
	int i;

	for (k = 0; k < sizeof *t; k++)
		b[k] = 0;
	t->cur = -1;
	for (i = 0; i < V_N; i++) {
		struct part *q = &t->pt[i];
		int j;
		q->rng = seed * 0x9e3779b9u + 0x707u * (u32)(i + 1);
		for (j = 0; j < 6; j++)                       /* free-running cymbal squares, spread start phases */
			q->ph[j] = q->rng * (0x2545f491u + 0x9e3779b9u * (u32)j);
	}
	xrel_init(&t->xr, seed);
}

/* tuning in Q16 octaves: PITCH (+-2 octaves), FINE (+-2 semitones), trig note */
static __attribute__((noinline)) s32 tune_oct(s32 pmod, const char *p)
{
	const s32 fine = clamp(P16(0x22), 0, 0x7f00) - 0x4000;           /* +-64 << 8 */
	const s32 semi = (((pmod >> 16) - TRIG_NOTE0) << 16) + (fine << 3);   /* Q16 semitones */
	return clamp(((knob(P16(0x14)) - 64) << 16) / 32 + semi / 12, -(3 << 16), 3 << 16);
}

/* DECAY -> Q16 factor 2^((DECAY - 64) / 24), Long Decay on top */
static u32 decay_k(const char *p)
{
	const s32 x = XK(1);
	u32 k = exp2q16(((clamp((s8)p[0x24], 0, 127) - 64) << 16) / 24);
	if (x) {
		k = (k >> 4) * (exp2q16((x << 16) / 32) >> 12);
		if (k > 50u << 16)
			k = 50u << 16;
	}
	return k;
}

/* the knobs of a part (each block on the part hit last, at the trig on the others) */
static void part_set(struct part *q, s32 voice, s32 pmod, const char *p, s32 dn)
{
	const s32 tone = knob(P16(0x16)), snap = knob(P16(0x1a)), spread = knob(P16(0x1c));
	const u32 r = exp2q16(tune_oct(pmod, p) + dn / 12), dk = decay_k(p);
	int i;

	switch (voice) {
	case V_CB: {
		const u32 iv = exp2q16(((spread - 64) << 16) / 280);         /* x1.28 .. x1.76 around x1.504 */
		q->inc[0] = inc_of(562, r);
		q->inc[1] = inc_of(845, (r >> 8) * (iv >> 8));
		svf_set(&q->f1, fidx(71, tone, 18), 3413);                    /* 1.9 kHz, Q 1.2 */
		q->r1 = rate(ms_k(45, dk));
		q->r2 = rate(96);                                             /* snap 4 ms */
		q->l2 = snap * (FULL / 160);
		q->gain = G_CB;
		break;
	}
	case V_TB: {
		svf_set(&q->f1, fidx(102, tone, 9), 819);                     /* jingles 6.3 kHz, Q 5 */
		svf_set(&q->f2, fidx(111, tone, 9), 819);                     /* 8.9 kHz */
		svf_set(&q->f3, 96, 5793);                                    /* shaker: high-pass 5 kHz */
		q->r1 = rate(ms_k(70, dk));                                   /* jingles */
		q->r2 = rate(72);                                             /* shaker bursts 3 ms */
		q->l2 = snap * (FULL / 140);
		q->gap = 72 + spread * 528 / 127;                             /* 3 .. 25 ms */
		q->gain = G_TB;
		break;
	}
	case V_CP:
		svf_set(&q->f1, fidx(59, tone, 18), 2926);                    /* 1.2 kHz, Q 1.4 */
		svf_set(&q->f2, fidx(79, tone, 18), 2926);                    /* 2.6 kHz */
		q->r1 = rate(60);                                             /* bursts 2.5 ms */
		q->r2 = rate(ms_k(60, dk));                                   /* tail */
		q->l2 = snap * (FULL / 127);
		q->gap = 96 + spread * 336 / 127;                             /* 4 .. 18 ms */
		q->gain = G_CP;
		break;
	case V_RS: {
		const u32 iv = exp2q16(((spread - 64) << 16) / 128);          /* x0.7 .. x1.4 */
		q->inc[0] = inc_of(500, r);
		q->inc[1] = inc_of(1700, (r >> 8) * (iv >> 8));
		svf_set(&q->f1, 80, 5793);                                    /* click: high-pass 2.7 kHz */
		q->r1 = rate(ms_k(7, dk));
		q->r2 = rate(ms_k(4, dk));
		q->r3 = rate(19);                                             /* click 0.8 ms */
		q->l3 = snap * (FULL / 127);
		q->l1 = 0x10000000 + tone * (0x6fffffff / 127);              /* drive x2 .. x16 (Q27; x1 .. x8 of the half-scale sum) */
		q->gain = G_RS;
		break;
	}
	default: {                                                        /* CR, RD */
		const u32 sp = exp2q16(((spread - 64) << 16) / 64);           /* x0.5 .. x2 */
		for (i = 0; i < 6; i++) {
			const u32 b = (metal_inc[0] >> 8) * (r >> 8), d = metal_inc[i] - metal_inc[0];
			u32 x = b + (((d >> 8) * (r >> 8)) >> 8) * (sp >> 8);
			q->inc[i] = x > (1u << 31) ? 1u << 31 : x;
		}
		q->l3 = voice == V_CR ? snap * (FULL / 254) : FULL / 8;       /* noise in the metal */
		svf_set(&q->f1, fidx(92, tone, 18), 5793);                    /* high-pass 4.4 kHz, Q 0.7 */
		if (voice == V_CR) {
			svf_set(&q->f2, 81, 2731);                            /* band 2.8 kHz, Q 1.5 */
			q->r1 = rate(ms_k(330, dk));
			q->r2 = rate(480);                                    /* splash 20 ms */
			q->gain = G_CR;
		} else {
			svf_set(&q->f2, 89, 1024);                            /* bell 3.9 kHz, Q 4 */
			q->r1 = rate(ms_k(380, dk));                          /* wash */
			q->r2 = rate(ms_k(140, dk));                          /* bell */
			q->l1 = (127 - snap) * (FULL / 127);                  /* bell level */
			q->gain = G_RD;
		}
		break;
	}
	}
	{                                                                 /* rounding: 8 bits, cymbals 6 */
		const s32 bits = voice >= V_CR ? 6 : 8;
		q->mask = (s32)(~0u << (32 - bits));
		q->hlen = 1;
	}
}

static void part_trig(struct part *q, s32 voice, s32 acc)
{
	switch (voice) {
	case V_CB:
		q->e1 = qm(acc, 0x66666666);                                  /* 0.8 */
		q->e2 = qm(acc, q->l2);
		break;
	case V_TB:
		q->cnt = 0;
		q->burst = 3;
		q->l1 = acc;
		q->e1 = q->e2 = 0;
		break;
	case V_CP:
		q->cnt = 0;
		q->burst = 4;                                                 /* three bursts, then the tail */
		q->l1 = acc;
		q->e1 = q->e2 = 0;
		break;
	case V_RS:
		q->ph[0] = q->ph[1] = 0;
		q->e1 = q->e2 = 0x5999999a;                                   /* 0.7 */
		q->e3 = q->l3;
		q->l2 = acc;
		break;
	case V_CR:
		q->e1 = qm(acc, 0x5999999a);
		q->e2 = qm(acc, 0x4ccccccd);                                  /* splash 0.6 */
		break;
	default:
		q->e1 = qm(acc, FULL - q->l1 / 2);                            /* wash */
		q->e2 = qm(acc, q->l1);                                       /* bell */
		break;
	}
	q->live = 1;
}

/* a square of amplitude a with polyBLEP edges: phase p, increment inc (edges at 0 and 2^31) */
static inline s32 blsq(u32 p, u32 inc, s32 a)
{
	s32 y = (s32)p >= 0 ? a : -a;
	const u32 q = p + 0x80000000u, d = inc >> 15;
	if (p < inc) {                                                    /* just after the rising edge */
		const s32 x = 32768 - (s32)(p / d);
		y -= (qm(a, x * x) << 1);
	} else if (-p < inc) {                                            /* just before it */
		const s32 x = 32768 - (s32)(-p / d);
		y += (qm(a, x * x) << 1);
	}
	if (q < inc) {                                                    /* falling edge */
		const s32 x = 32768 - (s32)(q / d);
		y += (qm(a, x * x) << 1);
	} else if (-q < inc) {
		const s32 x = 32768 - (s32)(-q / d);
		y -= (qm(a, x * x) << 1);
	}
	return y;
}

/* 16 samples at 24 kHz of a part into s (Q31, before the output gain); returns 0 when the part fell silent */
static s32 part_run(struct part *q, s32 voice, s32 *s)
{
	s32 k, e1 = q->e1, e2 = q->e2, e3 = q->e3;
	const s32 r1 = q->r1, r2 = q->r2, r3 = q->r3;
	u32 rng = q->rng;

	switch (voice) {
	case V_CB:
		for (k = 0; k < 16; k++) {
			s32 lp, x, y;
			q->ph[0] += q->inc[0];
			q->ph[1] += q->inc[1];
			x = blsq(q->ph[0], q->inc[0], FULL / 8) + blsq(q->ph[1], q->inc[1], FULL / 8);
			y = svf_tick(&q->f1, x, &lp);
			y = (qm(q->f1.k, y) << 1) + (lp >> 2);
			s[k] = qm(y, (e1 >> 1) + (e2 >> 1));
			e1 = qm(e1, r1);
			e2 = qm(e2, r2);
		}
		break;
	case V_TB:
	case V_CP:
		for (k = 0; k < 16; k++) {
			s32 n;
			if (q->burst && --q->cnt <= 0) {                      /* the next burst */
				const s32 b = q->burst--;
				q->cnt = q->gap;
				if (voice == V_TB) {
					const s32 l = b == 3 ? q->l1 : qm(q->l1, b == 2 ? 0x4ccccccd : 0x2ccccccd);
					e2 = qm(l, q->l2);                    /* shaker */
					if (l > e1)
						e1 = l;                       /* the jingles rung again */
				} else if (b > 1) {
					e1 = q->l1;
				} else {                              /* the tail, as loud as a burst at its start */
					e2 = qm(q->l1, q->l2);
					e1 = q->l1 - e2;
				}
			}
			rng = rng * 1664525u + 1013904223u;
			n = (s32)rng >> 1;
			if (voice == V_TB) {
				const s32 j = (svf_bp(&q->f1, n >> 4) + svf_bp(&q->f2, n >> 4)) << 2;   /* headroom in the filters */
				s[k] = qm(j, e1) + qm(svf_hp(&q->f3, n >> 3) << 1, e2);
			} else {
				const s32 c = (svf_bp(&q->f1, n >> 3) + (svf_bp(&q->f2, n >> 3) >> 1)) << 2;
				s[k] = qm(c, (e1 >> 1) + (e2 >> 1));
			}
			e1 = qm(e1, r1);
			e2 = qm(e2, r2);
		}
		break;
	case V_RS:
		for (k = 0; k < 16; k++) {
			s32 x, n;
			q->ph[0] += q->inc[0];
			q->ph[1] += q->inc[1];
			x = (qm(sine(q->ph[0]), e1) >> 2) + (qm(sine(q->ph[1]), e2) >> 2);
			rng = rng * 1664525u + 1013904223u;
			n = (s32)rng >> 2;
			x += qm(svf_hp(&q->f1, n >> 2), e3) << 1;
			x = sat(qm(x, q->l1), FULL >> 4) << 4;                /* x drive (Q27 x 16) */
			x = qm(x + qm(x, 0x40000000 - (qm(x, x) >> 1)), 0x55555555) >> 1;   /* 1.5 x - 0.5 x^3 */
			s[k] = qm(x, q->l2);                                  /* accent after the clip */
			e1 = qm(e1, r1);
			e2 = qm(e2, r2);
			e3 = qm(e3, r3);
		}
		break;
	default:                                                          /* CR, RD: six naive squares + noise */
		for (k = 0; k < 16; k++) {
			s32 m = 0, x, y;
			int i;
			for (i = 0; i < 6; i++) {
				q->ph[i] += q->inc[i];
				m += (s32)q->ph[i] >= 0 ? FULL / 16 : -(FULL / 16);
			}
			rng = rng * 1664525u + 1013904223u;
			m += qm((s32)rng >> 1, q->l3);
			x = svf_hp(&q->f1, m >> 2) << 1;
			if (voice == V_CR) {
				y = qm(x, (e1 >> 1) + (e2 >> 1)) + qm(svf_bp(&q->f2, m >> 2) << 1 >> 2, e1);
			} else {
				y = (qm(x, e1) >> 1) + (qm(svf_bp(&q->f2, m >> 2) << 1, e2) >> 1);
			}
			s[k] = y;
			e1 = qm(e1, r1);
			e2 = qm(e2, r2);
		}
		break;
	}
	q->rng = rng;
	q->e1 = e1;
	q->e2 = e2;
	q->e3 = e3;
	return e1 >= QUIET || e2 >= QUIET || e3 >= QUIET || q->burst;
}

/* a part into out (added): gain, rounding to its bits (held hlen samples), 24 -> 48 kHz */
static void part_render(struct part *q, s32 voice, s32 *out)
{
	s32 s[16], k;
	const s32 half = (s32)((u32)~q->mask >> 1) + 1, mask = q->mask, hlen = q->hlen;
	s32 prev = q->prev, hold = q->hold, hcnt = q->hcnt;

	q->live = part_run(q, voice, s);
	for (k = 0; k < 16; k++) {
		s32 x = sat(qm(s[k], q->gain), FULL >> 6) << 6;
		if (++hcnt >= hlen) {
			hcnt = 0;
			hold = (x >> 1) + (half >> 1);
			hold = (hold > (FULL >> 1) - (half >> 1) ? (FULL >> 1) - (half >> 1) : hold) & (mask >> 1);
			hold <<= 1;
		}
		x = hold;
		{
			const s32 a = out[2 * k], b = out[2 * k + 1], m = (prev >> 1) + (x >> 1);
			out[2 * k] = sat((a >> 1) + (m >> 1), FULL >> 1) << 1;
			out[2 * k + 1] = sat((b >> 1) + (x >> 1), FULL >> 1) << 1;
		}
		prev = x;
	}
	if (!q->live)
		prev = hold = 0;
	q->prev = prev;
	q->hold = hold;
	q->hcnt = hcnt;
}

/* --- OS entries ----------------------------------------------------------------------------------------------- */
void t707_update(s32 pmod, char *v, const char *p)
{
	struct track *t = track_of(v);
	s32 dn = 0, pick = -1;
	const char *pp = p;
	s16 q[0x1c];                                       /* the parts' copy of p: extras 0 (Drift) and 2 at 0 */
	s32 j;

	if (V32(MARK_OFF) != MARK) {                      /* first note on this machine: clean voices */
		track_clear(t, 0x707u + (u32)(t - t707_tracks));
		V32(MARK_OFF) = MARK;
	}
	if (V32(0x38))
		pick = clamp(knob(P16(0x18)), 0, V_N - 1);
	if (pick >= 0)
		xrel_trig(&t->xr, XK(0), 0, 0);
	dn = t->xr.dn;
	for (j = 0; j < 0x1c; j++)
		q[j] = (j == 0x18 || j == 0x1a) ? 0 : P16(2 * j);
	pp = (const char *)q;
	{
		const s32 xa = XK(3);
		t->xgain = xa > 64 ? (xa - 64) * (FULL / 63) : 0;
	}
	if (pick >= 0) {
		const s32 xa = XK(3);
		s32 acc = P16(0x1e) ? FULL : ACC_OFF;
		if (acc != FULL && xa)                        /* Accent Level: plain hits up to the accent */
			acc += (s32)((u32)(FULL - ACC_OFF) / 64 * (u32)(xa > 64 ? 64 : xa));
		part_set(&t->pt[pick], pick, pmod, pp, dn);
		part_trig(&t->pt[pick], pick, acc);
		t->cur = pick;
	} else if (t->cur >= 0 && t->pt[t->cur].live) {
		part_set(&t->pt[t->cur], t->cur, pmod, pp, dn);
	}
}

void t707_render(s32 *out, char *v)
{
	struct track *t = track_of(v);
	s32 k, any = 0;
	int i;

	for (k = 0; k < 32; k++)
		out[k] = 0;
	for (i = 0; i < V_N; i++)
		if (t->pt[i].live) {
			part_render(&t->pt[i], i, out);
			any = 1;
		}
	if (!any)
		return;
	if (t->xgain)
		xgain_block(out, t->xgain);
	xrel_block(&t->xr, out);
}
