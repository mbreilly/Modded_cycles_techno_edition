/*
 * ATMOS: dark pad voice, added machine of the Model:Cycles (OS 1.13). Written from scratch for Modded Cycles (MIT, see
 * the end of this comment) after m_reilly's five "IT Atmosphere" pads (30/10/2026, notes/99): a 4-note chord of detuned
 * saw pairs under a dark low-pass that drifts slowly at random, nothing above about 8 kHz, and its own diffuse tail.
 *
 * Knobs (PITCH, FINE and the trig note tune: PITCH 64 + C4 = C3, 130.8 Hz, the chord's root):
 *   COLOR   Color: cutoff of the low-pass (2-pole SVF, Q 1, then one pole 1.5 x higher at 0 .. 5.5 x at 127: 18 dB/oct
 *           when dark, opening to 12 dB/oct), 110 Hz .. 6.6 kHz, a quarter key tracking
 *   SHAPE   Chord: OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU (list MC_CHORD of ../chords/chords.h, shared with
 *           UBSAW since 19/11/2026, notes/123; names in list_names.c LN_AT)
 *   SWEEP   Drift: how far the cutoff (up to +-2 octaves) and the level (up to -4 dB) wander, slowly and at random
 *           (two random swings, about 10 .. 16 s each); 0 = still
 *   CONTOUR Space: the diffuse tail (a mono plate after J. Dattorro's figure, run at 24 kHz); 0 = dry, up: longer
 *           (t60 about 1 .. 12 s) and wetter (to 60 %)
 *   DECAY   release after the note end, 10 ms .. 30 s; 127 = holds forever
 *   GATE    on = drone: it starts and holds with no trig at all while the sequencer plays (STOP
 *           releases it with DECAY, PLAY starts it again); off = it plays the sequencer's notes. Muting the track
 *           (FUNC + track) ends the drone in 10 ms and the plate's tail rings out at its shortest (about 1 s), as a
 *           muted track's notes ring out; unmuted, it starts again. (notes/124: the OS's mute only holds back the
 *           sequencer's trigs, which the drone does not need: it went on sounding on a muted track.)
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127):
 *   0 Swell   attack: 0 = 20 ms .. 127 = 10 s (quadratic)
 *   1 Air     breathy noise under the same filter, 0 = none
 *   2 Wobble  slow pitch wobble (tape wow): 0 = none, up: faster (0.2 .. 4 Hz) and deeper (to +-30 cents)
 *   3 Width   detune of each saw pair: 0 = 6 cents .. 127 = 40 cents (the track is mono: width is beating)
 *
 * Signal: 8 polyBLEP saws (4 notes x 2, each drifting a little) + noise -> SVF low-pass + one pole (cutoff ramped per
 * sample) -> envelope x level drift -> plate (at half rate, averaged in, linear out) -> output gain and soft knee.
 *
 * Voice contract: update(pmod, v, p) then render(out, v), once per block of 32 frames
 * at 48 kHz; p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, +0x20 GATE, +0x22 FINE,
 * byte +0x24 DECAY, extras +0x30..0x36; pmod >> 16 = trig note; v+0x34 trig this block, v+0x38 note starts, v+0x3c
 * note end. Own envelope (the OS's amplitude chain is not used), out: 32 x int32 Q31, exact zeros while silent.
 *
 * Memory: the plate's lines live outside the payload, at ATMOS_RAM + track x 0x10000 (0x42900000 .. 0x42960000, in
 * the free part of the Model:Samples' sample area under the payload, after SMP's 64 KiB inode buffer at 0x42800000;
 * notes/74 §3, 99): twelve lines of int16, each in a power-of-two ring. When the machine is picked on a track (mark
 * 'ATM1' at v+0x2c missing) they are cleared, 2,048 words per block (8 blocks).
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
#include "../mutable/mi_common.h"
#include "atmos_tables.h"
#include "../chords/chords.h"

#ifndef ATMOS_RAM
#define ATMOS_RAM   0x42900000
#endif
#define TRACK_BYTES 0x10000
#define MARK        0x41544d31                       /* 'ATM1' */
#define RAM_WORDS   (TRACK_BYTES / 4)
#define CLEAR_STEP  2048

