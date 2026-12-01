/*
 * MIDI: added machine of the Model:Cycles (OS 1.13) for the public release (Modded Cycles Techno Edition), written
 * from scratch (MIT, see the end of this comment) after m_reilly's request of 15/11/2026: "a machine just for sending midi
 * out to some other device" (notes/113). It makes no sound; the track drives another instrument over MIDI OUT and
 * USB.
 *
 * Notes: the OS already sends the notes of every track whose MOUT is on (TRACK SETUP), on the track's channel
 * (MIDI CONFIG > CHANNELS), from its own MIDI task (0x4008a0ba): note, trig velocity, note-off after the trig length.
 * On a track playing MIDI, mo_hook (mo_hooks.S, at 0x4008a104 in that task, before the note is read) changes the
 * message of the note (type 1: +8 track, +9 note, +10 velocity, +12 length in half musical time, one step =
 * 2 700 000) and sends the CCs first, so the other instrument has them before the note:
 *   PITCH    transposes the note, one semitone per step (64 = the note as played; the OS sends the trig note only)
 *   DECAY    gate: 0 = the trig's own length (LEN), 1..127 = DECAY / 8 steps (8 = one step, 127 ~ 16 steps)
 *   COLOR, SHAPE, SWEEP, CONTOUR   four CCs, value 0..127; CC numbers on the extras (hold MACHINES + PITCH / DECAY /
 *            COLOR / SHAPE): 0 = the default (MO_DEF: 74, 71, 1, 10; the OS does not reset the extras when the machine
 *            changes, so 0 must mean the default), 1..119 = that CC, 120..127 = OFF
 *   PUNCH, GATE, VEL and the amplitude chain: unused (no sound)
 * A CC is sent when its value (p-locks included) or its number changed since it was last sent on that track: before
 * a note in the MIDI task, and when a knob turns (mo_tick, from the UI clock: smp_tick), so the other instrument
 * follows the knobs with the sequencer stopped too.
 *
 * Values: the targets of the six tracks' sounds (*0x800015a0 + 14 + 66 t + 2 slot, before the OS's smoothing; a
 * p-lock is there from its trig on), the same words the voices are given.
 *
 * Voice contract (as tools/machines/empty/empty.c): update(pmod, v, p) then render(out, v); render writes exact zeros.
 *
 * -D MIDI_MACH: the index of this machine in the MACHINES list (word +0x12 of a sound, high byte); -D MO_DEF: the
 * four default CC numbers; from gen_md_combos.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef unsigned char u8;
typedef signed char s8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

#define TARGETS         0x800015a0                   /* targets of the six sounds, before the smoothing */
#define TARGET(t, slot) (*(volatile const s16 *)(TARGETS + 14 + 66 * (t) + 2 * (slot)))
#define CHAN(t)         (((volatile const s8 *)0x40fdd580)[t])   /* the MIDI task's channel of each track, -1 OFF */
#define SEND(n, b)      ((void (*)(u32, const u8 *))0x40082726)(n, b)   /* what the MIDI task sends with */
#define OS_CC(c, n, v)  ((u32 (*)(u32, u32, u32))0x40082800)(c, n, v)   /* CC from the UI task: 0 if not sent */

enum { S_MACH = 0x09, S_PITCH = 0x0a, S_COLOR = 0x0b, S_DECAY = 0x12, S_X0 = 0x18 };
#define STEP_LEN  2700000                            /* one step in the length of a note message */
#define NO_CC     0xff

static u8 sent_cc[6][4];                             /* CC number and value last sent per track and knob */
static u8 sent_v[6][4];
static u8 inited;

void midi_update(s32 pmod, char *v, const char *p)
{
	(void)pmod;
	(void)v;
	(void)p;
}

void midi_render(s32 *out, char *v)
{
	s32 i;

	(void)v;
	for (i = 0; i < 32; i += 4) {
		out[i] = 0;
		out[i + 1] = 0;
		out[i + 2] = 0;
		out[i + 3] = 0;
	}
}

