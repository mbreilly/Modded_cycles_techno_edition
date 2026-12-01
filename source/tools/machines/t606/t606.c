/*
 * 606: TR-606 style drum machine for the Model:Cycles (OS 1.13), one machine whose SHAPE picks the voice:
 *   SHAPE 0 BD (bass drum), 1 SD (snare), 2 LT (low tom), 3 HT (high tom), 4 CH (closed hat), 5 OH (open hat),
 *   6 CY (cymbal). The 909-style closed hat, open hat, ride, crash (9CH 9OH 9RD 9CR, voices 7..10, 28/10/2026) are
 *   played by the "909" machine since 30/10/2026 (t909_update at the end of this file), no longer by the 606's SHAPE.
 *   The voice is taken at each trig (a ringing note keeps its voice when SHAPE moves).
 * Written from scratch for Modded Cycles (MIT, see LICENSE), from the published description of the TR-606 circuits
 * and the analysis of TR-606 recordings by Matthew Fecher (analogcode / Super 606, MIT: pitches, glides, decay
 * times). Integer maths only (no float, no 64-bit), one Q31 product per mac.l, as tools/machines/t8/tr808.c.
 *
 * Contract of the voice loop: update(pmod, v, p), then render(out, v), once per block of 32 frames at 48 kHz.
 * p = track parameters (8.8 words: +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR,
 * +0x1e PUNCH, +0x22 FINE, byte +0x24 DECAY); pmod >> 16 = trig note (60 = as set); v + 0x38: trig (note starts);
 * out: 32 x int32 (Q31). A silent voice renders exact zeros.
 *
 * Common: PITCH tunes the voice (64 = the 606, +-2 octaves over the knob) with FINE (+-2 semitones) and the trig
 * note; DECAY scales the voice's decay (64 = the 606, 0 = /6, 127 = x6); PUNCH = accent (+3 dB).
 *   BD  a sine (with a little saw in it: harmonics) with a fast pitch drop and a soft clip, plus a low-passed noise
 *       click. COLOR click tone (low-pass 750 Hz .. 12 kHz), SWEEP pitch drop depth, CONTOUR click level.
 *   SD  a 201 Hz shell (sine, pitch bend at the trig, long + short envelopes) and the snappy wires (noise through
 *       a band + high-pass at 3 kHz, with a short attack).
 *       COLOR wire tone (+-1 octave), SWEEP shell bend depth, CONTOUR snappy level.
 *   30/10/2026, against m_reilly's TR-606 recordings (notes/89 §11): saw in the kick and toms (their harmonics), a
 *   brighter kick click, the snappy louder from the start over a quieter shell, longer toms with brighter stick
 *   noise, a body under the hats, the open hat and the cymbal about 2 s.
 *   LT, HT  a sine with a little saw in it falling into its note (124 / 208 Hz), a short strike sine (367 / 285 Hz) and band-passed stick
 *       noise. COLOR noise tone (+-1 octave), SWEEP pitch glide depth, CONTOUR stick noise level.
 *   CH, OH  the six square oscillators of the 606 metal section (245, 306, 365, 415, 437, 619 Hz, polyBLEP),
 *       noise added, a band-pass (8 kHz), the VCA, then a high-pass (4.4 kHz), plus the raw metal through the VCA
 *       (the body). Closed / open = VCA length.
 *       COLOR band-pass centre (+-1 octave), SWEEP high-pass (+-1.7 octaves), CONTOUR noise in the metal.
 *   CY  the same metal into a low band (3.4 kHz) and a high band (8.7 kHz) with their own VCAs.
 *       COLOR low <-> high band balance, SWEEP high band length (fraction of the low band), CONTOUR noise.
 *   9CH, 9OH, 9RD, 9CR (Modded Cycles, 28/10/2026, m_reilly's request for 909-style hats and cymbals for hard techno):
 *       written from scratch, no sample. The 909 plays its hats and cymbals from 6-bit samples; here the same
 *       grit comes from six squares of our own (m909_inc) plus noise, computed at 32 kHz, held and rounded to
 *       6 bits before the VCA, so the rounding noise dies away with the note as on the 909.
 *       9CH / 9OH: band-pass 7.1 kHz -> VCA (50 / 120 ms) -> high-pass 4 kHz, plus the raw metal through the VCA
 *       (the body under 2 kHz of the 909 hat samples); knobs as CH / OH.
 *       9RD: a ringing bell (band-pass 4.3 kHz, Q 5, 100 ms) over a wash (high-pass 4.4 kHz, 200 ms time constant)
 *       and the raw metal. COLOR bell <-> wash balance, SWEEP bell pitch (+-1 octave), CONTOUR noise.
 *       9CR: a low band (band-pass 3.4 kHz) and the raw metal from the trig, a high band (high-pass 8.7 kHz) that
 *       swells in, 580 ms time constant. COLOR low <-> high balance, SWEEP swell length (1 .. 150 ms), CONTOUR noise.
 *       Retuned on 30/10/2026 against m_reilly's 909 kit (notes/89 §11): body, shorter open hat, darker crash start.
 */
