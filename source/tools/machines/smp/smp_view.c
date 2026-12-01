/*
 * Sample screen of SAMPLER, GRANULAR and WAVETABLE (m_reilly, 28/10/2026, notes/91): on the main screen, a track whose
 * machine plays the track's sample shows that sample instead of the machine picture.
 *   SAMPLER    the waveform; a Start bar and an End bar, the Loop Start mark in LOOP and PING, the
 *              part that does not play drawn dotted, the play position while a note sounds
 *   GRANULAR   the waveform; the scan position, the Spray spread as a bracket, a mark under each grain that sounds
 *   WAVETABLE  the frame that plays (one cycle, 2048 samples) as Warp reads it, where it sits among the frames, Env
 *              as an arrow
 * Under it the track, the knob values, the length of the sample; on the right edge a bar for the track's level.
 * Idea from AveyCole's Supermodel (its Sample Wizard home screen: min/max columns kept in a cache, drawn by the screen
 * only); none of its code (it has no license): written here, MIT (see README.md).
 *
 * Cost: nothing in the audio interrupt. The screen code (UI task) reads the sample only when the sample changes:
 * 122 columns x 32 points; WAVETABLE reads its frame (2 048 samples) at each redraw. While a voice of these machines
 * sounds, smp_tick (called from cpu-monitor's clock) asks for a redraw every 64 audio blocks (23 Hz), so the play
 * and grain marks move (the voice of the shown track is asked at each tick).
 *
 * Hook: the epilogue of MainScreenView::draw (0x4001b84e : movem.l -64(fp),d2-d7/a2-a5 ; unlk fp ; rts), reached
 * after the stock drawing and also by its early exit (a value window open): jmp sv_epi, which draws, then does the
 * same epilogue. level-pan-values wraps the same function from its entry: its numbers stay drawn over this screen.
 * Bitmap: +12 words per column, +16 data; pixel (x, y) = bit 31 - (y & 31) of word x * step + y / 32, y = 0 at the
 * bottom (notes/44 §2).
 */
typedef signed char s8;
typedef unsigned char u8;
typedef short s16;
typedef unsigned short u16;
typedef int s32;
typedef unsigned int u32;
#include "smp_region.h"

/* the OS (functions that return pointers: declared u32, the result is in d0) */
#define UISTATES    ((u32 (*)(void))0x400cf9a8)
#define UI_FLAG(a)  ((u8 (*)(u32))(a))               /* 0x4006b704 value window, 0x4006b736 trig held, 0x4006bb18 */
#define CUR_PROJ    ((u32 (*)(void))0x400cf866)
#define PROJ_SEQ    ((u32 (*)(u32))0x4000eb90)
#define PROJ_KIT    ((u32 (*)(u32))0x4000eb9c)
#define SEL_TRACK   ((u32 (*)(u32))0x40012412)
#define TRACK_OBJ   ((u32 (*)(u32, u32))0x400097f0)  /* (kit side of the project, track): its sequencer object */
#define TRACK_LEVEL ((u32 (*)(u32, u32))0x40009c5a)
#define FILL_RECT   ((void (*)(u32, s32, s32, s32, s32, s32))0x40070dea)
#define TEXT        ((void (*)(u32, u32, s32, s32, u32, const char *, ...))0x40071a04)
#define SPRINTF     ((int (*)(char *, const char *, ...))0x40000e6e)
#define NEEDS_REDRAW ((void (*)(u32))0x40076082)
#define FONT        0x40ea14cc                       /* the small font (6 points a character) */
#define TITLE_Y     55          /* title and length: rows 55..63 (at 56 the top row fell off the screen, notes/102) */
#define CLOCK       (*(volatile u32 *)0x8000184c)    /* audio blocks */
#define VIEW_SUB    284                              /* MainScreenView + 284: another page over it (stock: own draw) */
#define KEY_HELD    ((u8 (*)(u32))0x4007faf4)        /* a key held (logical code, FUNC = 1) */
#define K_FUNC      1
#define UI_REC      0x40a71754                       /* the descriptors' interface objects (100 bytes; 51.. SNARE) */

struct slot {                                        /* smp.c */
	const s16 *pcm;
	volatile s32 n;
	u32 hash;
	u32 fail;
};
extern struct slot smp_slot[6];
char *smp_sound_of(s32 t);
extern s8 smp_err[6];
u32 tok_of(const char *snd);
s32 smp_peek(s32 t, s32 *lo, s32 *hi, s32 *lp);
s32 gran_peek(s32 t, s32 *g);
s32 wave_peek(s32 t);

