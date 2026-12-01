/*
 * XMOD: two-oscillator cross-modulation, added machine of the Model:Cycles (OS 1.13). Written from scratch for
 * Modded Cycles (MIT, see README.md) after the algorithms of Mutable Instruments Warps (Emilie Gillet, MIT): a carrier
 * at the note and a modulator at a musical ratio, combined by one of six algorithms that the CONTOUR knob morphs
 * through: crossfade, fold, diode ring, ring (multiply), XOR, comparator. Harsh, metallic: stabs, sirens, clangs.
 *
 * Knobs: PITCH and FINE tune, like the stock machines (C4 at PITCH 64 = the carrier).
 *   COLOR   Timbre: the amount of the algorithm (crossfade position, fold gain, ring drive, XOR bit depth, ...)
 *   SHAPE   Mod Ratio, stepped: 1/4, 1/2, 1, 3/2, 2, 5/2, 3, 4, 5, 6, 7 (x the carrier)
 *   SWEEP   Mod Wave: sine -> triangle -> saw -> square (continuous)
 *   CONTOUR Algorithm: crossfade -> fold -> diode ring -> ring -> XOR -> comparator (continuous morph)
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127):
 *   0 Car Wave  carrier wave: 0 = sine -> triangle -> saw -> square
 *   1 Mod Env   0 = static timbre; up = timbre jumps up by this much at each trig and decays (a quarter of DECAY)
 *   2 Detune    0 = exact ratio; up = modulator 0 .. +1 semitone sharp: beating, inharmonic
 *   3 Crush     0 = off; up = sample-and-hold (1 .. 32 samples) and fewer bits (16 .. 4)
 * The waves are not band-limited (the algorithms fold and multiply them anyway): high notes alias, as hardware does.
 */
#include "mi_common.h"

#define MARK        0x584d4431                       /* 'XMD1' */
#define DC_K        2811175                          /* 2 pi 10 Hz / fs, Q31 */
#define OUT_G       0x20000000                       /* 0.5 / 2, Q31 (applied with << 1) */

static const s32 RATIO[11] = { -(24 << 16), -(12 << 16), 0, 460045, 12 << 16, 1039601, 1246465, 24 << 16, 1826039,
			       2032897, 2207794 };   /* semitones << 16 of 1/4 1/2 1 3/2 2 5/2 3 4 5 6 7 */

struct track {
	s32 note, tune, timbre, ratio, mwave, algo, cwave, menv, det, crush, trig, edec;
	s32 idle;
	u32 pa, pb;
	s32 env, held, hcount, dcx;
};

static struct track trk[6];

/* one of four waves of a phase, Q31: 0 sine, 1 triangle, 2 saw, 3 square */
static inline s32 wave1(u32 ph, s32 w)
{
	s32 t;
	switch (w) {
	case 0:
		return mi_sin(ph);
	case 1:
		t = (s32)(mag((s32)(ph - 0x40000000u)) >> 1) - 0x20000000;   /* sine-aligned triangle */
		return t >= 0x20000000 ? -FULL : (t <= -0x20000000 ? FULL : -(t << 2));
	case 2:
		return (s32)(ph ^ 0x80000000u);
	default:
		return ph < 0x80000000u ? FULL : -FULL;
	}
}

/* morph 0..32766 across the four waves */
static inline s32 wave(u32 ph, s32 m)
{
	s32 p = m * 3, i = p >> 15, f = (p & 32767) << 16, a = wave1(ph, i);
	if (!f)
		return a;
	return a + (qm((wave1(ph, i + 1) >> 1) - (a >> 1), f) << 1);
}

/* algorithm j of a and b with timbre t (Q31 0..1); result Q29 (|y| <= 1.5) */
static inline __attribute__((always_inline)) s32 algo(s32 j, s32 a, s32 b, s32 t)
{
	s32 u, w, d;
	switch (j) {
	case 0:                                          /* crossfade */
		return (a >> 2) + (qm((b >> 1) - (a >> 1), t) >> 1);
	case 1: {                                        /* fold: (a + b) / 2 x (1 .. 8), folded back into +-1 */
		s32 g = (1 << 27) + qm(7 << 27, t);
		u32 ph = ((u32)qm((a >> 1) + (b >> 1), g) << 3) + 0x40000000u;
		s32 f = (s32)(0x40000000 - mag((s32)(ph - 0x80000000u)));
		return f >> 1;                               /* Q30 -> Q29 */
	}
	case 2:                                          /* diode ring: |u| u - |w| w, u, w = (a +- b) / 2, x 2 .. 8 */
		u = (a >> 1) + (b >> 1);
		w = (a >> 1) - (b >> 1);
		d = (qm((s32)mag(u), u) >> 1) - (qm((s32)mag(w), w) >> 1);
		return sat(qm(d, (2 << 27) + qm(6 << 27, t)), 3 << 26) << 2;
	case 3:                                          /* ring: a x b, x 1 .. 4 */
		return sat(qm(qm(a, b), (1 << 27) + qm(3 << 27, t)), 3 << 26) << 2;
	case 4: {                                        /* XOR of the two, 16 .. 4 bits */
		s32 sh = 16 + ((t >> 16) * 12 >> 15);
		return (((a ^ b) >> sh) << sh) >> 2;
	}
	default:                                         /* comparator: the larger one -> a square of their order */
		d = a > b ? a : b;
		u = a > b ? 0x5999999a : -0x5999999a;    /* 0.7 */
		return (d >> 2) + (qm((u >> 1) - (d >> 1), t) >> 1);
	}
}

