/* Échelle et longueur du pattern recopiées dans les pistes au passage Mod PTN -> TRK (menu PAGE, notes/129), écrit par
 * le firmware sans le Syntakt (tools/gen_md_combos.py, SCL_HOOKS). MIT License, Copyright (c) 2026 Modded Cycles
 * contributors.
 *
 * L'OS d'origine (notes/126 §3) : en mode PTN, une seule échelle (octet 26 de l'en-tête du pattern) et une seule
 * longueur (mot 20, recopiée aussi dans les six pistes par la ligne Len du menu, 0x4002f982) ; en mode TRK, celles de
 * chaque piste (+715 et +713 des données de la piste). Rien ne recopie l'échelle du pattern dans les pistes au passage
 * en TRK : elles gardent la leur, x1 si on ne l'a jamais réglée. Ici, après le changement de mode de l'OS, si le pattern
 * vient de passer en TRK, chaque piste reçoit la longueur et l'échelle de l'en-tête par les fonctions de l'OS qui les
 * écrivent quand on tourne le bouton (bornes et avis de changement compris). Tâche de l'interface, une fois par appui :
 * aucun coût audio. */
	.globl	scl_mode

	.section .text.scl_hooks, "ax"

/* 0x4002f832 (6 o) : jmp scl_mode au lieu de jmp 0x4000cba6, fin de la ligne Mod du menu PAGE (0x4002f7e4 : en-tête
 * du pattern actif, mode ^ 1). Même contrat que 0x4000cba6 (fonction C : 4(sp) l'en-tête, 8(sp) le nouveau mode,
 * d0-d1/a0-a1 libres, le reste gardé) : on l'appelle, puis, nouveau mode 1 (TRK) et mode lu 1 après l'appel, pour
 * chaque piste i = 0..5 : longueur (0x4000c994) -> 0x40016aec, échelle (0x4000caf2) -> 0x40016bc4. Passage en PTN :
 * rien de plus que l'OS.
 * La piste i est 0x4000cfcc(pattern, i) = pattern + 0x70 + 88 i, où pattern = 0x4000f208(0x400cf866()), l'objet dont
 * l'en-tête est pattern + 44 (0x4000d0dc), comme les lignes Len (0x4002f9fc) et Scl (0x4000f23e) de l'OS. v1.16..v1.17
 * passaient l'en-tête à 0x4000cfcc : « pistes » décalées de 44 o, 0x40016aec appelait une fausse vtable, EXCEPTION
 * V04 à chaque passage PTN -> TRK (retour d'un utilisateur, 01/12/2026, notes/129 §5). On refait donc le chemin de
 * l'OS et on ne touche à rien si son en-tête n'est pas celui reçu. */
scl_mode:
	movea.l	4(%sp), %a0
	move.l	8(%sp), %d0
	lea	-16(%sp), %sp
	movem.l	%d2-%d3/%a2-%a3, (%sp)
	movea.l	%a0, %a2
	move.l	%d0, %d2
	move.l	%d2, -(%sp)
	move.l	%a2, -(%sp)
	jsr	0x4000cba6
	addq.l	#8, %sp
	moveq	#1, %d0
	cmp.l	%d2, %d0
	bne.s	9f
	move.l	%a2, -(%sp)
	jsr	0x4000c964
	addq.l	#4, %sp
	moveq	#1, %d1
	cmp.l	%d0, %d1
	bne.s	9f
	jsr	0x400cf866
	move.l	%d0, -(%sp)
	jsr	0x4000f208
	movea.l	%d0, %a3
	move.l	%a3, (%sp)
	jsr	0x4000d0dc
	addq.l	#4, %sp
	cmpa.l	%d0, %a2
	bne.s	9f
	moveq	#0, %d3
1:	move.l	%d3, -(%sp)
	move.l	%a3, -(%sp)
	jsr	0x4000cfcc
	addq.l	#8, %sp
	move.l	%d0, %d2
	move.l	%a2, -(%sp)
	jsr	0x4000c994
	addq.l	#4, %sp
	move.l	%d0, -(%sp)
	move.l	%d2, -(%sp)
	jsr	0x40016aec
	addq.l	#8, %sp
	move.l	%a2, -(%sp)
	jsr	0x4000caf2
	addq.l	#4, %sp
	move.l	%d0, -(%sp)
	move.l	%d2, -(%sp)
	jsr	0x40016bc4
	addq.l	#8, %sp
	addq.l	#1, %d3
	moveq	#6, %d0
	cmp.l	%d3, %d0
	bne.s	1b
9:	movem.l	(%sp), %d2-%d3/%a2-%a3
	lea	16(%sp), %sp
	rts
