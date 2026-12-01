/* Crochets de la polarité du LFO (notes/81 §1), liés avec polarity.c dans des masques de sprites libérés
 * (tools/gen_lfo_polarity.py). -D SC_NRPN : sc_nrpn du sidechain (63-sidechain.json). */
	.globl	pol_apply, pol_setup_tail, pol_nrpn, pol_label

	.section .text.pol_apply, "ax"

/* 0x40091cda (6 o) : jsr pol_apply au lieu de mvs.b (a4),d2 ; moveq #32,d5 ; mvs.w d2,d1, début de la modulation
 * dans les LFO (0x40091ab2). d0 = la sortie du LFO (forme sous le fondu, environ -2^31..2^31), a6 = le fondu
 * (0..0x3fffffff, posé en 0x40091c56), d4 = WAVE bornée à 0..6, 48(sp) = la piste (44(sp) de la fonction, compteur
 * de 0x40091d2c). Piste en UNI, forme autre que EXP (4) et RMP (5) : d0 = max(0, d0 / 2 + fondu). La sortie gardée
 * pour le bloc suivant (4(a2), rangée en 0x40091cd6) reste bipolaire. d1, d2 et d5 sont rendus comme l'OS les
 * laisse ; a0 et a1 sont réécrits avant usage (0x40091cee). */
pol_apply:
	tst.b	pol_ready
	bne.s	1f
	move.l	%d0, -(%sp)
	jsr	pol_load
	move.l	(%sp)+, %d0
1:	move.l	48(%sp), %d1
	move.b	pol_mask, %d2
	btst	%d1, %d2
	beq.s	2f
	moveq	#4, %d2
	cmp.l	%d4, %d2
	beq.s	2f
	moveq	#5, %d2
	cmp.l	%d4, %d2
	beq.s	2f
	asr.l	#1, %d0
	add.l	%a6, %d0
	bpl.s	2f
	moveq	#0, %d0
2:	mvs.b	(%a4), %d2
	moveq	#32, %d5
	mvs.w	%d2, %d1
	rts

	.section .text.pol_hooks, "ax"

/* 0x40026ea0 (6 o) : jmp pol_setup_tail au lieu de movem.l 24(sp),d2-d6/a2-a6, épilogue du constructeur du menu
 * LFO Setup (0x40026b4c, a2 = le menu, ses trois lignes ajoutées). Notre ligne, puis l'épilogue d'origine. */
pol_setup_tail:
	move.l	%a2, -(%sp)
	jsr	pol_menu_add
	addq.l	#4, %sp
	movem.l	24(%sp), %d2-%d6/%a2-%a6
	lea	128(%sp), %sp
	rts

/* 0x4000b442 : jmp pol_nrpn ; nop au lieu de jmp sc_nrpn ; nop (sidechain), en tête de la méthode NRPN du canal FX
 * (objet, numéro, valeur 14 bits). 1:56 (184) : pol_midi(valeur), rend 0 comme l'OS pour un NRPN sans paramètre.
 * 1:59..1:79 : smp_nrpn si le firmware a SMP (notes/93 ; 1:63..1:65 : l'EQ master, notes/101 ; 1:66..1:73 : les projets,
 * notes/109). Tout autre numéro : sc_nrpn (1:50..1:55, puis 1:47 de Mod
 * Settings, puis la méthode de l'OS). */
pol_nrpn:
	move.l	8(%sp), %d0
	cmpi.l	#184, %d0
	bne.s	1f
	move.l	12(%sp), -(%sp)
	jsr	pol_midi
	addq.l	#4, %sp
	moveq	#0, %d0
	rts
1:	jmp	pol_smp

/* 1:59..1:62 (187..190) : les samples du greffon (notes/93) ; 1:63..1:65 (191..193) : l'EQ master (notes/101) ;
 * 1:66..1:73 (194..201) : la liste des projets, leur chargement, enregistrer d'abord ou non (notes/109) ; 1:74..1:79
 * (202..207) : l'arpégiateur (notes/125 §9). Si 0x40032ae6 est le jmp de la ligne Transfer (firmware
 * avec SMP, smp_transfer.S) et que sa cible est précédée de « SMPN » et d'un pointeur non nul : smp_nrpn(numéro,
 * valeur), rend 0. Sinon, comme tout autre numéro : sc_nrpn. d0 = le numéro. */
	.section .text.pol_smp, "ax"
pol_smp:
	cmpi.l	#187, %d0
	bcs.s	2f
	cmpi.l	#207, %d0
	bhi.s	2f
	move.w	0x40032ae6, %d1
	cmpi.w	#0x4ef9, %d1
	bne.s	2f
	movea.l	0x40032ae8, %a0
	move.l	-16(%a0), %d1
	cmpi.l	#0x534d504e, %d1
	bne.s	2f
	move.l	-12(%a0), %d1
	beq.s	2f
	movea.l	%d1, %a0
	move.l	12(%sp), -(%sp)
	move.l	%d0, -(%sp)
	jsr	(%a0)
	addq.l	#8, %sp
	moveq	#0, %d0
	rts
2:	jmp	SC_NRPN

	.section .text.pol_hooks, "ax"

/* Libellé de la ligne, comme mc_label : la std::string rendue est construite en a0. */
pol_label:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	pol_text
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
pol_text:
	.asciz	"Pol"
