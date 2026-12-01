/* Crochets du LFO Turing Machine (notes/119, turing.c), écrits par le firmware sans le Syntakt (tools/gen_machines.py,
 * TM_HOOKS). MIT License, Copyright (c) 2026 Modded Cycles contributors (voir turing.c). */
	.globl	tm_rnd, tm_quant, tm_fmt, tm_draw, tm_init, tm_ready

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

/* Dessin de WAVE (fonction de dessin des objets d'interface du descripteur Waveform, rangée au démarrage par
 * 0x400ded80 : move.l #0x400461c2,d1 -> move.l #tm_draw,d1). L'OS dessine WAVE par une image de 17 × 9 points, pas
 * par le texte du formateur : 0x400461c2 prend l'image v >> 8 de la planche 0x40fe367c (7 images, 0x400af91e ;
 * 0x40072058 borne l'index à la dernière : RND) et la pose par 0x40071da4 (toile, image, x, y, 0). Arguments : 4(sp)
 * l'objet, 8(sp) la valeur (8.8), 12(sp) la toile, 16(sp) x, 20(sp) y (le coin de l'image). 7..14 : le nom T3..T16 en
 * texte (0x40071a04, « %s ») à la place de l'image :
 *   - fenêtre de valeur (0x4001d818, toujours en 0x60, 0x22) : comme l'OS y écrit une valeur sans image
 *     (0x4001d8b8..0x4001d8d6) : grande police {0x401117e0, 0x401429ec}, mêmes x et y, drapeau 2 (centré sur x) ;
 *   - ailleurs (la ligne WAVE de la page LFO, 0x40025d28, image en x + 7) : petite police {0x401117e0, 0x40140ab0}
 *     (celle des valeurs de LFO Setup), centrée sur le milieu de l'image (x + 8).
 * Le reste : l'image de l'OS (retour d'un utilisateur, 01/12/2026 : WAVE restait sur l'image de RND). */
tm_draw:
	move.l	8(%sp), %d0
	asr.l	#8, %d0
	subq.l	#7, %d0
	moveq	#7, %d1
	cmp.l	%d0, %d1
	bcs.s	2f
	link	%fp, #-8
	move.l	#0x401117e0, %d1
	move.l	%d1, -8(%fp)
	lea	tm_names, %a0
	add.l	%d0, %d0
	add.l	%d0, %d0
	move.l	(%a0, %d0.l), -(%sp)
	pea	0x40124b58
	pea	2
	move.l	24(%fp), -(%sp)			/* y */
	move.l	20(%fp), %d0			/* x */
	move.l	#0x401429ec, %d1		/* fenêtre de valeur : grande police en (0x60, 0x22) */
	cmpi.l	#0x60, %d0
	bne.s	1f
	movea.l	24(%fp), %a1
	cmpa.l	#0x22, %a1
	beq.s	3f
1:	move.l	#0x40140ab0, %d1		/* ailleurs : petite police, centrée sur l'image */
	addq.l	#8, %d0
3:	move.l	%d1, -4(%fp)
	move.l	%d0, -(%sp)
	pea	-8(%fp)
	move.l	16(%fp), -(%sp)
	jsr	0x40071a04
	unlk	%fp
	rts
2:	jmp	0x400461c2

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
