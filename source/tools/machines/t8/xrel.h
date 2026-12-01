/*
 * Public release knobs of the drum machines (Modded Cycles, MIT, see LICENSE), compiled with -DMC_RELEASE only:
 * Accent and Drift, around a whole machine (its glue: tr808.c, ../t606/t606.c, ../t9/t9_cycles.c), in place of the
 * drum extras (drive, grit, crush), which the glue zeroes in its copy of the parameters before the voices read
 * them.
 *
 *   Drift (0..127): at each trig a new random offset, up to +-25 cents of pitch (added to the note) and about +-1 dB of
 *   level, as the parts of a real drum machine drift from hit to hit.
 *   Accent (0..127): accented hits (PUNCH) up to +6 dB louder than the machine's own accent, like turning up the
 *   909's TOTAL ACCENT; plain hits unchanged. Above 0.7 of full scale the gained block goes through a soft knee
 *   (y = K + o R / (o + R)), so a loud accent rounds off under full scale instead of clipping.
 *
 * Both at 0: offset 0 and gain 1, xrel_block does nothing, the machine is bit-identical to the one without them.
 * Integer only, no 64-bit maths, no EMAC (the glue of t9 runs in the OS's MACSR mode). Include after s32 / u32.
 */
#ifndef XREL_H
#define XREL_H

#define XREL_ONE    16384                                     /* gain 1, Q14 */
#define XREL_KNEE   45875                                     /* 0.7 of full scale, in x / 4 >> 13 (full scale 65536) */
#define XREL_ROOM   (65535 - XREL_KNEE)

struct xrel { s32 dn, g, g0; u32 rng; };                  /* note offset (semitones << 16), gain, last block's gain */

static inline void xrel_init(struct xrel *r, u32 seed)
{
	r->dn = 0;
	r->g = r->g0 = XREL_ONE;
	r->rng = seed;
}

/* a trig: drift, acc 0..127, accented = PUNCH on */
static __attribute__((unused)) void xrel_trig(struct xrel *r, s32 drift, s32 acc, s32 accented)
{
	s32 g = XREL_ONE;

	r->dn = 0;
	if (drift) {
		s32 a, b;
		r->rng = r->rng * 1664525u + 1013904223u;
		a = (s32)r->rng >> 16;                            /* -32768 .. 32767 */
		r->rng = r->rng * 1664525u + 1013904223u;
		b = (s32)r->rng >> 16;
		r->dn = (a * drift) >> 8;                         /* up to 16256 = 0.248 semitone */
		g += (b * drift) >> 11;                           /* up to +-2032 / 16384: -1.1 .. +1.0 dB */
	}
	if (acc && accented)
		g += (g * acc) / 127;                             /* up to x 2 */
	r->g = g;
}

/* the machine's block (32 x Q31), gain ramped from the last block's over this one (no step on a ringing tail) */
static __attribute__((unused)) void xrel_block(struct xrel *r, s32 *out)
{
	const s32 g1 = r->g, g0 = r->g0, st = (g1 - g0) / 32;
	int k;

	if (g1 == XREL_ONE && g0 == XREL_ONE)
		return;
	for (k = 0; k < 32; k++) {
		const s32 g = k == 31 ? g1 : g0 + st * (k + 1), x = out[k];
		s32 t = (x >> 16) * g + (s32)(((u32)(x & 0xffff) * (u32)g) >> 16);    /* x g / 4 */
		s32 a = t < 0 ? -t : t;
		if (a > XREL_KNEE << 13) {                    /* above 0.7: a soft knee up to full scale, no hard clip */
			const u32 o = (u32)(a >> 13) - XREL_KNEE;
			a = (s32)((XREL_KNEE + o * XREL_ROOM / (o + XREL_ROOM)) << 13);
			t = t < 0 ? -a : a;
		}
		out[k] = t << 2;
	}
	r->g0 = g1;
}

#endif
