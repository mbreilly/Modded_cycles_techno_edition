/*
 * METAL2: modal metal resonator, added machine of the Model:Cycles (OS 1.13). Written from scratch for Modded Cycles
 * (MIT, see README.md) after the ideas of the modal resonators of Mutable Instruments Rings and Plaits (Emilie
 * Gillet, MIT): a mallet / noise exciter into a bank of 8 damped sine resonators whose frequency ratios morph across
 * six materials, with the excitation position, brightness and damping of Rings. Struck pipes, sheet metal, plates,
 * bells, bars; scraped with the Scrape extra.
 *
 * Knobs: PITCH and FINE tune (C4 at PITCH 64 = the first mode; the bell's hum is an octave below).
 *   DECAY   Damping: t60 of the lowest mode, 50 ms .. 10 s (upper modes die sooner, see Hi Damp)
 *   COLOR   Structure: the material, morphing string -> pipe (odd) -> sheet -> plate -> bell -> bar
 *   SHAPE   Brightness: exciter low-pass 520 Hz .. 13 kHz and the level of the upper modes
 *   SWEEP   Position: where the metal is struck, 2 % (edge: every mode) .. 50 % (middle: odd modes only)
 *   CONTOUR Exciter: 0 = a hard mallet (a click) .. a soft 40 ms noise burst at 127
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127):
 *   0 Dent      0 = true ratios; up = every mode detuned by its own fixed amount, up to +-1 semitone: broken metal
 *   1 Scrape    0 = off; up = noise keeps exciting the modes while the note is held (bowed / scraped metal)
 *   2 Hi Damp   0 = upper modes die a little sooner (about x 0.9 per mode); up = much sooner (x 0.5 per mode)
 *   3 Drive     0 = clean (soft knee only); up = gain up to x 8 into the soft clipper
 * VEL sets the note level through the OS; DECAY is the machine's own (no OS amplitude chain: metal rings on).
 *
 * Resonators: "magic circle" oscillators (c += e s; s -= e c, e = 2 sin(pi f / fs): exact frequency, stable below
 * fs / 2), damped every 4 samples, states bounded; modes above 0.4 fs are skipped.
 */
#include "mi_common.h"

#define MARK        0x4d544c32                       /* 'MTL2' */
#define NM          8                                /* modes sounded (of the 10 in MI_MODES) */
#define NT          10
#define QUIET       (1 << 15)
#define SLIM        0x3fffffff
#define PI_4        1686629713                       /* pi / 4, Q31 */
#define INC_MAX     0x66666666u                      /* 0.4 fs */
#define STRIKE      (6 << 23)                        /* mallet impulse, 0.75 in Q27 */

struct track {
	s32 note, tune, decay, struc, bright, pos, exc, dent, scrape, hdamp, drive, trig, held;
	s32 live;
	u32 seed;
	s32 benv, lp;
	s32 c[NM], s[NM];
	s32 key[7];                                      /* the inputs of the mode table below (none yet: key[0] = 0x80000000) */
	s32 e[NM], amp[NM], r4[NM];                      /* mode table: frequencies, levels, damping per 4 samples */
};

static struct track trk[6];

void metal2_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];

	if (V32(MARK_OFF) != MARK) {
		int k;
		tr->live = 0;
		tr->held = 0;
		tr->benv = 0;
		for (k = 0; k < NM; k++)
			tr->c[k] = tr->s[k] = 0;
		tr->key[0] = (s32)0x80000000;              /* no table yet */
		V32(MARK_OFF) = MARK;
	}
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = mi_tune(p);
	tr->decay = knob(clamp((s8)p[0x24], 0, 127) << 8);
	tr->struc = knob(P16(0x16));
	tr->bright = knob(P16(0x18));
	tr->pos = knob(P16(0x1a));
	tr->exc = knob(P16(0x1c));
	tr->dent = knob(P16(0x30));
	tr->scrape = knob(P16(0x32));
	tr->hdamp = knob(P16(0x34));
	tr->drive = knob(P16(0x36));
	tr->trig = V32(0x38) != 0;
	if (tr->trig)
		tr->held = 1;
	if (V32(0x3c))
		tr->held = 0;
}

