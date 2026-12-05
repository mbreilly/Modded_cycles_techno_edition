/*
 * DX: 6-operator FM voice in the manner of the Yamaha DX7, added machine of the Model:Cycles (OS 1.13). Written from
 * scratch for Modded Cycles (MIT, see README.md); the 32 algorithms are the DX7's in the encoding of Mutable
 * Instruments Plaits (Emilie Gillet, MIT); the patch bank is ours (gen_dx_tables.py), no Yamaha voice.
 *
 * Knobs: PITCH and FINE tune, like the stock machines (C4 at PITCH 64).
 *   COLOR   Patch, 0..31 (list names: BEL TUB GNG ANV CLG ... VOX)
 *   SHAPE   Brightness: the modulators' levels, -18 .. +18 dB around the patch (64)
 *   SWEEP   Envelope time: every operator's envelope x 4 faster (0) .. x 4 slower (127), 64 = the patch
 *   CONTOUR Algorithm: 0 = the patch's (PAT), 1..32 = DX7 algorithm 1..32 (A1..A32)
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE; the end of the note releases the envelopes
 * Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, 0..127; CC 20..23):
 *   0 Feedback   0 = the patch's; up = + up to 7 steps (clamped to the DX's 7)
 *   1 Op6 Ratio  0 = the patch's; up = operator 6 at 1/2 .. 32 x the note, continuously (inharmonic in between)
 *   2 Vel Sens   0 = the patch's; up = + up to 7: soft notes darker (the modulators' levels follow velocity)
 *   3 Detune     0 = none; up = the six operators spread up to +-24 cents (chorus, beating)
 *
 * Sound: per sample, the six operators in the algorithm's order (6 first): phase (32 bits) + the modulation of its
 * source bus (x 8 cycles at full level), sine (1024-point table), x its level, replaced into or added to its
 * destination bus. Feedback: the average of the source operator's last two outputs, as the DX7. Envelopes: four rates
 * and levels per operator in the log domain (0.75 dB per DX level step), once per block, the linear level
 * interpolated across the block. The output (bus 0) is divided by the number of carriers, DC-blocked, through a
 * soft knee.
 */
#include "../mutable/mi_common.h"
#include "dx_tables.h"

#define MARK        0x44583731                       /* 'DX71' */
#define ATT_MAX     (16 << 16)                       /* 96 dB: silent */
#define DC_K        2811175                          /* 2 pi 10 Hz / fs, Q31 */

#ifdef MI_HOST
static const s16 dx_vgain[6] = { 100, 100, 100, 100, 100, 100 };
#define VGAIN       dx_vgain
#else
#define VGAIN       ((const s16 *)0x40fe4c90)        /* velocity gain of this block (0..127) */
#endif

struct op {
	u32 ph, inc;
	s32 amp, damp;
	s32 keep;                                        /* -1: add to the destination, 0: replace it */
	s32 si, di;                                      /* source (0 none, 1, 2, 3 feedback) and destination buses */
};

struct track {
	s32 note, tune, patch, bright, etime, alg, trig, off, vel;
	s32 x_fb, x_r6, x_vs, x_det;
	s32 idle;
	u32 ph[6];
	s32 att[6], stage[6], amp[6];
	s32 y1, y2;
	s32 dcx;                                         /* DC blocker state */
};

static struct track trk[6];

/* 2^(-a / 65536), Q31, a >= 0 */
static s32 exp2neg(s32 a)
{
	s32 i, j, f, v;
	if (a <= 0)
		return FULL;
	if (a >= ATT_MAX)
		return 0;
	i = a >> 16;
	j = (a >> 10) & 63;
	f = (a & 1023) << 21;
	v = DX_EXP2[j] + qm(DX_EXP2[j + 1] - DX_EXP2[j], f);
	return v >> i;
}

