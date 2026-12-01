/*
 * GROWL: added machine of the Model:Cycles (OS 1.13). Written from scratch for Modded Cycles (MIT, see the end of
 * this comment) after m_reilly's hard techno bass references (30/10/2026, notes/98): a dark, growling bass of three
 * detuned saws and a sub, a fast "growl" modulator on the filter, the level and (at high depth) the pitch, a noise
 * layer, drive and a dark low-pass.
 *
 * Voice contract (as tools/machines/ubersaw/ubersaw.c): update(pmod, v, p) then render(out, v), once per block of 32
 * frames at 48 kHz. p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, +0x22 FINE,
 * byte +0x24 DECAY; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the previous one (the note
 * starts at v+0x38); out: 32 x int32 Q31. A silent voice renders exact zeros.
 *
 * Knobs: PITCH and FINE tune, like the stock machines.
 *   COLOR   Detune: spread of the two side saws around the centre one (about 2.5 cents at 0, 60 cents at 127,
 *           quadratic), each saw drifting slowly at random: slow beating at low settings, a wide chorus at the top
 *   SHAPE   Growl Rate: 4 .. 32 Hz (exponential), the modulator restarts at each note
 *   SWEEP   Growl Depth: 0 = none; the growl opens and closes the filter (up to +-2 octaves) and the level (down to
 *           -12 dB at full depth); in the top quarter it also wobbles the pitch (up to +-1.5 semitones)
 *   CONTOUR Tone: cutoff of the 2-pole low-pass (Chamberlin SVF, Q 1.2), ~30 Hz .. ~6 kHz, half key tracking
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE (as UBSAW does)
 *
 * Extra parameters (hold MACHINES + PITCH / DECAY / COLOR / SHAPE: 8.8 words at p + 0x30..0x36):
 *   0 Sub Level   sine one octave below the note, 0 = none
 *   1 Attack      0 = none; up = a linear fade-in after each trig, 1.3 ms .. 3 s (quadratic)
 *   2 Noise       white noise before the drive and the filter, 0 = none
 *   3 Drive       0 = warm (x 1.5 into a soft knee) .. x 16 into the knee (hard clipping); before the filter
 *
 * Signal: saws (2-point polyBLEP, as UBSAW; one sample late) + sub + noise -> drive -> low-pass -> growl level ->
 * output gain and soft knee -> the OS's amplitude chain.
 *
 * State: one voice per track (BSS, zero at boot), reset on the first note after the machine is picked (mark in
 * v+0x2c) and after the voice went silent.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef signed char s8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#include "growl_tables.h"

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x47524c31                       /* 'GRL1' */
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

#define NSAW        3                                /* 0 centre, 1 up, 2 down */
#define G_CENTRE    0x11eb851f                       /* 0.14 */
#define G_SIDE      0x0f5c28f6                       /* 0.12 */
#define G_SUB       0x2e147ae1                       /* 0.36 (the parabola below is at half scale) */
#define G_NOISE     0x0a3d70a4                       /* 0.08 */
#define DET_MIN     0x0030d2c3                       /* 2.5 cents, relative frequency, Q31 */
#define DET_MAX     0x047c4d3a                       /* 60 cents */
#define DET_DOWN    0x7851eb85                       /* the lower saw: 0.94 x the upper one's offset */
#define OUT_GAIN    0x66666666                       /* x 3.2 into Q29 (0.8, Q31): x 1.6 after the filter's half scale */
#define KNEE        (3 << 27)                        /* 0.75 in Q29 */
#define PF_PI4      0x6487ed51                       /* pi / 4, Q31 */
#define PF_Q        0x35555555                       /* 1 / Q: 0.833 / 2, Q31 (x 2 in the loop) */
#define PF_FMAX     0x50000000                       /* coefficient ceiling (~6 kHz: the SVF stays stable) */
#define DC_K        0x00225088                       /* 2 pi 8 / 48000, Q31 */
#define A_ONE       0x7fffffff
#define LFO_PHASE0  0x40000000                       /* the growl starts at its top: full level, filter open */

struct track {
	u32 ph[NSAW], sub, lfo, seed;
	s32 drift[NSAW], vdrift;                         /* relative frequency drifts, Q31 */
	s32 last;                                        /* the sample held back for the polyBLEP (sum buffer) */
	s32 flp, fbp, fq;                                /* SVF states, its coefficient at the end of the last block */
	s32 dc;                                          /* DC blocker state */
	s32 alev;                                        /* growl level of the previous block, Q31 */
	s32 aenv;                                        /* Attack: level, Q31 */
	s32 idle;
	/* settings of the block */
	s32 note, tune, det, rate, depth, tone, trig;
	s32 x_sub, x_att, x_noise, x_drive;
};

static struct track trk[6];

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline s32 knob(s32 x) { x = clamp(x, 0, 0x7f00); return x + (x >> 7); }    /* 8.8 -> 0..32766 */
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }
static inline u32 rnd(struct track *t) { return t->seed = t->seed * 1664525u + 1013904223u; }