#ifdef MI_HOST
extern short atmos_host_ram[];
extern int atmos_host_play, atmos_host_mute;
#define RAM_OF(t)   (atmos_host_ram + (t) * (TRACK_BYTES / 2))
#define SEQ_PLAYS   (atmos_host_play == 1)
#define MUTED(t)    ((atmos_host_mute >> (t)) & 1)
#else
#define RAM_OF(t)   ((s16 *)(ATMOS_RAM + (t) * TRACK_BYTES))
/* the sequencer plays: 0x4005481a returns 0x40a78874 | 0x40a7883c, 0 stopped, 1 playing, 2 paused (notes/34) */
#define SEQ_PLAYS   ((*(volatile s32 *)0x40a78874 | *(volatile s32 *)0x40a7883c) == 1)
/* the track is muted (FUNC + track, CC 94): bit t of *(d + 20), d = *(app + 64) the project's MIDI settings, app =
 * *0x40fe4228 (what 0x400cf866 returns); 0x4001381c sets and clears it (notes/94, 124). No project yet: not muted */
static inline s32 track_muted(s32 t)
{
	const char *app = *(char *const volatile *)0x40fe4228, *d;

	if (!app)
		return 0;
	d = *(char *const volatile *)(app + 64);
	return d ? (s32)((*(const volatile u32 *)(d + 20) >> t) & 1) : 0;
}
#define MUTED(t)    track_muted(t)
#endif

#define IDLE_ENV    (1 << 16)                        /* envelope under -90 dB */
#define QUIET_PK    (1 << 18)                        /* tail under -72 dB (half scale) */
#define QUIET_N     600                              /* blocks of it before the voice stops */
#define G_SAW       0x0b851eb8                       /* 0.09 per saw */
#define G_AIR       0x26666666                       /* 0.30 x Air^2 */
#define SVF_Q       0x40000000                       /* 1 / Q = 1.0, / 2 (x 2 in the loop) */
#define F_MAX       0x6ccccccd                       /* 0.85: ~6.6 kHz, the SVF (1/Q 1, stable to 1) */
#define PF_PI4      0x6487ed51                       /* pi / 4, Q31 */
#define OUT_G       0x60000000                       /* output gain 0.75 */
#define N_CHORD     MC_NCHORD

/* SHAPE: the four notes of each chord, semitones over the root: the list shared with UBSAW (chords.h) */
#define AT_CHORD    MC_CHORD

/* The plate (after J. Dattorro, "Effect Design part 1", 1997: the figure only, lengths x 24000 / 29761), mono, at
 * 24 kHz: four input diffusers, then two cross-coupled tank halves (allpass, delay, damping, decay, allpass, delay).
 * Each line is a power-of-two ring in the track's RAM: offset, mask, length. */
enum { D1, D2, D3, D4, A1, A2, A3, A4, L1, L2, L3, L4, NL };
static const unsigned short L_OFF[NL] = { 0, 128, 256, 768, 1024, 2048, 4096, 5120, 9216, 13312, 17408, 21504 };
static const unsigned short L_MSK[NL] = { 127, 127, 511, 255, 1023, 2047, 1023, 4095, 4095, 4095, 4095, 4095 };
static const unsigned short L_LEN[NL] = { 115, 86, 306, 223, 542, 1451, 732, 2141, 3589, 2998, 3399, 2550 };
/* A1 L1 A2 L2: tank half A; A3 L3 A4 L4: half B. Taps of the left output of the figure (sign, line, samples ago) */
#define G_IN1       0x60000000                       /* 0.75 */
#define G_IN2       0x50000000                       /* 0.625 */
#define G_DD1       (-0x5999999a)                    /* -0.70 */
#define G_DD2       0x40000000                       /* 0.5 */

struct trk {
	s32 clr, live, held, start, gate, att, env, first, quiet, cut;
	s32 t_note, t_col, t_chord, t_drift, t_space, t_dec, x_swell, x_air, x_wob, x_width;
	s32 k_col, k_drift, k_space, k_width;            /* smoothed, Q15 << 8 */
	u32 ph[8], seed, wob, n;
	s32 last;                                        /* the sample held back for the polyBLEP */
	s32 pd[8];                                       /* pitch drift of each saw, semitones << 16 */
	s32 dw[2][3];                                    /* the two random walks: target, follower, smoothed */
	s32 dn[2];                                       /* blocks before each walk picks a new target */
	s32 flp, fbp, fq, f1, y1;                        /* SVF, its coefficient, the extra pole and its state */
	s32 lev;                                         /* level of the last block (envelope x drift), Q31 */
	s32 lpa, lpb, rb, wy;                            /* plate: damping of each half, B's output, last wet sample */
};

