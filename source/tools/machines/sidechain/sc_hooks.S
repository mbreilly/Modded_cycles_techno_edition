/* Crochets du sidechain (notes/81 §2), liés avec sidechain.c dans des masques de sprites libérés
 * (tools/gen_sidechain.py). -D MODS_TICK, MODS_MENU_ADD : symboles de Mod Settings (12-mod-settings.json). */
	.globl	sc_cfg_tail, sc_post, sc_label, sc_nrpn

	.section .text.sc_hooks, "ax"

/* Juste avant sc_cfg_tail, comme avant cfg_tail (mods_hooks.S) : « MODS » et la fonction d'horloge. L'horloge de
 * l'interface du moniteur CPU (cm_mods) les trouve par le jmp de 0x4003c99a, qui vise maintenant sc_cfg_tail :
 * sc_tick, qui appelle mods_tick puis sauve un changement MIDI du sidechain. */
	.long	0x4d4f4453
	.long	sc_tick
/* 0x4003c99a : jmp sc_cfg_tail au lieu de jmp cfg_tail (fin du constructeur du Config Menu, a2 = le menu). Ce que
 * fait cfg_tail (la ligne Mods et sa page), puis nos lignes dans la page, puis l'épilogue d'origine. */
sc_cfg_tail:
	move.l	%a2, -(%sp)
	jsr	MODS_MENU_ADD
	jsr	sc_menu_add
	addq.l	#4, %sp
	movem.l	-104(%fp), %d2-%d7/%a2-%a5
	unlk	%fp
	rts

/* 0x4005985c : jsr sc_post au lieu de jsr 0x40056ea8, dans la fonction audio 0x4005979e, après le filtre de piste
 * (0x40059852) et avant le mixeur ; a3 = son argument, 16(a3) = masque des trigs du bloc. 4(sp) reste l'argument
 * de 0x40056ea8. */
sc_post:
	move.l	16(%a3), -(%sp)
	jsr	sc_run
	addq.l	#4, %sp
	jmp	0x40056ea8

/* Libellé d'une ligne, comme item_label (mods_hooks.S) et 0x4002cc44 : la std::string rendue est construite en a0
 * depuis sc_labels[r], r gardé dans la fermeture. */
sc_label:
	movea.l	4(%sp), %a1
	movea.l	(%a1), %a1
	move.l	(%a1), %d0
	lea	sc_labels, %a1
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	move.l	(%a1, %d0.l*4), -(%sp)
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts

/* 0x4000b442 : jmp sc_nrpn ; nop au lieu de jmp nrpn_fx ; nop (Mod Settings), en tête de la méthode NRPN du canal FX
 * (objet, numéro, valeur 14 bits ; notes/78). 1:50..1:55 (178..183) : sc_midi(numéro - 178, valeur), rend 0 comme
 * l'OS pour un NRPN sans paramètre. Tout autre numéro : nrpn_fx (1:47, puis la méthode de l'OS). */
sc_nrpn:
	move.l	8(%sp), %d0
	subi.l	#178, %d0
	moveq	#5, %d1
	cmp.l	%d0, %d1
	bcs.s	1f
	move.l	12(%sp), -(%sp)
	move.l	%d0, -(%sp)
	jsr	sc_midi
	addq.l	#8, %sp
	moveq	#0, %d0
	rts
1:	jmp	NRPN_FX
