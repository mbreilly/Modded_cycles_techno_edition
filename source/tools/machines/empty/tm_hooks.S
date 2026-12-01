/* Crochets du LFO Turing Machine (notes/119, turing.c), écrits par le firmware sans le Syntakt (tools/gen_machines.py,
 * TM_HOOKS). MIT License, Copyright (c) 2026 Modded Cycles contributors (voir turing.c). */
	.globl	tm_rnd, tm_quant, tm_fmt, tm_init, tm_ready

	.section .text.tm_hooks, "ax"

/* 0x40091ca4 (6 o) : jmp tm_rnd au lieu de tst.l d7 ; blt.s 0x40091cb0 ; movea.l d2,a0, début du chemin de RND dans
 * les LFO (0x40091ab2 ; WAVE au-delà de 6 y arrive déjà : la borne 0x40091b4e la ramène à 6). WAVE de la piste relu
 * en 2(a4) : 7..14, tm_step puis la suite de l'OS (0x40091cce : fondu, sortie rangée) ; sinon les trois instructions
 * remplacées et la suite de RND. d0 = la sortie tenue (4(a2), lue en 0x40091c72), d2 = la phase, d3 = MODE, d6 = le
 * trig de la piste, d7 = le pas de phase, a2 = le bloc d'état. d1, d5, a0, a1 ne sont pas lus avant d'être réécrits
 * (0x40091cda) ; tm_step garde d2-d7/a2-a6. */
tm_rnd:
	mvs.b	2(%a4), %d1
	subq.l	#7, %d1
	moveq	#7, %d5
	cmp.l	%d1, %d5
	bcs.s	9f
	move.l	%d0, -(%sp)
	mvs.w	4(%a4), %d5
	move.l	%d5, -(%sp)
	move.l	%d7, -(%sp)
	move.l	%d6, -(%sp)
	move.l	%d3, -(%sp)
	move.l	%d1, -(%sp)
	move.l	%a2, -(%sp)
	jsr	tm_step
	lea	28(%sp), %sp
	jmp	0x40091cce
9:	tst.l	%d7
	blt.s	8f
	movea.l	%d2, %a0
	jmp	0x40091caa
8:	jmp	0x40091cb0

/* 0x40091d00 (6 o) : jsr tm_quant au lieu de move.l d0,20(a2) ; mvs.w (a0),d1, la modulation (sortie × DEP) avant
 * son ajout au mot visé. WAVE 7..14 : arrondie au cran entier (0x100) du paramètre, des demi-tons sur PITCH. d5 est
 * réécrit au tour suivant (0x40091cdc). */
tm_quant:
	mvs.b	2(%a4), %d1
	subq.l	#7, %d1
	moveq	#7, %d5
	cmp.l	%d1, %d5
	bcs.s	1f
	addi.l	#0x80, %d0
	andi.l	#0xffffff00, %d0
1:	move.l	%d0, 20(%a2)
	mvs.w	(%a0), %d1
	rts

/* Une fois, depuis fx_early (chaque bloc, avant la boucle des voix) : le maximum du descripteur Waveform (groupe LFO
 * 0x11, emplacement 5) de 6 à 14, dans la table que lit 0x4005a65a (range d'un descripteur), trouvée à l'add.l
 * #table+8 de 0x4005a678 : celle de l'OS (0x4010dce0) ou la copie des machines ajoutées (DESCN). Autre chose là : rien.
 * Garde tous les registres. */
tm_init:
	move.l	%d0, -(%sp)
	move.l	%a0, -(%sp)
	movea.l	0x4005a67a, %a0
	lea	33 * 0x38 - 8(%a0), %a0
	moveq	#0x11, %d0
	cmp.l	(%a0), %d0
	bne.s	1f
	moveq	#5, %d0
	cmp.l	4(%a0), %d0
	bne.s	1f
	move.l	#0x600, %d0
	cmp.l	12(%a0), %d0
	bne.s	1f
	move.l	#0xe00, %d0
	move.l	%d0, 12(%a0)
1:	moveq	#1, %d0
	move.b	%d0, tm_ready
	movea.l	(%sp)+, %a0
	move.l	(%sp)+, %d0
	rts

/* Formateur de WAVE (std::function rangée au démarrage par 0x400de696 : lea 0x400458dc,a0 -> lea tm_fmt,a0).
 * Arguments : 4(sp) ?, 8(sp) la valeur (8.8), 12(sp) le texte. 7..14 : sprintf(texte, "%s", nom) comme le formateur
 * de l'OS (0x40000e6e, « %s » en 0x40124b58) ; le reste : le formateur de l'OS. */
tm_fmt:
	move.l	8(%sp), %d0
	asr.l	#8, %d0
	subq.l	#7, %d0
	moveq	#7, %d1
	cmp.l	%d0, %d1
	bcs.s	2f
	lea	tm_names, %a0
	add.l	%d0, %d0
	add.l	%d0, %d0
	move.l	(%a0, %d0.l), %d0
	move.l	12(%sp), 4(%sp)
	move.l	%d0, 12(%sp)
	move.l	#0x40124b58, %d0
	move.l	%d0, 8(%sp)
	jmp	0x40000e6e
2:	jmp	0x400458dc

	.section .data.tm, "aw"
	.balign	4
tm_names:
	.long	1f, 2f, 3f, 4f, 5f, 6f, 7f, 8f
1:	.asciz	"T3"
2:	.asciz	"T4"
3:	.asciz	"T5"
4:	.asciz	"T6"
5:	.asciz	"T7"
6:	.asciz	"T8"
7:	.asciz	"T12"
8:	.asciz	"T16"
tm_ready:
	.byte	0