static struct trk trk[6];

static inline s32 knob7(s32 x) { return clamp(x, 0, 0x7f00) >> 8; }
static inline u32 rnd(struct trk *t) { return lcg(&t->seed); }

static void trk_reset(struct trk *tr, s32 idx)
{
	s32 *w = (s32 *)tr;
	unsigned k;

	for (k = 0; k < sizeof *tr / 4; k++)
		w[k] = 0;
	tr->first = 1;
	tr->seed = 0x9e3779b9u * (u32)(idx + 1);
}

void atmos_update(s32 pmod, char *v, const char *p)
{
	const s32 idx = TRACK_OF(v);
	struct trk *tr = &trk[idx];
	s32 d;

	if (V32(MARK_OFF) != MARK) {                     /* machine just picked on this track: clear everything */
		if (!(tr->live && tr->gate))                 /* (a drone the OS hands the voice at a trig goes on) */
			trk_reset(tr, idx);
		V32(MARK_OFF) = MARK;
	}
	if (V32(0x34))
		tr->held = 1;
	if (V32(0x38))
		tr->start = 1;
	if (V32(0x3c))
		tr->held = 0;
	/* GATE on: the drone starts by itself and never fades while the sequencer plays; GATE off, or the sequencer
	 * stopped: notes, released with DECAY. Track muted: no drone; one that sounds is cut (10 ms) */
	d = P16(0x20) != 0 && SEQ_PLAYS;
	if (d && MUTED(idx)) {
		if (tr->gate && tr->live) {
			tr->cut = 1;
			tr->held = tr->att = 0;
		}
		d = 0;
	}
	if (d && !(tr->live && tr->gate) && !tr->start)
		tr->start = 1;
	tr->gate = d;
	if (!V32(0x34))
		tr->t_note = clamp(pmod, 0, 127 << 16) + mi_tune(p) - (12 << 16);
	tr->t_col = knob(P16(0x16));
	d = P16(0x18) >> 8;                              /* SHAPE: stepped 0 .. 11 */
	tr->t_chord = clamp(d, 0, N_CHORD - 1);
	tr->t_drift = knob(P16(0x1a));
	tr->t_space = knob(P16(0x1c));
	d = (s8)p[0x24];
	tr->t_dec = clamp(d, 0, 127);
	tr->x_swell = knob7(P16(0x30));
	tr->x_air = knob(P16(0x32));
	tr->x_wob = knob(P16(0x34));
	tr->x_width = knob(P16(0x36));
}

/* one saw pair added into buf[1..32] (buf[0] = the previous block's last sample), gain G_SAW */
static void __attribute__((noinline)) pair_add(s32 *buf, u32 *pu, const u32 *inc, s32 sh)
{
	u32 u0 = pu[0], u1 = pu[1], i0 = inc[0], i1 = inc[1], r0, r1;
	int n;

	r0 = 0x7fffffffu / ((i0 >> sh) ? (i0 >> sh) : 1);
	r1 = 0x7fffffffu / ((i1 >> sh) ? (i1 >> sh) : 1);
	for (n = 1; n <= 32; n++) {
		s32 acc;
		u0 += i0;
		u1 += i1;
		acc = buf[n] + qm((s32)(u0 ^ 0x80000000u), G_SAW) + qm((s32)(u1 ^ 0x80000000u), G_SAW);
		if (u0 < i0) {                               /* wrapped: polyBLEP on this sample and the previous one */
			s32 x = (s32)(((u0 >> sh) * r0) >> 16), y = 32768 - x;
			if (y > 32767)
				y = 32767;
			acc += qm((y * y) << 1, G_SAW);
			buf[n - 1] -= qm((x * x) << 1, G_SAW);
		}
		if (u1 < i1) {
			s32 x = (s32)(((u1 >> sh) * r1) >> 16), y = 32768 - x;
			if (y > 32767)
				y = 32767;
			acc += qm((y * y) << 1, G_SAW);
			buf[n - 1] -= qm((x * x) << 1, G_SAW);
		}
		buf[n] = acc;
	}
	pu[0] = u0;
	pu[1] = u1;
}