#define X0      3                                    /* waveform: columns X0 .. X0 + W - 1 */
#define W       122
#define YC      32                                   /* its centre line, and half its height */
#define H       18
#define FRAME   2048                                 /* wave.c */
#define NG      8                                    /* gran.c */

static s16 cmin[W], cmax[W];                         /* the cache: one sample's columns */
/* the descriptors of the knobs whose value window the screen replaces (gen_md_combos sets them, -1 = none) */
static const s16 *c_pcm;
static s32 c_n;
static u32 c_hash;
static s32 c_peak;
static u32 sv_view, sv_live;                         /* for sv_tick: the screen, a voice sounded at its last draw */
static s32 sv_t, sv_m;                               /* the track and machine it shows */
static u32 sv_shown;                                 /* the last draw was ours (a sample machine on the track) */

static inline s32 clamp(s32 x, s32 lo, s32 hi) { return x < lo ? lo : (x > hi ? hi : x); }

/* The zoom (m_reilly, 19/11/2026, notes/122): FUNC + COLOR (Start) or FUNC + SHAPE (End) on SAMPLER turn that knob in 1/64
 * steps, and while FUNC stays held the screen shows only the samples around it: vwn samples from vw0 across the W
 * columns (vwn = 0: the whole sample). sv_zk: 0 Start, 1 End, the one turned last. */
static s32 vw0, vwn;
u32 sv_zoom, sv_zk;                                  /* exported for the proof (test_smp_view.py) */

static void pixel(u32 bmp, s32 x, s32 y)
{
	u32 *d = *(u32 **)(bmp + 16), st = *(u32 *)(bmp + 12);
	if (x >= 0 && x < 128 && y >= 0 && y < 64)
		d[(u32)x * st + ((u32)y >> 5)] |= 1u << (31 - (y & 31));
}

static void vline(u32 bmp, s32 x, s32 y0, s32 y1, s32 dots)
{
	s32 y;
	for (y = y0; y <= y1; y++)
		if (!dots || !((x + y) & 1))
			pixel(bmp, x, y);
}

static void hline(u32 bmp, s32 x0, s32 x1, s32 y)
{
	s32 x;
	for (x = x0; x <= x1; x++)
		pixel(bmp, x, y);
}

/* min / max of n samples from p, at most 32 points (the sample is never read whole) */
static void span(const s16 *p, s32 n, s16 *lo, s16 *hi)
{
	s32 st = n > 32 ? n / 32 : 1, i, a = 0x7fff, b = -0x8000;
	for (i = 0; i < n; i += st) {
		s32 v = p[i];
		a = v < a ? v : a;
		b = v > b ? v : b;
	}
	*lo = (s16)a;
	*hi = (s16)b;
}

/* columns of n samples at p (n >= 1), and their peak (at least 1) */
static s32 columns(const s16 *p, s32 n, s16 *lo, s16 *hi)
{
	s32 c, pk = 1;
	for (c = 0; c < W; c++) {
		s32 a = (s32)(((u32)n * (u32)c) / W), b = (s32)(((u32)n * (u32)(c + 1)) / W);
		if (b <= a)
			b = a + 1;
		if (b > n)
			b = n, a = n - 1;
		span(p + a, b - a, &lo[c], &hi[c]);
		pk = -lo[c] > pk ? -lo[c] : pk;
		pk = hi[c] > pk ? hi[c] : pk;
	}
	return pk;
}

/* the column of sample position s in a sample of n */
static s32 colx(s32 s, s32 n)
{
	if (vwn) {                                       /* zoomed: before the window -1, after it X0 + W */
		s32 d = s - vw0;
		if (d < 0)
			return -1;
		if (d >= vwn)
			return X0 + W;
		return X0 + (s32)(((u32)d * W) / (u32)vwn);
	}
	return X0 + clamp((s32)(((u32)clamp(s, 0, n) * W) / (u32)n), 0, W - 1);
}

