/* MIDI machine (midi.c, notes/113): the hook in the OS's MIDI task.
 *
 * 0x4008a104 (in the loop of 0x4008a0ba, a note message taken from the queue 0x40fcb2ec, a3 = the message, d3 =
 * 0x40fdd580, the channels): `mvsb 8(%a3),%d0 ; movea.l %d3,%a0` -> `jsr mo_hook`. mo_note can change the note and
 * its length and sends the CCs first; then the two instructions replaced. d0-d1/a0-a1 are free there (the task
 * reloads them), d2-d7/a2-a6 are kept by the C call.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
	.text
	.globl	mo_hook
	.align	2
mo_hook:
	move.l	%a3, -(%sp)
	jsr	mo_note
	addq.l	#4, %sp
	mvs.b	8(%a3), %d0
	movea.l	%d3, %a0
	rts
