/*
 * TR-808 style machines for the Model:Cycles (OS 1.13): 808BD (bass drum), and in the "808" machine the hi-hat and the
 * cymbal (808HH, 808CY below). Written from scratch for Modded Cycles (MIT, see LICENSE) from the published description
 * of the TR-808 circuits; no code taken from elsewhere. Integer maths only (no float, no 64-bit), one Q31 product per
 * mac.l.
 *
 * Contract of the voice loop: update(pmod, v, p), then render(out, v), once per block of 32 frames at 48 kHz.
 * p = track parameters (8.8 words: +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, +0x1e PUNCH,
 * byte +0x24 DECAY); pmod >> 16 = trig note (60 leaves the pitch as set); v + 0x38: trig; out: 32 x int32 (Q31).
 * A silent voice renders exact zeros.
 *
 * 808BD: a resonator rung by the trig, like the bridged-T of the 808: a sine whose amplitude decays exponentially,
 *        with a short pitch drop at the start, plus the trigger click through the TONE low-pass.
 *        PITCH tune (64 = 56 Hz, + trig note), DECAY length, COLOR tone (click brightness), SHAPE pitch drop depth,
 *        SWEEP pitch drop time, CONTOUR Accent Level (below), PUNCH louder click.
 * 808HH: the six square oscillators of the 808 metal section, a band-pass, the VCA, then a high-pass.
 *        PITCH oscillator tuning (64 = the 808), DECAY length (low = closed, high = open), COLOR band-pass centre,
 *        SHAPE high-pass, SWEEP band-pass resonance, CONTOUR noise added to the metal (0 = pure 808), PUNCH accent.
 * 808CY: the same oscillators split into a low band (3.4 kHz) and a high band (8.4 kHz) with their own VCAs, mixed
 *        by TONE, then a high-pass. PITCH tuning, DECAY low band length, COLOR tone (low <-> high band), SHAPE
 *        high-pass, SWEEP high band length (fraction of DECAY), CONTOUR band spread, PUNCH accent.
 *
 * Extra knobs (MACHINES + PITCH / DECAY / COLOR / SHAPE = 8.8 words at p + 0x30, +0x32, +0x34, +0x36, 0..127,
 * default 0). Every extra at 0 leaves the machine bit-identical to the version without them; turning one up moves
 * away. Modelled on 808 hardware mods:
 *   808BD  0 Drift (xrel.h), 1 Tail (amplitude decay x1..x245, up to near-infinite; the resonator amplitude is then
 *          held under 0.55 when PITCH goes down while it rings), 2 Click (a second click, same tone, up to half scale,
 *          added with saturation); CONTOUR is its Accent Level (accented hits, PUNCH on, up to +6 dB into a
 *          full-scale clip).
 *   808HH  0 Metal Tune (the cowbell pair of the six oscillators retuned: 540 Hz up to +1 octave, 800 Hz down to -1/2),
 *          1 Drift (xrel.h), 2 Open/Closed Filter (band-pass and high-pass down by up to 1.5 octaves, as the R153/R147
 *          pots), 3 Accent Level (as 808BD).
 *   808CY  0 Metal Tune, 1 Drift, 2 Decay Curve (exponential -> a linear part over 10 time constants: louder, longer
 *          tail; applied as a rate per block, the loop unchanged), 3 Accent Level.
 */
#include <stdint.h>
#include "tr808.h"
#include "tr808_tables.h"

typedef int32_t s32;
typedef uint32_t u32;
typedef int16_t s16;
typedef signed char s8;

#ifndef CYC_VOICE0
#define CYC_VOICE0  0x42308828
#endif
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x54380000                       /* 'T8' + machine: the voice is initialised */
#define TRIG_NOTE0  60
#define FULL        0x7fffffff
#define QUIET       0x8000                           /* about -96 dB: below, a voice is silent */

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))
#define XK(j)       knob(P16(0x30 + 2 * (j)))            /* extra knob j, 0..127 */

