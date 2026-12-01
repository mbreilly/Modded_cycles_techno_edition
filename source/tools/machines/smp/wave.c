/*
 * WAVE: added machine of the Model:Cycles (OS 1.13), a wavetable oscillator made from the track's sample. Written for
 * Modded Cycles (MIT, see the end of this comment). It reads the sample SMP's loader put in the track's slot (smp.c:
 * smp_slot, loaded from the preset browser or from the sound's "SMP" name, notes/74 §8) as a table of single-cycle
 * frames of 2048 samples (the whole sample is one frame when it is shorter).
 *
 * Voice contract (as tools/machines/ubersaw/ubersaw.c): update(pmod, v, p) then render(out, v), once per block of
 * 32 frames at 48 kHz. p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, byte +0x24
 * DECAY; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the previous one (the note starts at
 * v+0x38); out: 32 x int32 Q31. A silent voice renders exact zeros.
 *
 * Knobs:
 *   PITCH   tuning in semitones (64 = none); the trig note plays one frame per period, note 60 = C4 (261.6 Hz)
 *   COLOR   Position: which frame, 0 = the first .. 127 = the last, with a morph between neighbours
 *   SHAPE   Warp: hard sync, the frame read 1 .. 4 times per period
 *   SWEEP   Env: how far a decaying envelope moves the position at each trig (0 = none .. 127 = the whole table)
 *   CONTOUR Env speed: 0 = slow .. 127 = fast
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 * The phase restarts at each trig.
 *
 * Extra parameters (hold MACHINES + PITCH / DECAY / COLOR / SHAPE: 8.8 words at p + 0x30..0x36, default 0):
 *   0 Sub         a triangle one octave down, 0 = off .. 127 = loud
 *   1 Detune      a second oscillator up to +50 cents, mixed with the first (off at 0)
 *   2 Crush       bit reduction, 0 = 16 bits .. 127 = 4 bits
 *   3 Drive       gain 1 .. 8 into a soft knee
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

#include "smp_tables.h"

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x57415631                       /* 'WAV1' */
#define IDLE_LEVEL  (1 << 14)                        /* amplitude envelope under -102 dB: silent voice */
#define FRAME       2048
#define C4_INC      23409366u                        /* 261.63 Hz / 48 kHz x 2^32 */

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

struct track {
	u32 ph, ph2, sub;                                /* phases: oscillator, detuned one, sub (half speed) */
	s32 env;                                         /* position envelope, Q15 */
	s32 fpos, live;                                  /* last position (frames 8.8) and whether it sounds, for smp_view.c */
	/* settings of the block */
	s32 note, tune, pos, warp, amt, speed, trig;
	s32 x_sub, x_det, x_crush, x_drive;
};

static struct track trk[6];

/* for the sample screen (smp_view.c, notes/91): the frame position of track t (frames 8.8), -1 when silent */
s32 wave_peek(s32 t)
{
	return trk[t].live ? trk[t].fpos : -1;
}

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }

/* semitones << 16 from C4 (clamped to -48 .. +36) -> ratio, 16.16 (as smp.c) */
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

/* ratio 16.16 -> phase increment per sample */
static u32 inc_of(u32 r)
{
	return (r >> 8) * (C4_INC >> 8) + (((r & 255) * (C4_INC >> 8)) >> 8);
}

void wave_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {                     /* 1st note on this machine */
		tr->ph = tr->ph2 = tr->sub = 0;
		tr->env = 0;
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
	tr->warp = clamp(P16(0x18) >> 8, 0, 127);
	tr->amt = clamp(P16(0x1a) >> 8, 0, 127);
	tr->speed = clamp(P16(0x1c) >> 8, 0, 127);
	tr->trig = V32(0x38) != 0;
	tr->x_sub = clamp(P16(0x30) >> 8, 0, 127);
	tr->x_det = clamp(P16(0x32) >> 8, 0, 127);
	tr->x_crush = clamp(P16(0x34) >> 8, 0, 127);
	tr->x_drive = clamp(P16(0x36) >> 8, 0, 127);
}

