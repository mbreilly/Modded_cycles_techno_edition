/*
 * SMP: added machine of the Model:Cycles (OS 1.13), a one-shot sample player. Written for Modded Cycles (MIT, see
 * the end of this comment); the way samples reach the machine follows Model-TG (TinyGregAudio, MIT): Elektron
 * Transfer sends them to the +Drive while Device Config > Transfer is on SMP (smp_transfer.S), the preset browser
 * loads one on a track (smp_browser.S calls smp_pick), and the sound's name keeps it ("SMP" + 8 hex digits of the
 * file's hash, as Model-TG's sample tokens), so a saved project, a pattern change or a reboot brings it back
 * (smp_tick). Notes/74.
 *
 * Voice contract (as tools/machines/ubersaw/ubersaw.c): update(pmod, v, p) then render(out, v), once per block of
 * 32 frames at 48 kHz. p: 8.8 words +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR, byte +0x24
 * DECAY; pmod >> 16 = trig note; v+0x34 / v+0x38 trig of this block / of the previous one (the note starts at
 * v+0x38); out: 32 x int32 Q31. A silent voice renders exact zeros.
 *
 * Knobs:
 *   PITCH   transpose (64 = as recorded); the trig note too, note 60 (C4) = as recorded
 *   COLOR   Start: where the sample starts, 0 = its beginning .. 127 = near its end; FUNC + COLOR turns it in
 *           1/64 steps (the fraction is kept, 19/11/2026, notes/122), and FUNC + SHAPE End the same way
 *   SHAPE   End: where the played part ends, 0 = near the beginning .. 127 = the end of the sample (at least 2
 *           samples after Start; was Length, the part of the rest, until 28/10/2026, notes/91)
 *   SWEEP   Mode, stepped 0..5: FWD (once forward), REV (once backward), LOOP (forward, looping back to Loop
 *           Start), PING (forward, then back and forth between Loop Start and the end), SLIDE (LOOP, but SHAPE is
 *           the loop's Length, fine at the bottom: the window keeps its length and moves with Start; 17/11/2026),
 *           SLIDE REV (the same window played backwards, from its end, looping back to its end, or to the mirror of
 *           Loop Start; 23/11/2026, notes/127, asked by a Techno Edition user, as the Model:Samples' reverse)
 *   CONTOUR Lo-fi: 0 = clean; up = a lower sample rate (hold, up to x 16) and fewer bits (down to 2)
 *   DECAY, PUNCH, GATE, VEL: the OS's own amplitude chain, set like TONE
 * Mode is taken at each trig. Start, End (Length) and Loop Start are too, and since 17/11/2026 (notes/115, asked by a
 * Techno Edition user) a sounding note also follows them as they turn, as on the Model:Samples (smp_region.h).
 *
 * Extra parameters (hold MACHINES + PITCH / DECAY / COLOR / SHAPE: 8.8 words at p + 0x30..0x36, default 0):
 *   0 Fine        0 .. +1 semitone (100 cents) up
 *   1 Attack      0 = none; up = a linear fade-in after each trig, 1.3 ms .. 2 s (quadratic), as UBSAW's
 *   2 Loop Start  LOOP and PING: where the loop starts within the played part, 0 = at Start
 *   3 Drive       0 = clean; up = gain up to x 8 into a soft clipper
 *
 * Sound: the file is 16-bit at 48 kHz (the +Drive's format, header of 64 bytes, byte 1 = 1 for interleaved stereo,
 * mixed to mono at load, notes/118); playback reads it with a
 * 16.16 step and linear interpolation. Nothing is resampled at load time.
 *
 * Memory: one slot per track, 6.5 MiB each (71 s), at 0x44100000 + track x 0x680000 (notes/74 §3); the inode table
 * is read 64 KiB at a time into 0x42800000. A track that names a sample not yet in its slot is silent until the
 * load is done; two tracks on the same file each get a copy (from memory, not from the disk). The preview slot
 * (smp_pv, 1/12/2026, notes/130): one more slot of the same size at 0x42980000 .. 0x43000000, under the payload, for
 * the file under the browser's cursor; a pad note on the selected SAMPLER / GRANULAR / WAVETABLE track plays it
 * (smp_src) without changing the track's sample.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind. The file system facts (inode table,
 * chunks, sample header) come from Model-TG's src/model_tg.s (Copyright (c) 2026 TinyGregAudio, MIT, notice in
 * tweaks/model-cycles_OS1.13/LICENSE-Model-TG); no Model-TG code is compiled here.
 */
typedef signed char s8;
typedef unsigned char u8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#include "smp_tables.h"
#include "smp_region.h"

#define IS_SMP(m)   ((m) == SMP_MACHINE || (m) == GRAN_MACHINE || (m) == WAVE_MACHINE)
#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x534d5031                       /* 'SMP1' */
#define IDLE_LEVEL  (1 << 14)                        /* amplitude envelope under -102 dB: silent voice */
#define A_ONE       0x7fffffff

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const s16 *)(p + (o)))

/* one slot per track: what the audio plays. The loader sets n to 0 first, n last. */
struct slot {
	const s16 *pcm;
	volatile s32 n;                                  /* samples, 0 = nothing (silent) */
	u32 hash;                                        /* file of the slot, 0 = none */
	u32 fail;                                        /* last hash that did not load (not retried by smp_tick) */
};

struct slot smp_slot[6];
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

enum { M_FWD, M_REV, M_LOOP, M_PING, M_SLIDE, M_SREV };

struct track {
	s32 ipos;                                        /* position: ipos + fpos / 65536 samples */
	u32 fpos;
	s32 dir;                                         /* +1 forward, -1 backward */
	s32 lo, hi;                                      /* played part [lo, hi), and the loop [lp, hi) */
	s32 lp;
	s32 mode, play;
	s32 hold, hcnt;                                  /* lo-fi: held sample, samples left to hold */
	s32 aenv;                                        /* Attack: level, Q31 */
	/* settings of the block */
	s32 note, tune, start, len, mode_k, lofi, trig;
	s32 x_fine, x_att, x_lp, x_drv;
};

static struct track trk[6];

/* the slot a note plays (1/12/2026, notes/130): the track's, or the preview slot when the note is a preview note of
 * the browser (the event loop's hook smp_pvev wrote the sample its sound names in smp_pv_tok) and that sample is the
 * one in the preview slot; chosen at the trig (trig != 0) and kept until the next one. Also used by gran.c, wave.c. */
const struct slot *smp_src(s32 t, s32 trig);
struct slot smp_pv;                                  /* the preview slot (smp_pv_load) */
volatile u32 smp_pv_tok[6];                          /* sample named by the last note's preview sound, 0 = none */
static u8 pv_on[6];                                  /* the note playing on track t plays the preview slot */

/* Sample locks (m_reilly, 1/12/2026, notes/131; after Model-TG's sp_lock, notes/46, on our own loader): a step locked to
 * a sound of the pattern's pool whose name is "SMP" + hash plays that sample. The OS records the sound of each
 * track's last note in CUR_SNDS[t] (the event loop, 0x40058a0a, before the voices run): the kit's own track sound,
 * or a pool sound for a sound lock. The lock pool keeps the locked samples that are in no track's slot. */
