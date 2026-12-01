/*
 * The chord list shared by ATMOS (SHAPE) and UBSAW (SWEEP 1..12), Modded Cycles (MIT, as atmos.c and ubersaw.c).
 * Four notes per chord, in semitones over the played note (ATMOS's list of 30/10/2026, notes/99; UBSAW took it on
 * 19/11/2026, notes/123). Names on screen: tools/machines/names/list_names.c (nat, nub).
 *
 * New chords go at the END of the list (both machines then reach them with the same knob, saved projects keep their
 * chords); never reorder or edit a row: ATMOS's sound (and its saved projects) depends on each row as it is.
 *
 * ATMOS plays the four notes, each as a pair of detuned saws. UBSAW plays the played note as its supersaw and the
 * other notes as chord saws: notes at 0 are skipped, and when four notes are left (CLU) the octave (+12) is dropped,
 * so a chord gives UBSAW two or three chord saws.
 */
#ifndef MC_CHORDS_H
#define MC_CHORDS_H

#define MC_NCHORD 12

static const signed char MC_CHORD[MC_NCHORD][4] = {
	{ -12, 0, 12, 0 },  /* OCT */
	{ -12, 0, 7, 12 },  /* 5TH */
	{ 0, 3, 7, 12 },    /* MIN */
	{ 0, 3, 7, 10 },    /* MI7 */
	{ 0, 3, 10, 14 },   /* MI9 */
	{ 0, 7, 10, 17 },   /* M11 */
	{ 0, 2, 7, 12 },    /* SU2 */
	{ 0, 5, 7, 12 },    /* SU4 */
	{ 0, 4, 7, 12 },    /* MAJ */
	{ 0, 4, 7, 11 },    /* MA7 */
	{ -12, 0, 1, 7 },   /* DRK */
	{ -12, 10, 12, 13 },/* CLU: low root under a b7 / octave / b9 cluster (m_reilly's LF_DRONE_C3 references, notes/99 §6) */
};

#endif