/* the frames a and a + 1 (b), mixed by mx / 256, at phase ph (already warped) */
static inline s32 rd(const s16 *fa, const s16 *fb, u32 f, u32 ph, s32 mx)
{
	u32 q = (ph >> 12) * f, i = q >> 20, j = i + 1 == f ? 0 : i + 1;
	s32 fr = (s32)((q >> 6) & 0x3fff), a, b;
	a = fa[i] + (((fa[j] - fa[i]) * fr) >> 14);
	b = fb[i] + (((fb[j] - fb[i]) * fr) >> 14);
	return a + (((b - a) * mx) >> 8);
}

void wave_render(s32 *out, char *v)
{
	s32 idx = TRACK_OF(v);
	struct track *tr = &trk[idx];
	const struct slot *sl = smp_src(idx, tr->trig);  /* the track's slot, or the preview's (notes/130) */
	const s16 *pcm = sl->pcm, *fa, *fb;
	s32 n = sl->n;
	s32 nf, fpos, mx, a, t, gain, crush, sub, det;
	u32 f, inc, inc2, m8, ph, ph2, sp;
	int m;

	if (!n || (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < IDLE_LEVEL && mag(V32(0x234)) < IDLE_LEVEL)) {
		for (m = 0; m < 32; m++)                     /* silent voice: not computed */
			out[m] = 0;
		tr->live = 0;
		return;
	}
	f = n < FRAME ? (u32)n : FRAME;
	if (f < 2) {
		for (m = 0; m < 32; m++)
			out[m] = 0;
		tr->live = 0;
		return;
	}
	nf = n / (s32)f;
	if (tr->trig) {
		tr->ph = tr->ph2 = tr->sub = 0;
		tr->env = 32767;
	}
	/* position: COLOR plus the envelope, in frames 8.8 */
	fpos = (tr->pos * (nf - 1) * 256) / 127 + (((tr->env * tr->amt) >> 7) * (nf - 1) >> 7);
	if (fpos > (nf - 1) * 256)
		fpos = (nf - 1) * 256;
	tr->fpos = fpos;
	tr->live = 1;
	a = fpos >> 8;
	mx = fpos & 255;
	fa = pcm + a * (s32)f;
	fb = a + 1 < nf ? fa + f : fa;
	t = 2 + ((127 - tr->speed) * (127 - tr->speed)) / 8;
	tr->env -= tr->env / t;

	inc = inc_of(step_of(tr->note - (60 << 16) + tr->tune));
	det = tr->x_det;
	inc2 = det ? inc_of(step_of(tr->note - (60 << 16) + tr->tune + (det * 32768) / 127)) : 0;
	m8 = 256 + (u32)(tr->warp * 768) / 127;          /* 1 .. 4, 8.8 */
	sub = tr->x_sub;
	gain = 256 + (tr->x_drive * 7 * 256) / 127;
	crush = ~((1 << ((tr->x_crush * 12) / 127)) - 1);
	ph = tr->ph;
	ph2 = tr->ph2;
	sp = tr->sub;
	for (m = 0; m < 32; m++) {
		s32 y = rd(fa, fb, f, (ph >> 8) * m8, mx), b;
		if (det)
			y = (y + rd(fa, fb, f, (ph2 >> 8) * m8, mx)) >> 1;
		if (sub) {                                   /* triangle from the sub phase */
			s32 tri = (s32)(((s32)sp < 0 ? ~sp : sp) >> 15) - 32768;
			y = (y * (256 - (sub >> 1)) + tri * sub) >> 8;
		}
		y = (y * gain) >> 8;
		b = y < 0 ? -y : y;                          /* soft knee: linear to 0.75, flat at 1.0 */
		if (b > 24576) {
			s32 e = b - 24576;
			b = e >= 16384 ? 32767 : b - ((e * e) >> 15);
			if (b > 32767)
				b = 32767;
		}
		y = (y < 0 ? -b : b) & crush;
		out[m] = y << 16;
		ph += inc;
		ph2 += inc2;
		sp += inc >> 1;
	}
	tr->ph = ph;
	tr->ph2 = ph2;
	tr->sub = sp;

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
