/*
 * The played part [lo, hi) and the loop [lp, hi) of a SAMPLER note from its knobs (0..127 each), shared by the voice
 * (smp.c, at each block since 17/11/2026, notes/115) and the sample screen (smp_view.c) so they always agree.
 *   start  COLOR, Start, 8.8 (0 .. 0x7fff): lo = n x start / 32768, so n x knob / 128 for a whole knob value; the low
 *          byte is the fine part that FUNC + COLOR sets (19/11/2026, notes/122)
 *   endk   SHAPE, 8.8 as Start: End (hi = n x (endk + 256) / 32768), or in SLIDE the loop Length (whole steps only),
 *          n x (k + 1)^2 / 16384, k = endk >> 8 (fine at the bottom for short loops); the window keeps its length and
 *          slides with Start, stopping at the end
 *   lpk    extra Loop Start: lp = lo + (hi - lo) x lpk / 128
 *   mode   SLIDE (4) and SLIDE REV (5, 23/11/2026, notes/127) share the sliding window; SLIDE REV loops backwards
 *          in [lo, smp_rev_top(lo, hi, lp)), the loop mirrored so that Loop Start cuts the same share off each pass
 * At least 2 samples are played.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors (see smp.c).
 */
#ifndef SMP_REGION_H
#define SMP_REGION_H

#define SMP_SLIDE 4                                  /* Mode: FWD 0, REV 1, LOOP 2, PING 3, SLIDE 4, SLIDE REV 5 */
#define SMP_SLIDE_REV 5
#define SMP_MODES 6

/* n x v / 32768 for v in 0 .. 0x7fff + 256 (8.8), with no 64 bits: exactly n x (v >> 8) / 128 when v is whole */
static inline s32 smp_frac(s32 n, s32 v)
{
	return (s32)((((u32)n >> 8) * (u32)v + ((((u32)n & 255) * (u32)v) >> 8)) >> 7);
}

static inline void smp_region(s32 n, s32 start, s32 endk, s32 lpk, s32 mode, s32 *plo, s32 *phi, s32 *plp)
{
	s32 lo = smp_frac(n, start), hi, lp;
	if (mode >= SMP_SLIDE) {
		u32 k = (u32)((endk >> 8) + 1) * (u32)((endk >> 8) + 1);  /* 1 .. 16384 */
		s32 len = (s32)(((u32)n >> 14) * k + ((((u32)n & 0x3fff) * k) >> 14));   /* n x k / 16384, no 64 bits */
		if (len < 2)
			len = 2;
		if (len > n)
			len = n;
		if (lo > n - len)
			lo = n - len;
		hi = lo + len;
	} else {
		hi = smp_frac(n, endk + 256);
		if (hi > n)
			hi = n;
		if (hi < lo + 2)
			hi = lo + 2 > n ? n : lo + 2;
	}
	lp = lo + (s32)(((u32)(hi - lo) * (u32)lpk) >> 7);
	if (lp > hi - 2)
		lp = hi - 2 < lo ? lo : hi - 2;
	*plo = lo;
	*phi = hi;
	*plp = lp;
}

/* SLIDE REV: the top of the backward loop, the mirror of Loop Start in the window (at least 2 samples above lo) */
static inline s32 smp_rev_top(s32 lo, s32 hi, s32 lp)
{
	return hi - (lp - lo);
}

#endif