void dx_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];

	if (V32(MARK_OFF) != MARK) {
		tr->idle = 1;
		V32(MARK_OFF) = MARK;
	}
	mi_os_amp(v, p);
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = mi_tune(p);
	tr->patch = clamp(P16(0x16) >> 8, 0, 31);
	tr->bright = knob(P16(0x18));
	tr->etime = knob(P16(0x1a));
	tr->alg = clamp(P16(0x1c) >> 8, 0, 32);
	tr->x_fb = knob(P16(0x30));
	tr->x_r6 = knob(P16(0x32));
	tr->x_vs = knob(P16(0x34));
	tr->x_det = knob(P16(0x36));
	tr->trig = V32(0x38) != 0;
	if (tr->trig)
		tr->vel = clamp(VGAIN[TRACK_OF(v)], 0, 127);
	tr->off = V32(0x3c) != 0;
}

void dx_render(s32 *out, char *v)
{
	struct track *tr = &trk[TRACK_OF(v)];
	const struct dx_patch *pt = &DX_BANK[tr->patch];
	const unsigned char *alg = DX_ALG[tr->alg ? tr->alg - 1 : pt->alg];
	struct op o[6];
	s32 pitch, f16, bright, fb, fbs, ncar = 0, gain, i, k, g, fdst = -1, fsrc = -1;
	s32 bb[3][32];
	int n;

	if (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < (1 << 14) && mag(V32(0x234)) < (1 << 14)) {
		for (n = 0; n < 32; n++)
			out[n] = 0;
		tr->idle = 1;
		return;
	}
	if (tr->trig) {
		for (k = 0; k < 6; k++) {
			tr->ph[k] = 0;                           /* key sync */
			tr->stage[k] = 0;
			if (tr->idle) {
				tr->att[k] = pt->op[k].lev[3];
				tr->amp[k] = 0;
			}
		}
		tr->y1 = tr->y2 = 0;
		tr->idle = 0;
	}
	if (tr->off)
		for (k = 0; k < 6; k++)
			tr->stage[k] = 3;

	/* envelope speed factor: 2^(2 - SWEEP / 32), Q16 */
	f16 = exp2neg(tr->etime << 3) >> 13;
	bright = (16511 - tr->bright) * 12;              /* (64 - SHAPE) x 3072: +-3 log2 units (18 dB) */
	pitch = tr->note + tr->tune;
	fb = pt->fb + ((tr->x_fb * 8) >> 15);
	fb = fb > 7 ? 7 : fb;

	for (i = 0; i < 6; i++) {                        /* opcode i = operator 6 - i */
		s32 kk = 5 - i, code = alg[i], a, s, target, sp, vs;
		const struct dx_op *d = &pt->op[kk];
		/* envelope: toward the stage's level at its speed; stages 0 and 1 move on, 2 holds, 3 = release */
		s = tr->stage[kk];
		target = d->lev[s];
		sp = ((d->rate[s] >> 4) * (f16 >> 6)) >> 6;
		a = tr->att[kk];
		if (a < target) {
			a += sp;
			if (a >= target) {
				a = target;
				if (s < 2)
					tr->stage[kk] = s + 1;
			}
		} else {
			a -= sp;
			if (a <= target) {
				a = target;
				if (s < 2)
					tr->stage[kk] = s + 1;
			}
		}
		tr->att[kk] = a;
		/* level: envelope + output level; modulators: + brightness and velocity */
		a += d->att;
		if (((code >> 2) & 3) != 0) {
			vs = d->vs + ((tr->x_vs * 8) >> 15);
			a += bright + vs * (127 - tr->vel) * 221;
		} else
			ncar++;
		s = exp2neg(a);
		o[i].amp = tr->amp[kk];
		o[i].damp = (s - tr->amp[kk]) >> 5;
		tr->amp[kk] = o[i].amp + (o[i].damp << 5);
		/* frequency: ratio, op 6 override, detune spread */
		a = pitch + d->pitch + ((kk - 2) * 2 - 1) * ((tr->x_det * 3) >> 5);
		if (kk == 5 && tr->x_r6)
			a = pitch - (12 << 16) + tr->x_r6 * 144;   /* 1/2 .. 32: -12 .. +60 semitones */
		o[i].inc = mi_inc(a);
		o[i].ph = tr->ph[kk];
		o[i].keep = (code & 16) ? -1 : 0;
		o[i].si = code & 3;
		o[i].di = (code >> 2) & 3;
		if ((code & 3) == 3)
			fdst = i;
		if (code & 32)
			fsrc = i;
	}
	fbs = fb ? 8 - fb : 31;
	gain = ncar <= 1 ? FULL : FULL / ncar;

	for (n = 0; n < 32; n++)
		bb[0][n] = 0;
	g = fdst == fsrc ? -1 : fsrc;                    /* algorithms 4 and 6: ops 6 .. the feedback's source */
	if (g >= 0) {
		/* the feedback loop across operators, a plain chain in both algorithms (op 6 -> ... -> the feedback's source
		 * -> the output): those operators sample by sample, each one's output the next one's modulation */
		s32 y1 = tr->y1, y2 = tr->y2, ph[3], amp[3];
		for (i = 0; i <= g; i++) {
			ph[i] = (s32)o[i].ph;
			amp[i] = o[i].amp;
		}
		for (n = 0; n < 32; n++) {
			s32 m = fb ? ((y1 >> 1) + (y2 >> 1)) >> fbs : 0;
			for (i = 0; i <= g; i++) {
				ph[i] += (s32)o[i].inc;
				m = qm(DX_SIN[((u32)ph[i] + ((u32)m << 6)) >> 22] << 16, amp[i]) >> 2;   /* Q29 */
				amp[i] += o[i].damp;
			}
			bb[0][n] += m;
			y2 = y1;
			y1 = m;
		}
		for (i = 0; i <= g; i++)
			o[i].ph = (u32)ph[i];
		tr->y1 = y1;
		tr->y2 = y2;
	}
	/* the other operators one by one over the block, as Plaits renders */
	for (i = g + 1; i < 6; i++) {
		struct op *q = &o[i];
		const s32 *in = q->si == 0 || q->si == 3 ? 0 : bb[q->si];
		s32 *d = bb[q->di], keep = q->keep, amp = q->amp, damp = q->damp;
		u32 ph = q->ph, inc = q->inc;
		if (q->si == 3) {                            /* self feedback: its own last two outputs */
			s32 y1 = tr->y1, y2 = tr->y2, y;
			for (n = 0; n < 32; n++) {
				s32 m = fb ? ((y1 >> 1) + (y2 >> 1)) >> fbs : 0;
				ph += inc;
				y = qm(DX_SIN[(ph + ((u32)m << 6)) >> 22] << 16, amp) >> 2;
				amp += damp;
				d[n] = (d[n] & keep) + y;
				y2 = y1;
				y1 = y;
			}
			tr->y1 = y1;
			tr->y2 = y2;
		} else if (in) {                     /* modulated (each case as the line above: (d & keep) + y) */
			if (keep)
				for (n = 0; n < 32; n++) {
					ph += inc;
					d[n] += qm(DX_SIN[(ph + ((u32)in[n] << 6)) >> 22] << 16, amp) >> 2;
					amp += damp;
				}
			else
				for (n = 0; n < 32; n++) {
					ph += inc;
					d[n] = qm(DX_SIN[(ph + ((u32)in[n] << 6)) >> 22] << 16, amp) >> 2;
					amp += damp;
				}
		} else {                                     /* no modulation in */
			if (keep)
				for (n = 0; n < 32; n++) {
					ph += inc;
					d[n] += qm(DX_SIN[ph >> 22] << 16, amp) >> 2;
					amp += damp;
				}
			else
				for (n = 0; n < 32; n++) {
					ph += inc;
					d[n] = qm(DX_SIN[ph >> 22] << 16, amp) >> 2;
					amp += damp;
				}
		}
		q->ph = ph;
	}
	{
		s32 dcx = tr->dcx;
		for (n = 0; n < 32; n++) {
			s32 x = qm(sat(bb[0][n], 0x3fffffff) << 1, gain), y;
			x -= dcx;                                /* DC blocker, ~10 Hz */
			dcx += qm(x, DC_K);
			y = mi_q31(mi_knee(x));
			out[n] = tr->trig ? (y >> 5) * n : y;    /* fade-in of a new note (anti-click) */
		}
		tr->dcx = dcx;
	}
	for (i = 0; i < 6; i++)
		tr->ph[5 - i] = o[i].ph;

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}