/* semitones << 16 (clamped to 0 .. 131.99) -> phase increment */
static u32 inc_of(s32 pitch)
{
	s32 s, o, n, j, f;
	pitch = clamp(pitch, 0, (132 << 16) - 1);
	s = pitch >> 16;
	o = s / 12;
	n = s - o * 12;
	j = (pitch >> 10) & 63;
	f = GRL_FRAC[j] + qm(GRL_FRAC[j + 1] - GRL_FRAC[j], (pitch & 1023) << 21);
	return (u32)qm((s32)GRL_NOTE[n], f) >> (10 - o);
}

/* sine-like wave of a phase, half scale (+-0.5 at the peaks), Q31: 2x(1 - |x|) on the signed phase, then
 * y (0.775 + 0.44 |y|) (P (0.775 + 0.225 |P|) at half scale, harmonics about -40 dB) */
static inline s32 psin(u32 u)
{
	s32 x = (s32)(u | 1), y;                       /* | 1: never -1 exactly */
	y = qm(x, 0x7fffffff - (s32)mag(x));             /* x (1 - |x|), +-0.25 */
	y <<= 1;                                         /* +-0.5 */
	return qm(y, 0x63333333 + (s32)((mag(y) >> 1) - (mag(y) >> 4)));   /* x (0.775 + 0.44 |y|) */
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

/* two saws at once */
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

static void growl_reset(struct track *t, s32 idx)
{
	int k;
	if (!t->seed)
		t->seed = 0x9e3779b9u * (u32)(idx + 1);
	for (k = 0; k < NSAW; k++)
		t->drift[k] = 0;
	t->vdrift = 0;
	t->last = t->flp = t->fbp = t->dc = 0;
}

void growl_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {                     /* 1st note on this machine */
		tr->idle = 1;
		V32(MARK_OFF) = MARK;
	}
	/* the OS's amplitude chain, set like TONE (0x400aa7b8), as UBSAW does */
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
	tr->rate = knob(P16(0x18));
	tr->depth = knob(P16(0x1a));
	tr->tone = knob(P16(0x1c));
	tr->trig = V32(0x38) != 0;
	tr->x_sub = P16(0x30);                           /* raw 8.8: knob() only where used (<= 0: off) */
	tr->x_att = P16(0x32);
	tr->x_noise = P16(0x34);
	tr->x_drive = P16(0x36);
}

