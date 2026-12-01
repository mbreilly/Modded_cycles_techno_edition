/*
 * T9: TR-909-style voices in integer arithmetic. See t9.h.
 *
 * Written from scratch. The analog voices (t9_analog.inc) model the 909's circuit as described in public sources
 * (network-909.de circuit pages, Robin Whittle's TR-909 sound-mod notes, the TR-909 Service Notes; collected in
 * research/909-circuits.md), with the constants fitted to the 909 From Mars hits (proto/). No code was taken from
 * other emulations.
 *
 * Fixed point: audio is Q15 in int32, envelopes Q31 (Q28 for the bass drum's, which starts above 1 and so holds
 * flat), phases are 32-bit. Coefficients come from knob values once a block (cold code: log2/exp2 polynomials).
 *
 */
/*
 * Modded Cycles changes: the extra knobs (t9_knobs.x; 0 = the code as it was, bit for bit). Here the post stage of
 * the BD, toms and rim/clap: extra 3 Tone (a tilt after the voice: darker, lows up, highs down). The other extras
 * are in t9_analog.inc. Only when an extra is up: v->fx = 0 leaves t9_render as it was.
 * The Modded Cycles builds use the BD, the SD, the toms and the rim/clap (tools/gen_machines.py T9): the sampled
 * hats and cymbals are compiled only with -DT9_ALL_KINDS. Without it a voice of those kinds never starts (silent).
 */
#include "t9.h"
#include "t9_tables.h"
#include "t9_samples.h"

typedef int32_t s32;
typedef uint32_t u32;

#if defined(__GNUC__) && !defined(__clang__)
#define COLD __attribute__((noinline, optimize("Os")))
#else
#define COLD __attribute__((noinline))
#endif

#define SR 48000
#define ONE31 0x7fffffff
#define ACCENT_GAIN 6880                                   /* +4.5 dB, Q12 */

/* ---- multiply: a x / 2^31, truncated. The EMAC must be in fractional mode (t9_render sets it). ---------- */
#if defined(__mcoldfire__)
static inline s32 q31(s32 a, s32 x)
{
	s32 r;
	__asm__ volatile ("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=d"(r) : "r"(a), "r"(x));
	return r;
}
/* sums of products in the accumulator, read once (each separate q31 waits for the EMAC to finish before its read):
 * a x + b y, and a biquad's b0 x + b1 x1 + b2 x2 - a1 y1 - a2 y2 */
static inline s32 q31x2(s32 a, s32 x, s32 b, s32 y)
{
	s32 r;
	__asm__ volatile ("mac.l %1,%2,%%acc0\n\tmac.l %3,%4,%%acc0\n\tmovclr.l %%acc0,%0"
			  : "=d"(r) : "r"(a), "r"(x), "r"(b), "r"(y));
	return r;
}
static inline s32 q31bq(const s32 *c, s32 x, s32 x1, s32 x2, s32 y1, s32 y2)
{
	s32 r;
	__asm__ volatile ("mac.l %1,%2,%%acc0\n\tmac.l %3,%4,%%acc0\n\tmac.l %5,%6,%%acc0\n\t"
			  "msac.l %7,%8,%%acc0\n\tmsac.l %9,%10,%%acc0\n\tmovclr.l %%acc0,%0"
			  : "=d"(r) : "r"(c[0]), "r"(x), "r"(c[1]), "r"(x1), "r"(c[2]), "r"(x2), "r"(c[3]), "r"(y1),
			    "r"(c[4]), "r"(y2));
	return r;
}
struct emac_save { s32 macsr, acc0; };
static inline void emac_enter(struct emac_save *e)
{
	s32 z = 0;
	__asm__ volatile ("move.l %%macsr,%0\n\tmove.l %%acc0,%1\n\tmove.l #0x20,%%macsr\n\tmove.l %2,%%acc0"
			  : "=&d"(e->macsr), "=&d"(e->acc0) : "d"(z));
}
static inline void emac_leave(const struct emac_save *e)
{
	__asm__ volatile ("move.l %0,%%acc0\n\tmove.l %1,%%macsr" : : "d"(e->acc0), "d"(e->macsr));
}
#else
static inline s32 q31(s32 a, s32 x) { return (s32)(((int64_t)a * x) >> 31); }
/* the EMAC in fractional mode keeps each product a x to units of 2^-39 (its low 23 bits truncated), sums, and the
 * read takes the sum >> 31: modelled exactly (as tools/emu/emac.py), so the Mac build stays sample-exact */