/* the columns lo..hi, each from its min to its max; outside [a, b) dotted */
static void wave(u32 bmp, const s16 *lo, const s16 *hi, s32 pk, s32 a, s32 b)
{
	s32 c;
	for (c = 0; c < W; c++) {
		s32 y0 = YC + lo[c] * H / pk, y1 = YC + hi[c] * H / pk;
		vline(bmp, X0 + c, y0, y1 > y0 ? y1 : y0, X0 + c < a || X0 + c >= b);
	}
	for (c = 0; c < W; c += 4)                       /* the zero line, dotted */
		pixel(bmp, X0 + c, YC);
}

/* a bar from y 13 to 53 with a flag at the top, towards the inside (dir +1 right, -1 left); the texts take rows 0..9
 * and 56..63 */
static void bar(u32 bmp, s32 x, s32 dir, s32 dots)
{
	if (x < X0 || x >= X0 + W)                       /* outside the zoom window */
		return;
	vline(bmp, x, 13, 53, dots);
	hline(bmp, dir > 0 ? x : x - 3, dir > 0 ? x + 3 : x, 53);
	hline(bmp, dir > 0 ? x : x - 2, dir > 0 ? x + 2 : x, 52);
}

/* a mark under the waveform (a small triangle pointing up) */
static void mark(u32 bmp, s32 x, s32 y)
{
	hline(bmp, x - 2, x + 2, y);
	hline(bmp, x - 1, x + 1, y + 1);
	pixel(bmp, x, y + 2);
}

/* a 3 x 5 font of our own for the knob values (the OS's small font is 6 points a character: they would not fit);
 * rows top to bottom, 3 bits each (4 = left) */
static const char tf_chars[] = "0123456789POSIZDENRC%WF/";
static const u16 tf_bits[] = {
	075557, 026227, 071747, 071717, 055711, 074717, 074757, 071111, 075757, 075717,
	075744, 025552, 034216, 072227, 071247, 065556, 074647, 065555, 065655, 034443, 051245,
	055775, 074644, 011244,
};

/* text s at (x, y) = its bottom left, 4 points a character */
static void tiny(u32 bmp, s32 x, s32 y, const char *s)
{
	for (; *s; s++, x += 4) {
		s32 c, r, i;
		for (c = 0; tf_chars[c] && tf_chars[c] != *s; c++)
			;
		if (!tf_chars[c])
			continue;
		for (r = 0; r < 5; r++)
			for (i = 0; i < 3; i++)
				if (tf_bits[c] >> ((4 - r) * 3 + (2 - i)) & 1)
					pixel(bmp, x + i, y + 4 - r);
	}
}

static const char *const mode_name[SMP_MODES] = { "FWD", "REV", "LOOP", "PING", "SLIDE", "SL.REV" };

/* an 8.8 knob value as text: "40", or "40.50" with a fine part (hundredths of a step) */
static void kv(char *d, s32 v)
{
	if (v & 255)
		SPRINTF(d, "%d.%02d", (int)(v >> 8), (int)(((v & 255) * 100) >> 8));
	else
		SPRINTF(d, "%d", (int)(v >> 8));
}

/* A trig held (p-lock, notes/116): the first held step, from UIStates + 348 / + 352 (the 64-bit mask that
 * 0x4006be48 walks for the MACHINES screen; + 352 holds steps 0..31), else -1 */
static s32 held_step(u32 ui)
{
	u32 hi = *(const u32 *)(ui + 348), lo = *(const u32 *)(ui + 352);
	s32 i;
	for (i = 0; i < 64; i++)
		if ((i < 32 ? lo >> i : hi >> (i - 32)) & 1)
			return i;
	return -1;
}

/* the lock of descriptor desc on that step of the track's sequencer object, -1 if none (its vtable + 36, as the
 * MACHINES screen reads a machine lock at 0x400a1ec6); the value is 8.8 like the sound's knobs */
static s32 lock_of(u32 trk, s32 desc, s32 step)
{
	s32 (*const *vt)(u32, s32, s32) = *(s32 (*const **)(u32, s32, s32))trk;
	return vt[9](trk, desc, step);
}