#define CUR_SNDS    ((volatile u32 *)0x800017ec)    /* 0x800015a0 + (147 + t) x 4 */
#define CUR_KIT     (*(volatile u32 *)0x40a78888)    /* the playing kit: track t's sound at +28 + 100 t */
#define AUD_KIT     (*(volatile u32 *)0x800017e4)    /* the same, as the audio event loop took it */
#define LK_MAX      32
struct slot smp_lk[LK_MAX];                          /* the lock pool's samples (n = 0: free or loading) */
volatile u32 smp_lk_dirty = 1;                       /* a lock names a sample not in memory: the preloader's job */
const struct slot *smp_lk_on[6];                /* the note playing on track t plays this locked sample */
u32 tok_of(const char *snd);

/* Sample locks follow the track (15/12/2026, notes/131 §5): a step locked to a sample sound plays the TRACK's sound
 * (its knobs now, the step's p-locks on top), only the sample changes, as on the Digitakt. The event loop's hook
 * smp_lkev (0x400590b4) calls this to choose the note's sound: the preview sound (+48), else the sequencer's lock
 * (+44), else the track's. A lock to a "SMP" + hash sound of a sample machine, on a track whose machine is one too,
 * plays the track's sound and notes the sample in smp_lk_tok[t]; any other lock (a preset) stays a sound lock. */
volatile u32 smp_lk_tok[6];                          /* sample of the last note's sample lock, 0 = none */
u32 smp_lk_ev(s32 t, u32 pv, u32 lock, u32 track);
u32 smp_lk_ev(s32 t, u32 pv, u32 lock, u32 track)
{
	u32 h = 0, r = pv ? pv : (lock ? lock : track);
	if ((u32)t < 6) {
		if (!pv && lock && lock != track && IS_SMP(((const u8 *)lock)[38]) && IS_SMP(((const u8 *)track)[38])
		    && (h = tok_of((const char *)lock)) != 0)
			r = track;
		smp_lk_tok[t] = h;
	}
	return r;
}

static const struct slot *lk_find(s32 t)
{
	u32 p = CUR_SNDS[t], h = smp_lk_tok[t];
	const char *snd = (const char *)p;
	s32 i;
	if (h) {                                         /* a sample lock on the track's own sound (smp_lk_ev) */
		if (h == smp_slot[t].hash)
			return 0;
		goto look;
	}
	if (p < 0x40000000u || p >= 0x48000000u || p == CUR_KIT + 28 + 100 * (u32)t || p == AUD_KIT + 28 + 100 * (u32)t)
		return 0;                                    /* no sound, or the track's own: no lock */
	if (!IS_SMP((u8)snd[38]) || !(h = tok_of(snd)) || h == smp_slot[t].hash)
		return 0;                                    /* not a sample lock, or the track's own sample */
look:
	for (i = 0; i < 6; i++)                          /* in another track's slot */
		if (smp_slot[i].hash == h && smp_slot[i].n > 0)
			return &smp_slot[i];
	for (i = 0; i < LK_MAX; i++)
		if (smp_lk[i].hash == h && smp_lk[i].n > 0)
			return &smp_lk[i];
	smp_lk_dirty = 1;                                /* not in memory yet: the track's sample meanwhile */
	return 0;
}

const struct slot *smp_src(s32 t, s32 trig)
{
	if (trig) {
		u32 h = smp_pv_tok[t];
		pv_on[t] = h && h == smp_pv.hash && smp_pv.n > 0;
		smp_lk_on[t] = pv_on[t] ? 0 : lk_find(t);
	}
	return pv_on[t] ? &smp_pv : (smp_lk_on[t] ? smp_lk_on[t] : &smp_slot[t]);
}

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }
static inline s32 knob(s32 x) { x = clamp(x, 0, 0x7f00); return x + (x >> 7); }    /* 8.8 -> 0..32766 */
static inline u32 mag(s32 x) { return x < 0 ? 0u - (u32)x : (u32)x; }

/* semitones << 16 from the recorded pitch (clamped to -48 .. +36) -> step, 16.16 */
static u32 step_of(s32 rel)
{
	s32 s, o, n, j, f;
	rel = clamp(rel, -(48 << 16), (36 << 16) - 1) + (48 << 16);
	s = rel >> 16;
	o = s / 12;                                      /* 0 .. 6: octaves above -4 */
	n = s - o * 12;
	j = (rel >> 10) & 63;
	f = SMP_FRAC[j] + qm(SMP_FRAC[j + 1] - SMP_FRAC[j], (rel & 1023) << 21);
	return (u32)qm(SMP_NOTE[n], f) >> (17 - o);       /* Q29 x 2^(o - 4) -> Q16 */
}

