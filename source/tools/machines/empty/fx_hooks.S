/* Les crochets du delay et de la reverb arrêtés quand rien ne leur est envoyé (fx_idle.c, notes/110 §1), et Volume +
 * Dist sauté sur une paire de pistes muettes (notes/110 §2). Écrits par le firmware sans le Syntakt
 * (tools/gen_machines.py, FX_HOOKS). D'après fx_a / fx_b / fx_c de Model-TG (src/model_tg.s, MIT License,
 * Copyright (c) 2026 TinyGregAudio) pour les effets.
 * MIT License, Copyright (c) 2026 Modded Cycles contributors (voir master_eq.c). */
	.globl	fx_dly, fx_rev, fx_wb, vd_a, vd_b, vd_skip

	.section .text.fx_idle, "ax"

/* 0x4005699c : jsr fx_dly au lieu de jsr 0x40057488 (sortie 0x8000ba90, entrée 0x8000b990, réglage + 428). L'étage de
 * sortie garde d2-d7/a2-a6 après l'appel (comme le delay, fxi_dly et le réglage les gardent). */
fx_dly:
	move.l	12(%sp), -(%sp)
	jsr	fxi_dly
	addq.l	#4, %sp
	tst.l	%d0
	beq.s	fx_zero_out			/* arrêtés : sortie du delay muette */
	subq.l	#1, %d0
	beq.s	1f
	/* relancés à ce bloc, le réglage sauté en tête : le lancer ici, là où l'OS d'origine l'appelait (étage de
	 * sortie), puis attendre son DMA comme en 0x4005697e. Le réglage n'utilise que acc0 et acc1, qu'il rend vides
	 * comme ils le sont déjà ici (mouvements de 0x400567f4..0x4005693c), et laisse MACSR à 0x20 : MACSR rendu tel
	 * que le delay le trouve d'habitude (0xa0, posé en 0x40056940). */
	move.l	%macsr, %d0
	move.l	%d0, -(%sp)
	move.l	16(%sp), %d0			/* réglage + 428 */
	subi.l	#428, %d0
	move.l	%d0, -(%sp)
	jsr	0x4005802e
	addq.l	#4, %sp
2:	moveq	#16, %d1
	move.w	0xfc0453de, %d0
	and.l	%d1, %d0
	tst.w	%d0
	bne.s	2b
	move.l	(%sp)+, %d0
	move.l	%d0, %macsr
1:	jmp	0x40057488

/* 32 trames stéréo de silence en 4(sp) (la sortie de l'effet sauté) */
fx_zero_out:
	movea.l	4(%sp), %a0
	moveq	#7, %d1
3:	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	clr.l	(%a0)+
	subq.l	#1, %d1
	bpl.s	3b
	rts

/* 0x40056a2c : jsr fx_rev au lieu de jsr 0x400579c4 (sortie 0x8000bb90, entrée 0x8000b990, réglage + 432) */
fx_rev:
	tst.l	fx_skip
	bne.s	fx_zero_out
	move.l	(%sp)+, fx_ret			/* la pile de l'appelant telle quelle pour la reverb */
	jsr	0x400579c4
	move.l	fx_ret, -(%sp)
	jmp	fxi_count

/* 0x40056a36 : jsr fx_wb ; 3 nop au lieu de jsr 0x40057942 ; jsr 0x400573fa (pas des anneaux de la reverb,
 * réécriture par DMA du delay et de la reverb), sautés avec eux */
fx_wb:
	tst.l	fx_skip
	bne.s	4f
	jsr	0x40057942
	jmp	0x400573fa
4:	rts

/* Volume + Dist (0x40056f58), une paire de pistes (t, t+1 : 64 Q31 à partir de 64(sp)) par tour. Quand les deux sont
 * des zéros exacts (voix arrêtées, EMPTY), sa sortie est ces zéros : la distorsion (0x40057062..0x40057100) et le mix
 * final (0x400571be..0x400571f4) sont sautés ; ce qui est rangé après (gains visés) l'est comme d'habitude.
 * 0x40057062 : jmp vd_a ; nop au lieu de movea.l 56(sp),a4 ; movea.l 64(sp),a0. Libres ici : d0-d6, a0-a4. */
vd_a:
	movea.l	64(%sp), %a0
	moveq	#8, %d6
5:	movem.l	(%a0), %d0-%d5/%a1-%a2
	or.l	%d1, %d0
	or.l	%d2, %d0
	or.l	%d3, %d0
	or.l	%d4, %d0
	or.l	%d5, %d0
	move.l	%a1, %d1
	or.l	%d1, %d0
	move.l	%a2, %d1
	or.l	%d1, %d0
	bne.s	6f
	lea	32(%a0), %a0
	subq.l	#1, %d6
	bne.s	5b
	moveq	#1, %d0
	move.l	%d0, vd_skip
	movclr.l %acc3, %d0			/* la distorsion le laisse vide ; acc2 : vidé en 0x40057100 */
	jmp	0x40057100
6:	clr.l	vd_skip
	movea.l	56(%sp), %a4
	movea.l	64(%sp), %a0
	jmp	0x4005706a

/* 0x400571be : jmp vd_b au lieu de move.l (a0),d1 ; move.l (a1),d2 ; moveq #32,d0 (début du mix final) */
vd_b:
	tst.l	vd_skip
	bne.s	7f
	move.l	(%a0), %d1
	move.l	(%a1), %d2
	moveq	#32, %d0
	jmp	0x400571c4
7:	movclr.l %acc0, %d0			/* le mix final les laisse vides */
	movclr.l %acc1, %d0
	jmp	0x400571f4

	.section .bss.fx_idle, "aw", @nobits
	.align	2
fx_ret:	.space	4
vd_skip: .space	4
