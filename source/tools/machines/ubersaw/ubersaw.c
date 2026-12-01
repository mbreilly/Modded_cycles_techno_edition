/*
 * UBERSAW: added machine of the Model:Cycles (OS 1.13). Written from scratch for Modded Cycles (MIT, see the end
 * of this comment), after the idea of the NTS-1 "UberSaw" oscillator: a JP-8000 style supersaw (7 saws, Adam
 * Szabo's detune and mix curves) plus up to two chord saws at exact equal-tempered intervals.
 *
 * Voice contract (as tools/machines/tear/tear.c): update(pmod, v, p) then render(out, v), once per block of 32
 * frames at 48 kHz. p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, +0x22 FINE,
 * byte +0x24 DECAY; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the previous one (the note
 * starts at v+0x38); out: 32 x int32 Q31. A silent voice renders exact zeros.
 *
 * Knobs: PITCH and FINE tune, like the stock machines.
 *   COLOR   Detune: Szabo's detune curve (fine at first, wide at the top end) on the JP-8000 saw offsets
 *   SHAPE   Mix: centre saw vs the 6 side saws, Szabo's two mix curves
 *   SWEEP   Chord, stepped 0..12: OFF, then ATMOS's chords OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU (the
 *           shared list ../chords/chords.h): two or three chord saws at exact equal-tempered intervals
 *   CONTOUR Chord Level: 0 = the chord saws at 0.75 x the centre saw (x 2/3 each when there are three), up = louder,
 *           up to x 3 (no effect with Chord OFF)
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 *
 * Sound: each saw is a 32-bit phase accumulator (2^32 = one cycle), band-limited by a 2-point polyBLEP: at a wrap
 * the fraction x of the sample where the step happened (one reciprocal per saw per block, no division per
 * sample) corrects this sample by +(1-x)^2 and the previous one by -x^2. The previous sample is still in the sum
 * buffer: the output is one sample late. Every saw starts at a random phase at each note (LCG), and drifts slowly
 * (a low-passed random walk per saw, about 1.5 cents rms) so notes never sound identical. Gains are normalised so
 * that the integer sum cannot overflow; an output gain and a soft knee (linear to 0.75, flat at 1.0) follow.
 *
 * Extra parameters (hold MACHINES + PITCH / DECAY: 8.8 words at p + 0x30, 0x32, default 0; COLOR and SHAPE free):
 *   0 Low Cut     a 1-pole high-pass whose cutoff tracks the pitch (0 = off .. 2 x the fundamental at 127), the
 *                 JP-8000's supersaw HPF (on CONTOUR until 19/11/2026)
 *   1 Drift       0 = stock (~1.5 cents rms, ~1 Hz); up adds a slower walk (~0.2 Hz) of the same random source,
 *                 up to ~12 cents rms (~60 cents peak to peak) per saw: detuned tape / unstable analogue
 * The filter and the fade-in of the notes are the track's (track filter, per-track Attack, notes/117): UBSAW's own
 * Attack and Pad Filter extras were removed on 19/11/2026 (notes/123), Chord Level moved to CONTOUR.
 *
 * State: one voice per track (BSS, zero at boot), reset on the first note after the machine is picked (mark in
 * v+0x2c) and after the voice went silent.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 *
 * Modded Cycles changes (23/10/2026): four extra parameters (Attack, Drift, Sub Osc, Chord Level) read at
 * p + 0x30..0x36; at 0 the output is unchanged, bit for bit (test_ubersaw_extras.py).
 * (19/11/2026, notes/123): one filter and one Attack per track: Low Cut (the high-pass, from CONTOUR) and Drift as
 * extras, Chord Level on CONTOUR, Attack and Pad Filter removed; the chords are ATMOS's (../chords/chords.h), with a
 * third chord saw. With Chord OFF the sound is the one of before, bit for bit (test_ubersaw_extras.py).
 */