/* a slow random swing, +-1 (Q31) at most: every 5 .. 8 s a new target on the other side of the centre, 0.4 .. 1.0
 * away from it, followed through two one-pole stages of ~0.7 s each, so a whole swing takes about 10 .. 16 s */
static s32 walk(struct trk *tr, s32 k)
{
	s32 *w = tr->dw[k];
	if (--tr->dn[k] <= 0) {
		const s32 m = 0x33333333 + (s32)((rnd(tr) >> 17) * 0x4ccc);    /* 0.4 .. 1.0 */
		w[0] = w[0] > 0 ? -m : m;
		tr->dn[k] = 7500 + (s32)((rnd(tr) >> 16) * 4500u >> 16);
	}
	w[1] += (w[0] >> 10) - (w[1] >> 10);
	w[2] += (w[1] >> 10) - (w[2] >> 10);
	return w[2];
}

/* to int16, towards zero (a floor would leave the plate's loop humming at -1 forever) */
static inline s16 st16(s32 x) { x = (x < 0 ? x + 0xffff : x) >> 16; return (s16)(x > 32767 ? 32767 : (x < -32768 ? -32768 : x)); }

/* Schroeder allpass on line l at time n: v = x - g d, y = d + g v */
static inline s32 ap(s16 *r, s32 l, u32 n, s32 g, s32 x)
{
	s16 *b = r + L_OFF[l];
	const s32 m = L_MSK[l], d = (s32)b[(n - L_LEN[l]) & m] << 16, w = x - qm(g, d);
	b[n & m] = st16(w);
	return d + qm(g, w);
}

/* delay line l: write x, return the sample of L_LEN ago */
static inline s32 dl(s16 *r, s32 l, u32 n, s32 x)
{
	s16 *b = r + L_OFF[l];
	const s32 m = L_MSK[l], d = (s32)b[(n - L_LEN[l]) & m] << 16;
	b[n & m] = st16(x);
	return d;
}

/* a tap of line l, k samples after the last write, as stored (int16): seven of them are summed before scaling */
static inline s32 tap(const s16 *r, s32 l, u32 n, s32 k)
{
	return r[L_OFF[l] + ((n - 1 - k) & L_MSK[l])];
}

/* the plate over 16 samples at 24 kHz, in place; decay, damping, Q31 */
static void __attribute__((noinline)) plate(struct trk *tr, s16 *r, s32 *x, s32 dec, s32 dmp)
{
	s32 lpa = tr->lpa, lpb = tr->lpb, rb = tr->rb, j;
	u32 n = tr->n;

	for (j = 0; j < 16; j++, n++) {
		s32 s = x[j], a, b, y;
		s = ap(r, D1, n, G_IN1, s);
		s = ap(r, D2, n, G_IN1, s);
		s = ap(r, D3, n, G_IN2, s);
		s = ap(r, D4, n, G_IN2, s);
		/* half A, fed by B's end */
		a = ap(r, A1, n, G_DD1, s + qm(rb, dec));
		a = dl(r, L1, n, a);
		lpa += qm(a - lpa, dmp);
		a = ap(r, A2, n, G_DD2, qm(lpa, dec));
		a = dl(r, L2, n, a);
		/* half B, fed by A's end */
		b = ap(r, A3, n, G_DD1, s + qm(a, dec));
		b = dl(r, L3, n, b);
		lpb += qm(b - lpb, dmp);
		b = ap(r, A4, n, G_DD2, qm(lpb, dec));
		rb = dl(r, L4, n, b);
		/* left output of the figure (n + 1: the samples just written count) */
		y = tap(r, L3, n + 1, 214) + tap(r, L3, n + 1, 2397) - tap(r, A4, n + 1, 1542) + tap(r, L4, n + 1, 1609)
		    - tap(r, L1, n + 1, 1604) - tap(r, A2, n + 1, 151) - tap(r, L2, n + 1, 859);
		x[j] = clamp(y, -16383, 16383) << 16;        /* x 4 x 0.25 (the input came in / 4), at most half scale (the sum of
		                                               * seven taps used to wrap past 32 bits: loud clicks at high Space) */
	}
	tr->lpa = lpa;
	tr->lpb = lpb;
	tr->rb = rb;
	tr->n = n;
}

