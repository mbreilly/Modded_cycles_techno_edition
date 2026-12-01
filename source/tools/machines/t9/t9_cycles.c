/*
 * T9 on the Model:Cycles (OS 1.13): the six stock machines' update/render entries point here. KICK BD, SNARE SD,
 * METAL hats, PERC RS/CP, TONE toms, CHORD cymbals.
 *
 * Voice-loop contract (Modded-Cycles notes/14): update(pmod, v, p) then render(out, v), once a
 * block of 32 frames at 48 kHz. pmod = the trig's note (semitones << 16); v = the Cycles voice (0x31c bytes);
 * p = the track's parameters (8.8 words: +0x14 PITCH, +0x16 COLOR, +0x18 SHAPE, +0x1a SWEEP, +0x1c CONTOUR,
 * +0x1e PUNCH, +0x22 FINE, +0x24 DECAY); v+0x38: a trig this block; out: 32 x int32 (Q31).
 *
 * The 909 voices make their own envelopes, so the stock amp chain (AMP_ENV/VCA/PUNCH) is not called: DECAY is
 * each voice's own decay, PUNCH is the 909's accent (t9.h), GATE does nothing. State: one t9_voice a track, set
 * up on the first note after a machine change (mark at v+0x2c, cleared by the voice reset 0x400a7ab8).
 *
 * Modded Cycles changes (23/10/2026): the four extra knobs (MACHINES held + PITCH/DECAY/COLOR/SHAPE) arrive as
 * 8.8 words at p+0x30..0x36 and go to t9_knobs.x[0..3] (0 = the voices as before, bit for bit).
 */
#include <stdint.h>
#include "t9.h"

typedef int32_t s32;
typedef uint32_t u32;

#define CYC_VOICE0  0x42308828
#define CYC_VSTRIDE 0x31c
#define MARK_OFF    0x2c
#define MARK        0x54393039                       /* 'T909' */

#define V32(o)      (*(s32 *)(v + (o)))
#define P16(o)      (*(const int16_t *)(p + (o)))

static struct t9_voice voices[6];

static inline struct t9_voice *voice_of(const char *v)
{
	return &voices[((u32)v - CYC_VOICE0) / CYC_VSTRIDE];
}

static inline uint8_t knob(s32 x)                    /* 8.8 -> 0..127 */
{
	x >>= 8;
	return (uint8_t)(x < 0 ? 0 : x > 127 ? 127 : x);
}

static void update(int kind, s32 pmod, char *v, const char *p)
{
	struct t9_voice *t = voice_of(v);
	struct t9_knobs k;
	s32 n, d;

	if (V32(MARK_OFF) != MARK || t->kind != kind) {   /* first note on this machine */
		t9_init(t, kind, 0x9090u + (u32)v);
		V32(MARK_OFF) = MARK;
	}
	/* note: PITCH - 64 + the trig's note + FINE (+-2 semitones), like the stock machines */
	n = ((s32)P16(0x14) << 8) + (((s32)P16(0x22) - 0x4000) << 3) - (64 << 16) + pmod;
	k.note = n < 0 ? 0 : n > (127 << 16) ? 127 << 16 : n;
	d = (signed char)p[0x24];
	k.decay = (uint8_t)(d < 0 ? 0 : d > 127 ? 127 : d);
	k.color = knob(P16(0x16));
	k.shape = knob(P16(0x18));
	k.sweep = knob(P16(0x1a));
	k.contour = knob(P16(0x1c));
	k.accent = P16(0x1e) != 0;
	for (d = 0; d < 4; d++)                          /* the extras */
		k.x[d] = knob(P16(0x30 + 2 * d));
	t9_update(t, &k, V32(0x38) != 0);
}

static void render(s32 *out, char *v)
{
	s32 buf[T9_BLOCK];
	int i;

	t9_render(voice_of(v), buf);
	for (i = 0; i < T9_BLOCK; i++) {                 /* Q15 -> Q31 / 2, clipped */
		s32 x = buf[i];
		x = x > 65535 ? 65535 : x < -65535 ? -65535 : x;
		out[i] = x << 15;
	}
}

#define ENTRY(name, kind)                                                         \
	void t9_##name##_update(s32 pmod, char *v, const char *p) { update(kind, pmod, v, p); } \
	void t9_##name##_render(s32 *out, char *v) { render(out, v); }

/*
 * Public release (-DMC_RELEASE, ../t8/xrel.h): 909BD's extra 0 is Accent, accented hits up to +6 dB over the 909's
 * own accent; extra 3 is its Tone, the tilt. The voice gets a copy of p with extra 0 at 0.
 */
#include "../t8/xrel.h"
static struct xrel rel_bd[6];

void t9_bd_update(s32 pmod, char *v, const char *p)
{
	struct xrel *r = &rel_bd[voice_of(v) - voices];
	int16_t q[0x1c];
	s32 j;

	if (V32(MARK_OFF) != MARK || voice_of(v)->kind != T9_BD)
		xrel_init(r, 0x909bdu);
	if (V32(0x38))
		xrel_trig(r, 0, knob(P16(0x30)), P16(0x1e) != 0);
	for (j = 0; j < 0x1c; j++)
		q[j] = P16(2 * j);
	q[0x30 / 2] = 0;
	update(T9_BD, pmod, v, (const char *)q);
}