/*
 * Modded Cycles changes (extra knobs, MACHINES + PITCH / DECAY / COLOR / SHAPE = 8.8 words at p + 0x30, +0x32,
 * +0x34, +0x36, 0..127, default 0; they act on the current voice). Every extra at 0 leaves the machine bit-identical
 * to the version without them (gated); turning one up moves away. Modelled on 606 hardware mods:
 *   0 Drift (../t8/xrel.h): at each trig a small random offset of pitch (+-25 cents) and level (about +-1 dB).
 *   1 Long Decay: the DECAY factor x 2^(LONG / 32) (x15.6 at 127, at most x50 in all): the kick up to an 808-length
 *     boom (R163 mod), also the snare (shell and snappy), toms, hats and cymbal.
 *   2 Sweep: pitch envelope depth added (+4 x f at the trig at 127) and glide up to 2x longer: kick pitch envelope
 *     (Filippo Samore mod), tom sweep (Analog Solutions), snare shell bend; no effect on the metal voices.
 *   3 Accent Level: 0..64 unaccented hits rise to the accent level (accent override), 64..127 every hit up to +6 dB
 *     more into a full-scale clip (a hard hit).
 */
#include <stdint.h>
#include "t606.h"
#include "t606_tables.h"

typedef int32_t s32;
typedef uint32_t u32;
typedef int16_t s16;
typedef signed char s8;

#ifndef CYC_VOICE0
#define CYC_VOICE0  0x42308828
#endif
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x54363036                       /* 'T606': the voice is initialised */
#define TRIG_NOTE0  60
#define FULL        0x7fffffff
#define QUIET       0x8000                           /* about -96 dB: below, a voice is silent */
#define ACC_OFF     0x5a7ed197                       /* no accent: -3 dB */

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))
#define XK(j)       knob(P16(0x30 + 2 * (j)))            /* extra knob j, 0..127 */

enum { V_BD, V_SD, V_LT, V_HT, V_CH, V_OH, V_CY, V_9CH, V_9OH, V_9RD, V_9CR, V_N };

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

/* one-pole decay with time constant n samples, as a Q31 multiplier (1 - 1/n): e = qm(e, R) always falls by at least
 * one LSB, so every envelope reaches QUIET */
static inline s32 rate(u32 n) { return FULL - (s32)(FULL / (n < 2 ? 2 : n)); }

/* scaled time constant: n * d / 65536 (d Q16, at most ~6.3 x 65536) */
static inline u32 scaled(u32 n, u32 d) { return (n * (d >> 4)) >> 12; }

/* sin(2 pi ph / 2^32), Q31 */
static inline s32 sine(u32 ph)
{
	const u32 i = ph >> 24;
	const s32 a = sine_t[i], b = sine_t[i + 1];
	return (a << 16) + (b - a) * (s32)((ph >> 8) & 0xffff);
}

/* --- state-variable filter (topology-preserving), as tr808.c ------------------------------------------------- */
struct svf { s32 a1, a2, a3, k, ic1, ic2; };          /* coefficients Q30 (k Q30), state Q31 */