void smp_update(s32 pmod, char *v, const char *p)
{
	struct track *tr = &trk[TRACK_OF(v)];
	s32 dec;

	if (V32(MARK_OFF) != MARK) {                     /* 1st note on this machine */
		tr->play = 0;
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
	/* in the block of a trig the OS fades the old note out with its pitch; the new one starts at v+0x38 */
	if (!V32(0x34))
		tr->note = clamp(pmod, 0, 127 << 16);
	tr->tune = ((s32)P16(0x14) << 8) - (64 << 16);
	tr->start = clamp(P16(0x16), 0, 0x7fff);         /* 8.8: the low byte is FUNC + COLOR's fine part (notes/122) */
	tr->len = clamp(P16(0x18), 0, 0x7fff);
	tr->mode_k = clamp(P16(0x1a) >> 8, 0, SMP_MODES - 1);
	tr->lofi = clamp(P16(0x1c) >> 8, 0, 127);
	tr->trig = V32(0x38) != 0;
	tr->x_fine = clamp(P16(0x30), 0, 0x7f00);
	tr->x_att = P16(0x32);                           /* raw 8.8: knob() only where used (<= 0: off) */
	tr->x_lp = clamp(P16(0x34) >> 8, 0, 127);
	tr->x_drv = clamp(P16(0x36), 0, 0x7f00);
}

/* a new note: its Mode, the played part and the loop, from the knobs of this trig */
static void note_on(struct track *tr, s32 n)
{
	tr->mode = tr->mode_k;
	smp_region(n, tr->start, tr->len, tr->x_lp, tr->mode, &tr->lo, &tr->hi, &tr->lp);
	tr->dir = tr->mode == M_REV || tr->mode == M_SREV ? -1 : 1;
	tr->ipos = tr->dir < 0 ? tr->hi - 1 : tr->lo;
	tr->fpos = 0;
	tr->hcnt = 0;
	tr->aenv = 0;
	tr->play = tr->hi > tr->lo;
}

/* a sounding note follows Start, End (Length) and Loop Start as they turn (17/11/2026, notes/115; until then they
 * were taken at the trig only): the new bounds, and the play position brought back inside them. The Mode stays the
 * note's. A turn is heard at once, with a click where the position jumps, as on the Model:Samples. */
static void follow(struct track *tr, s32 n)
{
	s32 lo, hi, lp, ip = tr->ipos;
	smp_region(n, tr->start, tr->len, tr->x_lp, tr->mode, &lo, &hi, &lp);
	if (lo == tr->lo && hi == tr->hi && lp == tr->lp)
		return;
	tr->lo = lo;
	tr->hi = hi;
	tr->lp = lp;
	if (tr->dir > 0) {
		if (ip < lo)                                 /* Start moved past the position: from Start */
			ip = lo, tr->fpos = 0;
		else if (ip >= hi) {                         /* End moved before it: what the mode does at the end */
			if (tr->mode == M_LOOP || tr->mode == M_SLIDE)
				ip = lp;
			else if (tr->mode == M_PING)
				ip = hi - 1, tr->dir = -1;
			else
				tr->play = 0;
			tr->fpos = 0;
		}
	} else {
		if (ip >= hi)                                /* backward: from the end */
			ip = hi - 1, tr->fpos = 0;
		else if (ip < (tr->mode == M_PING ? lp : lo)) {
			if (tr->mode == M_PING)
				ip = lp, tr->dir = 1;
			else if (tr->mode == M_SREV)             /* Start moved past it: from the top of the loop */
				ip = smp_rev_top(lo, hi, lp) - 1;
			else
				tr->play = 0;
			tr->fpos = 0;
		}
	}
	tr->ipos = ip;
}

void smp_render(s32 *out, char *v)
{
	s32 idx = TRACK_OF(v);
	struct track *tr = &trk[idx];
	const struct slot *sl = smp_src(idx, tr->trig);
	const s16 *pcm = sl->pcm;
	s32 n = sl->n;
	u32 inc, ii, fi;
	s32 hold, hmask, g, ip, lo, hi, lp;
	int m;

	if (tr->trig)
		note_on(tr, n);
	else if (tr->play && n && tr->hi <= n)
		follow(tr, n);
	if (!n || tr->hi > n)                            /* nothing loaded, or the slot changed under the note */
		tr->play = 0;
	if (!tr->play || (!V32(0x34) && !V32(0x38) && mag(V32(0x230)) < IDLE_LEVEL && mag(V32(0x234)) < IDLE_LEVEL)) {
		for (m = 0; m < 32; m++)                     /* silent voice: not computed */
			out[m] = 0;
		tr->play = 0;
		return;
	}
	inc = step_of(tr->note - (60 << 16) + tr->tune + ((tr->x_fine << 8) / 127));
	ii = inc >> 16;
	fi = inc & 0xffff;
	hold = tr->lofi ? 1 + ((tr->lofi * tr->lofi) >> 10) : 1;               /* 1 .. 16 samples */
	hmask = tr->lofi ? ~((1 << (tr->lofi / 9)) - 1) : -1;                  /* down to 2 bits */
	g = tr->x_drv ? 256 + ((tr->x_drv * 7) >> 7) : 0;                      /* drive gain, x 1 .. x 8 in 8.8 */
	ip = tr->ipos;
	lo = tr->lo;
	hi = tr->hi;
	lp = tr->lp;
	for (m = 0; m < 32; m++) {
		s32 y = 0;
		if (tr->play) {
			s32 a = pcm[ip], b = ip + 1 < hi ? pcm[ip + 1] : a;
			y = a + (((b - a) * (s32)(tr->fpos >> 2)) >> 14);
			if (tr->dir > 0) {                       /* next position */
				tr->fpos += fi;
				ip += (s32)ii + (s32)(tr->fpos >> 16);
				tr->fpos &= 0xffff;
				if (ip >= hi) {
					if (tr->mode == M_LOOP || tr->mode == M_SLIDE)
						ip = lp + (ip - hi) % (hi - lp);
					else if (tr->mode == M_PING) {
						ip = hi - 1 - (ip - hi) % (hi - lp);
						tr->dir = -1;
					} else
						tr->play = 0;
				}
			} else {
				u32 f = tr->fpos - fi;
				ip -= (s32)ii + (f > 0xffff ? 1 : 0);
				tr->fpos = f & 0xffff;
				if (ip < (tr->mode == M_PING ? lp : lo)) {
					if (tr->mode == M_PING) {
						ip = lp + (lp - ip) % (hi - lp);
						tr->dir = 1;
					} else if (tr->mode == M_SREV) {     /* backward loop: back to its top */
						s32 top = smp_rev_top(lo, hi, lp);
						ip = top - 1 - (lo - 1 - ip) % (top - lo);
					} else
						tr->play = 0;
				}
			}
		}
		if (hold > 1) {                              /* lo-fi: hold, then fewer bits */
			if (tr->hcnt <= 0) {
				tr->hold = y & hmask;
				tr->hcnt = hold;
			}
			tr->hcnt--;
			y = tr->hold;
		} else if (hmask != -1)
			y &= hmask;
		if (g) {                                     /* drive: gain, then y = a - (a - 0.75)^2 up to 1.25, then 1 */
			s32 a;
			y = (y * g) >> 8;
			a = y < 0 ? -y : y;
			if (a > 24576) {
				s32 e = a - 24576;
				a = e >= 16384 ? 32767 : a - ((e * e) >> 15);
				if (a > 32767)
					a = 32767;
			}
			y = y < 0 ? -a : a;
		}
		out[m] = y << 16;
	}
	tr->ipos = ip;
	if (tr->x_att <= 0)
		tr->aenv = A_ONE;
	else if (tr->aenv < A_ONE) {                     /* extra Attack: linear, 2 .. 2978 blocks */
		s32 a = knob(tr->x_att) >> 7, e0 = tr->aenv, e1, ds;
		s32 st = A_ONE / (2 + ((a * a * 3000) >> 16));
		e1 = A_ONE - e0 <= st ? A_ONE : e0 + st;
		ds = (e1 - e0) >> 5;
		for (m = 0; m < 32; m++, e0 += ds)
			out[m] = qm(out[m], e0);
		tr->aenv = e1;
	}

	AMP_ENV(v);
	VCA(out, v);
	PUNCH(out, v);
}

/* for the sample screen (smp_view.c, notes/91): the sample playing on track t, -1 when silent; *lo, *hi, *lp: the
 * played part and the loop of the note */
s32 smp_peek(s32 t, s32 *lo, s32 *hi, s32 *lp)
{
	const struct track *tr = &trk[t];
	*lo = tr->lo;
	*hi = tr->hi;
	*lp = tr->lp;
	return tr->play && !pv_on[t] && !smp_lk_on[t] ? tr->ipos : -1;   /* a preview or locked note: not the track's sample */
}

/* ---- loading (UI task only) -------------------------------------------------------------------------------------
 * File system of the +Drive (Model-TG's findings, verified on its hardware): readBlocks 0x4008b24a(block, bytes,
 * dest) -> 0 ok, 512-byte blocks; inode table at blocks 1835088 .. 1851472, 128-byte records (+0 0x00020001 = a
 * file, +4 size, +12 hash, +36 chunks, +40 first chunk); data at block 1851472 + chunk x 32, 16 KiB chunks, read
 * as one run from the first one; a sample file = 64-byte header (+4 data bytes, +8 rate) then 16-bit big-endian
 * mono PCM. */
#define READ_BLOCKS ((s32 (*)(u32, u32, void *))0x4008b24a)
#define CUR_OBJ     ((u32 (*)(void))0x400cf866)     /* the OS returns pointers in d0: declared as u32 */
#define CLOCK       (*(volatile u32 *)0x8000184c)    /* audio blocks */
#define STOCK_MSG   ((const char *)0x401302b2)       /* "Error loading\npreset" */
#define TABLE_BLOCK 1835088u
#define TABLE_END   1851472u
#define DATA_BASE   1851472u
#define TBL_BUF     ((u32 *)0x42800000)
#define SLOT_BASE   0x44100000u
#define SLOT_BYTES  0x680000u
#define PV_BASE     0x42980000u                      /* the preview slot, up to the payload (0x43000000), notes/130 */
#define PIECE       65536u

u32 smp_sel_hash;                                    /* the file under the browser's cursor (smp_getentry) */
char smp_msg[40];                                    /* the browser's popup text (the pea at 0x400a6752) */
static u32 smp_clk;
static volatile s32 smp_busy;

/* smp_busy pris d'un coup (IPL 7 le temps du test) : cm_led, qui appelle smp_tick, tourne dans plusieurs tâches, et
 * l'une peut couper l'autre entre le test et la prise (notes/107 §8) ; 1 si on l'a pris */
static s32 smp_take(void)
{
	u32 sr;
	s32 got;

	__asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");
	got = !smp_busy;
	if (got)
		smp_busy = 1;
	__asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
	return got;
}

/* the sound of track t (the kit object's track t, vtable +40), as Model-TG's sound_obj; also read by smp_view.c */
char *smp_sound_of(s32 t);
char *smp_sound_of(s32 t)
{
	char *o = (char *)CUR_OBJ(), *to;
	u32 (**vt)(char *);
	if (!o)
		return 0;
	to = o + 212 + 68 * t;
	vt = *(u32 (***)(char *))to;
	if (!vt || !vt[10])
		return 0;
	return (char *)vt[10](to);
}

/* why the last load of each track's slot failed (smp_load: -1 not found, -3 read error, -4 not a sample), 0 if it
 * did not; read by smp_view.c with smp_slot[t].fail to say so on the screen (instead of LOADING for ever) */
s8 smp_err[6];

/* the hash named by an "SMP" + 8 hex digits name (sound + 4), else 0 */
u32 tok_of(const char *snd);
u32 tok_of(const char *snd)
{
	u32 h = 0;
	int i;
	if (snd[4] != 'S' || snd[5] != 'M' || snd[6] != 'P')
		return 0;
	for (i = 7; i < 15; i++) {
		s32 c = (u8)snd[i];
		if (c >= '0' && c <= '9')
			c -= '0';
		else if (c >= 'A' && c <= 'F')
			c -= 'A' - 10;
		else
			return 0;
		h = h << 4 | (u32)c;
	}
	return h;
}

/* 0 ok, -1 not found, -3 read error, -4 not a sample, -5 no room: the sample of this hash into slot s, whose memory
 * is dst; a sample already in another slot (a track's, the preview's, notes/130, or the lock pool's, notes/131) is
 * copied from memory. With alloc (the lock pool, s and dst = 0), the slot and its memory come from alloc(bytes) once
 * the file's size is known (lk_alloc, which sets lk_new). */
static s32 lk_new = -1;
static char *lk_alloc(u32 bytes);

static s32 load_at(struct slot *s, char *dst, u32 hash, int pool)
{
	u32 blk, chunk = 0, chunks = 0, bytes, done, cnt, have, *h;
	s32 i, found = 0;

	if (s) {
		s->n = 0;                                    /* silent from now on, until the new sample is in */
		s->hash = 0;
	}
	if (!hash)
		return -1;
	for (i = 0; i < 7 + LK_MAX; i++) {              /* already in another slot (6 = the preview's): copy it */
		const struct slot *o = i < 6 ? &smp_slot[i] : (i == 6 ? &smp_pv : &smp_lk[i - 7]);
		if (o != s && o->hash == hash && o->n > 0) {
			const u32 *a = (const u32 *)((const char *)o->pcm - 64);
			u32 *b, w = (64 + 2 * (u32)o->n + 3) >> 2;
			if (pool) {
				if (!(dst = lk_alloc(w << 2)))
					return -5;
				s = &smp_lk[lk_new];
			}
			b = (u32 *)dst;
			while (w--)
				*b++ = *a++;
			s->pcm = (const s16 *)(dst + 64);
			s->hash = hash;
			s->n = o->n;
			return 0;
		}
	}
	for (blk = TABLE_BLOCK; blk < TABLE_END && !found; blk += PIECE >> 9) {
		if (READ_BLOCKS(blk, PIECE, TBL_BUF))
			return -3;
		for (i = 0; i < (s32)(PIECE / 128); i++) {
			const u32 *e = TBL_BUF + i * 32;
			if (e[0] == 0x00020001u && e[3] == hash) {
				chunks = e[9];
				chunk = e[10];
				found = 1;
				break;
			}
		}
	}
	if (!found || !chunks)
		return -1;
	bytes = chunks > SLOT_BYTES / 16384 ? SLOT_BYTES : chunks * 16384;
	if (pool) {
		if (!(dst = lk_alloc(bytes)))
			return -5;
		s = &smp_lk[lk_new];
	}
	blk = DATA_BASE + chunk * 32;
	for (done = 0; done < bytes; ) {
		u32 k = bytes - done > PIECE ? PIECE : bytes - done;
		if (READ_BLOCKS(blk, k, dst + done))
			return -3;
		done += k;
		blk += k >> 9;
	}
	h = (u32 *)dst;
	if (h[2] != 48000 || !h[1])
		return -4;
	cnt = h[1] >> 1;
	have = (bytes - 64) >> 1;
	if (cnt > have)
		cnt = have;
	if ((u8)dst[1] == 1) {                           /* stereo, frames L R interleaved (notes/118): mixed to mono */
		s16 *p = (s16 *)(dst + 64);
		u32 k;
		cnt >>= 1;
		for (k = 0; k < cnt; k++)                    /* in place: frame k is written at k, read from 2k, 2k + 1 */
			p[k] = (s16)(((s32)p[2 * k] + p[2 * k + 1]) >> 1);
		dst[1] = 0;                                  /* the slot now holds mono, as a copy to another track expects */
		h[1] = cnt << 1;
	}
	s->pcm = (const s16 *)(dst + 64);
	s->hash = hash;
	s->n = (s32)cnt;
	return 0;
}

static s32 load_to(struct slot *s, char *dst, u32 hash)
{
	return load_at(s, dst, hash, 0);
}

static s32 smp_load(s32 t, u32 hash)
{
	return load_to(&smp_slot[t], (char *)(SLOT_BASE + (u32)t * SLOT_BYTES), hash);
}

/* ---- the lock pool (notes/131): free SDRAM above the six track slots, up to 1 MiB under the stack ---------------
 * Entry i: smp_lk[i] (what the audio plays) and smp_lk_bytes[i] (its memory, 0 = free). A sample is in the pool only
 * if no track slot holds it. lk_alloc takes the first gap that fits; with lk_evict (a lock made in the browser, or
 * the playing pattern's preload), it frees entries no sound of the playing kit names and no note plays, one at a
 * time, until one fits. The other patterns' preload only takes free space. */
#define LK_BASE     0x46800000u                      /* SLOT_BASE + 6 x SLOT_BYTES */
#define LK_END      0x47f00000u
#define KIT_BASE    0x409c9c80u                      /* the 96 kits (Model-TG's findings, notes/46) */
#define KIT_SIZE    7094u
#define KIT_POOL    694u                             /* the 64 sounds of a kit's pool, 100 bytes each */
#define LK_NFAIL    8
u32 smp_lk_bytes[LK_MAX];                            /* memory of pool entry i, 0 = free */
static s32 lk_evict;
u32 smp_lk_fail[LK_NFAIL];                           /* samples a lock names that could not be read */
static u32 lk_fn, lk_kit;

static s32 lk_resident(u32 h)
{
	s32 i;
	for (i = 0; i < 6; i++)
		if (smp_slot[i].hash == h && smp_slot[i].n > 0)
			return 1;
	for (i = 0; i < LK_MAX; i++)
		if (smp_lk[i].hash == h && smp_lk[i].n > 0)
			return 1;
	return 0;
}

static s32 kit_ok(u32 kit)
{
	return kit >= KIT_BASE && kit < KIT_BASE + 96 * KIT_SIZE && (kit - KIT_BASE) % KIT_SIZE == 0;
}

/* a sound of the playing kit (its 6 tracks and its pool of 64) names sample h */
static s32 lk_named(u32 h)
{
	u32 kit = CUR_KIT;
	s32 i;
	if (!kit_ok(kit))
		return 1;                                    /* unknown layout: keep everything */
	for (i = 0; i < 70; i++) {
		const char *snd = (const char *)(kit + (i < 6 ? 28 + 100 * (u32)i : KIT_POOL + 100 * (u32)(i - 6)));
		if (IS_SMP((u8)snd[38]) && tok_of(snd) == h)
			return 1;
	}
	return 0;
}

static s32 lk_playing(s32 i)
{
	s32 t;
	for (t = 0; t < 6; t++)
		if (smp_lk_on[t] == &smp_lk[i])
			return 1;
	return 0;
}

static void lk_free(s32 i)
{
	smp_lk[i].n = 0;
	smp_lk[i].hash = 0;
	smp_lk_bytes[i] = 0;
}

/* the first gap of need bytes in the pool, or 0 */
static u32 lk_gap(u32 need)
{
	u32 at = LK_BASE;
	s32 i, moved = 1;
	while (moved) {
		moved = 0;
		for (i = 0; i < LK_MAX; i++) {
			u32 a = (u32)smp_lk[i].pcm - 64;
			if (smp_lk_bytes[i] && a < at + need && at < a + smp_lk_bytes[i]) {
				at = a + smp_lk_bytes[i];
				moved = 1;
			}
		}
	}
	return at + need <= LK_END ? at : 0;
}

static char *lk_alloc(u32 bytes)
{
	u32 need = (bytes + 15) & ~15u, at;
	s32 i, e;
	for (;;) {
		for (e = 0; e < LK_MAX && smp_lk_bytes[e]; e++)
			;
		if (e < LK_MAX && (at = lk_gap(need))) {
			smp_lk[e].n = 0;
			smp_lk[e].hash = 0;
			smp_lk[e].pcm = (const s16 *)(at + 64);
			smp_lk_bytes[e] = need;
			lk_new = e;
			return (char *)at;
		}
		if (!lk_evict)
			return 0;
		for (i = 0; i < LK_MAX; i++)
			if (smp_lk_bytes[i] && !lk_playing(i) && !lk_named(smp_lk[i].hash))
				break;
		if (i == LK_MAX)
			return 0;
		lk_free(i);
	}
}

/* sample h in memory for a lock: 0 ok (already there, or loaded into the pool), else load_at's error */
static s32 lk_load(u32 h)
{
	s32 r;
	if (lk_resident(h))
		return 0;
	lk_new = -1;
	r = load_at(0, 0, h, 1);
	if (r && lk_new >= 0 && smp_lk[lk_new].n == 0)
		lk_free(lk_new);
	return r;
}

static s32 lk_failed(u32 h)
{
	s32 i;
	for (i = 0; i < LK_NFAIL; i++)
		if (smp_lk_fail[i] == h)
			return 1;
	return 0;
}

/* one sample per call (smp_tick, UI task, smp_busy held): the playing kit's locks first (evicting what it does not
 * name), then every pattern's (free space only). 1 if a file was read. */
s32 smp_lk_pre(void);
s32 smp_lk_pre(void)
{
	u32 kit = CUR_KIT, k, h;
	s32 i, r, pass;
	if (kit != lk_kit) {                             /* another pattern plays: what it names may need loading */
		lk_kit = kit;
		smp_lk_dirty = 1;
	}
	if (!smp_lk_dirty || !kit_ok(kit))
		return 0;
	for (pass = 0; pass < 97; pass++) {
		k = pass == 0 ? kit : KIT_BASE + (u32)(pass - 1) * KIT_SIZE;
		for (i = 0; i < 64; i++) {
			const char *snd = (const char *)(k + KIT_POOL + 100 * (u32)i);
			if (!IS_SMP((u8)snd[38]) || !(h = tok_of(snd)) || lk_resident(h) || lk_failed(h))
				continue;
			lk_evict = pass == 0;
			r = lk_load(h);
			lk_evict = 0;
			if (r == -5 && pass > 0) {
				smp_lk_dirty = 0;                    /* full: until the pattern changes or a lock is made */
				return 1;
			}
			if (r && r != -5)
				smp_lk_fail[lk_fn++ % LK_NFAIL] = h;
			return 1;
		}
	}
	smp_lk_dirty = 0;
	return 0;
}

/* from cpu-monitor's clock (cm_led, IPL 0, UI task): an SMP track whose sound names a sample not in its slot loads
 * it, one per call, at most every 64 audio blocks (43 ms) */
void sv_tick(void);
void eq_tick(void) __attribute__((weak));            /* the master EQ (empty/master_eq.c, notes/101), if linked */
void sc_tick(void) __attribute__((weak));            /* the SRAM code cache (empty/sram_cache.c, notes/107), if linked */
s32 eq_nrpn(u32 n, u32 v) __attribute__((weak));
void mo_tick(void);
void arp_tick(void) __attribute__((weak));           /* the arpeggiator's plug-in NRPN (arp/arpx.c, notes/125 §9), if linked */
s32 arp_nrpn(u32 n, u32 v) __attribute__((weak));

static void nr_apply(void);
static void nr_report(void);
static void pj_tick(void);

void smp_tick(void)
{
	s32 t;
	sv_tick();                                       /* the sample screen's redraw (smp_view.c, notes/91) */
	if (eq_tick)
		eq_tick();
	if (sc_tick)
		sc_tick();
	mo_tick();                                       /* the MIDI machine's knob CCs (midi/midi.c, notes/113) */
	if (smp_busy || CLOCK - smp_clk < 64 || !smp_take())
		return;
	smp_clk = CLOCK;
	nr_apply();                                      /* a sample asked for by the plug-in (smp_nrpn, notes/93) */
	nr_report();
	pj_tick();                                       /* the plug-in's project list and project load (notes/109) */
	if (arp_tick)
		arp_tick();
	for (t = 0; t < 6; t++) {
		struct slot *s = &smp_slot[t];
		char *snd = smp_sound_of(t);
		u32 h;
		if (!snd || !IS_SMP((u8)snd[38]))
			continue;
		h = tok_of(snd);
		if (h == s->hash && (!h || s->n > 0))
			continue;
		if (!h) {
			s->n = 0;
			s->hash = 0;
			continue;
		}
		if (h == s->fail)
			continue;
		smp_err[t] = (s8)smp_load(t, h);
		s->fail = smp_err[t] ? h : 0;
		break;
	}
	if (t == 6)
		smp_lk_pre();                                    /* the tracks' samples first, then the locks' (notes/131) */
	smp_busy = 0;
}

static char *put(char *d, const char *s)
{
	while ((*d = *s++))
		d++;
	return d;
}

/* the browser could not read the file under the cursor as a preset (smp_browser.S): on an SMP track, load it as
 * the track's sample and name the sound after it; smp_msg = the popup's text either way */
void smp_pick(u32 track)
{
	s32 t = (s32)(track & 0xff), r, i;
	char *snd, *d;
	u32 h = smp_sel_hash;

	put(smp_msg, STOCK_MSG);
	if (t >= 6 || !h || !(snd = smp_sound_of(t)) || !IS_SMP((u8)snd[38]) || !smp_take())
		return;
	r = smp_load(t, h);
	smp_slot[t].fail = r ? h : 0;
	smp_err[t] = (s8)r;
	smp_busy = 0;
	if (r == 0) {
		snd[4] = 'S';
		snd[5] = 'M';
		snd[6] = 'P';
		for (i = 0; i < 8; i++) {
			u32 c = h >> (28 - 4 * i) & 15;
			snd[7 + i] = (char)(c < 10 ? '0' + c : 'A' + c - 10);
		}
		for (i = 15; i < 20; i++)
			snd[i] = 0;
		d = put(smp_msg, "Sample on\ntrack ");
		d[0] = (char)('1' + t);
		d[1] = 0;
	} else
		put(smp_msg, r == -4 ? "Not a\nsample" : (r == -3 ? "Read\nerror" : "Sample\nnot found"));
}

/* ---- sample locks in the browser (m_reilly, 1/12/2026, asked by a Techno Edition user; notes/131) ---------------------
 * Hold a trig, FUNC + PRESET, open a file: the browser's lock path (0x400a66a0 .. 0x400a6870) finds or takes an entry
 * of the pattern's sound pool and stores the file there as a preset through the function at +80 of the object at
 * browser + 628, (pool, sound, entry) -> 0 ok (0x400a6816), then locks the held trigs to that entry. A sample is not
 * a preset: "Error loading preset". smp_lkstore (smp_browser.S, after Model-TG's pool_store_hook, notes/46) runs the
 * stock store and, when it fails, asks smp_lk_make: on a SAMPLER / GRANULAR / WAVETABLE track, the sample is put in
 * memory (the lock pool) and the stock store is given a copy of the track's sound named after it ("SMP" + 8 hex
 * digits); an entry already holding that very sound is reused, as the stock search (0x40015226) does for a preset. */
#define SEL_PSEQ    ((u32 (*)(u32))0x4000eb90)
#define SEL_TRK     ((u32 (*)(u32))0x40012412)
#define POOL_EMPTY  ((u8 (*)(u32))0x40013ed8)       /* entry of the browser's pool object empty: != 0 */
char smp_lkmsg[40] = "Error loading\npreset";       /* the popup of the lock path (the pea at 0x400a6828) */
char smp_lksnd[100];                                 /* the sound smp_lkstore stores */
u32 smp_lk_fn;                                       /* the stock store function (set by smp_lkstore) */

/* -1: leave the stock failure (smp_lkmsg says why); 64: store smp_lksnd; 0..63: that pool entry holds it already */
s32 smp_lk_make(u32 pool);
s32 smp_lk_make(u32 pool)
{
	u32 proj = CUR_OBJ(), t, h = smp_sel_hash, i;
	char *snd;
	s32 r;

	put(smp_lkmsg, STOCK_MSG);
	if (!proj || !h)
		return -1;
	t = SEL_TRK(SEL_PSEQ(proj));
	if (t >= 6 || !(snd = smp_sound_of((s32)t)) || !IS_SMP((u8)snd[38]))
		return -1;
	if (!smp_take()) {
		put(smp_lkmsg, "Loading,\ntry again");
		return -1;
	}
	for (i = 0; i < LK_NFAIL; i++)                   /* asked for again: a new chance */
		if (smp_lk_fail[i] == h)
			smp_lk_fail[i] = 0;
	lk_evict = 1;
	r = lk_load(h);
	lk_evict = 0;
	smp_lk_dirty = 1;                                /* a new lock: room may have been made, preload again */
	smp_busy = 0;
	if (r) {
		put(smp_lkmsg, r == -5 ? "Lock memory\nfull" : (r == -4 ? "Not a\nsample" : (r == -3 ? "Read\nerror"
		    : "Sample\nnot found")));
		return -1;
	}
	for (i = 0; i < 100; i++)
		smp_lksnd[i] = snd[i];
	smp_lksnd[4] = 'S';
	smp_lksnd[5] = 'M';
	smp_lksnd[6] = 'P';
	for (i = 0; i < 8; i++) {
		u32 c = h >> (28 - 4 * i) & 15;
		smp_lksnd[7 + i] = (char)(c < 10 ? '0' + c : 'A' + c - 10);
	}
	for (i = 15; i < 20; i++)
		smp_lksnd[i] = 0;
	for (i = 0; i < 64; i++) {                       /* the same sound in the pool already: lock to it */
		u32 e = pool + 48 + 68 * i, k;
		const char *o;
		if (POOL_EMPTY(e))
			continue;
		o = (const char *)(*(u32 (**)(u32))(*(u32 *)e + 40))(e);
		if (!o)
			continue;
		for (k = 0; k < 100 && o[k] == smp_lksnd[k]; k++)
			;
		if (k == 100)
			return (s32)i;
	}
	return 64;
}

/* ---- sample preview in the browser (m_reilly, 1/12/2026, asked by a Techno Edition user; notes/130) -------------------
 * As the stock OS previews a preset: when the browser's cursor stops on a file, 0x400a63ac reads it as a preset and
 * "arms" it (0x40081bd6, ARMED); nothing plays by itself, the next note played on the selected track's pad (or its
 * keys in keyboard mode) plays the armed sound instead of the track's, for that note only. A sample file is not a
 * preset (48..160 bytes), so nothing was armed. Three hooks (smp_browser.S), after the design of the Model-TG
 * version (notes/46, hardware-tested 07/10/2026), on our own loader:
 *   smp_pvparse (0x400a6426): on a SAMPLER / GRANULAR / WAVETABLE track, a file that is not a preset is armed as a
 *     copy of the track's sound named after it ("SMP" + 8 hex digits, as a loaded sample);
 *   smp_pvnote (0x4008171e): the pad's note on an armed sound that names a sample loads it into the preview slot
 *     first (UI task, IPL 0); if it cannot (busy, read error, not a sample), the note is muted rather than playing
 *     the track's sample;
 *   smp_pvev (0x4005910e, audio event loop): notes which sample the note's preview sound names (smp_pv_tok), which
 *     smp_src then plays from the preview slot.
 * The track's sample, its sound and its name never change: opening the file still loads it (smp_pick). */
#define ACTIVE      (*(volatile u32 *)0x40a700c4)    /* the selected track, as the OS's note code sees it */
static char pv_src[100];                             /* the armed copy of the track's sound */
static u32 pv_fail, pv_failp;                        /* a load that failed: its hash, on this armed sound */

/* 0x400a63ac's preset reading of the file under the cursor (handle: {id, hash, size, ...}): 0 = the stock reading
 * only (not a sample track); 1 = the stock reading first (48..160 bytes: maybe a preset), smp_pv_sound if it reads
 * nothing; 2 = smp_pv_sound at once (not a preset) */
s32 smp_pv_kind(const u32 *handle);
s32 smp_pv_kind(const u32 *handle)
{
	char *snd = ACTIVE < 6 ? smp_sound_of((s32)ACTIVE) : 0;
	pv_fail = 0;                                     /* armed again: a failed load may be tried again */
	if (!snd || !IS_SMP((u8)snd[38]))
		return 0;
	return handle[2] - 48 <= 112 ? 1 : 2;
}

/* the sound to arm for the file: a copy of the track's sound named after the file, or 0 (nothing armed) */
char *smp_pv_sound(const u32 *handle);
char *smp_pv_sound(const u32 *handle)
{
	char *snd = ACTIVE < 6 ? smp_sound_of((s32)ACTIVE) : 0;
	u32 h = handle[1], i;
	if (!snd || handle[2] < 66 || !h)                /* a header of 64 bytes and one sample, at least */
		return 0;
	for (i = 0; i < 100; i++)
		pv_src[i] = snd[i];
	pv_src[4] = 'S';
	pv_src[5] = 'M';
	pv_src[6] = 'P';
	for (i = 0; i < 8; i++) {
		u32 c = h >> (28 - 4 * i) & 15;
		pv_src[7 + i] = (char)(c < 10 ? '0' + c : 'A' + c - 10);
	}
	for (i = 15; i < 20; i++)
		pv_src[i] = 0;
	return pv_src;
}

/* the pad's note on the selected track with this armed sound (smp_pvnote checked the source, the track and that
 * the note is sent): 1 = it plays, 0 = mute it. Loads the sample the sound names into the preview slot if needed. */
s32 smp_pv_note(const char *armed);
s32 smp_pv_note(const char *armed)
{
	u32 h = tok_of(armed), sr, t = ACTIVE;
	s32 r;
	if (!h || !IS_SMP((u8)armed[38]))
		return 1;                                    /* not a sample: as before */
	if ((smp_pv.hash == h && smp_pv.n > 0) || (t < 6 && smp_slot[t].hash == h && smp_slot[t].n > 0))
		return 1;                                    /* in the preview slot, or the track's own sample */
	if ((u32)armed == pv_failp && h == pv_fail)
		return 0;                                    /* failed already on this armed sound */
	__asm__ volatile("move.w %%sr,%0" : "=d"(sr));
	if (sr & 0x700 || !smp_take())                   /* the loader waits for the card: IPL 0 only, and not busy */
		return 0;
	r = load_to(&smp_pv, (char *)PV_BASE, h);
	smp_busy = 0;
	if (r) {
		pv_fail = h;
		pv_failp = (u32)armed;
		return 0;
	}
	return 1;
}

/* the browser marks the loaded sample like the MACHINES list marks the loaded machine (m_reilly, 01/11/2026, notes/107):
 * for a file row of the preset browser (smp_bmark, smp_browser.S, a = the browser, i = the row's index in its list),
 * -1 = the selected track plays no sample machine (the OS decides, as before), else 1 if the row is the file whose
 * hash the track's sound names ("SMP" + 8 hex digits), 0 if not. Only in +Drive (browser vt[152], as 0x400a63ac
 * before its getEntry); the index is the list's, the one 0x400a63ac gives getEntry for the row under the cursor. */
#define PROJ_SEQ    ((u32 (*)(u32))0x4000eb90)
#define SEL_TRACK   ((u32 (*)(u32))0x40012412)
u32 smp_entry_hash(u32 folder, s32 i);               /* smp_browser.S: getEntry(folder, i) -> its hash, 0 if none */
s32 smp_mark(u32 b, s32 i);
s32 smp_mark(u32 b, s32 i)
{
	u32 proj = CUR_OBJ(), t, h;
	char *snd;
	u8 (**vt)(u32);
	if (!proj)
		return -1;
	t = SEL_TRACK(PROJ_SEQ(proj));
	if (t >= 6 || !(snd = smp_sound_of((s32)t)) || !IS_SMP((u8)snd[38]))
		return -1;
	h = tok_of(snd);
	vt = *(u8 (***)(u32))b;
	if (!h || !vt[38](b))
		return 0;
	return smp_entry_hash(*(u32 *)(b + 640), i) == h;
}

/* the plug-in picks a sample for a track, and is told which sample each track names (notes/93). NRPN on the FX
 * channel, 14-bit values: 1:59 = hash bits 31..18, 1:60 = bits 17..4, 1:61 (MSB only, CC 6) = bits 3..0 << 3 | track
 * (0..5) and loads it, 1:62 = send every track's sample again. The firmware answers with the same 1:59..1:61 on the
 * FX channel whenever an SMP track's sample name changes (0 = none), one track per tick. */
static u32 nr_hi, nr_mid;
static volatile u32 nr_pend;                         /* 1 + track, the hash in nr_want */
static volatile u32 nr_want, nr_all;
static u32 nr_sent[6];                               /* hash last reported for each track */
static u8 nr_known;                                  /* bit t: nr_sent[t] is valid */
static u32 lk_sent[6];                               /* the locked sample last reported for each track (notes/131) */
static u8 lk_known = 0x3f;                            /* 0 = no lock is what the plug-in assumes */

#define OS_APP      ((u32 (*)(void))0x400cf866)
#define OS_MIDI     ((u32 (*)(u32))0x4000eb90)
#define OS_CC       ((u32 (*)(u32, u32, u32))0x40082800)

static volatile u32 pj_req, pj_load;                 /* the plug-in asked for the project list / to load slot pj_load - 1 */
static volatile u32 pj_how;                          /* how to load pj_load: 0 ask (1:70), 1 don't save (1:72), 2 save first (1:73) */

/* called by pol_nrpn (pol_hooks.S) for 1:59..1:79 (187..207), in the MIDI receive path: only notes it down. 1:62 also
 * asks the master EQ for its values, 1:63..1:65 are the EQ's (notes/101), 1:66, 1:70, 1:72 and 1:73 the projects'
 * (notes/109), 1:74..1:79 the arpeggiator's (notes/125 §9). */
s32 smp_nrpn(u32 n, u32 v)
{
	if (n >= 190 && n <= 193 && eq_nrpn)
		eq_nrpn(n, v);
	if ((n == 190 || n >= 202) && arp_nrpn)
		arp_nrpn(n, v);
	if (n == 194)
		pj_req = 1;
	else if (n == 198 || n == 200 || n == 201) {
		pj_how = n == 198 ? 0 : n - 199;
		pj_load = (v >> 7 & 0x7f) + 1;
	}
	if (n == 187)
		nr_hi = v & 0x3fff;
	else if (n == 188)
		nr_mid = v & 0x3fff;
	else if (n == 189) {
		u32 m = v >> 7 & 0x7f, t = m & 7;
		if (t < 6) {
			nr_want = nr_hi << 18 | nr_mid << 4 | m >> 3;
			nr_pend = t + 1;
		}
	} else if (n == 190)
		nr_all = 1;
	return 0;
}

/* UI task: the asked sample becomes the track's sample name ("SMP" + hash), which smp_tick then loads */
static void nr_apply(void)
{
	u32 p = nr_pend, h = nr_want, i;
	char *snd;
	if (!p)
		return;
	nr_pend = 0;
	if (!h || !(snd = smp_sound_of((s32)p - 1)) || !IS_SMP((u8)snd[38]))
		return;
	snd[4] = 'S';
	snd[5] = 'M';
	snd[6] = 'P';
	for (i = 0; i < 8; i++) {
		u32 c = h >> (28 - 4 * i) & 15;
		snd[7 + i] = (char)(c < 10 ? '0' + c : 'A' + c - 10);
	}
	for (i = 15; i < 20; i++)
		snd[i] = 0;
	smp_slot[p - 1].fail = 0;                        /* asked again: try again even if it failed before */
}

static s32 nr_send(u32 ch, u32 n, u32 v, s32 lsb)
{
	return (u8)OS_CC(ch, 99, 1) && (u8)OS_CC(ch, 98, n & 0x7f) && (u8)OS_CC(ch, 6, v >> 7 & 0x7f)
		&& (!lsb || (u8)OS_CC(ch, 38, v & 0x7f));
}

/* the FX channel as sc_trk (sidechain.c, notes/81 §2.7): settings data d = vt[10](m), d[30] = channel of track 6;
 * 16 = OFF or no project */
static u32 fx_ch(void)
{
	u32 m = OS_MIDI(OS_APP());
	volatile u32 *d = (volatile u32 *)((u32 (**)(u32))*(volatile u32 *)m)[10](m);
	return d ? d[30] : 16;
}

static void nr_report(void)
{
	u32 ch = fx_ch(), t;
	if (ch > 15)
		return;
	if (nr_all) {
		nr_all = 0;
		nr_known = 0;
		for (t = 0; t < 6; t++)                      /* 1:62: the plug-in clears its locks, the set ones go again */
			lk_sent[t] = 0;
		lk_known = 0x3f;
	}
	for (t = 0; t < 6; t++) {
		char *snd = smp_sound_of((s32)t);
		u32 h = snd && IS_SMP((u8)snd[38]) ? tok_of(snd) : 0;
		if (nr_known >> t & 1 && nr_sent[t] == h)
			continue;
		if (nr_send(ch, 187, h >> 18, 1) && nr_send(ch, 188, h >> 4, 1) && nr_send(ch, 189, (h & 15) << 10 | t << 7, 0)) {
			nr_sent[t] = h;
			nr_known |= (u8)(1 << t);
		}
		return;                                      /* one track per tick, a refused send is tried again */
	}
	/* the sample a locked note plays on each track (notes/131), 0 = none: 1:80 = hash bits 31..18, 1:81 = bits
	 * 17..4, 1:82 (MSB only) = bits 3..0 << 3 | track, as 1:59..1:61; sent when it changes (none = 0 is assumed at
	 * start and after 1:62), one track per tick */
	for (t = 0; t < 6; t++) {
		const struct slot *l = smp_lk_on[t];
		u32 h = l ? l->hash : 0;
		if (lk_known >> t & 1 && lk_sent[t] == h)
			continue;
		if (nr_send(ch, 208, h >> 18, 1) && nr_send(ch, 209, h >> 4, 1) && nr_send(ch, 210, (h & 15) << 10 | t << 7, 0)) {
			lk_sent[t] = h;
			lk_known |= (u8)(1 << t);
		}
		return;
	}
}

/* The plug-in's project list (notes/109). The OS keeps the 96 slots' names in RAM (the project manager's table:
 * 0x400d0a10() = the object, 0x4008c14a(o, slot) = the slot holds a project, 0x4008c25c(o, slot) = its name, both
 * under the table's lock, as the PROJECT menu's rows, 0x40037b4a). 1:66 from the plug-in: for each used slot, 1:67 =
 * slot (0..95), then 1:68 = one character of its name, at most 16; after the last slot, 1:69 = current slot + 1 (0 =
 * not saved in a slot, 0x4000f00e). 1:69 is sent again whenever the current slot changes (a project loaded on the
 * Cycles or by the plug-in). 1:70 from the plug-in = load that slot, as the PROJECT menu's LOAD does (0x4003abb0:
 * interactiveLoad(slot, empty callback, 1, 1), 0x4003a858), here in the UI task. All values on CC 6 only (MSB). */
#define PJ_MGR      ((u32 (*)(void))0x400d0a10)
#define PJ_USED     ((u8 (*)(u32, u32))0x4008c14a)
#define PJ_NAME     ((u32 (*)(u32, u32))0x4008c25c)      /* pointer in d0, as CUR_OBJ */
#define PJ_CUR      ((s32 (*)(u32))0x4000f00e)
#define PJ_LOAD     ((u32 (*)(s32, void *, u32, u32))0x4003a858)
#define PJ_SAVE     ((u32 (*)(s32, void *, u32, u32))0x40039d9a)   /* interactiveSave, the menu's SAVE (0x4003abd0) */
#define PJ_DIRTY    ((u8 (*)(u32))0x4000f040)            /* the project changed since it was loaded or saved (0x404e9b4e) */
#define PJ_WAIT     3000                             /* blocks (2 s) a save may take; then the load asks on the Cycles */
#define PJ_SLOTS    96
#define PJ_BURST    48                               /* NRPN sent per tick at most (the OS's MIDI out queue) */

static s32 pj_pos = -1, pj_ci = -1;                  /* list being sent: slot, character (-1: its 1:67 first) */
static s32 pj_cur = -2;                              /* current slot last reported (-2: none yet) */
static s32 pj_dirty = -1;                            /* changed flag last reported (-1: none yet) */
static s32 pj_after = -1;                            /* slot to load once the save is done (1:73), -1: none */
static u32 pj_since;                                 /* CLOCK when that save began */

static void pj_tick(void)
{
	u32 ch, o, k, fn[4];
	s32 cur, dirty;
	fn[0] = fn[1] = fn[2] = fn[3] = 0;               /* an empty std::function, as the menu passes */
	if (pj_after >= 0) {                             /* 1:73: the save is done (or taking too long): the load */
		u32 d = PJ_DIRTY(OS_APP());
		if (d && CLOCK - pj_since < PJ_WAIT)
			return;
		PJ_LOAD(pj_after, fn, 1, d);                 /* still changed (the save failed): asked on the Cycles */
		pj_after = -1;
		pj_cur = -2;
		pj_dirty = -1;
		return;
	}
	if (pj_load) {
		u32 s = pj_load - 1, how = pj_how;
		pj_load = 0;
		if (s < PJ_SLOTS) {
			/* 1:70 asks as the menu's LOAD does; 1:72 loads without asking to save (interactiveLoad's 4th argument:
			 * 0x4003a616); 1:73 saves the current project in its slot first (interactiveSave, no question for its own
			 * slot, 0x40039f96), then loads without asking; a project in no slot is asked about as with 1:70 */
			cur = PJ_CUR(OS_APP());
			if (how == 2 && cur >= 0 && PJ_DIRTY(OS_APP())) {
				PJ_SAVE(cur, fn, 1, 1);
				pj_after = (s32)s;
				pj_since = CLOCK;
				return;
			}
			PJ_LOAD((s32)s, fn, 1, how == 1 || (how == 2 && cur >= 0) ? 0 : 1);
			pj_cur = -2;                         /* report the slot again once loaded, even the same one */
			pj_dirty = -1;
		}
		return;
	}
	ch = fx_ch();
	if (ch > 15)
		return;
	if (pj_req) {
		pj_req = 0;
		pj_pos = 0;
		pj_ci = -1;
	}
	o = PJ_MGR();
	cur = PJ_CUR(OS_APP());
	dirty = PJ_DIRTY(OS_APP()) ? 1 : 0;
	for (k = 0; pj_pos >= 0 && k < PJ_BURST; ) {
		if (pj_pos >= PJ_SLOTS) {
			if (!nr_send(ch, 199, (u32)dirty << 7, 0) || !nr_send(ch, 197, (u32)(cur + 1) << 7, 0))
				return;
			pj_dirty = dirty;
			pj_pos = -1;
			pj_cur = cur;
			return;
		}
		if (pj_ci < 0) {
			if (!PJ_USED(o, (u32)pj_pos)) {
				pj_pos++;
				continue;
			}
			if (!nr_send(ch, 195, (u32)pj_pos << 7, 0))
				return;
			pj_ci = 0;
		} else {
			u32 c = pj_ci < 16 ? ((const u8 *)PJ_NAME(o, (u32)pj_pos))[pj_ci] : 0;
			if (!c) {
				pj_pos++;
				pj_ci = -1;
				continue;
			}
			if (!nr_send(ch, 196, (c & 0x7f) << 7, 0))
				return;
			pj_ci++;
		}
		k++;
	}
	if (pj_pos < 0 && (cur != pj_cur || dirty != pj_dirty) && nr_send(ch, 199, (u32)dirty << 7, 0) &&
	    nr_send(ch, 197, (u32)(cur + 1) << 7, 0)) {
		pj_cur = cur;
		pj_dirty = dirty;
	}
}