/* 0: not a sample machine on the selected track (the stock screen stays) */
static int draw(u32 view, u32 bmp)
{
	u32 ui = UISTATES(), proj, t, lv;
	const char *snd;
	const struct slot *sl;
	const s16 *pcm;
	s32 m, n, x, k, lo, hi, lp, at, held;
	char s[32];

	if (*(u32 *)(view + VIEW_SUB) || (ui && (UI_FLAG(0x4006b704)(ui) || UI_FLAG(0x4006bb18)(ui))))
		return 0;
	held = ui && UI_FLAG(0x4006b736)(ui);
	proj = CUR_PROJ();
	if (!proj)
		return 0;
	t = SEL_TRACK(PROJ_SEQ(proj));
	if (t >= 6 || !(snd = smp_sound_of((s32)t)))
		return 0;
	m = (u8)snd[38];
	if (m != SMP_MACHINE && m != GRAN_MACHINE && m != WAVE_MACHINE)
		return 0;
	if (held && m != SMP_MACHINE)                    /* a trig held: only SAMPLER shows its locks (notes/116) */
		return 0;
#define K(o) clamp(*(const s16 *)(snd + 20 + (o)) >> 8, 0, 127)   /* the sound's knob at p + o (8.8) */

	FILL_RECT(bmp, 0, 0, 127, 63, 0);
	sl = &smp_slot[t];
	n = sl->n;
	pcm = sl->pcm;
	SPRINTF(s, "T%d %s", (int)t + 1, m == SMP_MACHINE ? "SAMPLER" : (m == GRAN_MACHINE ? "GRANULAR" : "WAVETABLE"));
	TEXT(bmp, FONT, 1, TITLE_Y, 0x10, "%s", s);
	lv = TRACK_LEVEL(PROJ_KIT(proj), t) & 255;       /* the level: a bar on the right edge */
	lv = lv > 127 ? 127 : lv;
	FILL_RECT(bmp, 126, 0, 127, (s32)(lv * 63 / 127), 1);
	sv_view = view;
	sv_t = (s32)t;
	sv_m = m;
	sv_live = 0;
	if (n <= 0 || !pcm) {
		/* LOADING only while the sound names a sample that has not been tried yet (smp_tick loads it within
		 * ~43 ms); a failed one says why; no sample: how to pick one (notes/116) */
		u32 h = tok_of(snd);
		const char *a = "LOADING", *b = 0;
		if (!h) {
			a = "NO SAMPLE";
			b = "FUNC+MACHINES: PICK";
		} else if (sl->fail == h) {
			a = smp_err[t] == -4 ? "NOT A SAMPLE" : (smp_err[t] == -3 ? "READ ERROR" : "NOT FOUND");
			b = "FUNC+MACHINES: PICK";
		}
		TEXT(bmp, FONT, 62, b ? 38 : 30, 0x12, "%s", a);
		if (b)
			TEXT(bmp, FONT, 62, 26, 0x12, "%s", b);
		return 1;
	}
	SPRINTF(s, "%d.%02ds", (int)(n / 48000), (int)(n % 48000 / 480));
	TEXT(bmp, FONT, 124, TITLE_Y, 0x14, "%s", s);

	if (m == WAVE_MACHINE) {                         /* the frame that plays, warped as it plays, and its place */
		s16 lo_[W], hi_[W];
		s32 f = n < FRAME ? n : FRAME, nf = n / f, fp = wave_peek((s32)t), pk, c, m8, ln, amt = K(0x1a);
		const s16 *fr;
		if (fp < 0)
			fp = (K(0x16) * (nf - 1) * 256) / 127;
		else
			sv_live = 1;
		fp = clamp(fp, 0, (nf - 1) * 256);
		fr = pcm + (fp >> 8) * f;
		m8 = 256 + (K(0x18) * 768) / 127;            /* Warp: the frame read 1 .. 4 times per period (wave.c) */
		ln = (s32)(((u32)f * (u32)m8) / (256u * W));
		ln = ln < 1 ? 1 : ln;
		for (c = 0, pk = 1; c < W; c++) {
			s32 p0 = (s32)((((u32)f * (u32)m8 / 256u) * (u32)c / W) % (u32)f);
			span(fr + p0, ln < f - p0 ? ln : f - p0, &lo_[c], &hi_[c]);
			pk = -lo_[c] > pk ? -lo_[c] : pk;
			pk = hi_[c] > pk ? hi_[c] : pk;
		}
		wave(bmp, lo_, hi_, pk, 0, 128);
		hline(bmp, X0, X0 + W - 1, 11);
		x = nf > 1 ? X0 + (fp * (W - 1)) / ((nf - 1) * 256) : X0;
		FILL_RECT(bmp, x - 1, 10, x + 1, 12, 1);
		if (amt) {                                   /* Env: how far each trig moves the position, an arrow */
			s32 l = 2 + amt * (W - 1) / 127;
			hline(bmp, x, x + l, 8);
			vline(bmp, x + l - 1, 7, 9, 0);
		}
		SPRINTF(s, "PO%d WP%d EN%d ES%d F%d/%d", (int)K(0x16), (int)K(0x18), (int)amt, (int)K(0x1c),
			(int)(fp >> 8) + 1, (int)nf);
		tiny(bmp, 1, 1, s);
		return 1;
	}

	if (c_pcm != pcm || c_n != n || c_hash != sl->hash) {   /* a new sample: its columns, once */
		c_peak = columns(pcm, n, cmin, cmax);
		c_pcm = pcm;
		c_n = n;
		c_hash = sl->hash;
	}

	if (m == SMP_MACHINE) {                          /* Start, End, Loop Start from the knobs, as note_on */
		/* Start and End in 8.8: the low byte is the fine part (FUNC + COLOR / SHAPE, notes/122) */
		s32 st = clamp(*(const s16 *)(snd + 20 + 0x16), 0, 0x7fff), en = clamp(*(const s16 *)(snd + 20 + 0x18), 0, 0x7fff);
		s32 mode = clamp(K(0x1a), 0, SMP_MODES - 1), a, b, l, lk = 0, zoom, zx;
		char t1[12], t2[12];
		if (held) {                              /* a trig held: its locks of Start, End, Mode (notes/116) */
			s32 step = held_step(ui), v;
			u32 trk = step >= 0 ? TRACK_OBJ(PROJ_KIT(proj), t) : 0;
			if (trk && SV_D0 >= 0) {
				if ((v = lock_of(trk, SV_D0, step)) != -1)
					st = clamp(v, 0, 0x7fff), lk = 1;
				if ((v = lock_of(trk, SV_D1, step)) != -1)
					en = clamp(v, 0, 0x7fff), lk = 1;
				if ((v = lock_of(trk, SV_D0 + 2, step)) != -1)
					mode = clamp(v >> 8, 0, SMP_MODES - 1), lk = 1;
			}
		}
		/* the bars follow the knobs, also while a note sounds (m_reilly, 28/10: with the note's own bounds, a
		 * turn showed only at the next trig); the play mark stays the note's */
		at = smp_peek((s32)t, &a, &b, &l);
		if (at >= 0 && b <= n)
			sv_live = 1;
		else
			at = -1;
		smp_region(n, st, en, K(0x34), mode, &lo, &hi, &lp);                /* as the voice (smp.c) */
		zoom = sv_zoom && KEY_HELD(K_FUNC);
		sv_zoom = (u32)zoom;
		if (zoom) {                              /* FUNC held after FUNC + COLOR / SHAPE: around that bar */
			s16 zmin[W], zmax[W];
			s32 c0 = sv_zk ? hi : lo, pk;
			vwn = n >> 6;                        /* two steps of the knob */
			if (vwn < 2400)                      /* at least 50 ms */
				vwn = 2400;
			if (vwn > n)
				vwn = n;
			vw0 = clamp(c0 - vwn / 4, 0, n - vwn);
			pk = columns(pcm + vw0, vwn, zmin, zmax);
			wave(bmp, zmin, zmax, pk, colx(lo, n), colx(hi, n) + 1);
			zx = c0;
		} else {
			wave(bmp, cmin, cmax, c_peak, colx(lo, n), colx(hi, n) + 1);
			zx = -1;
		}
		bar(bmp, colx(lo, n), 1, 0);
		bar(bmp, colx(hi, n), -1, 0);
		if (mode == SMP_SLIDE_REV)                   /* the backward loop starts at the mirror of Loop Start */
			lp = lp > lo ? smp_rev_top(lo, hi, lp) : lo;
		if (mode >= 2 && lp > lo && (x = colx(lp, n)) >= X0 && x < X0 + W)
			vline(bmp, x, 13, 53, 1);
		if (at >= 0 && (x = colx(at, n)) >= X0 && x < X0 + W)
			mark(bmp, x, 10);
		vwn = 0;
		kv(t1, st);
		if (zx >= 0) {                           /* the zoomed bar's value, and where it is in the sample */
			kv(t2, sv_zk ? en : st);
			SPRINTF(s, "%sZOOM %s%s %s", lk ? "LK " : "", sv_zk ? (mode >= SMP_SLIDE ? "LEN" : "END") : "ST", t2,
				mode_name[mode]);
			FILL_RECT(bmp, 70, TITLE_Y, 125, 63, 0);
			SPRINTF(t2, "@%d.%03ds", (int)(zx / 48000), (int)(zx % 48000 / 48));
			TEXT(bmp, FONT, 124, TITLE_Y, 0x14, "%s", t2);
		} else
			SPRINTF(s, mode >= SMP_SLIDE ? "%sST%s LEN%d %s" : "%sST%s END%d %s", lk ? "LK " : "", t1,
				(int)(en >> 8), mode_name[mode]);
		TEXT(bmp, FONT, 1, 0, 0x10, "%s", s);
		return 1;
	}

	/* GRANULAR: the position, Spray's spread (+- n/4 at 127, gran.c) as a bracket, Scan as an arrow (its speed),
	 * the grains: those that sound, or while silent a preview of Density (1 .. 8 marks across the spread) */
	{
		s32 g[NG], sp = (s32)(((u32)n * (u32)K(0x1c)) >> 9), a, b, live;
		at = gran_peek((s32)t, g);
		live = at >= 0;
		if (!live)
			at = (s32)(((u32)n * (u32)K(0x16)) >> 7);
		else
			sv_live = 1;
		wave(bmp, cmin, cmax, c_peak, 0, 128);
		x = colx(at, n);
		vline(bmp, x, 13, TITLE_Y - 2, 0);
		a = colx(at - sp, n);
		b = colx(at + sp, n);
		if (b > a) {                                 /* the bracket, under the title */
			hline(bmp, a, b, TITLE_Y - 2);
			vline(bmp, a, TITLE_Y - 5, TITLE_Y - 2, 0);
			vline(bmp, b, TITLE_Y - 5, TITLE_Y - 2, 0);
		}
		k = K(0x34);                                 /* Scan (extra 2): an arrow, longer = faster */
		if (k) {
			s32 l = 3 + k * 36 / 127;
			hline(bmp, x, x + l, 48);
			vline(bmp, x + l - 1, 47, 49, 0);
			vline(bmp, x + l - 2, 46, 50, 0);
		}
		if (live) {
			for (k = 0; k < NG; k++)
				if (g[k] >= 0)
					mark(bmp, colx(g[k] < n ? g[k] : n - 1, n), 10);
		} else {
			s32 c = 1 + K(0x1a) * 7 / 127, w = b - a < 6 * c ? 6 * c : b - a;
			for (k = 0; k < c; k++)
				mark(bmp, x - w / 2 + (2 * k + 1) * w / (2 * c), 10);
		}
		SPRINTF(s, "PO%d SZ%d DE%d SP%d SC%d", (int)K(0x16), (int)K(0x18), (int)K(0x1a), (int)K(0x1c), (int)K(0x34));
		tiny(bmp, 1, 1, s);
	}
	return 1;
#undef K
}