static inline int64_t emac_p(s32 a, s32 x) { return ((int64_t)a * x) >> 23; }
static inline s32 q31x2(s32 a, s32 x, s32 b, s32 y) { return (s32)((emac_p(a, x) + emac_p(b, y)) >> 8); }
static inline s32 q31bq(const s32 *c, s32 x, s32 x1, s32 x2, s32 y1, s32 y2)
{
	return (s32)((emac_p(c[0], x) + emac_p(c[1], x1) + emac_p(c[2], x2) - emac_p(c[3], y1) - emac_p(c[4], y2)) >> 8);
}
struct emac_save { int unused; };
static inline void emac_enter(struct emac_save *e) { (void)e; }
static inline void emac_leave(const struct emac_save *e) { (void)e; }
#endif

/* ---- cold helpers ---------------------------------------------------------------------------------------- */

/* log2(x) in Q16, x >= 1 */
COLD static s32 lg(u32 x)
{
	s32 e = 31, f, p;

	if (!x)
		return 0;
	while (!(x & 0x80000000u)) {
		x <<= 1;
		e--;
	}
	f = (s32)((x >> 15) & 0xffff);
	p = -1381;
	p = 5302 + ((p * f) >> 16);
	p = -11110 + ((p * f) >> 16);
	p = 23569 + ((p * f) >> 16);
	return (e << 16) + (((p * f) >> 16) << 2);
}

/* 2^(x / 65536), 0 <= x < 32 << 16 */
COLD static u32 pow2(s32 x)
{
	s32 i = x >> 16;
	u32 f = (u32)x & 0xffff, p = 5071;

	p = 14873 + ((p * f) >> 16);
	p = 45576 + ((p * f) >> 16);
	p = 65536 + ((p * f) >> 16);
	if (i < 0)
		return 0;
	return i >= 16 ? p << (i - 16) : p >> (16 - i);
}

/* lo (hi / lo)^(knob / 127): an exponential knob between lo and hi (any unit, integers) */
COLD static u32 kexp(int knob, u32 lo, u32 hi)
{
	s32 a = lg(lo), b = lg(hi);
	return pow2(a + (b - a) * knob / 127);
}

/* per-sample decay factor for a time constant of ms16 / 16 milliseconds */
COLD static s32 kdecay(u32 ms16)
{
	u32 tau = ms16 * 3;                                  /* samples: ms16 / 16 x 48 */
	if (tau < 2)
		tau = 2;
	return (s32)(ONE31 - ONE31 / tau);
}

#define L2_INC_1HZ 1078018                                  /* log2(2^32 / 48000), Q16 */

/* phase increment of hz16 / 16 Hz, transposed by note - 60 semitones (note Q16) */
COLD static u32 inc_of(u32 hz16, s32 note)
{
	s32 x = L2_INC_1HZ + lg(hz16) - (4 << 16) + (note - (60 << 16)) / 12;
	if (x > (31 << 16))
		x = 31 << 16;
	return pow2(x);
}

/* x (r / 65536), x up to 2^31. Modded Cycles, 16/11/2026: the low half's product (x & 0xffff) x r is split too:
 * with r above 1.0 (a knob above 64) it went past 32 bits and wrapped, so the clap's DECAY / CONTOUR, the toms'
 * CONTOUR and the extras' times jumped back short past the middle (found porting the 909 to the Tracker). */
static inline u32 ratio(u32 x, u32 r)
{
	u32 xl = x & 0xffff;
	return (x >> 16) * r + xl * (r >> 16) + ((xl * (r & 0xffff)) >> 16);
}

/* one-pole coefficient (Q15) for a cutoff of hz: w / (1 + w), w = 2 pi hz / SR */
COLD static s32 kpole(u32 hz)
{
	u32 w = hz * 549u >> 6;                              /* Q16: 2 pi / 48000 x 2^16 = 8.578 = 549 / 64 */
	return (s32)((w << 8) / ((65536 + w) >> 7));
}

/* ---- audio helpers -------------------------------------------------------------------------------------- */

static inline s32 noise15(u32 *s)
{
	*s = *s * 1664525u + 1013904223u;
	return (s32)*s >> 16;
}

static inline s32 clip15(s32 x)
{
	return x > 32767 ? 32767 : x < -32768 ? -32768 : x;
}

#include "t9_analog.inc"

/* ---- Modded Cycles extras: tone after the analog voices -------------------------------------------------- *
 * Tone: a tilt around 700 Hz.                                                                                   */

#define FX_TA 2754                                         /* the tilt's pivot: kpole(700) */