typedef signed char s8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#include "ubersaw_tables.h"
#include "../chords/chords.h"

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x55425331                       /* 'UBS1' */
#define IDLE_LEVEL  (1 << 14)                        /* amplitude envelope under -102 dB: silent voice */

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))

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
	__asm__("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=r"(r) : "r"(a), "r"(b));
	return r;
}
#else
static inline s32 qm(s32 a, s32 b)
{
	long long x = ((long long)a * b) >> 31;
	return x > 0x7fffffffLL ? 0x7fffffff : (x < -0x80000000LL ? (s32)0x80000000 : (s32)x);
}
#endif

#define NSAW        10                               /* 0 centre, 1..6 sides, 7..9 chord */
#define NRND        9                                /* saws drawn from seed; the 10th from seed2 (as before 19/11) */
#define TWO_THIRDS  0x55555555                       /* 2/3, Q31: each of three chord saws */
#define OUT_GAIN    0x60000000                       /* output gain / 4, Q31 (x 3) */
#define KNEE        (3 << 27)                        /* 0.75 in Q29 */
#define HP_K        104578                           /* (c / 127)^2 x 2 pi / 8 in Q31, per c^2 */

struct track {
	u32 ph[NSAW];
	s32 drift[NSAW];                                 /* relative frequency drift, Q31 */
	u32 seed, seed2;
	s32 last;                                        /* the sample held back for the polyBLEP (sum buffer) */
	s32 lp;                                          /* high-pass state */
	s32 idle;
	/* settings of the block */
	s32 note, tune, det, mix, chord, hpf, chl, trig;
	/* extras */
	s32 slow[NSAW];                                  /* Drift: the slower walk */
	s32 x_drift;
};

static struct track trk[6];

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline s32 knob(s32 x) { x = clamp(x, 0, 0x7f00); return x + (x >> 7); }    /* 8.8 -> 0..32766 */
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }
static inline u32 rnd(struct track *t) { return t->seed = t->seed * 1664525u + 1013904223u; }
static inline u32 rnd2(struct track *t) { return t->seed2 = t->seed2 * 1664525u + 1013904223u; }

/* semitones << 16 (clamped to 0 .. 131.99) -> phase increment */
static u32 inc_of(s32 pitch)
{
	s32 s, o, n, j, f;
	pitch = clamp(pitch, 0, (132 << 16) - 1);
	s = pitch >> 16;
	o = s / 12;
	n = s - o * 12;
	j = (pitch >> 10) & 63;
	f = UBS_FRAC[j] + qm(UBS_FRAC[j + 1] - UBS_FRAC[j], (pitch & 1023) << 21);
	return (u32)qm((s32)UBS_NOTE[n], f) >> (10 - o);
}

/* one saw added into buf[1..32] (buf[0] = the previous block's last sample) with gain g */
static void __attribute__((noinline)) saw_add(s32 *buf, u32 *pu, u32 inc, s32 g, u32 r, s32 sh)
{
	u32 u = *pu;
	int n;

	for (n = 1; n <= 32; n++) {
		u += inc;
		if (u < inc) {                               /* wrapped: polyBLEP on this sample and the previous one */
			s32 x = (s32)(((u >> sh) * r) >> 16);    /* fraction of the sample past the step, Q15 */
			s32 y = 32768 - x;
			if (y > 32767)
				y = 32767;
			buf[n] += qm((y * y) << 1, g);
			buf[n - 1] -= qm((x * x) << 1, g);
		}
		buf[n] += qm((s32)(u ^ 0x80000000u), g);
	}
	*pu = u;
}

/* two saws at once, as two saw_add calls (the sums into buf[] are the same integers in another order) */
static void __attribute__((noinline)) saw_add2(s32 *buf, u32 *pu0, u32 inc0, s32 g0, u32 r0, u32 *pu1, u32 inc1,
					       s32 g1, u32 r1, s32 sh)
{
	u32 u0 = *pu0, u1 = *pu1;
	int n;

	for (n = 1; n <= 32; n++) {
		s32 acc;
		u0 += inc0;
		u1 += inc1;
		acc = buf[n] + qm((s32)(u0 ^ 0x80000000u), g0) + qm((s32)(u1 ^ 0x80000000u), g1);
		if (u0 < inc0) {
			s32 x = (s32)(((u0 >> sh) * r0) >> 16), y = 32768 - x;
			if (y > 32767)
				y = 32767;
			acc += qm((y * y) << 1, g0);
			buf[n - 1] -= qm((x * x) << 1, g0);
		}
		if (u1 < inc1) {
			s32 x = (s32)(((u1 >> sh) * r1) >> 16), y = 32768 - x;
			if (y > 32767)
				y = 32767;
			acc += qm((y * y) << 1, g1);
			buf[n - 1] -= qm((x * x) << 1, g1);
		}
		buf[n] = acc;
	}
	*pu0 = u0;
	*pu1 = u1;
}