/* one wave kind over the block (phases from ph + inc), into b[] */
static void fill1(s32 *b, u32 ph, u32 inc, s32 w)
{
	int n;
	switch (w) {
	case 0:
		for (n = 0; n < 32; n++)
			b[n] = mi_sin(ph += inc);
		break;
	case 1:
		for (n = 0; n < 32; n++)
			b[n] = wave1(ph += inc, 1);
		break;
	case 2:
		for (n = 0; n < 32; n++)
			b[n] = (s32)((ph += inc) ^ 0x80000000u);
		break;
	default:
		for (n = 0; n < 32; n++)
			b[n] = (ph += inc) < 0x80000000u ? FULL : -FULL;
		break;
	}
}

/* wave(ph, m) over the block, as wave() sample by sample; returns the last phase */
static u32 fillw(s32 *b, u32 ph, u32 inc, s32 m)
{
	s32 p = m * 3, i = p >> 15, f = (p & 32767) << 16, c[32];
	int n;

	fill1(b, ph, inc, i);
	if (f) {
		fill1(c, ph, inc, i + 1);
		for (n = 0; n < 32; n++)
			b[n] += qm((c[n] >> 1) - (b[n] >> 1), f) << 1;
	}
	return ph + (inc << 5);
}

/* algo(j, a, b, t) over the block, the switch out of the loop */
static void filla(s32 *y, const s32 *a, const s32 *b, s32 j, s32 t)
{
	int n;
	switch (j) {
	case 0:
		for (n = 0; n < 32; n++)
			y[n] = algo(0, a[n], b[n], t);
		break;
	case 1:
		for (n = 0; n < 32; n++)
			y[n] = algo(1, a[n], b[n], t);
		break;
	case 2:
		for (n = 0; n < 32; n++)
			y[n] = algo(2, a[n], b[n], t);
		break;
	case 3:
		for (n = 0; n < 32; n++)
			y[n] = algo(3, a[n], b[n], t);
		break;
	case 4:
		for (n = 0; n < 32; n++)
			y[n] = algo(4, a[n], b[n], t);
		break;
	default:
		for (n = 0; n < 32; n++)
			y[n] = algo(5, a[n], b[n], t);
		break;
	}
}

void xmod_update(s32 pmod, char *v, const char *p)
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
	tr->timbre = knob(P16(0x16));
	tr->ratio = clamp((knob(P16(0x18)) * 11) >> 15, 0, 10);
	tr->mwave = knob(P16(0x1a));
	tr->algo = knob(P16(0x1c));
	tr->cwave = knob(P16(0x30));
	tr->menv = knob(P16(0x32));
	tr->det = knob(P16(0x34));
	tr->crush = knob(P16(0x36));
	/* mod envelope: t60 a quarter of DECAY's range, 15 ms .. 1.5 s (MI_T60 points 15 .. 89) */
	dec = knob(clamp((s8)p[0x24], 0, 127) << 8);
	tr->edec = mi_lut(MI_T60, (15 << 8) + ((dec * 74) >> 7));
	tr->trig = V32(0x38) != 0;
}

void xmod_render(s32 *out, char *v)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 pitch, t, j, f, e, hold_n = 0, sh = 0;
	u32 ia, ib;
	int n;

	if (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < (1 << 14) && mag(V32(0x234)) < (1 << 14)) {
		for (n = 0; n < 32; n++)
			out[n] = 0;
		tr->idle = 1;
		return;
	}
	if (tr->trig) {
		tr->pa = tr->pb = 0;
		tr->env = FULL;
		tr->hcount = 0;
		tr->idle = 0;
	}
	pitch = tr->note + tr->tune;
	ia = mi_inc(pitch);
	ib = mi_inc(pitch + RATIO[tr->ratio] + tr->det * 2);
	t = clamp((tr->timbre << 15) + qm(tr->menv << 15, tr->env), 0, 0x3fffffff) << 1;
	j = (tr->algo * 5) >> 15;
	f = ((tr->algo * 5) & 32767) << 16;
	if (tr->crush) {
		hold_n = 1 + ((tr->crush * 31) >> 15);
		sh = 15 + ((tr->crush * 12) >> 15);
	}
	{
		/* as passes over the block (the oscillators, the algorithm, then the rest): the same arithmetic */
		s32 a[32], b[32], c[32], dcx = tr->dcx, held = tr->held, hc = tr->hcount;
		tr->pa = fillw(a, tr->pa, ia, tr->cwave);
		tr->pb = fillw(b, tr->pb, ib, tr->mwave);
		filla(out, a, b, j, t);
		if (f) {
			filla(c, a, b, j + 1, t);
			for (n = 0; n < 32; n++)
				out[n] += qm(c[n] - out[n], f);
		}
		for (n = 0; n < 32; n++) {
			s32 y = out[n] - dcx;                    /* DC blocker, ~10 Hz */
			dcx += qm(y, DC_K);
			y = mi_q31(mi_knee(qm(y, OUT_G) << 1));
			if (hold_n) {                            /* crush: hold, then drop bits */
				if (hc-- <= 0) {
					held = (y >> sh) << sh;
					hc = hold_n - 1;
				}
				y = held;
			}
			out[n] = tr->trig ? (y >> 5) * n : y;    /* fade-in of a new note (anti-click) */
		}
		tr->dcx = dcx; tr->held = held; tr->hcount = hc;
	}
	e = tr->edec;                                    /* per block: x edec^32 */
	for (n = 0; n < 5; n++)
		e = qm(e, e);
	tr->env = qm(tr->env, e);

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
