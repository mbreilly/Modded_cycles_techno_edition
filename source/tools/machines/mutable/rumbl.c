/*
 * RUMBL: rumble kick, added machine of the Model:Cycles (OS 1.13). Written from scratch for Modded Cycles (MIT, see
 * README.md). The "rumble" of industrial techno on one track: a sine kick with a pitch drop (and an optional hold), fed into a
 * dark 4-line feedback delay network (a small reverb, Householder matrix, a low-pass in every loop), whose tail is
 * low-passed again and driven with the kick into a soft clipper.
 *
 * Knobs: PITCH and FINE tune (the trig note too: C4 at PITCH 64 = a G#1 kick, 52 Hz).
 *   DECAY   kick body t60, 60 ms .. 3 s
 *   COLOR   Tail: rumble t60, 0.15 .. 6 s
 *   SHAPE   Damp: rumble low-pass, 41 Hz .. 1.2 kHz (in the loops and after them)
 *   SWEEP   Drive: kick + rumble into the soft clipper, gain 0.5 .. 4
 *   CONTOUR Hold: the kick body stays at full level for 0 .. 500 ms (squared curve) before DECAY starts
 *           (31/10/2026, replaces Duck, notes/105)
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127):
 *   0 Sweep       pitch drop of the kick: 0 = 2.5 octaves (the standard drop), up to 5 octaves
 *   1 Sweep Time  speed of the pitch drop: 0 = tau 20 ms (the standard drop), up to ~135 ms (a long zap)
 *                 (31/10/2026, replaces Click, notes/105)
 *   2 Rumble Lvl  0 = standard (0.5), up to 1.5
 *   3 Tail Pitch  0 = long loops (31 .. 60 ms: low, rolling); up = loops down to a quarter: higher, metallic ring
 * VEL sets the note level through the OS, as on stock machines; DECAY / GATE / PUNCH are the machine's own (no OS
 * amplitude chain: the rumble outlives the kick).
 *
 * Memory: the delay lines live outside the payload, at RUMBL_RAM + track x 0x8000 (4 lines x 4,096 x int16 per
 * track, 192 KiB for 6 tracks), in the Model:Samples sample zone, unused by the Cycles OS
 * (notes/73, notes/76). They are cleared 4 KiB per block when the machine is first played on a track.
 */
#include "mi_common.h"

#define MARK        0x524d4231                       /* 'RMB1' */
#ifndef RUMBL_RAM
#define RUMBL_RAM   0x44080000
#endif
#ifdef MI_HOST
extern short mi_ram[];
#define RAM_OF(t)   (mi_ram + (t) * 16384)
#else
#define RAM_OF(t)   ((s16 *)(RUMBL_RAM + (t) * 0x8000))
#endif
#define LMASK       4095
#define QUIET       (1 << 15)                        /* block peak under -96 dB with the kick done: silent */
#define KICK0       (28 << 16)                       /* trig note - 28 semitones: C4 -> G#1 */
#define PDEC32      0x7bcdbcb8                       /* pitch envelope per block: tau 20 ms (Sweep Time 0) */
#define PI_4        1686629713                       /* pi / 4, Q31 */
#define RUM_SH      4                                /* rumble make-up gain (Q31 -> Q29 x 16: x 64 / 2, Q30 level) */
#define LIM_DOWN    0x7c000000                       /* loop limiter: x 0.97 per block while the lines are near full */

static const s16 LEN[4] = { 1499, 1877, 2333, 2861 };

struct track {
	s32 note, tune, kdec, tail, damp, drive, hold, sweep, stime, level, tpitch, trig;
	s32 live, clr;
	u32 ph;
	s32 gl;                                          /* loop limiter gain, Q31 */
	s32 env, penv, hcnt;                             /* kick and pitch envelopes (Q31), hold samples left */
	s32 ks, pdec;                                    /* Sweep Time of the cached pitch decay per block */
	u32 inc_prev;
	s32 lp[4], o1, o2, hpx, hpy;
	s32 w, sh;                                       /* write index, last half-rate loop sample */
	s32 kt, kp, kd;                                  /* tail, tail pitch and damp of the cached values below */
	s32 d[4], md[4], dc;                             /* loop lengths, m^L, damping (as long as kt, kp, kd hold) */
};

static struct track trk[6];

/* x^n, Q31, by squaring */
static s32 qpow(s32 x, s32 n)
{
	s32 r = FULL;
	while (n) {
		if (n & 1)
			r = qm(r, x);
		x = qm(x, x);
		n >>= 1;
	}
	return r;
}

/* t60 table index (Q8 of MI_T60) from a knob 0..32766 between table points lo and hi */
/* a loop write, Q30 -> int16, towards zero (16/11/2026): a floor (>> 15) let the loops hold themselves at -1 for ever
 * with Rumble Lvl and Tail Pitch up, a hum at -65 dB that also kept the voice from stopping */