void sv_draw(u32 view, u32 bmp);
void sv_draw(u32 view, u32 bmp)
{
	u32 ui = UISTATES();
	if (ui && UI_FLAG(0x4006b704)(ui))               /* a value window over the screen: what is under it stays known */
		return;
	sv_shown = (u32)draw(view, bmp);
	if (!sv_shown && sv_view == view)
		sv_live = 0;
}

/* The value window (m_reilly, 28/10/2026): SAMPLER Start and End, GRANULAR Position, Spray, Density and Scan, WAVETABLE
 * Position, Warp, Env and Env Speed open none while this screen
 * is up; their lines on the waveform move instead. Called in place of the OS's UIStates::setValueWindow (0x4006b71c,
 * UIStates + 88 = the descriptor shown, 0 = none) by the knob handler of the parameter page (0x4001f6fa) and its
 * repeat (0x4001f0a6). The knob's turn itself is untouched (the handler keeps its descriptor in d3). */
#define SET_WINDOW ((void (*)(u32, s32))0x4006b71c)
/* The trig menu over the waveform (m_reilly, 19/11/2026, notes/121). Holding a trig, the OS draws its trig menu
 * (NoteVelocityView, draw 0x400299de: NOTE / VEL / LEN) over the left half of the screen, x 0..63, which hid half of the
 * waveform while setting a locked Start or End. Turning SAMPLER Start or End with a trig held now hides the menu: the
 * whole waveform shows with that trig's locked bars. The menu comes back as soon as something in it changes (DATA
 * pressed: its row, view + 104; DATA turned: its texts NOTE / VEL / LEN, view + 144 .. + 167), or the held trigs
 * change, or no trig is held. */
