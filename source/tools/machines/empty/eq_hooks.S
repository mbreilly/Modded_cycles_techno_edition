/* Crochets de l'EQ master (notes/101, master_eq.c), écrits par le firmware sans le Syntakt (tools/gen_machines.py,
 * EQ_HOOKS). MIT License, Copyright (c) 2026 Modded Cycles contributors (voir master_eq.c). */
	.globl	eq_out, eq_psave, eq_pload, eq_enc_th

	.section .text.eq_hooks, "ax"

/* 0x40056b38 (8 o) : jsr eq_out ; bra.s 0x40056b48 au lieu de pea 4 ; pea 0x8000b990, dans l'étage de sortie
 * 0x400567ba, une fois le mix stéréo fait (six pistes, retours du delay et de la reverb) : sa mise à l'échelle
 * d'origine (jsr 0x400565c6 ; addq.l #8,sp, sautés), puis l'EQ. La suite (0x40056b48) ne lit ni d0-d1 ni a0-a1 ;
 * MACSR vaut 0xa0 (posé en 0x40056a42, rendu par 0x400565c6). */
eq_out:
	pea	4
	pea	0x8000b990
	jsr	0x400565c6
	addq.l	#8, %sp
	jmp	eq_process

/* 0x4005ba6c (18 o) : jsr eq_psave + 6 nop au lieu de move.l d3,-(sp) ; pea 4332(a3) ; pea 4336(a2) ; jsr 0x4005b95c
 * (pc-relatif) ; lea 12(sp),sp, dans l'écriture du projet 0x4005ba0a (a2 = le fichier, a3 = la mémoire, d3) : l'appel
 * d'origine, puis nos octets dans le bloc de réglages du fichier (+14736). d0 (son résultat, rendu par 0x4005ba0a)
 * gardé. */
eq_psave:
	move.l	%d3, -(%sp)
	pea	4332(%a3)
	pea	4336(%a2)
	jsr	0x4005b95c
	lea	12(%sp), %sp
	move.l	%d0, -(%sp)
	pea	14736(%a2)
	jsr	eq_put
	addq.l	#4, %sp
	move.l	(%sp)+, %d0
	rts

/* 0x4005b8dc (10 o) : jsr eq_pload ; nop ; nop au lieu de clr.l d2 ; lea 4(a3),a4 ; lea 0x4005b4ec(pc),a5, dans la
 * lecture du projet 0x4005b894 (version 4, a3 = le fichier), après la lecture du bloc de réglages (réussie, ou les
 * défauts) : nos valeurs du bloc du fichier, puis les trois instructions remplacées. */
eq_pload:
	pea	14736(%a3)
	jsr	eq_get
	addq.l	#4, %sp
	clr.l	%d2
	lea	4(%a3), %a4
	lea	0x4005b4ec, %a5
	rts

/* 0x401005d0 : la 2e table virtuelle de la page des paramètres (0x401005c8, this - 4), par où l'OS envoie les potards ;
 * d'origine 0x4001f976 (subq.l #4,4(sp) ; bra 0x4001f4f0). Le même relais vers eq_enc (comme mc_enc_th, notes/88). */
eq_enc_th:
	subq.l	#4, 4(%sp)
	jmp	eq_enc