static inline s16 st15(s32 x) { return (s16)((x < 0 ? x + 0x7fff : x) >> 15); }
static inline s32 t60_of(s32 k, s32 lo, s32 hi) { return (lo << 8) + ((k * (hi - lo)) >> 7); }

void rumbl_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];

	if (V32(MARK_OFF) != MARK) {                     /* first note on this machine: clear the lines */
		tr->clr = 8;
		tr->live = 0;
		tr->env = tr->penv = tr->hcnt = 0;
		tr->ks = -1;
		tr->gl = FULL;
		tr->kt = -1;
		tr->kd = -1;
		V32(MARK_OFF) = MARK;
	}
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = mi_tune(p);
	tr->kdec = mi_lut(MI_T60, t60_of(knob(clamp((s8)p[0x24], 0, 127) << 8), 38, 98));
	tr->tail = knob(P16(0x16));
	tr->damp = knob(P16(0x18));
	tr->drive = knob(P16(0x1a));
	tr->hold = knob(P16(0x1c));
	tr->sweep = knob(P16(0x30));
	tr->stime = knob(P16(0x32));
	tr->level = knob(P16(0x34));
	tr->tpitch = knob(P16(0x36));
	tr->trig = V32(0x38) != 0;
	if (tr->ks != tr->stime) {                       /* pitch envelope per block: tau 20 ms .. ~135 ms */
		tr->ks = tr->stime;
		tr->pdec = tr->stime ? qpow(mi_lut(MI_T60, t60_of(tr->stime, 51, 80)), 32) : PDEC32;
	}
}

