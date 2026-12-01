/* EMPTY et le budget de CPU (notes/100) : ce que le firmware sans le Syntakt écrit en 0x4005a79c, la machine par
 * défaut d'une piste d'un kit neuf (0x400618f2 la demande pour les pistes 0..5 quand un kit est initialisé : nouveau
 * projet, kit effacé). L'OS donnait la machine t à la piste t (KICK .. CHORD) ; cg_default donne EMPTY (CG_EMPTY) à
 * toutes. « CGX1 » et l'adresse de cg_tab (cpu_grey.c) juste avant : machine-click (machine_click.c, cg()) y trouve le
 * budget de CPU, et s'en passe dans un autre firmware.
 * MIT License, Copyright (c) 2026 Modded Cycles contributors (voir empty.c). */
	.globl	cg_default, cg_label

	.section .text.cg_default, "ax"
	.long	0x43475831
	.long	cg_tab
cg_default:
	moveq	#CG_EMPTY, %d0
	rts

/* Libellé de la ligne, comme mc_label (machine-click) : la std::string rendue est construite en a0. */
cg_label:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	cg_text
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
cg_text:
	.asciz	"CPU Lim"
	.balign	2
