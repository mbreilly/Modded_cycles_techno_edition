/*
 * VACF: virtual-analog voice with a resonant filter, added machine of the Model:Cycles (OS 1.13). Written from
 * scratch for Modded Cycles (MIT, see README.md) after the structure of the "virtual analog VCF" engine of Mutable
 * Instruments Plaits (Emilie Gillet, MIT): a variable-shape oscillator (saw -> square -> narrow pulse) and a sub into
 * two state-variable filters, the first resonant, the second a gentle low-pass that makes it 24 dB at low resonance
 * and fades out as the resonance rises (12 dB, screaming), soft clippers before and after the first one. Added here:
 * a filter envelope, hard sync, a detuned second oscillator, drive.
 *
 * Knobs: PITCH and FINE tune, like the stock machines (C4 at PITCH 64).
 *   COLOR   Cutoff, relative to the note: -2 .. +8 octaves (the filter follows the keyboard)
 *   SHAPE   Resonance: 0 = none (24 dB) .. self-oscillation at the top (12 dB)
 *   SWEEP   Env Mod: filter envelope depth, 0 .. +5 octaves; it decays with DECAY (about half the amp's time)
 *   CONTOUR Wave: 0..63 saw -> square, 64..127 square -> narrow pulse (50 .. 95 %)
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127):
 *   0 Sync     0 = off; up = oscillator 1 is hard-synced to the note and swept 0 .. +36 semitones above it
 *   1 Detune   0 = one oscillator; up = a second one (same wave, not synced) 0 .. +40 cents above: reese, chorus
 *   2 Sub      0 = off; up = a triangle one octave down, up to 0.8
 *   3 Drive    0 = Plaits' input gain (0.85); up to x 6 into the first clipper, and harder after the filter
 *
 * Oscillators: 32-bit phases, saws band-limited by a 2-point polyBLEP (wraps and sync resets alike: the step's
 * height scales the correction); a pulse is a saw minus a shifted saw. Output one sample late (polyBLEP).
 * Filter: TPT state-variable (Zavalishin), coefficients once per block (one division), states bounded.
 */
#include "mi_common.h"

#define MARK        0x56434631                       /* 'VCF1' */
#define U           (1 << 25)                        /* 1.0 in the filter */
#define C427        318145725                        /* 4 / 27, Q31 */
#define S_LIM       0x3f000000                       /* filter states bound */
#define SUB_MAX     0x66666666                       /* 0.8 */
#define GIN0        228170138                        /* 0.85, Q28 */

struct osc {
	u32 ph;
};

struct track {
	s32 note, tune, cut, res, env_amt, wave, sync, det, sub, drv, trig, edec;
	s32 idle;
	struct osc a, b;                                 /* oscillator 1 (synced) and 2 (detuned) */
	u32 mph, sph;                                    /* master (note) phase, sub phase */
	s32 hold, fenv;
	s32 ic1[2], ic2[2];                              /* the two filters */
};

static struct track trk[6];

/* polyBLEP of a step: correction c (Q31, = - step / 2) at fraction x (Q15) past the sample n */
static inline void blep(s32 *buf, int n, s32 x, s32 c)
{
	s32 y = 32768 - x;
	if (y > 32767)
		y = 32767;
	buf[n] += qm((y * y) << 1, c);
	buf[n - 1] -= qm((x * x) << 1, c);
}

/* one saw (gain g, phase offset off) into buf[1..32]; rst[n] >= 0: a sync reset x (Q15) into sample n */
static void saw(s32 *buf, u32 ph0, u32 inc, s32 g, u32 off, const s32 *rst, u32 r, s32 sh, u32 *phs)
{
	u32 u = ph0 + off;
	int n;

	for (n = 1; n <= 32; n++) {
		if (rst[n] >= 0) {                           /* hard sync: jump to x x inc past the start */
			u32 nu = (u32)qm((s32)(inc >> 1), rst[n] << 16) * 2 + off;
			u32 old = u + inc;
			blep(buf, n, rst[n], qm((s32)((old >> 1) - (nu >> 1)), g));
			u = nu;
		} else {
			u += inc;
			if (u < inc) {
				s32 x = (s32)(((u >> sh) * r) >> 16);
				blep(buf, n, x > 32767 ? 32767 : x, g);
			}
		}
		buf[n] += qm((s32)(u ^ 0x80000000u), g);
	}
	if (phs)
		*phs = u - off;
}

