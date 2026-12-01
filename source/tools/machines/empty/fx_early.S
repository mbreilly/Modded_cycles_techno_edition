/* Le réglage par bloc des effets d'envoi (0x4005802e) avant la boucle des voix, pour que la lecture du delay (DMA,
 * eDMA canal 30) se fasse pendant que les voix calculent au lieu d'être attendue dans l'étage de sortie (notes/106).
 * D'après fx_early de Model-TG (src/model_tg.s, MIT License, Copyright (c) 2026 TinyGregAudio) ; comme lui, sauté
 * quand les effets sont arrêtés (fx_off de fx_idle.c, notes/110 §1). Écrit par le firmware sans le Syntakt (tools/gen_machines.py, FX_HOOKS).
 * MIT License, Copyright (c) 2026 Modded Cycles contributors (voir master_eq.c). */
	.globl	fx_early

	.section .text.fx_early, "ax"

/* 0x4005981e : jsr fx_early au lieu de jsr 0x400a7d4a (la boucle des voix, a2 = l'état du bloc, son 2e argument,
 * le même que l'étage de sortie 0x400567ba reçoit et passe au réglage en 0x400567d6). Le réglage garde d2-d5/a2-a5 ;
 * la boucle des voix trouve ses arguments sur la pile comme avant. En 0x400567d6, l'appel d'origine est remplacé par
 * ce qu'il laissait : MACSR 0x20, acc0 et acc1 à zéro. */
fx_early:
	tst.b	tm_ready			/* une fois : WAVE jusqu'à T16 (LFO Turing Machine, tm_hooks.S, notes/119) */
	bne.s	0f
	jsr	tm_init
0:	clr.l	fx_setup
	tst.l	fx_off				/* effets arrêtés : ni réglage ni DMA */
	bne.s	1f
	move.l	%a2, -(%sp)
	jsr	0x4005802e
	addq.l	#4, %sp
	moveq	#1, %d0
	move.l	%d0, fx_setup
1:	jmp	0x400a7d4a