#define NV_SEL  104
#define NV_TXT  144
#define NV_LEN  24
static u32 nv_hide, nv_ok, nv_view, nv_mask[2];
static u8 nv_snap[4 + NV_LEN];

static void nv_read(u32 view, u8 *d)
{
	const u8 *a = (const u8 *)(view + NV_SEL), *b = (const u8 *)(view + NV_TXT);
	s32 i;
	for (i = 0; i < 4; i++)
		d[i] = a[i];
	for (i = 0; i < NV_LEN; i++)
		d[4 + i] = b[i];
}

/* from nv_ent, before the menu's own drawing: 1 = skip it (the waveform stays whole) */
u32 nv_skip(u32 view);
u32 nv_skip(u32 view)
{
	u32 ui = UISTATES();
	u8 now[4 + NV_LEN];
	s32 i;
	nv_view = view;
	if (!nv_hide)
		return 0;
	if (!ui || !UI_FLAG(0x4006b736)(ui) || !sv_shown || sv_m != SMP_MACHINE || *(const u32 *)(ui + 348) != nv_mask[0]
	    || *(const u32 *)(ui + 352) != nv_mask[1]) {
		nv_hide = 0;
		return 0;
	}
	nv_read(view, now);
	if (!nv_ok) {                                    /* the first hidden draw: what the menu holds now */
		for (i = 0; i < 4 + NV_LEN; i++)
			nv_snap[i] = now[i];
		nv_ok = 1;
		return 1;
	}
	for (i = 0; i < 4 + NV_LEN; i++)
		if (now[i] != nv_snap[i]) {              /* DATA pressed or turned: the menu again */
			nv_hide = 0;
			return 0;
		}
	return 1;
}