void t9_bd_render(s32 *out, char *v)
{
	render(out, v);
	xrel_block(&rel_bd[voice_of(v) - voices], out);
}
ENTRY(sd, T9_SD)
ENTRY(hh, T9_HH)
ENTRY(rc, T9_RC)
ENTRY(tom, T9_TOM)
ENTRY(cy, T9_CY)

/*
 * "909" (Modded Cycles, 30/10/2026, m_reilly's request to free machine slots): the toms and the rim shot / hand clap in one
 * machine, with the 909-style hats and cymbals of the 606 code (tools/machines/t606/t606.c, t909_update), which
 * calls these two. Its Voice knob (SHAPE) picks, at each trig, LT MT HT RIM CLAP (sel 0..4 here; 5..8 are the hats,
 * played by t606.c). The toms and the rim / clap have a voice each on every track, as on the 909 where they are
 * separate circuits: a clap does not cut a ringing tom. The knobs go to the voice of the last trig only; a voice
 * still ringing from an earlier trig keeps its settings. Every other knob means what it meant on 909TM / 909RC.
 *
 * t9_perc_update(pmod, v, p, sel, fresh): sel = the voice of this block's trig (-1: no trig, or a hat);
 * fresh: the track has just come onto the machine (both voices cleared). t9_perc_render(out, v): the toms plus the
 * rim / clap, Q31 (as render() above), returns 0 when both are silent (out is then zeros).
 */
#define PERC_DC_N   96                               /* T9_DECLICK_N (t9_tables.h) */

#define PERC_W      3
static struct t9_voice perc[PERC_W][6];              /* [0] toms, [1] rim / clap, [2] SD (release) */
static uint8_t perc_cur[6];                          /* the voice of the last trig: 0 toms, 1 rim / clap, 2 SD */

void t9_perc_update(s32 pmod, char *v, const char *p, s32 sel, s32 fresh)
{
	u32 i = ((u32)v - CYC_VOICE0) / CYC_VSTRIDE;
	struct t9_voice *t;
	struct t9_knobs k;
	s32 n, d;

	if (fresh) {
		t9_init(&perc[0][i], T9_TOM, 0x9090u + (u32)v);
		t9_init(&perc[1][i], T9_RC, 0x9090u + (u32)v);
		t9_init(&perc[2][i], T9_SD, 0x9090u + (u32)v);
		perc_cur[i] = 0;
	}
	if (sel >= 0)
		perc_cur[i] = sel > 4 ? 2 : sel > 2;
	t = &perc[perc_cur[i]][i];
	n = ((s32)P16(0x14) << 8) + (((s32)P16(0x22) - 0x4000) << 3) - (64 << 16) + pmod;
	k.note = n < 0 ? 0 : n > (127 << 16) ? 127 << 16 : n;
	d = (signed char)p[0x24];
	k.decay = (uint8_t)(d < 0 ? 0 : d > 127 ? 127 : d);
	k.color = knob(P16(0x16));
	k.shape = sel >= 0 ? (uint8_t)(sel > 4 ? 64 : sel > 2 ? sel - 3 : sel) : t->kn.shape;
	k.sweep = knob(P16(0x1a));
	k.contour = knob(P16(0x1c));
	k.accent = P16(0x1e) != 0;
	for (d = 0; d < 4; d++)
		k.x[d] = knob(P16(0x30 + 2 * d));
	if (perc_cur[i] == 2) {                          /* the SD at the kit's defaults = the median of m_reilly's 909 SD
							    samples (notes/112 §4): 3 semitones down (178 Hz), longer */
		n = (s32)k.note - (3 << 16);
		k.note = n < 0 ? 0 : n;
		d = k.contour + 46;
		k.contour = (uint8_t)(d > 127 ? 127 : d);
		d = k.decay + 40;
		k.decay = (uint8_t)(d > 127 ? 127 : d);
	}
	t9_update(t, &k, sel >= 0);
}

s32 t9_perc_render(s32 *out, char *v)
{
	u32 i = ((u32)v - CYC_VOICE0) / CYC_VSTRIDE;
	s32 buf[T9_BLOCK];
	int j, w, live = 0;

	for (j = 0; j < T9_BLOCK; j++)
		out[j] = 0;
	for (w = 0; w < PERC_W; w++) {
		struct t9_voice *t = &perc[w][i];
		if (!t->active && !(t->dc_n < PERC_DC_N && t->dc_off) && !t->last)
			continue;                                /* silent: nothing to add */
		t9_render(t, buf);
		live = 1;
		for (j = 0; j < T9_BLOCK; j++) {              /* Q15 -> Q31 / 2, clipped, summed */
			s32 x = buf[j];
			x = x > 65535 ? 65535 : x < -65535 ? -65535 : x;
			x <<= 15;
			out[j] = (x > 0 && out[j] > 0x7fffffff - x) ? 0x7fffffff
				 : (x < 0 && out[j] < (s32)0x80000000 - x) ? (s32)0x80000000 : out[j] + x;
		}
	}
	return live;
}

