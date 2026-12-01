/* Crochets du sidechain gardé avec le projet (notes/86), liés avec sc_project.c dans des masques de sprites libérés
 * (tools/gen_sc_project.py). */
	.globl	sp_save, sp_load

	.section .text.sp_hooks, "ax"

/* 0x4005ba32 (6 o) : jsr sp_save au lieu de jsr 0x4008f1f0, dans l'écriture du projet 0x4005ba0a : la copie des 64 o
 * du bloc de réglages (4(sp) le fichier + 14736, 8(sp) la mémoire + 30642, 12(sp) 64), puis nos octets. L'appelant
 * dépile lui-même les arguments et n'utilise ensuite ni d0-d1 ni a0-a1. */
sp_save:
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	0x4008f1f0
	lea	12(%sp), %sp
	move.l	4(%sp), -(%sp)
	jsr	sp_put
	addq.l	#4, %sp
	rts

/* 0x4005b8c6 (6 o) : jsr sp_load au lieu de jsr 0x4005b3b4 (pc-relatif) ; addq.l #8,sp, dans la lecture du projet
 * 0x4005b894 (version 4) : 4(sp) la mémoire + 30642, 8(sp) le fichier + 14736. La lecture d'origine, puis nos
 * octets si elle a réussi ; d0 (le résultat, testé ensuite) gardé, les deux arguments dépilés comme le addq.l. */
sp_load:
	move.l	8(%sp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	0x4005b3b4
	addq.l	#8, %sp
	tst.b	%d0
	beq.s	1f
	move.l	%d0, -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	sp_get
	addq.l	#4, %sp
	move.l	(%sp)+, %d0
1:	movea.l	(%sp)+, %a0
	addq.l	#8, %sp
	jmp	(%a0)