COLD static void fx_update(struct t9_voice *v, const struct t9_knobs *k)
{
	int t = k->x[3];

	v->fx = (uint8_t)(t ? 4 : 0);
	v->t1 = 32768 + t * 129;                                         /* lows x 1 .. 1.5, Q15 */
	v->t2 = 32768 - t * 226;                                         /* highs x 1 .. 1/8, Q15 */
}

__attribute__((noinline)) static void fx_render(struct t9_voice *v, s32 *out)
{
	int i;

	if (v->fx & 4) {
		s32 gl = v->t1, gh = v->t2, lp = v->tlp;
		for (i = 0; i < T9_BLOCK; i++) {
			s32 y = out[i];
			lp += ((y - lp) * FX_TA) >> 15;
			out[i] = ((((y - lp) >> 1) * gh) >> 14) + (((lp >> 1) * gl) >> 14);
		}
		v->tlp = lp;
	}
}

/* ---- entry points ---------------------------------------------------------------------------------------- */

void t9_init(struct t9_voice *v, int kind, u32 seed)
{
	char *p = (char *)v;
	u32 i;

	for (i = 0; i < sizeof *v; i++)
		p[i] = 0;
	v->kind = (uint8_t)kind;
	v->rng = seed;
}

void t9_update(struct t9_voice *v, const struct t9_knobs *k, int trig)
{
	struct emac_save e;

	emac_enter(&e);
	if (trig || !v->acc)                                  /* the analog voices take the accent themselves */
		v->acc = k->accent && (v->kind == T9_HH || v->kind == T9_CY) ? ACCENT_GAIN : 4096;
	if (trig)
		v->start = 1;
	/* the coefficients only change with the knobs or the note: without a trig and with the same knobs (most
	 * blocks, and every block of a silent track), there is nothing to recompute */
	if (!trig && v->kn.note == k->note && v->kn.decay == k->decay && v->kn.color == k->color &&
	    v->kn.shape == k->shape && v->kn.sweep == k->sweep && v->kn.contour == k->contour && v->kn.accent == k->accent &&
	    v->kn.x[0] == k->x[0] && v->kn.x[1] == k->x[1] && v->kn.x[2] == k->x[2] && v->kn.x[3] == k->x[3]) {
		emac_leave(&e);
		return;
	}
	v->kn = *k;
	switch (v->kind) {
	case T9_BD: bd_update(v, k, trig); break;
	case T9_SD: sd_update(v, k, trig); break;
	case T9_TOM: tom_update(v, k, trig); break;
	case T9_RC: rc_update(v, k, trig); break;
	default: break;
	}
	if (v->kind == T9_BD || v->kind == T9_TOM || v->kind == T9_RC
	    || v->kind == T9_SD                           /* the release's Tone (extra 3) on the SD too */
	    )
		fx_update(v, k);                              /* Modded Cycles extras */
	emac_leave(&e);
}

/* A new hit restarts the voice from zero while the last one may still sound: the output would step from the old
 * note's last sample to the new one's first (a click, measured up to 19000 on a BD retriggered mid-decay). The step
 * is added back and faded out on a half cosine over 2 ms; the new hit itself is unchanged. */
static void declick(struct t9_voice *v, s32 *out)
{
	int i;

	if (v->start) {
		s32 d = v->last - out[0];
		v->dc_off = d > 65535 ? 65535 : d < -65535 ? -65535 : d;
		v->dc_n = 0;
		v->start = 0;
	}
	for (i = 0; i < T9_BLOCK && v->dc_n < T9_DECLICK_N; i++, v->dc_n++)
		out[i] += (v->dc_off * t9_declick[v->dc_n]) >> 15;
	v->last = out[T9_BLOCK - 1];
}

void t9_render(struct t9_voice *v, s32 *out)
{
	struct emac_save e;
	int i;

	if (!v->active) {
		for (i = 0; i < T9_BLOCK; i++)
			out[i] = 0;
		if (v->dc_n < T9_DECLICK_N && v->dc_off) {
			declick(v, out);
			if (v->fx)
				fx_render(v, out);                    /* Modded Cycles extras */
		} else {
			v->last = 0;
		}
		return;
	}
	emac_enter(&e);
	switch (v->kind) {
	case T9_BD: bd_render(v, out); break;
	case T9_SD: sd_render(v, out); break;
	case T9_TOM: tom_render(v, out); break;
	case T9_RC: if (v->sub) clap_render(v, out); else rim_render(v, out); break;
	default: break;
	}
	emac_leave(&e);
	declick(v, out);
	/* Modded Cycles extras, after the declick (which works on the voice itself) */
	if (v->fx)
		fx_render(v, out);
}