void sv_win(u32 ui, s32 desc);
void sv_win(u32 ui, s32 desc)
{
	/* the main screen redraws only on a change: no "drawn lately" test here (it kept the window on the machine) */
	if ((desc == SV_D0 || desc == SV_D1 || desc == SV_D2 || desc == SV_D3 || desc == SV_D4 || desc == SV_D5
	     || desc == SV_D6 || desc == SV_D7 || desc == SV_D8 || desc == SV_D9) && sv_shown && sv_view
	    && !*(u32 *)(sv_view + VIEW_SUB) && !UI_FLAG(0x4006bb18)(ui)
	    && (!UI_FLAG(0x4006b736)(ui) || ((desc == SV_D0 || desc == SV_D1) && sv_m == SMP_MACHINE))) {
		/* a trig held (p-lock): SAMPLER Start / End only, drawn locked on the waveform (notes/116) */
		SET_WINDOW(ui, 0);                       /* closes another knob's window too */
		if ((desc == SV_D0 || desc == SV_D1) && sv_m == SMP_MACHINE && KEY_HELD(K_FUNC)) {
			sv_zoom = 1;                     /* FUNC + COLOR / SHAPE: the zoom while FUNC stays held */
			sv_zk = desc == SV_D1;
		}
		if (UI_FLAG(0x4006b736)(ui)) {           /* the trig menu steps aside (notes/121) */
			nv_hide = 1;
			nv_ok = 0;
			nv_mask[0] = *(const u32 *)(ui + 348);
			nv_mask[1] = *(const u32 *)(ui + 352);
			if (nv_view)
				NEEDS_REDRAW(nv_view);
		}
		NEEDS_REDRAW(sv_view);                   /* drawn after the turn: the handler writes the value first */
		return;
	}
	SET_WINDOW(ui, desc);
}

/* from smp_tick (cpu-monitor's clock, UI task): while the screen shows a sample machine and its voice on that track
 * sounds (and once after it stops), a redraw every 64 audio blocks so the play and grain marks move. The main screen
 * redraws only on a change, so the voice is asked here, not at the last draw. Another screen up: the request only
 * sets the main screen's flag. */