void rumbl_render(s32 *out, char *v)
{
	s32 t = TRACK_OF(v);
	struct track *tr = &trk[t];
	s16 *ram = RAM_OF(t);
	s32 d[4], g[4], kb[32], rb[32], m, dc, dl, fc, gain, lvl, depth, peak = 0, inc_step, inc;
	u32 inc1;
	int n, k;

	if (tr->clr > 0) {                               /* 4 KiB per block */
		s32 *z = (s32 *)(ram + (8 - tr->clr) * 2048);
		for (n = 0; n < 1024; n++)
			z[n] = 0;
		tr->clr--;
		tr->w = 0;
		for (k = 0; k < 4; k++)
			tr->lp[k] = 0;
		tr->o1 = tr->o2 = tr->hpx = tr->hpy = tr->sh = 0;
	}
	if (tr->trig) {
		tr->env = FULL;
		tr->penv = FULL;
		tr->hcnt = (((tr->hold * tr->hold) >> 15) * 24000) >> 15;   /* 0 .. 500 ms, squared */
		tr->ph = 0;
		tr->live = 1;
	}
	if (!tr->live) {
		for (n = 0; n < 32; n++)
			out[n] = 0;
		return;
	}

	/* loops: lengths, feedback gains from the tail t60 (per sample m, per loop m^L); recomputed only when Tail or
	 * Tail Pitch move */
	if (tr->kt != tr->tail || tr->kp != tr->tpitch) {
		tr->kt = tr->tail;
		tr->kp = tr->tpitch;
		m = mi_lut(MI_T60, t60_of(tr->tail, 52, 108));
		for (k = 0; k < 4; k++) {
			tr->d[k] = (LEN[k] - qm(LEN[k] * 3 / 4, tr->tpitch << 16)) >> 1 | 1;   /* half rate, odd */
			tr->md[k] = qpow(m, tr->d[k] << 1);       /* m per 48 kHz sample, 2 of them per loop sample */
		}
	}
	for (k = 0; k < 4; k++) {
		d[k] = tr->d[k];
		g[k] = qm(tr->md[k], tr->gl);
	}
	/* damping low-pass: 1 - pole ~ 2 pi fc / fs, fc = MIDI 28 .. 87 */
	if (tr->kd != tr->damp) {
		tr->kd = tr->damp;
		fc = (s32)mi_inc((28 << 16) + qm(59 << 16, tr->damp << 16));
		tr->dc = qm(fc, PI_4) << 2;
	}
	dc = tr->dc;
	dl = dc >= 0x20000000 ? 0x40000000 : dc << 1;    /* in the loops: an octave higher (less loss per pass) */
	dl += qm(dl, FULL - dl);                         /* at half rate: 1 - (1 - dl)^2, the same pole per 48 kHz pair */
	gain = (1 << 26) + (tr->drive * 7 << 11);         /* drive 0.5 .. 4, Q27 */
	lvl = 0x20000000 + (tr->level << 15);            /* rumble level 0.5 .. 1.5, Q30 */
	depth = (30 << 16) + qm(30 << 16, tr->sweep << 16);

	/* pitch: the kick drops from depth semitones above, the increment ramps across the block */
	inc1 = mi_inc(tr->note + tr->tune - KICK0 + qm(depth, tr->penv));
	inc = (s32)(tr->trig ? inc1 : tr->inc_prev);
	inc_step = ((s32)inc1 - inc) >> 5;
	tr->inc_prev = inc1;

	/* kick: held at full level for hcnt samples, then decaying */
	{
		u32 ph = tr->ph;
		s32 env = tr->env, kd = tr->kdec, hc = tr->hcnt;
		if (env && hc > 0)
			for (n = 0; n < 32; n++) {
				inc += inc_step;
				ph += (u32)inc;
				kb[n] = qm(mi_sin(ph), env);
				if (hc > 0)
					hc--;
				else
					env = qm(env, kd);
			}
		else if (env)
			for (n = 0; n < 32; n++) {
				inc += inc_step;
				ph += (u32)inc;
				kb[n] = qm(mi_sin(ph), env);
				env = qm(env, kd);
			}
		else                                         /* the kick has died out: only its phase runs on */
			for (n = 0; n < 32; n++) {
				inc += inc_step;
				ph += (u32)inc;
				kb[n] = 0;
			}
		tr->ph = ph;
		tr->env = env;
		tr->hcnt = hc;
	}
	/* rumble: 4 loops, Householder matrix, a low-pass in each, then 2 more poles, DC blocker */
	if (!tr->clr) {
		s16 *l0 = ram, *l1 = ram + 4096, *l2 = ram + 8192, *l3 = ram + 12288;
		s32 w = tr->w, p0 = tr->lp[0], p1 = tr->lp[1], p2 = tr->lp[2], p3 = tr->lp[3];
		s32 o1 = tr->o1, o2 = tr->o2, hx = tr->hpx, hy = tr->hpy, sh = tr->sh, hs[16];
		u32 pk = 0;
		/* the loops run at half rate (24 kHz, 16 samples a block): the rumble is under 1.2 kHz; half the lengths
		 * (same times), the same m^L per pass, the in-loop low-pass twice as fast per sample */
		for (n = 0; n < 16; n++) {
			s32 r0 = l0[(w - d[0]) & LMASK] << 15, r1 = l1[(w - d[1]) & LMASK] << 15;
			s32 r2 = l2[(w - d[2]) & LMASK] << 15, r3 = l3[(w - d[3]) & LMASK] << 15;
			s32 s = (r0 >> 2) + (r1 >> 2) + (r2 >> 2) + (r3 >> 2), s2 = s << 1;
			s32 e = (kb[2 * n] >> 4) + (kb[2 * n + 1] >> 4);
			p0 += qm(qm(r0 - s2, g[0]) - p0, dl);
			p1 += qm(qm(r1 - s2, g[1]) - p1, dl);
			p2 += qm(qm(r2 - s2, g[2]) - p2, dl);
			p3 += qm(qm(r3 - s2, g[3]) - p3, dl);
			l0[w] = st15(sat(p0 + e, 0x3fff8000));
			l1[w] = st15(sat(p1 + e, 0x3fff8000));
			l2[w] = st15(sat(p2 + e, 0x3fff8000));
			l3[w] = st15(sat(p3 + e, 0x3fff8000));
			w = (w + 1) & LMASK;
			hs[n] = s;
		}
		tr->w = w;
		for (n = 0; n < 32; n++) {
			s32 s, y;
			if (n & 1)
				s = hs[n >> 1];
			else                                     /* back to 48 kHz: halfway between two loop samples */
				s = (sh >> 1) + (hs[n >> 1] >> 1);
			sh = hs[n >> 1];
			o1 += qm(s - o1, dc);                    /* dark again, 2 poles */
			o2 += qm(o1 - o2, dc);
			y = o2 - hx + qm(hy, 0x7f94c458);        /* DC blocker, ~25 Hz */
			hx = o2;
			hy = y;
			rb[n] = y;
		}
		/* loop limiter: lines near full (above a quarter of their range at the end of the block) -> a little less
		 * feedback next block, else back to the full t60, slowly; the lines never hard-clip in use */
		pk = mag(p0) | mag(p1) | mag(p2) | mag(p3);
		if (pk > (1u << 28))
			tr->gl = qm(tr->gl, LIM_DOWN);
		else
			tr->gl += (FULL - tr->gl) >> 6;
		tr->lp[0] = p0; tr->lp[1] = p1; tr->lp[2] = p2; tr->lp[3] = p3;
		tr->o1 = o1; tr->o2 = o2; tr->hpx = hx; tr->hpy = hy; tr->sh = sh;
	} else
		for (n = 0; n < 32; n++)
			rb[n] = 0;
	/* rumble (make-up gain, its own soft knee) + kick, / 2 x drive into the soft knee; Q29 */
	for (n = 0; n < 32; n++) {
		s32 r = mi_knee(sat(qm(rb[n], lvl), 5 << 22) << RUM_SH);
		s32 x = sat(qm(((kb[n] >> 2) + r) >> 1, gain), 3 << 24) << 4, y;
		y = mi_q31(mi_knee(x));
		out[n] = y;
		peak |= (s32)mag(y);
	}
	tr->penv = qm(tr->penv, tr->pdec);
	if (!tr->trig && (u32)peak < QUIET && tr->env < (1 << 20))
		tr->live = 0;
}