static u32 knob(s32 w)                               /* 8.8 word -> 0..127 */
{
	w >>= 8;
	return w < 0 ? 0 : (w > 127 ? 127 : (u32)w);
}

static u32 is_midi(u32 t)
{
	return t < 6 && (u32)(TARGET(t, S_MACH) >> 8 & 0xff) == MIDI_MACH;
}

static void forget(void)
{
	u32 t, k;

	for (t = 0; t < 6; t++)
		for (k = 0; k < 4; k++)
			sent_cc[t][k] = NO_CC;
	inited = 1;
}

/* the CC of knob k of track t to send now (1) or not (0) */
/* CC number of knob k: its extra, 0 = the default (MO_DEF), 120..127 (channel mode messages) = OFF (not sent) */
static const u8 cc_def[4] = { MO_DEF };

static u32 cc_of(u32 t, u32 k)
{
	u32 x = knob(TARGET(t, S_X0 + k));

	return x ? x : cc_def[k];
}

/* track t is seen playing MIDI for the first time: what its knobs show is taken as sent, so picking the machine (or
 * loading a project) does not throw CCs at the other instrument; a knob turned or a p-lock then sends */
static void adopt(u32 t)
{
	u32 k;

	for (k = 0; k < 4; k++) {
		sent_cc[t][k] = (u8)cc_of(t, k);
		sent_v[t][k] = (u8)knob(TARGET(t, S_COLOR + k));
	}
}

static u32 due(u32 t, u32 k, u32 *cc, u32 *v)
{
	*cc = cc_of(t, k);
	*v = knob(TARGET(t, S_COLOR + k));
	if (*cc >= 120)
		return 0;
	return sent_cc[t][k] != *cc || sent_v[t][k] != *v;
}

/* MIDI task, a note of a track whose MOUT is on (msg: the task's message, type 1) */
void mo_note(u8 *msg)
{
	u32 t = (u32)(s8)msg[8], k, cc, v, ch;
	s32 n, d;
	u8 b[3];

	if (!inited)
		forget();
	if (!is_midi(t))
		return;
	if (sent_cc[t][0] == NO_CC)
		adopt(t);
	n = (s32)msg[9] + (s32)knob(TARGET(t, S_PITCH)) - 64;
	msg[9] = (u8)(n < 0 ? 0 : (n > 127 ? 127 : n));
	d = (s32)knob(TARGET(t, S_DECAY));
	if (d)
		*(s32 *)(msg + 12) = d * (STEP_LEN / 8);
	ch = (u32)(s32)CHAN(t);
	if (ch > 15)
		return;
	for (k = 0; k < 4; k++)
		if (due(t, k, &cc, &v)) {
			b[0] = (u8)(0xb0 | ch);
			b[1] = (u8)cc;
			b[2] = (u8)v;
			SEND(3, b);
			sent_cc[t][k] = (u8)cc;
			sent_v[t][k] = (u8)v;
		}
}

/* UI clock (smp_tick, IPL 0): the CCs of knobs turned on tracks playing MIDI */
void mo_tick(void)
{
	u32 t, k, cc, v, ch;

	if (!inited)
		forget();
	for (t = 0; t < 6; t++) {
		if (!is_midi(t)) {
			for (k = 0; k < 4; k++)
				sent_cc[t][k] = NO_CC;    /* back on MIDI later: adopted again */
			continue;
		}
		if (sent_cc[t][0] == NO_CC)
			adopt(t);
		ch = (u32)(s32)CHAN(t);
		if (ch > 15)
			continue;
		for (k = 0; k < 4; k++)
			if (due(t, k, &cc, &v) && (u8)OS_CC(ch, cc, v)) {
				sent_cc[t][k] = (u8)cc;
				sent_v[t][k] = (u8)v;
			}
	}
}