enum { M_BD, M_HH, M_CY, M_MT };

/* Q31 x Q31 -> Q31, floor (the voice loop leaves the EMAC in signed fractional mode, MACSR = 0xa0) */
#if defined(__mcoldfire__)
static inline s32 qm(s32 a, s32 b)
{
	s32 r;
	__asm__ volatile ("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=d"(r) : "d"(a), "d"(b));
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
static __attribute__((noinline)) u32 exp2q16(s32 x)
{
	const s32 i = x >> 16;
	const u32 f = (u32)x & 0xffff, j = f >> 10;
	const u32 t = exp2_frac[j] + (((exp2_frac[j + 1] - exp2_frac[j]) * (f & 1023)) >> 10);
	return i >= 0 ? t << (i > 14 ? 14 : i) : t >> (-i > 31 ? 31 : -i);
}

#include "xdrum.h"

/* decay per sample with time constant n samples (amplitude / e): Q31 epsilon = 1/n */
static inline s32 eps_of(s32 n) { return FULL / (n < 2 ? 2 : n); }

/* --- state-variable filter (topology-preserving, stable up to Nyquist) ------------------------------------------ */
struct svf { s32 a1, a2, a3, k, ic1, ic2; };          /* coefficients Q30 (k Q30), state Q31 */

static void svf_set(struct svf *f, s32 s, s32 k_q15)  /* s: index of svf_g (500 Hz * 2^(s/18)); k = 1/Q, Q15 */
{
	const u32 g = svf_g[clamp(s, 0, SVF_N - 1)];
	const u32 den = 32768 + (((g >> 1) * (g + (u32)k_q15)) >> 14);   /* 1 + g (g + k), Q15 */
	const s32 a1 = (s32)((0x80000000u / den) << 14);                  /* Q30 */
	f->a1 = a1;
	f->a2 = (s32)(g * (u32)(a1 >> 15));
	f->a3 = (s32)(g * (u32)(f->a2 >> 15));
	f->k = k_q15 << 15;
}

static inline void svf_clear(struct svf *f) { f->ic1 = f->ic2 = 0; }

/* one sample; returns the band-pass (v1), *lp = low-pass; high-pass = x - k bp - lp */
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

static inline s32 svf_hp(struct svf *f, s32 x)
{
	s32 lp;
	const s32 bp = svf_tick(f, x, &lp);
	return x - (qm(f->k, bp) << 1) - lp;
}

/* --- machines --------------------------------------------------------------------------------------------------- */
struct bd {
	s32 y1, y2;                 /* resonator, Q31 */
	s32 w0, eps, bend, benv, beps;
	s32 click, clp, ca, cmax;   /* click envelope, its low-pass state and coefficient */
	s32 live;
	s32 punch, acc, xk3, xacc;  /* PUNCH now, PUNCH of the hit, Accent Level knob, its gain (Q31, 0 = off) */
	s32 tail;                   /* Tail extra on: the resonator amplitude is held under 0.55 */
	s32 xclk, xc, xclp;         /* Click extra: its peak level (0 = off), envelope, low-pass state */
};

struct metal {
	u32 ph[6], inc[6];
	u32 noise;
	s32 nlev;
	struct svf b1, b2, hp;
	s32 e1, e2, r1, r2, acc, mix1, mix2;   /* envelopes Q31, their decay epsilons, accent, band levels */
	s32 live;
	s32 l1, l2;                 /* CY Decay Curve: linear part of the envelope decays (0 = exponential) */
	s32 xk3, xacc;              /* Accent Level knob, its gain (Q31) */
};

struct track {
	s32 kind;
	s32 trig;
	union { struct bd bd; struct metal m; } u;
};

static struct track tracks[6];

static inline struct track *track_of(const char *v) { return &tracks[((u32)v - CYC_VOICE0) / CYC_VSTRIDE]; }

static void track_init(struct track *t, s32 kind)
{
	char *b = (char *)&t->u;
	unsigned k;

	for (k = 0; k < sizeof t->u; k++)
		b[k] = 0;
	t->kind = kind;
	t->trig = 0;
}

/* note of the trig, in Q16 octaves from note 60 */
static s32 rel_dn;                                   /* Drift of the track being updated, semitones << 16 (xrel.h) */
static inline s32 note_oct(s32 pmod) { return ((((pmod >> 16) - TRIG_NOTE0) << 16) + rel_dn) / 12; }

static void bd_set(struct bd *d, s32 pmod, const char *p)
{
	const s32 pitch = knob(P16(0x14)), color = knob(P16(0x16)), shape = knob(P16(0x18));
	const s32 sweep = knob(P16(0x1a)), contour = knob(P16(0x1c)), punch = P16(0x1e) != 0;
	const s32 dec = clamp((s8)p[0x24], 0, 127);
	/* f = 20 Hz * 2^(PITCH / 43) * 2^(note / 12), in Q8 Hz, at most 1 kHz; w0 = 2 pi f / 48000 in Q31 */
	s32 lf = (pitch << 16) / 43 + note_oct(pmod), f8;
	lf = clamp(lf, -(8 << 16), 6 << 16);
	f8 = (s32)((20u * 256u * (exp2q16(lf) >> 4)) >> 12);
	f8 = clamp(f8, 256, 1000 * 256);
	d->w0 = f8 * 1098;
	const s32 tail = XK(1), click = XK(2);
	d->tail = tail;
	d->xclk = click * (FULL / 254);
	/* amplitude time constant (Modded Cycles, 30/10/2026, m_reilly's 808 recordings): 1050 * 2^(DECAY / 16.4) samples up to
	 * DECAY 64, then x 2^((DECAY - 64) / 44.5): -40 dB after 0.1 s (DECAY 0, "Short"), 1.5 s (64, "Classic"), 4 s
	 * (127); Tail: x 2^(TAIL / 16) */
	{
		s32 e = dec <= 64 ? dec * 4001 : 64 * 4001 + (dec - 64) * 1473;
		if (tail)
			e = clamp(e + (tail << 16) / 16, 0, 12 << 16);
		d->eps = eps_of((s32)(((exp2q16(e) >> 10) * 1050u) >> 6));
	}
	/* pitch drop: up to +1 octave at the trig, time constant 96 * 2^(SWEEP / 24) samples, updated per block */
	d->bend = shape * (FULL / 127);
	d->beps = eps_of((s32)((96u * exp2q16((sweep << 16) / 24)) >> 16)) * 32;
	/* click low-pass: a = g / (1 + g), g from svf_g, COLOR 0..127 -> 500 Hz .. 13 kHz */
	{
		const u32 g = svf_g[clamp(color * (SVF_N - 1) / 127, 0, SVF_N - 1)];
		d->ca = (s32)(((g << 16) / (32768 + g)) << 15);
	}
	d->cmax = punch ? 0x40000000 : 0x20000000;
	(void)contour;
	d->punch = punch;
	d->xk3 = XK(3);
	d->xacc = d->acc ? d->xk3 * (FULL / 127) : 0;
}

static void bd_trig(struct bd *d)
{
	/* y[-1] += A sin w: the resonator rings as A sin(w n) r^n on top of what it still rings (as the 808's bridged T:
	 * a retrig no longer cuts the tail, Modded Cycles 30/10/2026; bd_render keeps the sum under 0.7) */
	const s32 w = d->w0 + qm(d->w0, d->bend);
	d->y1 += qm(0x2ccccccd, w - qm(w, qm(w, w)) / 6);   /* A = 0.35 */
	d->benv = FULL;
	d->click = d->cmax;
	d->clp = 0;
	d->live = 1;
	d->acc = d->punch;
	d->xc = d->xclk;
	d->xclp = 0;
	d->xacc = d->acc ? d->xk3 * (FULL / 127) : 0;
}

static s32 bd_render(struct bd *d, s32 *out)
{
	s32 y1 = d->y1, y2 = d->y2, c = d->click, clp = d->clp;
	s32 w, w2, h, eps = d->eps, K, D, k;
	const s32 ca = d->ca, ceps = FULL / 48;           /* click: 1 ms time constant */

	if (!d->live) {
		for (k = 0; k < 32; k++)
			out[k] = 0;
		return 0;
	}
	/* coefficients of this block: K = 2 - 2 r cos w, D = 1 - r^2 (r = 1 - eps), small numbers kept exact in Q31 */
	w = d->w0 + qm(d->w0, qm(d->bend, d->benv));
	w2 = qm(w, w);
	h = (w2 >> 1) - qm(w2, w2) / 24;                  /* 1 - cos w */
	K = 2 * eps + 2 * h - 2 * qm(eps, h);
	D = 2 * eps - qm(eps, eps);
	d->benv -= qm(d->benv, d->beps);
	if (d->tail) {
		/* with a near-infinite decay, PITCH turned down (or the drop ending) while the drum rings raises the amplitude
		 * of the resonator (A sin w is what it keeps): E = (y1 - y2)^2 + K y1 y2 ~ A^2 sin^2 w held under 0.55^2 w^2 */
		const s32 lim = qm(w2, 0x26b851ec);
		int n;
		for (n = 0; n < 16; n++) {
			const s32 a = (y1 >> 1) - (y2 >> 1);   /* at half scale: E / 4 against lim / 4 */
			if (qm(a, a) + qm(K, qm(y1 >> 1, y2 >> 1)) <= lim >> 2)
				break;
			y1 = qm(y1, 0x60000000);
			y2 = qm(y2, 0x60000000);
		}
	} else {
		/* retrigs add up (bd_trig): the sum is held under 0.7 (E under 0.7^2 w^2), a single hit never gets there */
		const s32 lim = qm(w2, 0x3eb851ec);
		int n;
		for (n = 0; n < 16; n++) {
			const s32 a = (y1 >> 1) - (y2 >> 1);
			if (qm(a, a) + qm(K, qm(y1 >> 1, y2 >> 1)) <= lim >> 2)
				break;
			y1 = qm(y1, 0x78000000);
			y2 = qm(y2, 0x78000000);
		}
	}
	for (k = 0; k < 32; k++) {
		const s32 y = (y1 - qm(K, y1)) + (y1 - y2) + qm(D, y2);   /* = 2 y1 - y2 - K y1 + D y2, no overflow */
		s32 x;
		y2 = y1;
		y1 = y;
		clp += qm(ca, c - clp);
		c -= qm(c, ceps);
		x = y + (clp >> 1);
		out[k] = x;
	}
	d->y1 = y1;
	d->y2 = y2;
	d->click = c;
	d->clp = clp;
	if (d->xclk)                                      /* Click extra: a second click, added with saturation */
		for (k = 0; k < 32; k++) {
			s32 x;
			d->xclp += qm(ca, d->xc - d->xclp);
			d->xc -= qm(d->xc, ceps);
			x = (out[k] >> 1) + (d->xclp >> 1);
			out[k] = sat(x, FULL >> 1) << 1;
		}
	if (d->xacc)
		xgain_block(out, d->xacc);
	if ((u32)(y1 < 0 ? -y1 : y1) + (u32)(y2 < 0 ? -y2 : y2) < QUIET && c < QUIET && (clp < 0 ? -clp : clp) < QUIET
	    && d->xc < QUIET)
		d->live = 0;                                  /* next block silent (this one already decayed under -90 dB) */
	return 1;
}

/* 808 metal: six squares (+-SQ each), Q31 sum within +-6 SQ */
#define SQ (FULL / 40)

static void metal_tune(struct metal *m, s32 pmod, const char *p)
{
	/* PITCH 64 = the 808 frequencies, +-2 octaves over the knob, + trig note */
	const s32 lr = ((knob(P16(0x14)) - 64) << 16) / 32 + note_oct(pmod);
	const u32 r = exp2q16(clamp(lr, -(3 << 16), 3 << 16));            /* Q16 */
	int i;
	const s32 xt = XK(0);
	for (i = 0; i < 6; i++)
		m->inc[i] = (metal_inc[i] >> 12) * (r >> 4);  /* inc * r / 2^16 */
	if (xt) {                                         /* Metal Tune: the cowbell pair, 540 Hz up, 800 Hz down */
		m->inc[4] = (m->inc[4] >> 12) * (exp2q16((xt << 16) / 127) >> 4);
		m->inc[5] = (m->inc[5] >> 12) * (exp2q16(-(xt << 16) / 254) >> 4);
	}
	m->xk3 = XK(3);
	m->xacc = m->acc == FULL ? m->xk3 * (FULL / 127) : 0;
}

static inline s32 metal_sample(struct metal *m)
{
	s32 x = 0;
	int i;
	for (i = 0; i < 6; i++) {
		m->ph[i] += m->inc[i];
		x += SQ ^ ((s32)m->ph[i] >> 31);              /* +SQ, or ~SQ = -SQ - 1 */
	}
	if (m->nlev) {
		m->noise = m->noise * 1664525u + 1013904223u;
		x += qm((s32)m->noise >> 3, m->nlev);
	}
	return x;
}

static void hh_set(struct metal *m, s32 pmod, const char *p)
{
	const s32 color = knob(P16(0x16)), shape = knob(P16(0x18)), sweep = knob(P16(0x1a));
	const s32 contour = knob(P16(0x1c)), dec = clamp((s8)p[0x24], 0, 127);
	metal_tune(m, pmod, p);
	/* band-pass 7.1 kHz at COLOR 64 (+-1 octave), Q 0.7 .. 5 by SWEEP; high-pass 6 kHz at SHAPE 64 */
	const s32 xf = XK(2) * 27 / 127;                 /* Open/Closed Filter: both filters down, 1/18 octave steps */
	svf_set(&m->b1, 69 + (color - 64) * 18 / 64 - xf, 46341 - sweep * (46341 - 6554) / 127);
	svf_set(&m->hp, 64 + (shape - 64) * 30 / 64 - xf, 46341);
	/* VCA: time constant 240 * 2^(DECAY / 17.8) samples (Modded Cycles, 30/10/2026, m_reilly's 808 kit): -40 dB after
	 * 70 ms at DECAY 32 (the closed hat, was 20 ms), 0.5 s at 80 (open), 3 s at 127 */
	m->r1 = eps_of((s32)((240u * exp2q16((dec << 16) * 10 / 178)) >> 16));
	m->nlev = contour * (FULL / 254);             /* at most half the metal level */
}

static void cy_set(struct metal *m, s32 pmod, const char *p)
{
	const s32 color = knob(P16(0x16)), shape = knob(P16(0x18)), sweep = knob(P16(0x1a));
	const s32 contour = knob(P16(0x1c)), dec = clamp((s8)p[0x24], 0, 127);
	const s32 spread = (contour - 64) * 9 / 64;       /* the two bands move apart (or together), +-half an octave */
	s32 n;
	metal_tune(m, pmod, p);
	svf_set(&m->b1, 50 - spread, 21845);              /* low band 3.4 kHz, Q 1.5 */
	svf_set(&m->b2, 73 + spread, 21845);              /* high band 8.4 kHz (was 7.1, 30/10/2026) */
	svf_set(&m->hp, 42 + (shape - 64) * 30 / 64, 46341);   /* high-pass 2.5 kHz at SHAPE 64 */
	/* low band: 4900 * 2^(DECAY / 20) samples (DECAY 64: -40 dB after about 2.8 s like the "Classic" of m_reilly's kit,
	 * DECAY 0: 0.45 s; was 240 * 2^(DECAY / 16), 0.3 s at 64); high band: (8 + SWEEP) / 135 of it */
	n = (s32)((4900u * (exp2q16((dec << 16) / 20) >> 4)) >> 12);
	m->r1 = eps_of(n);
	m->r2 = eps_of(n / 135 * (8 + sweep) + 1);
	m->l1 = m->l2 = 0;
	if (XK(2)) {                                      /* Decay Curve: c of each decay becomes linear (10 tau) */
		const s32 c = XK(2) * (FULL / 127), c1 = qm(m->r1, c), c2 = qm(m->r2, c);
		m->r1 -= c1;
		m->r2 -= c2;
		m->l1 = c1 / 10;
		m->l2 = c2 / 10;
	}
	m->mix1 = (127 - color) * (FULL / 127);
	m->mix2 = color * (FULL / 127);
	m->nlev = 0;
}

static void metal_trig(struct metal *m, s32 punch)
{
	m->acc = punch ? FULL : 0x5a7ed197;               /* accent: full, else -3 dB */
	m->e1 = m->e2 = m->acc;
	m->xacc = m->acc == FULL ? m->xk3 * (FULL / 127) : 0;
	svf_clear(&m->b1);
	svf_clear(&m->b2);
	svf_clear(&m->hp);
	m->live = 1;
}

/* Decay Curve: the linear decrement l per sample (Q31) as a decay rate for this block, l / e (Q31), one division per
 * block; at most 1/32 (the end of a linear decay: a fast finish) */
static s32 lin_rate(s32 l, s32 e)
{
	u32 n = (u32)l;
	int s = 0;
	if (!l)
		return 0;
	if (e < 0x10000 || e <= 32 * l)
		return FULL / 32;
	while (n < 0x40000000u) {
		n <<= 1;
		s++;
	}
	n /= (u32)e >> 16;                                /* l 2^s / (e 2^-16) */
	return s > 15 ? (s32)(n >> (s - 15)) : (s32)(n << (15 - s));
}

/* Accent Level on the rendered block (extra; not called at 0) */
static void metal_post(struct metal *m, s32 *out)
{
	if (m->xacc)
		xgain_block(out, m->xacc);
}

static s32 hh_render(struct metal *m, s32 *out)
{
	s32 e = m->e1, k;
	const s32 r = m->r1;
	if (!m->live) {
		for (k = 0; k < 32; k++)
			out[k] = 0;
		return 0;
	}
	for (k = 0; k < 32; k++) {
		s32 lp, x = svf_tick(&m->b1, metal_sample(m), &lp);
		x = qm(m->b1.k, x) << 1;                      /* k bp: unity gain at the centre, any Q */
		x = svf_hp(&m->hp, qm(x, e));
		e -= qm(e, r);
		out[k] = sat(x, FULL / 8) << 3;               /* x 8 to full scale */
	}
	m->e1 = e;
	metal_post(m, out);
	if (e < QUIET)
		m->live = 0;
	return 1;
}

static s32 cy_render(struct metal *m, s32 *out)
{
	s32 e1 = m->e1, e2 = m->e2, k, r1 = m->r1, r2 = m->r2;
	/* high band x5 (30/10/2026): as bright as the 808 recordings at COLOR 64, accent at COLOR 127 still under full scale */
	const s32 g1 = qm(m->mix1, 0x6666666), g2 = qm(m->mix2, 0x20000000);
	if (!m->live) {
		for (k = 0; k < 32; k++)
			out[k] = 0;
		return 0;
	}
	if (m->l1 | m->l2) {                              /* Decay Curve */
		r1 += lin_rate(m->l1, e1);
		r2 += lin_rate(m->l2, e2);
	}
	for (k = 0; k < 32; k++) {
		const s32 x = metal_sample(m);
		s32 lp, lo = svf_tick(&m->b1, x, &lp), hi = svf_tick(&m->b2, x, &lp), y;
		y = qm(qm(lo, e1), g1) + qm(qm(hi, e2), g2);
		y = svf_hp(&m->hp, y);
		e1 -= qm(e1, r1);
		e2 -= qm(e2, r2);
		out[k] = sat(y, FULL / 64) << 6;              /* x 64: the gains above are 1/20, the bands about 2.5 */
	}
	m->e1 = e1;
	m->e2 = e2;
	metal_post(m, out);
	if (e1 < QUIET && e2 < QUIET)
		m->live = 0;
	return 1;
}

/* --- OS entries ------------------------------------------------------------------------------------------------- */
static void update(s32 kind, s32 pmod, char *v, const char *p)
{
	struct track *t = track_of(v);
	if (V32(MARK_OFF) != MARK + kind || t->kind != kind) {
		track_init(t, kind);
		V32(MARK_OFF) = MARK + kind;
	}
	if (kind == M_BD)
		bd_set(&t->u.bd, pmod, p);
	else if (kind == M_HH)
		hh_set(&t->u.m, pmod, p);
	else
		cy_set(&t->u.m, pmod, p);
	if (V32(0x38)) {
		if (kind == M_BD)
			bd_trig(&t->u.bd);
		else
			metal_trig(&t->u.m, P16(0x1e) != 0);
	}
}

/*
 * Public release (-DMC_RELEASE, xrel.h): 808BD's extra 0 is Drift and its CONTOUR the Accent Level of extra 3 (the
 * 808's own ACCENT knob; extra 3 has no knob of its own there); the "808" machine's extra 1 is Drift. The voices get a
 * copy of p with those words moved or zeroed, the note + the drift.
 */
#include "xrel.h"
static struct xrel rel[6];

static void rel_copy(s16 *q, const char *p)
{
	s32 j;
	for (j = 0; j < 0x1c; j++)
		q[j] = P16(2 * j);
}

void tr808_bd_update(s32 pmod, char *v, const char *p)
{
	const s32 i = (s32)(track_of(v) - tracks);
	s16 q[0x1c];

	rel_copy(q, p);
	if (V32(MARK_OFF) != MARK + M_BD)
		xrel_init(&rel[i], 0x808b0u + (u32)i);
	if (V32(0x38))
		xrel_trig(&rel[i], knob(q[0x30 / 2]), 0, 0);
	q[0x30 / 2] = 0;                                  /* extra 0: Drift, not the voice's */
	q[0x36 / 2] = q[0x1c / 2];                        /* CONTOUR -> Accent Level */
	q[0x1c / 2] = 0;                                  /* CONTOUR: the Accent Level only */
	rel_dn = rel[i].dn;
	update(M_BD, pmod, v, (const char *)q);
	rel_dn = 0;
}
void tr808_hh_update(s32 pmod, char *v, const char *p) { update(M_HH, pmod, v, p); }
void tr808_cy_update(s32 pmod, char *v, const char *p) { update(M_CY, pmod, v, p); }

void tr808_render32(s32 *out, char *v)
{
	struct track *t = track_of(v);
	if (t->kind == M_BD) {
		bd_render(&t->u.bd, out);
		xrel_block(&rel[t - tracks], out);
	} else if (t->kind == M_HH)
		hh_render(&t->u.m, out);
	else
		cy_render(&t->u.m, out);
}

/*
 * "808" (Modded Cycles, 30/10/2026, m_reilly's request to free machine slots): 808HH and 808CY in one machine. SHAPE picks
 * the voice at each trig, 0..63 the hat and 64..127 the cymbal, and within each half it is that voice's high-pass, at
 * twice the step (the hat's SHAPE 2 x (0..63), the cymbal's 2 x (SHAPE - 64)); SHAPE moved into the other half
 * leaves the ringing voice's high-pass where it was until the next trig. The cymbal's DECAY is DECAY + 32 (the
 * machine's default DECAY 32 = 808HH's default and 808CY's DECAY 64). The hat and the cymbal have a voice each on every
 * track, as on the 808: a hat does not cut a ringing cymbal. The knobs go to the voice of the last trig only. Every
 * other knob and extra means what it meant on 808HH / 808CY (extra 2: Open/Closed Filter on the hat, Decay Curve on
 * the cymbal).
 */
static struct track mt_tracks[2][6];                 /* [0] hat, [1] cymbal */
static uint8_t mt_cur[6], mt_shape[6];               /* the voice of the last trig, its SHAPE (0..63) */

static void mt_update(s32 pmod, char *v, const char *p)
{
	const s32 i = (s32)(track_of(v) - tracks);
	const s32 shape = knob(P16(0x18));
	s32 c, j;
	s16 q[0x1c];                                       /* p with SHAPE (and the cymbal's DECAY) remapped */

	if (V32(MARK_OFF) != MARK + M_MT) {
		track_init(&mt_tracks[0][i], M_HH);
		track_init(&mt_tracks[1][i], M_CY);
		mt_cur[i] = 0;
		mt_shape[i] = 0;
		V32(MARK_OFF) = MARK + M_MT;
	}
	if (V32(0x38))
		mt_cur[i] = shape >= 64;
	c = mt_cur[i];
	if ((shape >= 64) == c)                           /* SHAPE in the other half: the ringing voice keeps its high-pass */
		mt_shape[i] = (uint8_t)(shape & 63);
	for (j = 0; j < 0x1c; j++)
		q[j] = P16(2 * j);
	q[0x18 / 2] = (s16)(mt_shape[i] << 9);
	if (c) {
		s32 d = clamp((s8)p[0x24], 0, 127) + 32;
		((s8 *)q)[0x24] = (s8)(d > 127 ? 127 : d);
	}
	if (c)
		cy_set(&mt_tracks[1][i].u.m, pmod, (const char *)q);
	else
		hh_set(&mt_tracks[0][i].u.m, pmod, (const char *)q);
	if (V32(0x38))
		metal_trig(&mt_tracks[c][i].u.m, P16(0x1e) != 0);
}

static void mt_render(s32 *out, char *v)
{
	const s32 i = (s32)(track_of(v) - tracks);
	struct metal *h = &mt_tracks[0][i].u.m, *y = &mt_tracks[1][i].u.m;
	s32 buf[32], k;

	if (!y->live) {
		hh_render(h, out);
		return;
	}
	cy_render(y, out);
	if (!h->live)
		return;
	hh_render(h, buf);
	for (k = 0; k < 32; k++) {
		const s32 a = out[k], b = buf[k];
		out[k] = (b > 0 && a > FULL - b) ? FULL : (b < 0 && a < -FULL - 1 - b) ? -FULL - 1 : a + b;
	}
}

void tr808_mt_update(s32 pmod, char *v, const char *p)
{
	const s32 i = (s32)(track_of(v) - tracks);
	s16 q[0x1c];

	rel_copy(q, p);
	if (V32(MARK_OFF) != MARK + M_MT)
		xrel_init(&rel[i], 0x808c0u + (u32)i);
	if (V32(0x38))
		xrel_trig(&rel[i], knob(q[0x32 / 2]), 0, 0);
	q[0x32 / 2] = 0;                                  /* extra 1: Drift, not the voice's */
	rel_dn = rel[i].dn;
	mt_update(pmod, v, (const char *)q);
	rel_dn = 0;
}

void tr808_mt_render(s32 *out, char *v)
{
	mt_render(out, v);
	xrel_block(&rel[track_of(v) - tracks], out);
}