/* one oscillator: saw(ph) - b saw(ph + off); returns the phase at the end */
static u32 osc_add(s32 *buf, u32 ph, u32 inc, s32 g, s32 wave, const s32 *rst, s32 sh)
{
	u32 is = inc >> sh, r = 0x7fffffffu / (is ? is : 1), off, ph1;
	s32 b;

	if (wave < 16384) {                              /* saw -> square */
		b = wave << 16;
		off = 0x80000000u;
	} else {                                         /* square -> 95 % pulse */
		b = FULL;
		off = 0x80000000u + (u32)qm(0x73333333, (wave - 16384) << 17);
	}
	saw(buf, ph, inc, g, 0, rst, r, sh, &ph1);
	if (b > 0)
		saw(buf, ph, inc, -qm(g, b), off, rst, r, sh, 0);
	return ph1;
}

/* TPT state-variable filter: c = a1, a2, a3 (Q31) for g (Q28) and Q = 0.5 + q (q Q26) */
static void svf_coef(s32 g, s32 q, s32 *c)
{
	u32 k, den, a;
	k = ((1u << 30) / ((u32)((1 << 25) + q) >> 12)) << 12;   /* 1 / (0.5 + q), Q28, <= 2 */
	den = (1u << 28) + ((u32)qm(g, g + (s32)k) << 3);        /* 1 + g (g + k), Q28 */
	a = (1u << 31) / (den >> 14);                            /* Q17 */
	c[0] = a >= (1u << 17) ? FULL : (s32)(a << 14);
	c[1] = qm(g << 3, c[0]);
	c[2] = qm(g << 3, c[1]);
}

/* cubic soft clip in U units: x - 4 x^3 / 27 within +-1.5 U, +-1 U beyond */
static inline s32 sclip(s32 x)
{
	s32 v;
	if (x >= 3 * U / 2)
		return U;
	if (x <= -3 * U / 2)
		return -U;
	v = x << 5;                                      /* Q30 */
	return x - (qm(qm(qm(v, v), v), C427) >> 3);
}

/* the two filters over the block, the states in registers; sub: with the sub (a constant per call site) */
static inline __attribute__((always_inline)) void vcf(struct track *tr, s32 *out, const s32 *buf, const s32 *c1,
						      const s32 *c2, s32 st2, s32 gin, s32 gout, s32 sgain, u32 sinc,
						      s32 trig, const int sub)
{
	s32 a1 = tr->ic1[0], a2 = tr->ic2[0], b1 = tr->ic1[1], b2 = tr->ic2[1];
	const s32 c10 = c1[0], c11 = c1[1], c12 = c1[2], c20 = c2[0], c21 = c2[1], c22 = c2[2];
	u32 sph = tr->sph;
	int n;

	for (n = 0; n < 32; n++) {
		s32 x = buf[n] >> 6, v1, v2, v3, lp, lp2, w;
		if (sub) {                                   /* sub: triangle one octave down */
			s32 tri;
			sph += sinc;
			tri = (s32)(mag((s32)sph) >> 1) - 0x20000000;
			x += qm(tri << 2, sgain) >> 6;
		}
		x = sclip(sat(qm(qm(x, gout), gin) << 3, 3 * U));
		/* stage 1: resonant */
		v3 = x - a2;
		v1 = qm(c10, a1) + qm(c11, v3);
		v2 = a2 + qm(c11, a1) + qm(c12, v3);
		a1 = sat((v1 << 1) - a1, S_LIM);
		a2 = sat((v2 << 1) - a2, S_LIM);
		lp = sclip(sat(qm(v2, gout), 3 * U));
		/* stage 2: a gentle low-pass, faded out as the resonance rises */
		v3 = lp - b2;
		v1 = qm(c20, b1) + qm(c21, v3);
		v2 = b2 + qm(c21, b1) + qm(c22, v3);
		b1 = sat((v1 << 1) - b1, S_LIM);
		b2 = sat((v2 << 1) - b2, S_LIM);
		lp2 = sclip(sat(v2, 3 * U));
		w = lp + qm(lp2 - lp, st2);
		w = sat(w, (U >> 1) - 1) << 7;               /* x 2: the level of the other machines */
		out[n] = trig ? (w >> 5) * n : w;            /* fade-in of a new note (anti-click) */
	}
	tr->ic1[0] = a1; tr->ic2[0] = a2; tr->ic1[1] = b1; tr->ic2[1] = b2;
	tr->sph = sph;
}

void vacf_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {
		tr->idle = 1;
		V32(MARK_OFF) = MARK;
	}
	mi_os_amp(v, p);
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = mi_tune(p);
	tr->cut = knob(P16(0x16));
	tr->res = knob(P16(0x18));
	tr->env_amt = knob(P16(0x1a));
	tr->wave = knob(P16(0x1c));
	tr->sync = knob(P16(0x30));
	tr->det = knob(P16(0x32));
	tr->sub = knob(P16(0x34));
	tr->drv = knob(P16(0x36));
	/* filter envelope t60 30 ms .. 3 s (MI_T60 points 23 .. 98) from DECAY, per block */
	dec = knob(clamp((s8)p[0x24], 0, 127) << 8);
	tr->edec = mi_lut(MI_T60, (23 << 8) + ((dec * 75) >> 7));
	tr->trig = V32(0x38) != 0;
}