void growl_render(s32 *out, char *v)
{
	s32 idx = TRACK_OF(v);
	struct track *tr = &trk[idx];
	s32 buf[33];
	u32 inc[NSAW], base, r[NSAW];
	s32 d, sh, lv, dep, wf, wp, pitch, c, fq, a0, a1, da, gd;
	int k, n;

	if (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < IDLE_LEVEL && mag(V32(0x234)) < IDLE_LEVEL) {
		for (n = 0; n < 32; n++)                     /* silent voice: not computed */
			out[n] = 0;
		tr->idle = 1;
		return;
	}
	if (tr->trig) {
		if (tr->idle) {
			growl_reset(tr, idx);
			tr->idle = 0;
		}
		for (k = 0; k < NSAW; k++)                   /* a random start phase for every saw at each note */
			tr->ph[k] = rnd(tr);
		tr->sub = 0;
		tr->lfo = LFO_PHASE0;
		tr->alev = A_ONE;
		tr->last = 0;
		tr->aenv = 0;
	}

	/* the growl modulator: one value per block (4 .. 32 Hz is 47 .. 375 blocks per cycle) */
	tr->lfo += inc_of((47 << 16) + tr->rate * 72);   /* MIDI 47 .. 83 = 128 .. 1024 Hz per sample = 4 .. 32 Hz per block */
	lv = psin(tr->lfo) << 1;                         /* +-1 (just under), Q31 */
	dep = (tr->depth * tr->depth) << 1;              /* (depth)^2, Q31 */
	wf = qm(lv, dep);                                /* filter and level: depth^2 x the growl */
	wp = 0;
	if (tr->depth > 24576) {                         /* top quarter: the pitch too */
		s32 e = (tr->depth - 24576) << 2;            /* 0 .. 1, Q15 */
		wp = qm(lv, e << 16);
	}

	/* pitch, slow random drift of the voice (~0.1 Hz) and of each saw (~1 Hz) */
	tr->vdrift += (((s32)rnd(tr) >> 6) - tr->vdrift) >> 10;
	for (k = 0; k < NSAW; k++) {
		s32 dr = tr->drift[k];
		dr += (((s32)rnd(tr) >> 5) - dr) >> 8;
		tr->drift[k] = dr;
	}
	pitch = tr->note + tr->tune + qm(wp, 3 << 15) + (tr->vdrift >> 8);   /* +-1.5 semitones of pitch growl */
	base = inc_of(pitch);
	d = DET_MIN + qm((tr->det * tr->det) << 1, DET_MAX);
	inc[0] = base + (u32)qm((s32)base, tr->drift[0]);
	inc[1] = base + (u32)qm((s32)base, d + tr->drift[1]);
	inc[2] = base - (u32)qm((s32)base, qm(d, DET_DOWN) - tr->drift[2]);

	/* polyBLEP reciprocals: inc >> sh, with the centre saw's between 2^14 and 2^15 */
	sh = 0;
	while ((base >> sh) >= 32768)
		sh++;
	for (k = 0; k < NSAW; k++) {
		u32 is = inc[k] >> sh;
		r[k] = 0x7fffffffu / (is ? is : 1);
	}
	buf[0] = tr->last;
	for (n = 1; n <= 32; n++)
		buf[n] = 0;
	saw_add2(buf, &tr->ph[1], inc[1], G_SIDE, r[1], &tr->ph[2], inc[2], G_SIDE, r[2], sh);
	saw_add(buf, &tr->ph[0], inc[0], G_CENTRE, r[0], sh);
	tr->last = buf[32];

	/* sub, noise, drive (x 1.5 .. x 16 into a soft knee, in Q27: +-16) */
	{
		s32 gs = 0, gn = 0, x, a, e;
		u32 su = tr->sub, si = base >> 1;
		if (tr->x_sub > 0)
			gs = qm(knob(tr->x_sub) << 16, G_SUB);
		if (tr->x_noise > 0)
			gn = qm(knob(tr->x_noise) << 16, G_NOISE);
		gd = 0x0c000000;                             /* 1.5 / 16 */
		if (tr->x_drive > 0) {
			s32 k2 = knob(tr->x_drive);
			gd += qm((k2 * k2) << 1, 0x74000000);    /* + 14.5 / 16 x drive^2 */
		}
		for (n = 0; n < 32; n++) {
			x = buf[n];
			su += si;
			if (gs)
				x += qm(psin(su), gs);
			if (gn)
				x += qm((s32)rnd(tr), gn);
			x = qm(x, gd);                           /* Q27 */
			a = x < 0 ? -x : x;
			if (a > (3 << 25)) {                     /* y = a - (a - 0.75)^2 up to 1.25, then 1.0 (Q27) */
				e = a - (3 << 25);
				a = e >= (1 << 26) ? (1 << 27) : a - (qm(e << 4, e << 4) >> 4);
			}
			a <<= 3;                                 /* +-0.5 */
			buf[n] = x < 0 ? -a : a;
		}
		tr->sub = su;
	}

	/* low-pass: Tone, half key tracking around C2, the growl +-2 octaves */
	c = (30 << 16) + tr->tone * 176 + ((tr->note - (36 << 16)) >> 1) + qm(wf, 24 << 16);
	fq = qm((s32)inc_of(c), PF_PI4);                /* 2 pi fc / fs / 4 */
	fq = fq > (PF_FMAX >> 2) ? PF_FMAX : fq << 2;
	if (tr->trig)
		tr->fq = fq;
	{
		s32 fl = tr->flp, fb = tr->fbp, dc = tr->dc, f = tr->fq, df = (fq - f) >> 5;
		for (n = 0; n < 32; n++, f += df) {        /* the cutoff ramped over the block (no zipper noise) */
			s32 hp = (buf[n] >> 1) - fl - (qm(fb, PF_Q) << 1);   /* at half scale: headroom for the resonance */
			fb += qm(hp, f);
			fl += qm(fb, f);
			dc += qm(fl - dc, DC_K);                /* DC blocker (~8 Hz): the drive is not symmetric with the sub */
			buf[n] = fl - dc;
		}
		tr->flp = fl;
		tr->fbp = fb;
		tr->dc = dc;
		tr->fq = fq;
	}

	/* growl level (down to 0.25 = -12 dB), ramped over the block; output gain, soft knee */
	a0 = tr->alev;
	a1 = A_ONE - qm(qm(dep, 0x60000000), (A_ONE >> 1) - (lv >> 1));
	da = (a1 - a0) >> 5;
	tr->alev = a1;
	for (n = 0; n < 32; n++, a0 += da) {
		s32 x = qm(qm(buf[n], a0), OUT_GAIN), a, y;      /* Q29 */
		a = x < 0 ? -x : x;
		if (a > KNEE) {                              /* y = a - (a - 0.75)^2 up to 1.25, then 1.0 */
			s32 e = a - KNEE;
			a = e >= (1 << 28) ? (1 << 29) : a - (qm(e << 2, e << 2) >> 2);
		}
		y = a >= (1 << 29) ? 0x7fffffff : a << 2;
		y = x < 0 ? -y : y;
		out[n] = tr->trig ? (y >> 5) * n : y;        /* fade-in of a new note (anti-click) */
	}
	if (tr->x_att <= 0)
		tr->aenv = A_ONE;
	else if (tr->aenv < A_ONE) {                     /* extra Attack: linear, 2 .. 4467 blocks (3 s) */
		s32 a = knob(tr->x_att) >> 7, e0 = tr->aenv, e1, ds;
		s32 st = A_ONE / (2 + ((a * a * 4500) >> 16));
		e1 = A_ONE - e0 <= st ? A_ONE : e0 + st;
		ds = (e1 - e0) >> 5;
		for (n = 0; n < 32; n++, e0 += ds)
			out[n] = qm(out[n], e0);
		tr->aenv = e1;
	}

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