#define SMOOTH(x, tg) (x) = sm ? (tg) << 8 : (x) + ((((tg) << 8) - (x)) >> 3)

void atmos_render(s32 *out, char *v)
{
	const s32 idx = TRACK_OF(v);
	struct trk *tr = &trk[idx];
	s16 *ram = RAM_OF(idx);
	s32 buf[33], n, k, e0, e1, sm, pk = 0, c, fq, f1, l0, l1, dl_, spc;

	if (tr->clr < RAM_WORDS) {                       /* clearing the lines after the machine was picked */
		s32 *z = (s32 *)ram + tr->clr;
		const s32 cn = RAM_WORDS - tr->clr < CLEAR_STEP ? RAM_WORDS - tr->clr : CLEAR_STEP;
		for (n = 0; n < cn; n += 8, z += 8) {
			z[0] = 0; z[1] = 0; z[2] = 0; z[3] = 0; z[4] = 0; z[5] = 0; z[6] = 0; z[7] = 0;
		}
		tr->clr += cn;
		goto silent;
	}
	if (tr->start) {
		tr->start = 0;
		if (!tr->live) {
			tr->quiet = 0;
			for (k = 0; k < 8; k++)                  /* random phases: every note starts differently */
				tr->ph[k] = rnd(tr);
		}
		tr->live = 1;
		tr->att = 1;
		tr->cut = 0;
	}
	if (!tr->live)
		goto silent;

	/* --- envelope (block rate, ramped per sample): Swell 20 ms .. 10 s, release DECAY */
	e0 = tr->env;
	if (tr->att) {
		const s32 st = FULL / (30 + ((tr->x_swell * tr->x_swell * 15000) >> 14));
		if (e0 >= FULL - st) {
			e1 = FULL;
			tr->att = 0;
		} else
			e1 = e0 + st;
	} else if (tr->cut)
		e1 = qm(e0, AT_REL[0]);
	else if (tr->held || tr->gate)
		e1 = e0;
	else
		e1 = qm(e0, AT_REL[tr->t_dec]);
	tr->env = e1;

	/* --- knobs: one-pole per block, tau 8 blocks */
	sm = tr->first;
	tr->first = 0;
	SMOOTH(tr->k_col, tr->t_col);
	SMOOTH(tr->k_drift, tr->t_drift);
	SMOOTH(tr->k_space, tr->t_space);
	SMOOTH(tr->k_width, tr->x_width);

	/* --- pitches: chord, pair detune (Width), slow drift of each saw, Wobble */
	{
		const s8 *ch = AT_CHORD[tr->t_chord];
		const s32 w = 1966 + (((tr->k_width >> 8) * 11141) >> 15);          /* half the pair's spread, 3 .. 20 cents */
		s32 wb = 0, base = tr->t_note;
		u32 inc[8];
		if (tr->x_wob) {
			const s32 x = tr->x_wob;
			tr->wob += 572662u + (u32)((x * x) >> 15) * 334u;    /* 0.2 .. 4 Hz per block of 1/1500 s */
			wb = qm(mi_sin(tr->wob), (x * 19660) >> 15);          /* to +-0.3 semitone */
		}
		for (k = 0; k < 8; k++) {
			s32 pd = tr->pd[k];
			pd += (((s32)rnd(tr) >> 15) - pd) >> 8;
			tr->pd[k] = pd;
			inc[k] = mi_inc(base + (ch[k >> 1] << 16) + ((k & 1) ? w : -w) + pd + wb);
		}
		buf[0] = tr->last;
		for (n = 1; n <= 32; n++)
			buf[n] = 0;
		for (k = 0; k < 8; k += 2) {
			s32 sh = 0;                              /* polyBLEP reciprocals: inc >> sh under 2^15 */
			while ((inc[k] >> sh) >= 32768)
				sh++;
			pair_add(buf, &tr->ph[k], &inc[k], sh);
		}
		tr->last = buf[32];
	}

	/* --- Air, then the low-pass: Color, a quarter key tracking around C3, Drift +-2 octaves */
	if (tr->x_air) {
		const s32 g = qm((tr->x_air * tr->x_air) << 1, G_AIR);
		for (n = 0; n < 32; n++)
			buf[n] += qm((s32)rnd(tr), g);
	}
	{
		const s32 dr = walk(tr, 0), dv = walk(tr, 1), am = tr->k_drift >> 8;
		const s32 a2 = (am * am) << 1;                                      /* Drift^2, Q31 */
		c = (45 << 16) + (tr->k_col >> 8) * 144 + ((tr->t_note - (48 << 16)) >> 2) + qm(qm(dr, a2), 24 << 16);
		fq = qm((s32)mi_inc(c), PF_PI4);
		fq = fq > (F_MAX >> 2) ? F_MAX : fq << 2;
		f1 = qm(fq, 0x0c000000 + ((tr->k_col >> 8) << 14));                 /* the extra pole: 1.5 x higher (Color 0) */
		f1 = f1 > (0x6b851eb8 >> 4) ? 0x6b851eb8 : f1 << 4;                  /* .. 5.5 x (127), Q27; 0.84 at most */
		/* level: envelope x (1 - up to 0.37 x Drift (1 + walk) / 2) */
		l1 = qm(e1, FULL - qm(qm(am << 16, 0x2f5c28f6), (FULL >> 1) + (dv >> 1)));
	}
	if (sm)
		tr->fq = fq;
	l0 = tr->lev;
	tr->lev = l1;
	{
		s32 fl = tr->flp, fb = tr->fbp, y1 = tr->y1, f = tr->fq, df = (fq - f) >> 5, l = l0, dl0 = (l1 - l0) >> 5;
		for (n = 0; n < 32; n++, f += df, l += dl0) {
			s32 hp = (buf[n] >> 1) - fl - (qm(fb, SVF_Q) << 1);
			fb += qm(hp, f);
			fl += qm(fb, f);
			y1 += qm(fl - y1, f1);
			buf[n] = qm(y1, l);                      /* half scale */
		}
		tr->flp = fl;
		tr->fbp = fb;
		tr->y1 = y1;
		tr->fq = fq;
	}

	/* --- Space: the plate at 24 kHz, wet up to 60 %, t60 about 1 .. 12 s */
	spc = tr->k_space >> 8;
	if (spc) {
		s32 h[16], wy = tr->wy;
		const s32 dec = tr->cut ? 0x3d70a3d7                               /* muted drone: the shortest tail */
		                        : 0x3d70a3d7 + qm(spc << 16, 0x3ae147ae);    /* 0.48 .. 0.94 */
		const s32 mix = qm(spc << 16, 0x4ccccccd);                           /* 0 .. 0.6 */
		for (n = 0; n < 16; n++)
			h[n] = (buf[2 * n] >> 3) + (buf[2 * n + 1] >> 3);   /* / 4: headroom in the tank (its sums are not saturated) */
		plate(tr, ram, h, dec, 0x46666666);                                  /* damping: one pole, 0.55 */
		for (n = 0; n < 16; n++) {
			const s32 y = h[n];
			buf[2 * n] += qm(((wy >> 1) + (y >> 1)) - buf[2 * n], mix);
			buf[2 * n + 1] += qm(y - buf[2 * n + 1], mix);
			wy = y;
		}
		tr->wy = wy;
	}

	/* --- output: gain into Q29, soft knee */
	for (n = 0; n < 32; n++) {
		const s32 y = qm(buf[n], OUT_G), a = y < 0 ? -y : y;           /* half scale Q31 x 0.75 = 1.5 x in Q29 */
		if (a > pk)
			pk = a;
		out[n] = mi_q31(mi_knee(y));
	}
	dl_ = 0;
	if (!tr->held && !tr->gate && !tr->att && tr->env < IDLE_ENV && (tr->t_dec != 127 || tr->cut)) {
		if (!spc)
			dl_ = 1;
		else if (pk < QUIET_PK) {
			if (++tr->quiet >= QUIET_N)
				dl_ = 1;
		} else
			tr->quiet = 0;
		if (dl_) {                                   /* released and under -72 dB: stop until the next note */
			tr->live = 0;
			tr->env = tr->lev = 0;
		}
	}
	return;
silent:
	for (n = 0; n < 32; n++)
		out[n] = 0;
}