void vacf_render(s32 *out, char *v)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 buf[33], rst[33], sh, pitch, cp, g, rn, q, c1[3], c2[3], st2, gin, gout, sgain, e, j;
	u32 minc, ainc, binc, rm, ms;
	int n, f;


	if (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < (1 << 14) && mag(V32(0x234)) < (1 << 14)) {
		for (n = 0; n < 32; n++)
			out[n] = 0;
		tr->idle = 1;
		return;
	}
	if (tr->trig) {
		if (tr->idle) {
			tr->a.ph = tr->b.ph = tr->mph = tr->sph = 0;
			tr->hold = 0;
			for (f = 0; f < 2; f++)
				tr->ic1[f] = tr->ic2[f] = 0;
			tr->idle = 0;
		}
		tr->fenv = FULL;
	}

	/* pitches */
	pitch = tr->note + tr->tune;
	minc = mi_inc(pitch);
	ainc = tr->sync ? mi_inc(pitch + qm(36 << 16, tr->sync << 16)) : minc;
	binc = minc + (u32)qm((s32)minc, qm(0x02fdea6b, tr->det << 16));   /* +40 cents max: x 0.0234 (16/11/2026: was x 0.0118, 20 cents) */
	sh = 0;
	while ((minc >> sh) >= 32768)
		sh++;
	while ((ainc >> sh) >= 65536)                    /* the synced oscillator: keep x (Q15) in range */
		sh++;

	/* master phase: sync resets and the sub */
	ms = minc >> sh;
	rm = 0x7fffffffu / (ms ? ms : 1);
	for (n = 1; n <= 32; n++) {
		u32 u = tr->mph + minc;
		rst[n] = -1;
		if (tr->sync && u < minc) {
			s32 x = (s32)(((u >> sh) * rm) >> 16);
			rst[n] = x > 32767 ? 32767 : x;
		}
		tr->mph = u;
	}

	buf[0] = tr->hold;
	for (n = 1; n <= 32; n++)
		buf[n] = 0;
	{
		s32 ga = 0x40000000, gb = 0;
		static const s32 none[33] = { -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1,
					      -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1 };
		if (tr->det) {                               /* the second oscillator fades in over the first steps */
			gb = tr->det >= 2048 ? 0x20000000 : (tr->det << 18);
			ga = 0x40000000 - gb;
		}
		tr->a.ph = osc_add(buf, tr->a.ph, ainc, ga, tr->wave, tr->sync ? rst : none, sh);
		if (gb)
			tr->b.ph = osc_add(buf, tr->b.ph, binc, gb, tr->wave, none, sh);
	}
	tr->hold = buf[32];

	/* filter coefficients: cutoff (MIDI), resonance */
	cp = pitch + qm(120 << 16, tr->cut << 16) - (24 << 16) + qm(qm(60 << 16, tr->env_amt << 16), tr->fenv);
	cp = clamp(cp, 0, 133 << 16);
	j = cp >> 16;
	g = MI_SVFG[j] + qm(MI_SVFG[j + 1] - MI_SVFG[j], (cp & 0xffff) << 15);   /* Q28 */
	rn = tr->res << 16;                              /* 0..1, Q31 */
	q = qm(qm(qm(rn, rn), qm(rn, rn)), 30 << 26);    /* Plaits: 48 r^4 (here up to 30), Q26 */
	svf_coef(g, q, c1);                              /* stage 1: Q = 0.5 + q */
	svf_coef(g, q / 40, c2);                         /* stage 2: Q = 0.5 + q / 40 */
	st2 = FULL - (clamp((tr->res - 11469) * 4, 0, 32767) << 16);   /* 24 dB below r 0.35, 12 dB from r 0.6 */
	gin = GIN0 + (tr->drv * 5 << 13);                /* 0.85 .. 5.85, Q28 */
	gout = FULL - qm(0x26666666, qm(rn, rn));        /* 1 - 0.3 r^2 (Plaits: less gain with resonance) */
	sgain = qm(SUB_MAX, tr->sub << 16);

	if (sgain)
		vcf(tr, out, buf, c1, c2, st2, gin, gout, sgain, minc >> 1, tr->trig, 1);
	else
		vcf(tr, out, buf, c1, c2, st2, gin, gout, 0, 0, tr->trig, 0);
	e = tr->edec;                                    /* filter envelope, per block: x edec^32 */
	for (n = 0; n < 5; n++)
		e = qm(e, e);
	tr->fenv = qm(tr->fenv, e);

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