static __attribute__((noinline)) void svf_set(struct svf *f, s32 s, s32 k_q15)  /* s: index of svf_g (125 Hz * 2^(s/18)); k = 1/Q, Q15 */
{
	const u32 g = svf_g[clamp(s, 0, SVF_N - 1)];
	const u32 den = 32768 + (((g >> 1) * (g + (u32)k_q15)) >> 14);   /* 1 + g (g + k), Q15 */
	const s32 a1 = (s32)((0x80000000u / den) << 14);                  /* Q30 */
	f->a1 = a1;
	f->a2 = (s32)(g * (u32)(a1 >> 15));
	f->a3 = (s32)(g * (u32)(f->a2 >> 15));
	f->k = k_q15 << 15;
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

/* --- voices --------------------------------------------------------------------------------------------------- */
struct drum {
	u32 pha, inca, incg, phb, incb;   /* main sine (settled increment, glide increment), strike sine */
	s32 g, rg;                        /* glide envelope */
	s32 ea, ra, ea2, ra2, eb, rb;     /* main sine envelopes (long, short), strike envelope */
	s32 r, rr;                        /* rise: the main and strike sines are multiplied by (1 - r) */
	s32 en, rn, enf, rnf;             /* noise envelope = en - enf (enf: attack) */
	s32 na, nb, nc;                   /* noise out = na bp + nb lp + nc x (Q30) */
	struct svf nf;
	u32 rng;
	s32 gain, clip;
	s32 ls;                           /* saw mixed into the main sine (harmonics), Q31 x 2 */
};

struct metal {
	u32 h[6], inc2[6], rh[6];         /* half-period phases (an edge at each carry), 2 x increments, 2^30 / (inc2 >> 16) */
	u32 sg;                           /* bit i: square i is low */
	s32 msum;                         /* naive sum of the six squares */
	s32 prev, pend;                   /* naive sum of the previous sample, its pending correction */
	u32 rng;
	s32 nlev;
	struct svf b1, b2, hp;
	s32 e1, r1, e2, r2;
	s32 gain;
	u32 cph;                          /* 909-style voices: 32 kHz hold phase (Q16), held 6-bit sample */
	s32 hold, e3, r3, l1, l2;         /* 9CR swell envelope; 9RD / 9CR band levels */
};

struct track {
	s32 voice, live;
	union { struct drum d; struct metal m; } u;
	s32 xgain;                        /* extra: Accent Level output gain (Q31); 0 = off */
};

static struct track t606_tracks[6];

static inline struct track *track_of(const char *v) { return &t606_tracks[((u32)v - CYC_VOICE0) / CYC_VSTRIDE]; }

static void track_clear(struct track *t)
{
	char *b = (char *)&t->u;
	unsigned k;

	for (k = 0; k < sizeof t->u; k++)
		b[k] = 0;
	t->live = 0;
}

/* tuning in Q16 octaves: PITCH (+-2 octaves), FINE (+-2 semitones), trig note */
static __attribute__((noinline)) s32 tune_oct(s32 pmod, const char *p)
{
	const s32 fine = clamp(P16(0x22), 0, 0x7f00) - 0x4000;           /* +-64 << 8 */
	const s32 semi = (((pmod >> 16) - TRIG_NOTE0) << 16) + (fine << 3);   /* Q16 semitones */
	return clamp(((knob(P16(0x14)) - 64) << 16) / 32 + semi / 12, -(3 << 16), 3 << 16);
}

/* DECAY -> Q16 factor 2^((DECAY - 64) / 24) */
static u32 decay_k(const char *p)
{
	const s32 x = XK(1);
	u32 k = exp2q16(((clamp((s8)p[0x24], 0, 127) - 64) << 16) / 24);
	if (x) {                                          /* Long Decay: x 2^(LONG / 32), at most 50 (Q16) */
		k = (k >> 4) * (exp2q16((x << 16) / 32) >> 12);
		if (k > 50u << 16)
			k = 50u << 16;
	}
	return k;
}

static inline u32 mul_ratio(u32 inc, u32 r) { return (inc >> 12) * (r >> 4); }   /* inc * r / 2^16, r Q16 */

static void drum_set(struct drum *d, s32 voice, s32 pmod, const char *p)
{
	const struct dspec *s = &drum_spec[voice];
	const s32 color = knob(P16(0x16)), sweep = knob(P16(0x1a)), xs = XK(2);
	const u32 r = exp2q16(tune_oct(pmod, p)), dk = decay_k(p);
	u32 inc = mul_ratio(s->inc, r);
	s32 m;

	if (inc > (1u << 28))                             /* 2.9 kHz at most */
		inc = 1u << 28;
	d->inca = inc;
	m = (s32)(s->glide * sweep) >> 6;                 /* glide x f, Q12, at most 2.5 x 2 */
	if (xs)                                           /* Sweep: + up to 4 x f at the trig (incg = inc m / 2^16) */
		m += xs * 2064;
	d->incg = (inc >> 14) * (u32)(m >> 2);
	d->incb = mul_ratio(s->incb, r);
	if (d->incb > (1u << 29))
		d->incb = 1u << 29;
	d->rg = rate(xs ? s->gtau + s->gtau * (u32)xs / 127 : s->gtau);
	d->ra = rate(s->dmask & 1 ? scaled(s->ta, dk) : s->ta);
	d->ra2 = rate(s->ta2);
	d->rb = rate(s->tb);
	d->rr = rate(s->rise);
	d->rn = rate(s->dmask & 2 ? scaled(s->tn, dk) : s->tn);
	d->rnf = rate(s->tnf);
	/* noise filter: COLOR moves it +-1 octave (the BD click: 350 Hz .. 5.6 kHz) */
	svf_set(&d->nf, s->nf + (color - 64) * (voice == V_BD ? 36 : 18) / 64, s->nk);
	d->na = s->na;
	d->nb = s->nb;
	d->nc = s->nc;
	d->gain = s->gain << 16;
	d->ls = s->ls << 17;
	d->clip = voice == V_BD;
}

static void drum_trig(struct drum *d, s32 voice, const char *p, s32 acc)
{
	const struct dspec *s = &drum_spec[voice];
	const s32 contour = knob(P16(0x1c));

	d->pha = s->ph;
	d->phb = s->phb;
	d->g = FULL;
	d->r = FULL;
	d->ea = qm(s->la << 16, acc);
	d->ea2 = qm(s->la2 << 16, acc);
	d->eb = qm(s->lb << 16, acc);
	d->en = qm((s->ln * contour) << 9, acc);           /* level x CONTOUR / 64, half scale */
	d->enf = s->tnf ? d->en : 0;
}

static s32 drum_render(struct drum *d, s32 *out)
{
	s32 k;
	u32 pha = d->pha, phb = d->phb, rng = d->rng;
	s32 g = d->g, ea = d->ea, ea2 = d->ea2, eb = d->eb, r = d->r, en = d->en, enf = d->enf;
	const s32 rg = d->rg, ra = d->ra, ra2 = d->ra2, rb = d->rb, rr = d->rr, rn = d->rn, rnf = d->rnf;
	const s32 incg = d->incg, na = d->na, nb = d->nb, nc = d->nc, gain = d->gain, clip = d->clip, ls = d->ls;
	const u32 inca = d->inca, incb = d->incb;

	for (k = 0; k < 32; k++) {
		s32 x, n, lp, bp;
		pha += inca + qm(incg, g);
		phb += incb;
		x = sine(pha);
		x += qm(((s32)pha >> 1) - (x >> 1), ls);       /* (1 - ls) sine + ls saw: the harmonics of the 606's shells */
		x = qm(x, ea + ea2) + qm(sine(phb), eb);
		x -= qm(x, r);                                /* rise */
		g = qm(g, rg);
		ea = qm(ea, ra);
		ea2 = qm(ea2, ra2);
		eb = qm(eb, rb);
		r = qm(r, rr);
		rng = rng * 1664525u + 1013904223u;
		n = (s32)rng >> 2;                            /* white, +-0.5 */
		bp = svf_tick(&d->nf, n, &lp);
		n = (qm(na, bp) + qm(nb, lp) + qm(nc, n)) << 1;
		x += qm(n, en - enf);
		en = qm(en, rn);
		enf = qm(enf, rnf);
		x = sat(qm(x, gain), FULL >> 3) << 3;
		if (clip)                                     /* BD: y = 1.5 x - 0.5 x^3, then -1.6 dB */
			x = qm(x + qm(x, 0x40000000 - (qm(x, x) >> 1)), 0x6a3d70a4);
		out[k] = x;
	}
	d->pha = pha;
	d->phb = phb;
	d->rng = rng;
	d->g = g;
	d->ea = ea;
	d->ea2 = ea2;
	d->eb = eb;
	d->r = r;
	d->en = en;
	d->enf = enf;
	return ea >= QUIET || ea2 >= QUIET || eb >= QUIET || en >= QUIET;
}

/* --- 606 metal: six squares (+-SQ each) with polyBLEP edges, output one sample late ---------------------------- */
#define SQ (FULL / 48)
/* output gains of the 909-style voices (x / 512, shift 6), found by test_t606.py: defaults peak near -3 dBFS */
#define M9_GCH 9100
#define M9_GOH 8000
#define M9_GRD 12300
#define M9_GCR 10500

static void metal_tune(struct metal *m, s32 pmod, const char *p, const u32 *tab)
{
	const u32 r = exp2q16(tune_oct(pmod, p));
	int i;
	for (i = 0; i < 6; i++) {
		const u32 inc2 = mul_ratio(tab[i], r) << 1;         /* 6.7 kHz at most: inc2 < 2^31 */
		const u32 h = inc2 >> 16;
		m->inc2[i] = inc2;
		m->rh[i] = (1u << 30) / (h ? h : 1);
	}
}

/* an edge of square i, h / inc2 samples ago: flip it and add the polyBLEP residuals (before / after the edge) */
static void metal_edge(struct metal *m, int i, u32 h, s32 *pre, s32 *post)
{
	u32 d = ((h >> 16) * m->rh[i]) >> 16;             /* Q14 */
	s32 a, b;
	if (d > 16384)
		d = 16384;
	a = qm(2 * SQ, (s32)(d * d) << 2);                /* SQ d^2 */
	b = qm(2 * SQ, (s32)((16384 - d) * (16384 - d)) << 2);   /* SQ (1 - d)^2 */
	m->sg ^= 1u << i;
	if (m->sg & (1u << i)) {                          /* falling: -2 SQ */
		m->msum -= 2 * SQ;
		*pre -= a;
		*post += b;
	} else {
		m->msum += 2 * SQ;
		*pre += a;
		*post -= b;
	}
}

static inline s32 metal_sample(struct metal *m)
{
	s32 pre = 0, post = 0, out;
	int i;
	for (i = 0; i < 6; i++) {
		const u32 inc2 = m->inc2[i], h = m->h[i] + inc2;
		m->h[i] = h;
		if (h < inc2)                                 /* carry: an edge since the last sample */
			metal_edge(m, i, h, &pre, &post);
	}
	out = m->prev + m->pend + pre;
	m->prev = m->msum;
	m->pend = post;
	if (m->nlev) {
		m->rng = m->rng * 1664525u + 1013904223u;
		out += qm((s32)m->rng >> 3, m->nlev);
	}
	return out;
}

static void hat_set(struct metal *m, s32 voice, s32 pmod, const char *p)
{
	const s32 color = knob(P16(0x16)), sweep = knob(P16(0x1a)), contour = knob(P16(0x1c));
	const u32 dk = decay_k(p);
	metal_tune(m, pmod, p, metal_inc);
	svf_set(&m->b1, 108 + (color - 64) * 18 / 64, 32768);            /* band-pass 8 kHz, Q 1 */
	svf_set(&m->hp, 92 + (sweep - 64) * 30 / 64, 46341);             /* high-pass 4.4 kHz */
	/* VCA: CH 30 ms, OH 460 ms time constants at DECAY 64; a 4 ms (CH) / 10 ms (OH) snap on top */
	m->r1 = rate(scaled(voice == V_CH ? 1440 : 22000, dk));
	m->r2 = rate(voice == V_CH ? 192 : 480);
	m->nlev = contour * (FULL / 128);
	m->gain = (voice == V_CH ? 11000 : 9500) << 16;    /* x 21.5 / 18.6 (shift 6) */
}

static void cy_set(struct metal *m, s32 pmod, const char *p)
{
	const s32 sweep = knob(P16(0x1a)), contour = knob(P16(0x1c));
	u32 n;
	metal_tune(m, pmod, p, metal_inc);
	svf_set(&m->b1, 86, 21845);                       /* low band 3.4 kHz, Q 1.5 */
	svf_set(&m->b2, 110, 21845);                      /* high band 8.7 kHz */
	/* low band: 625 ms time constant at DECAY 64; high band: (8 + SWEEP) / 135 of it */
	n = scaled(30000, decay_k(p));
	m->r1 = rate(n);
	m->r2 = rate(n / 135 * (u32)(8 + sweep) + 1);
	m->nlev = contour * (FULL / 128);
	m->gain = 7400 << 16;                             /* x 14.5 (shift 6) */
}

/* --- 909-style voices: the metal held at 32 kHz and rounded to 6 bits ----------------------------------------- */
static inline s32 m9_sample(struct metal *m)
{
	m->cph += 43691;                                  /* 2/3 of a sample: 32 kHz */
	if (m->cph >= 65536) {                            /* the metal runs at 32 kHz (m909_inc): a third less work */
		const s32 y = sat(metal_sample(m), FULL >> 2) << 1;   /* x 4 (half scale) */
		m->cph -= 65536;
		m->hold = ((y + (1 << 24)) & ~((1 << 25) - 1)) >> 1;   /* 6 bits, quarter scale (filter headroom) */
	}
	return m->hold;
}

static void m9_set(struct metal *m, s32 voice, s32 pmod, const char *p)
{
	const s32 color = knob(P16(0x16)), sweep = knob(P16(0x1a)), contour = knob(P16(0x1c));
	const u32 dk = decay_k(p);
	metal_tune(m, pmod, p, m909_inc);
	m->nlev = contour * (FULL / 128);
	switch (voice) {
	case V_9CH:
	case V_9OH:
		svf_set(&m->b1, 105 + (color - 64) * 18 / 64, 46341);        /* band-pass 7.1 kHz, Q 0.7 */
		svf_set(&m->hp, 90 + (sweep - 64) * 30 / 64, 46341);         /* high-pass 4 kHz */
		m->r1 = rate(scaled(voice == V_9CH ? 2400 : 5800, dk));     /* 50 / 120 ms */
		m->r2 = rate(voice == V_9CH ? 144 : 480);                    /* 3 / 10 ms snap */
		m->gain = (voice == V_9CH ? M9_GCH : M9_GOH) << 16;
		break;
	case V_9RD:
		svf_set(&m->b1, 92 + (sweep - 64) * 18 / 64, 6554);          /* bell: band-pass 4.3 kHz, Q 5 */
		svf_set(&m->hp, 92, 46341);                                  /* wash: high-pass 4.4 kHz */
		m->r1 = rate(scaled(9700, dk));                              /* wash 200 ms */
		m->r2 = rate(scaled(4800, dk));                              /* bell 100 ms */
		m->gain = M9_GRD << 16;
		break;
	default:
		svf_set(&m->b1, 86, 46341);                                  /* low band 3.4 kHz, Q 0.7 */
		svf_set(&m->hp, 110, 46341);                                 /* high band: high-pass 8.7 kHz */
		m->r1 = rate(scaled(13900, dk) << 1);                        /* 580 ms */
		m->r3 = rate(48 + 7000 * (u32)sweep / 127);                  /* high band swell 1 .. 150 ms */
		m->gain = M9_GCR << 16;
		break;
	}
}

/* 9CH / 9OH: band-pass -> VCA -> high-pass, as hat_render */
static s32 m9hat_render(struct metal *m, s32 *out)
{
	s32 e1 = m->e1, e2 = m->e2, k;
	const s32 r1 = m->r1, r2 = m->r2, kb = m->b1.k, kh = m->hp.k, gain = m->gain;
	for (k = 0; k < 32; k++) {
		const s32 s = m9_sample(m), e = e1 + e2;
		s32 lp, x = svf_tick(&m->b1, s, &lp);
		x = qm(kb, x) << 1;
		x = qm(x, e);
		e1 = qm(e1, r1);
		e2 = qm(e2, r2);
		{
			const s32 bp = svf_tick(&m->hp, x, &lp);
			x = x - (qm(kh, bp) << 1) - lp;
		}
		x += qm(qm(s, e), 0x12000000);                /* body: the raw metal, 0.14 */
		out[k] = sat(qm(x, gain), FULL >> 6) << 6;
	}
	m->e1 = e1;
	m->e2 = e2;
	return e1 >= QUIET || e2 >= QUIET;
}

/* 9RD: bell (band-pass, e2) + wash (high-pass, e1); 9CR: low band (band-pass) + high band (high-pass), levels l1 / l2,
 * one envelope e1 - e3 (the swell) */
static s32 m9cym_render(struct metal *m, s32 *out, s32 crash)
{
	s32 e1 = m->e1, e2 = m->e2, e3 = m->e3, k;
	const s32 r1 = m->r1, r2 = m->r2, r3 = m->r3, kb = m->b1.k, kh = m->hp.k, gain = m->gain;
	const s32 l1 = m->l1, l2 = m->l2;
	for (k = 0; k < 32; k++) {
		const s32 x = m9_sample(m);
		s32 lp, lp2, y;
		const s32 bp = qm(kb, svf_tick(&m->b1, crash ? x : x >> 2, &lp)) << (crash ? 1 : 3);   /* Q 5: headroom */
		const s32 hb = svf_tick(&m->hp, x, &lp2);
		const s32 hp = x - (qm(kh, hb) << 1) - lp2;
		if (crash) {
			y = qm(qm(bp, l1), e1) + qm(qm(hp, l2), e1 - e3) + qm(qm(x, e1), 0x10000000);
			e3 = qm(e3, r3);
		} else {
			y = qm(bp, e2) + qm(hp, e1) + qm(qm(x, e1), 0x10000000);
			e2 = qm(e2, r2);
		}
		e1 = qm(e1, r1);
		out[k] = sat(qm(y, gain), FULL >> 6) << 6;
	}
	m->e1 = e1;
	m->e2 = e2;
	m->e3 = e3;
	return e1 >= QUIET || e2 >= QUIET;
}

static void metal_trig(struct metal *m, s32 voice, const char *p, s32 acc)
{
	const s32 color = knob(P16(0x16));
	if (voice == V_9RD) {                             /* bell <-> wash by COLOR */
		m->e2 = qm(acc, (127 - color) * (FULL / 159));
		m->e1 = qm(acc, color * (FULL / 159));
	} else if (voice == V_9CR) {                      /* low <-> high by COLOR, swell from 0.9 of the level */
		m->l1 = (127 - color) * (FULL / 159);
		m->l2 = color * (FULL / 159);
		m->e1 = acc;
		m->e3 = qm(acc, 0x73333333);
		m->e2 = 0;
	} else if (voice == V_9CH || voice == V_9OH) {
		m->e1 = qm(acc, voice == V_9CH ? 0x60000000 : 0x5999999a);  /* 0.75 / 0.70 */
		m->e2 = qm(acc, voice == V_9CH ? 0x20000000 : 0x26666666);  /* 0.25 / 0.30 */
	} else if (voice == V_CY) {                              /* band levels by COLOR, 0.8 in all */
		m->e1 = qm(acc, (127 - color) * (FULL / 159));
		m->e2 = qm(acc, color * (FULL / 159));
	} else {
		m->e1 = qm(acc, voice == V_CH ? 0x5999999a : 0x53333333);   /* 0.70 / 0.65 */
		m->e2 = qm(acc, voice == V_CH ? 0x20000000 : 0x26666666);   /* 0.25 / 0.30 */
	}
}

static s32 hat_render(struct metal *m, s32 *out)
{
	s32 e1 = m->e1, e2 = m->e2, k;
	const s32 r1 = m->r1, r2 = m->r2, kb = m->b1.k, kh = m->hp.k, gain = m->gain;
	for (k = 0; k < 32; k++) {
		const s32 s = metal_sample(m), e = e1 + e2;
		s32 lp, x = svf_tick(&m->b1, s, &lp);
		x = qm(kb, x) << 1;                           /* k bp: unity gain at the centre */
		x = qm(x, e);
		e1 = qm(e1, r1);
		e2 = qm(e2, r2);
		{
			const s32 bp = svf_tick(&m->hp, x, &lp);
			x = x - (qm(kh, bp) << 1) - lp;
		}
		x += qm(qm(s, e), 0x0a000000);                /* body: the raw metal, 0.08 */
		out[k] = sat(qm(x, gain), FULL >> 6) << 6;
	}
	m->e1 = e1;
	m->e2 = e2;
	return e1 >= QUIET || e2 >= QUIET;
}

static s32 cy_render(struct metal *m, s32 *out)
{
	s32 e1 = m->e1, e2 = m->e2, k;
	const s32 r1 = m->r1, r2 = m->r2, gain = m->gain;
	for (k = 0; k < 32; k++) {
		const s32 x = metal_sample(m);
		s32 lp, lo = svf_tick(&m->b1, x, &lp), hi = svf_tick(&m->b2, x, &lp);
		const s32 y = qm(lo, e1) + qm(hi, e2);
		e1 = qm(e1, r1);
		e2 = qm(e2, r2);
		out[k] = sat(qm(y, gain), FULL >> 6) << 6;
	}
	m->e1 = e1;
	m->e2 = e2;
	return e1 >= QUIET || e2 >= QUIET;
}

static void metal_init(struct metal *m, u32 seed)
{
	int i;
	m->msum = 0;
	for (i = 0; i < 6; i++) {                         /* free-running oscillators, spread start phases */
		const u32 ph = seed * (0x9e3779b9u + 0x2545f491u * (u32)i);
		m->h[i] = ph << 1;
		m->sg |= (ph >> 31) << i;
		m->msum += ph >> 31 ? -SQ : SQ;
	}
	m->prev = m->msum;
	m->rng = seed;
}

/* --- OS entries ----------------------------------------------------------------------------------------------- */
/* one track: pick = the voice of this block's trig (-1: no trig) */
static void track_update(struct track *t, s32 pick, u32 seed, s32 pmod, const char *p)
{
	const s32 trig = pick >= 0;
	s32 voice;

	if (trig && pick != t->voice) {
		track_clear(t);
		if (pick >= V_CH)
			metal_init(&t->u.m, seed);
		else
			t->u.d.rng = seed;
		t->voice = pick;
	}
	voice = t->voice;
	if (voice < 0 || (!trig && !t->live))             /* silent voice: nothing to set */
		return;
	{
		const s32 xa = XK(3);
		t->xgain = xa > 64 ? (xa - 64) * (FULL / 63) : 0;
	}
	if (voice < V_CH)
		drum_set(&t->u.d, voice, pmod, p);
	else if (voice < V_CY)
		hat_set(&t->u.m, voice, pmod, p);
	else if (voice == V_CY)
		cy_set(&t->u.m, pmod, p);
	else
		m9_set(&t->u.m, voice, pmod, p);
	if (trig) {
		const s32 xa = XK(3);
		s32 acc = P16(0x1e) ? FULL : ACC_OFF;
		if (acc != FULL && xa)                        /* Accent Level: unaccented hits up to the accent */
			acc += (s32)((u32)(FULL - ACC_OFF) / 64 * (u32)(xa > 64 ? 64 : xa));
		if (voice < V_CH)
			drum_trig(&t->u.d, voice, p, acc);
		else
			metal_trig(&t->u.m, voice, p, acc);
		t->live = 1;
	}
}

static void track_render(struct track *t, s32 *out)
{
	s32 k;

	if (!t->live) {
		for (k = 0; k < 32; k++)
			out[k] = 0;
		return;
	}
	if (t->voice < V_CH)
		t->live = drum_render(&t->u.d, out);
	else if (t->voice < V_CY)
		t->live = hat_render(&t->u.m, out);
	else if (t->voice == V_CY)
		t->live = cy_render(&t->u.m, out);
	else if (t->voice < V_9RD)
		t->live = m9hat_render(&t->u.m, out);
	else
		t->live = m9cym_render(&t->u.m, out, t->voice == V_9CR);
	if (t->xgain)
		xgain_block(out, t->xgain);
}

/* the 606: SHAPE 0..6 (its 909-style hats went to the "909" machine below on 30/10/2026). T606_ALL_VOICES (the host
 * reference, cost_t606.py): all eleven, to test the voices' code, which "909" plays unchanged. */
#define V606_N      V_9CH

/*
 * Public release (-DMC_RELEASE, ../t8/xrel.h): the 606's extra 0 is Drift; on "909" (below) extra 0 is Accent and
 * extra 2 Drift. The voices get a copy of p with those words zeroed and the drift added to FINE (+-2 semitones over
 * the word, so +-25 cents is +-2032).
 */
#include "../t8/xrel.h"
static struct xrel rel6[6], rel9[6];

static void rel_copy(s16 *q, const char *p, s32 dn)
{
	s32 j, f;
	for (j = 0; j < 0x1c; j++)
		q[j] = P16(2 * j);
	f = q[0x22 / 2] + (dn >> 3);
	q[0x22 / 2] = (s16)clamp(f, 0, 0x7fff);
}

static void t606_update0(s32 pmod, char *v, const char *p)
{
	struct track *t = track_of(v);

	if (V32(MARK_OFF) != MARK) {                      /* first note on this machine: a clean voice */
		track_clear(t);
		t->voice = -1;
		V32(MARK_OFF) = MARK;
	}
	track_update(t, V32(0x38) ? clamp(knob(P16(0x18)), 0, V606_N - 1) : -1, 0x606u + (u32)(t - t606_tracks), pmod, p);
}

void t606_render(s32 *out, char *v)
{
	track_render(track_of(v), out);
	xrel_block(&rel6[track_of(v) - t606_tracks], out);
}

/*
 * "909" (Modded Cycles, 30/10/2026, m_reilly's request to free machine slots): one machine for the 909's toms, rim shot,
 * hand clap (model909, tools/machines/t9/t9_cycles.c: t9_perc_update / t9_perc_render, in the other code block, at
 * T9_PERC_UPDATE / T9_PERC_RENDER) and the 909-style hats and cymbals that were the 606's SHAPE 7..10. Voice (SHAPE)
 * at each trig: 0 LT, 1 MT, 2 HT, 3 RIM, 4 CLAP, 5 CH, 6 OH, 7 RD, 8 CR. Each part keeps ringing when another one is
 * hit (the toms, the rim / clap and the hats each have their own voice on every track). Knobs as on 909TM, 909RC and
 * the 606's 909 voices.
 */
/* extras of "909": 0 Accent, 1 Tune Range / Clap Tail / Long Decay, 2 Drift, 3 Tone (the hats: Long Decay only) */
#define MARK9       0x54395043                       /* 'T9PC' */
#define V9_N        10                               /* the release adds the 909's SD, Voice 9 (sel 5 of t9_perc) */

#define PERC_UPDATE ((void (*)(s32, char *, const char *, s32, s32))T9_PERC_UPDATE)
#define PERC_RENDER ((s32 (*)(s32 *, char *))T9_PERC_RENDER)

#ifdef PERC_UPDATE
static struct track t909_tracks[6];

static void t909_update0(s32 pmod, char *v, const char *p)
{
	const s32 i = (s32)(track_of(v) - t606_tracks);
	struct track *t = &t909_tracks[i];
	s32 fresh = 0, sel = -1, hat = -1;
	s16 q[0x1c];                                       /* the hats' copy of p: their extras 2 and 3 at 0 */
	s32 j;

	if (V32(MARK_OFF) != MARK9) {
		track_clear(t);
		t->voice = -1;
		fresh = 1;
		V32(MARK_OFF) = MARK9;
	}
	if (V32(0x38)) {
		sel = clamp(knob(P16(0x18)), 0, V9_N - 1);
		if (sel == 9)
			sel = 5;                              /* the SD (release) */
		else if (sel >= 5) {
			hat = V_9CH + sel - 5;
			sel = -1;
		}
	}
	PERC_UPDATE(pmod, v, p, sel, fresh);
	if (hat < 0 && !t->live)
		return;
	for (j = 0; j < 0x1c; j++)
		q[j] = j >= 0x1a ? 0 : P16(2 * j);
	track_update(t, hat, 0x606u + (u32)i, pmod, (const char *)q);
}

static void t909_render0(s32 *out, char *v)
{
	struct track *t = &t909_tracks[track_of(v) - t606_tracks];
	s32 buf[32], k;

	if (!PERC_RENDER(out, v)) {
		track_render(t, out);
		return;
	}
	if (!t->live)
		return;
	track_render(t, buf);
	for (k = 0; k < 32; k++) {
		const s32 a = out[k], b = buf[k];
		out[k] = (b > 0 && a > FULL - b) ? FULL : (b < 0 && a < -FULL - 1 - b) ? -FULL - 1 : a + b;
	}
}
#endif

void t606_update(s32 pmod, char *v, const char *p)
{
	struct xrel *r = &rel6[track_of(v) - t606_tracks];
	s16 q[0x1c];

	if (V32(MARK_OFF) != MARK)
		xrel_init(r, 0x606b0u + (u32)(r - rel6));
	if (V32(0x38))
		xrel_trig(r, knob(P16(0x30)), 0, 0);
	rel_copy(q, p, r->dn);
	q[0x30 / 2] = 0;                                  /* extra 0: Drift, not the voice's */
	t606_update0(pmod, v, (const char *)q);
}

#ifdef PERC_UPDATE
void t909_update(s32 pmod, char *v, const char *p)
{
	struct xrel *r = &rel9[track_of(v) - t606_tracks];
	s16 q[0x1c];

	if (V32(MARK_OFF) != MARK9)
		xrel_init(r, 0x909b0u + (u32)(r - rel9));
	if (V32(0x38))
		xrel_trig(r, knob(P16(0x34)), knob(P16(0x30)), P16(0x1e) != 0);
	rel_copy(q, p, r->dn);
	q[0x30 / 2] = 0;                                  /* extra 0: Accent, not the voice's */
	q[0x34 / 2] = 0;                                  /* extra 2: Drift, not the voice's */
	t909_update0(pmod, v, (const char *)q);
}

void t909_render(s32 *out, char *v)
{
	t909_render0(out, v);
	xrel_block(&rel9[track_of(v) - t606_tracks], out);
}
#endif