void metal2_render(s32 *out, char *v)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 buf[32], ex[32], bdec, lpc, sc, gain, peak = 0;
	const s32 *e, *amp, *r4;
	s32 pitch, excite = 0, burst;
	int n, k;

	if (tr->trig) {
		if (!tr->live)
			for (k = 0; k < NM; k++)
				tr->c[k] = tr->s[k] = 0;
		tr->live = 1;
		tr->benv = FULL;
		if (!tr->seed)
			tr->seed = 0x2545f491u * (u32)(TRACK_OF(v) + 1);
	}
	if (!tr->live) {
		for (n = 0; n < 32; n++)
			out[n] = 0;
		return;
	}

	/* exciter: a burst (tau 0.05 .. 40 ms) and the scrape, low-passed by Brightness */
	bdec = mi_lut(MI_T60, (0 << 8) + ((tr->exc * 115) >> 7));   /* t60 5 ms .. 1 s -> tau 0.7 .. 145 ms */
	bdec = tr->exc < 256 ? 0x40000000 : bdec;        /* hard mallet: half each sample */
	burst = FULL - qm(0x60000000, tr->exc << 16);    /* longer bursts a little softer */
	lpc = qm((s32)mi_inc((72 << 16) + qm(60 << 16, tr->bright << 16)), PI_4);
	/* Modded Cycles, 16/11/2026: 2 pi f / SR reaches 1.0 near 7.6 kHz (SHAPE ~98); above, << 2 wrapped the coefficient
	 * negative and the exciter blew up into full-scale noise (found porting METL2 to the Tracker). Capped at 1.0:
	 * the exciter is then unfiltered. */
	lpc = lpc >= 0x20000000 ? 0x7fffffff : lpc << 2;
	sc = tr->held ? qm(0x20000000, tr->scrape << 16) : 0;
	if (tr->benv > (1 << 16) || sc) {
		u32 seed = tr->seed;
		s32 be = tr->benv, lp = tr->lp;
		excite = 1;
		for (n = 0; n < 32; n++) {
			s32 w = (s32)lcg(&seed) >> 4;            /* noise, Q27 */
			s32 a = qm(be, burst) + sc;
			lp += qm(qm(w, a) - lp, lpc);
			ex[n] = lp;
			be = qm(be, bdec);
		}
		tr->seed = seed; tr->benv = be; tr->lp = lp;
		if (tr->trig)                                /* the strike itself */
			ex[0] += qm(STRIKE, burst);
	} else
		tr->benv = 0;

	/* modes: ratios morphed between two materials, dent, frequencies, levels, damping; the same as long as their
	 * inputs do not change (most blocks): kept from the last block */
	pitch = tr->note + tr->tune;
	if (tr->key[0] != pitch || tr->key[1] != tr->struc || tr->key[2] != tr->dent || tr->key[3] != tr->pos ||
	    tr->key[4] != tr->bright || tr->key[5] != tr->decay || tr->key[6] != tr->hdamp) {
		s32 set, sf, pos, bt, ba, idx, tilt;
		tr->key[0] = pitch; tr->key[1] = tr->struc; tr->key[2] = tr->dent; tr->key[3] = tr->pos;
		tr->key[4] = tr->bright; tr->key[5] = tr->decay; tr->key[6] = tr->hdamp;
		set = (tr->struc * 5) >> 15;                 /* 0..4 */
		sf = ((tr->struc * 5) & 32767) << 16;
		pos = 42949673 + qm(0x3d70a3d7, tr->pos << 16);   /* 0.02 .. 0.5, Q31 */
		bt = 0x39999999 + qm(0x46666666, tr->bright << 16);   /* upper-mode level ratio 0.45 .. 1.0 */
		idx = (35 << 8) + ((tr->decay * 82) >> 7);   /* t60 50 ms .. 10 s */
		tilt = (3 << 7) + ((tr->hdamp * 11) >> 7);   /* table points per mode: 1.5 .. 12.5 (Q8) */
		ba = FULL;
		for (k = 0; k < NM; k++) {
			const s32 *m0 = MI_MODES + set * NT, *m1 = m0 + (set < 5 ? NT : 0);
			s32 st = m0[k] + qm(m1[k] - m0[k], sf) + qm(MI_DENT[k], tr->dent << 16);
			u32 inc = mi_inc(pitch + st);
			s32 i2 = idx - k * tilt, m;
			tr->e[k] = inc < INC_MAX ? mi_sin(inc >> 1) : 0;
			tr->amp[k] = qm(ba, (s32)mag(mi_sin((u32)pos * (u32)(k + 1))));
			ba = qm(ba, bt);
			m = mi_lut(MI_T60, i2 < 0 ? 0 : i2);
			m = qm(m, m);
			tr->r4[k] = qm(m, m);
		}
	}
	e = tr->e; amp = tr->amp; r4 = tr->r4;

	for (n = 0; n < 32; n++)
		buf[n] = 0;
	for (k = 0; k < NM; k++)                         /* modes above 0.4 fs: silent, their state cleared */
		if (!e[k])
			tr->c[k] = tr->s[k] = 0;
	for (k = 0; k < NM; k += 2) {                    /* two modes per pass */
		s32 c0 = tr->c[k], s0 = tr->s[k], e0 = e[k], r0 = r4[k];
		s32 c1 = tr->c[k + 1], s1 = tr->s[k + 1], e1 = e[k + 1], r1 = r4[k + 1];
		if (!e0 && !e1)
			continue;
		if (excite) {
			s32 a0 = amp[k], a1 = e1 ? amp[k + 1] : 0;
			for (n = 0; n < 32; n++) {
				s32 x = ex[n];
				c0 += qm(x, a0);
				c1 += qm(x, a1);
				c0 += qm(e0, s0) << 1;
				s0 -= qm(e0, c0) << 1;
				c1 += qm(e1, s1) << 1;
				s1 -= qm(e1, c1) << 1;
				buf[n] += (s0 >> 3) + (s1 >> 3);
				if ((n & 3) == 3) {
					c0 = sat(qm(c0, r0), SLIM); s0 = sat(qm(s0, r0), SLIM);
					c1 = sat(qm(c1, r1), SLIM); s1 = sat(qm(s1, r1), SLIM);
				}
			}
		} else {
			for (n = 0; n < 32; n += 4) {
				int i;
				for (i = n; i < n + 4; i++) {
					c0 += qm(e0, s0) << 1;
					s0 -= qm(e0, c0) << 1;
					c1 += qm(e1, s1) << 1;
					s1 -= qm(e1, c1) << 1;
					buf[i] += (s0 >> 3) + (s1 >> 3);
				}
				c0 = sat(qm(c0, r0), SLIM); s0 = sat(qm(s0, r0), SLIM);
				c1 = sat(qm(c1, r1), SLIM); s1 = sat(qm(s1, r1), SLIM);
			}
		}
		tr->c[k] = e0 ? c0 : 0; tr->s[k] = e0 ? s0 : 0;
		tr->c[k + 1] = e1 ? c1 : 0; tr->s[k + 1] = e1 ? s1 : 0;
	}

	gain = (1 << 27) + (tr->drive * 7 << 12);         /* 1 .. 8, Q27 */
	for (n = 0; n < 32; n++) {
		s32 x = sat(qm(buf[n], gain), 3 << 22) << 6, y;     /* Q27 sum x gain (Q23 after qm) -> Q29 */
		y = mi_q31(mi_knee(x));
		out[n] = y;
		peak |= (s32)mag(y);
	}
	if (!tr->trig && !tr->held && (u32)peak < QUIET && !excite)
		tr->live = 0;
}