static void ubersaw_reset(struct track *t, s32 idx)
{
	int k;
	if (!t->seed)
		t->seed = 0x9e3779b9u * (u32)(idx + 1);
	if (!t->seed2)
		t->seed2 = 0x7f4a7c15u * (u32)(idx + 1);
	for (k = 0; k < NSAW; k++)
		t->drift[k] = t->slow[k] = 0;
	t->last = t->lp = 0;
}

void ubersaw_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {                     /* 1st note on this machine */
		tr->idle = 1;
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
	/* in the block of a trig the OS fades the old note out with its pitch; the new one starts at v+0x38 */
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = ((s32)P16(0x14) << 8) + (((s32)P16(0x22) - 0x4000) << 3) - (64 << 16);
	tr->det = knob(P16(0x16));
	tr->mix = knob(P16(0x18));
	tr->chord = clamp(P16(0x1a) >> 8, 0, MC_NCHORD);  /* 0 OFF, 1..12 the shared list */
	tr->chl = P16(0x1c);                             /* CONTOUR: Chord Level, raw 8.8 (<= 0: the stock balance) */
	tr->trig = V32(0x38) != 0;
	tr->hpf = clamp(P16(0x30) >> 8, 0, 127);         /* extra 0: Low Cut */
	tr->x_drift = P16(0x32);                         /* extra 1: Drift, raw 8.8: knob() only where used */
}

