/*
 * Shared helpers of the Mutable-inspired machines (RUMBL, VACF, METAL2, XMOD): Modded Cycles, MIT (see README.md).
 * Voice contract as tools/machines/ubersaw/ubersaw.c: update(pmod, v, p) then render(out, v), once per block of 32
 * frames at 48 kHz; p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, +0x22 FINE,
 * byte +0x24 DECAY, extras +0x30..0x36; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the
 * previous one; out: 32 x int32 Q31.
 * Host build (-DMI_HOST): the OS's amplitude chain is left out, voices live in mi_voices[] (host_ref_mi.c).
 */
#ifndef MI_COMMON_H
#define MI_COMMON_H

typedef signed char s8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#include "mi_tables.h"

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define FULL        0x7fffffff

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))

#ifdef MI_HOST
extern char mi_voices[];
extern s32 mi_lut_decay[128];
#define TRACK_OF(v) ((s32)((u32)((v) - mi_voices) / CYC_VSTRIDE))
#define AMP_ENV(v)  ((void)(v))
#define VCA(o, v)   ((void)(o), (void)(v))
#define PUNCH(o, v) ((void)(o), (void)(v))
#define LUT_DECAY   mi_lut_decay
#else
#define TRACK_OF(v) ((s32)(((u32)(v) - CYC_VOICE0) / CYC_VSTRIDE))
#define AMP_ENV(v)  ((void (*)(char *))0x400a9252)(v)
#define VCA(o, v)   ((void (*)(s32 *, char *))0x400a9430)(o, v)
#define PUNCH(o, v) ((void (*)(s32 *, char *))0x400a967a)(o, v)
#define LUT_DECAY   ((const s32 *)0x4011d84c)        /* DECAY -> multiplier per block (the one of TONE) */
#endif

/* a x b, Q31, floor: the EMAC in signed fractional mode (MACSR 0xa0), saturating; ACC0 left empty */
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

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline s32 knob(s32 x) { x = clamp(x, 0, 0x7f00); return x + (x >> 7); }    /* 8.8 -> 0..32766 */
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }
static inline u32 lcg(u32 *s) { return *s = *s * 1664525u + 1013904223u; }
static inline s32 sat(s32 x, s32 m) { return x > m ? m : (x < -m ? -m : x); }

/* the OS's amplitude chain, set like TONE (0x400aa7b8), as UBSAW does */
static inline void mi_os_amp(char *v, const char *p)
{
	V32(0x250) = LUT_DECAY[clamp((s8)p[0x24], 0, 127)];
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
}

/* tuning of the stock machines: PITCH (64 = 0) and FINE, semitones << 16 */
static inline s32 mi_tune(const char *p)
{
	return ((s32)P16(0x14) << 8) + (((s32)P16(0x22) - 0x4000) << 3) - (64 << 16);
}

/* MIDI semitones << 16 (clamped to 0 .. 119.99) -> phase increment (2^32 = one cycle at 48 kHz) */
static inline u32 mi_inc(s32 pitch)
{
	s32 s, o, n, j, f;
	pitch = clamp(pitch, 0, (120 << 16) - 1);
	s = pitch >> 16;
	o = s / 12;
	n = s - o * 12;
	j = (pitch >> 10) & 63;
	f = MI_FRAC[j] + qm(MI_FRAC[j + 1] - MI_FRAC[j], (pitch & 1023) << 21);
	return (u32)qm(MI_NOTE[n], f) >> (9 - o);
}

/* sine of a phase (2^32 = one cycle), Q31 */
static inline s32 mi_sin(u32 ph)
{
	s32 i = ph >> 24, a = MI_SIN[i], b = MI_SIN[i + 1];
	return (a << 16) + (b - a) * (s32)((ph >> 8) & 0xffff);
}

/* table of 129 points over a knob 0..32766 (Q15 index), linear */
static inline s32 mi_lut(const s32 *t, s32 k)
{
	s32 i = k >> 8, f = (k & 255) << 23;
	return t[i] + qm(t[i + 1] - t[i], f);
}

/* soft knee: linear to 0.75, then y = a - (a - 0.75)^2 up to 1.25, flat at 1.0; in and out Q29 (1.0 = 1 << 29) */
static inline s32 mi_knee(s32 x)
{
	s32 a = x < 0 ? -x : x;
	if (a > (3 << 27)) {
		s32 e = a - (3 << 27);
		a = e >= (1 << 28) ? (1 << 29) : a - (qm(e << 2, e << 2) >> 2);
	}
	return x < 0 ? -a : a;
}

/* Q29 (1.0 = 1 << 29, |x| <= 1.0) -> Q31 */
static inline s32 mi_q31(s32 x)
{
	return x >= (1 << 29) ? FULL : (x <= -(1 << 29) ? -FULL : x << 2);
}

#endif