static u32 sv_last;
void sv_tick(void);
void sv_tick(void)
{
	u32 c = CLOCK;
	s32 a, b, l, g[NG], on;
	if (sv_zoom && sv_shown && sv_view && !KEY_HELD(K_FUNC)) {   /* FUNC let go: back to the whole sample */
		sv_zoom = 0;
		NEEDS_REDRAW(sv_view);
	}
	if (!sv_shown || !sv_view || c - sv_last < 64)
		return;
	sv_last = c;
	on = sv_m == SMP_MACHINE ? smp_peek(sv_t, &a, &b, &l) >= 0
	   : sv_m == GRAN_MACHINE ? gran_peek(sv_t, g) >= 0 : wave_peek(sv_t) >= 0;
	if (on || sv_live)
		NEEDS_REDRAW(sv_view);
}

/* FUNC + COLOR / SHAPE on SAMPLER (notes/122): Start and End get their own interface objects, copies of SNARE's COLOR
 * and SHAPE (what they used until now, map_state of gen_syntakt_engines), whose FUNC turn (+0x50, the invoker of a
 * std::function: (functor, value, delta, min, max, default), notes/55 §8) moves the value by 1/64 step per click
 * instead of SNARE's own rule. The OS bounds and writes the result (0x4000b274), into the sound or the trig's lock. */
u32 sf_step(void *fn, s32 v, s32 d, s32 lo, s32 hi, s32 def);
u32 sf_step(void *fn, s32 v, s32 d, s32 lo, s32 hi, s32 def)
{
	(void)fn;
	(void)def;
	if (d >= 256 || d <= -256)                       /* a delta in whole steps (8.8): its clicks */
		d /= 256;
	v += d * 4;                                      /* 4 / 256 = 1/64 step per click; the OS's acceleration stays */
	return (u32)clamp(v, lo, hi);
}

static u32 sf_obj[2][25];
static u8 sf_ready[2];
u32 sf_state_at(s32 desc);
u32 sf_state_at(s32 desc)
{
	s32 k = desc == SV_D1, i;
	if (!sf_ready[k]) {                              /* built at the first call, after the OS's (0x400de244) */
		const u32 *o = (const u32 *)(UI_REC + 100 * (51 + k));
		for (i = 0; i < 25; i++)
			sf_obj[k][i] = o[i];
		sf_obj[k][0x50 / 4] = (u32)sf_step;
		sf_ready[k] = 1;
	}
	return (u32)sf_obj[k];
}

__asm__(
"	.text\n"
/* state_connect for Start and End: the value's text in the buffer 0x40a71500, by our object's text function (+0x14),
 * called by 0x400ddf60 (fn, value, buffer), as ln_state_connect (list_names.c) */
"	.globl	sf_state_connect\n"
"sf_state_connect:\n"
"	move.l	4(%sp), -(%sp)\n"
"	jsr	sf_state_at\n"
"	addq.l	#4, %sp\n"
"	addi.l	#0x14, %d0\n"
"	pea	0x40a71500\n"
"	move.l	12(%sp), -(%sp)\n"
"	move.l	%d0, -(%sp)\n"
"	jsr	0x400ddf60\n"
"	lea	12(%sp), %sp\n"
"	move.l	#0x40a71500, %d0\n"
"	rts\n"
);

__asm__(
"	.text\n"
"	.globl	sv_epi\n"
/* 0x4001b84e : jmp sv_epi. The stock drawing is done; draw(this, bitmap) of the frame, then its epilogue */
"sv_epi:\n"
"	move.l	12(%fp), -(%sp)\n"
"	move.l	8(%fp), -(%sp)\n"
"	jsr	sv_draw\n"
"	addq.l	#8, %sp\n"
"	movem.l	-64(%fp), %d2-%d7/%a2-%a5\n"
"	unlk	%fp\n"
"	rts\n"
/* 0x400299de : jmp nv_ent (6 bytes over lea -40(sp),sp ; movem.l d2-d4/a2-a6,(sp)). nv_skip(this): 1 -> nothing drawn,
 * else the menu's own prologue, then back into its body */
"	.globl	nv_ent\n"
"nv_ent:\n"
"	move.l	4(%sp), -(%sp)\n"
"	jsr	nv_skip\n"
"	addq.l	#4, %sp\n"
"	tst.l	%d0\n"
"	bne.s	1f\n"
"	lea	-40(%sp), %sp\n"
"	movem.l	%d2-%d4/%a2-%a6, (%sp)\n"
"	jmp	0x400299e6\n"
"1:	rts\n"
);