void ubersaw_render(s32 *out, char *v)
{
	s32 idx = TRACK_OF(v);
	struct track *tr = &trk[idx];
	s32 buf[33];
	u32 inc[NSAW], base, cb[4];
	s32 gain[NSAW], dd[NSAW], iv[4], *dp, d, i, f, gc, gs, gch, sh, g, lp, nsaw, nch;
	int k, n;

	if (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < IDLE_LEVEL && mag(V32(0x234)) < IDLE_LEVEL) {
		for (n = 0; n < 32; n++)                     /* silent voice: not computed */
			out[n] = 0;
		tr->idle = 1;
		return;
	}
	if (tr->trig) {
		if (tr->idle) {
			ubersaw_reset(tr, idx);
			tr->idle = 0;
		}
		for (k = 0; k < NRND; k++)                   /* a random start phase for every saw at each note */
			tr->ph[k] = rnd(tr);
		tr->ph[NRND] = rnd2(tr);
		tr->last = 0;
	}

	/* pitch, detune (Szabo curve, 65 points) and drift */
	base = inc_of(tr->note + tr->tune);
	i = tr->det >> 9;
	d = UBS_DET[i] + qm(UBS_DET[i + 1] - UBS_DET[i], (tr->det & 511) << 22);
	nch = 0;                                         /* the chord's notes other than the played one */
	if (tr->chord) {
		const signed char *c = MC_CHORD[tr->chord - 1];
		for (k = 0; k < 4; k++)
			if (c[k])
				iv[nch++] = c[k];
		if (nch > 3) {                               /* four left (CLU): without the octave */
			s32 j = 0;
			for (k = 0; k < nch; k++)
				if (iv[k] != 12)
					iv[j++] = iv[k];
			nch = j > 3 ? 3 : j;
		}
	}
	for (k = 0; k < nch; k++)
		cb[k] = inc_of(tr->note + tr->tune + (iv[k] << 16));
	nsaw = 7 + nch;
	for (k = 0; k < NSAW; k++) {                     /* slow random walk, low-passed (about 1 Hz) */
		s32 dr = tr->drift[k];
		dr += (((s32)(k < NRND ? rnd(tr) : rnd2(tr)) >> 5) - dr) >> 8;
		tr->drift[k] = dr;
	}
	dp = tr->drift;
	if (tr->x_drift > 0) {                           /* extra Drift: + a slower walk, up to x 32 */
		s32 x = knob(tr->x_drift), gd = (x * x) << 1;   /* (x / 32768)^2, Q31 */
		for (k = 0; k < NSAW; k++) {
			s32 sl = tr->slow[k];
			sl += (dp[k] - sl) >> 10;
			tr->slow[k] = sl;
			dd[k] = dp[k] + (qm(sl, gd) << 5);
		}
		dp = dd;
	}
	inc[0] = base + (u32)qm((s32)base, dp[0]);
	for (k = 1; k < 7; k++)
		inc[k] = base + (u32)qm((s32)base, qm(UBS_OFF[k - 1], d) + dp[k]);
	for (k = 0; k < nch; k++)
		inc[7 + k] = cb[k] + (u32)qm((s32)cb[k], qm(UBS_OFF[6 + k], d) + dp[7 + k]);

	/* mix (Szabo curves, 33 points, already normalised) */
	i = tr->mix >> 10;
	f = (tr->mix & 1023) << 21;
	gc = UBS_GC[i] + qm(UBS_GC[i + 1] - UBS_GC[i], f);
	gs = UBS_GS[i] + qm(UBS_GS[i + 1] - UBS_GS[i], f);
	gch = qm(gc, UBS_CHORD_GAIN);
	if (tr->chl > 0)                                 /* Chord Level: up to x 3 */
		gch += qm(gch, knob(tr->chl) << 16) << 1;
	if (nch > 2)                                     /* three chord saws sum no higher than two */
		gch = qm(gch, TWO_THIRDS);
	gain[0] = gc;
	for (k = 1; k < 7; k++)
		gain[k] = gs;
	gain[7] = gain[8] = gain[9] = gch;

	/* polyBLEP reciprocals: inc >> sh, with the centre saw's between 2^14 and 2^15 */
	sh = 0;
	while ((base >> sh) >= 32768)
		sh++;

	buf[0] = tr->last;
	for (n = 1; n <= 32; n++)
		buf[n] = 0;
	{
		u32 r[NSAW];
		for (k = 0; k < nsaw; k++) {
			u32 is = inc[k] >> sh;
			r[k] = 0x7fffffffu / (is ? is : 1);
		}
		for (k = 0; k + 1 < nsaw; k += 2)            /* two saws per pass */
			saw_add2(buf, &tr->ph[k], inc[k], gain[k], r[k], &tr->ph[k + 1], inc[k + 1], gain[k + 1], r[k + 1], sh);
		if (k < nsaw)
			saw_add(buf, &tr->ph[k], inc[k], gain[k], r[k], sh);
	}
	tr->last = buf[32];
	/* high-pass tracking the pitch, output gain, soft knee */
	g = 0;
	if (tr->hpf) {
		g = qm((s32)base, tr->hpf * tr->hpf * HP_K);
		g = g > 0x0e000000 ? 0x70000000 : g << 3;
	}
	lp = tr->lp;
	for (n = 0; n < 32; n++) {
		s32 x = buf[n], a, y;
		if (g) {
			lp += qm(x - lp, g);
			x -= lp;
		}
		x = qm(x, OUT_GAIN);                         /* Q29 */
		a = x < 0 ? -x : x;
		if (a > KNEE) {                              /* y = a - (a - 0.75)^2 up to 1.25, then 1.0 */
			s32 e = a - KNEE;
			a = e >= (1 << 28) ? (1 << 29) : a - (qm(e << 2, e << 2) >> 2);
		}
		y = a >= (1 << 29) ? 0x7fffffff : a << 2;
		y = x < 0 ? -y : y;
		out[n] = tr->trig ? (y >> 5) * n : y;        /* fade-in of a new note (anti-click) */
	}
	tr->lp = lp;

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
