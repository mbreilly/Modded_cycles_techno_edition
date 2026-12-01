/* Crochets de Trk Trig (notes/85), liés avec track_select.c dans des masques de sprites libérés
 * (tools/gen_track_select.py). -D MODS_MENU_ADD, SC_MENU_ADD, SC_TICK : symboles de Mod Settings et du sidechain. */
	.globl	ts_cfg_tail, ts_pad, ts_label

	.section .text.ts_hooks, "ax"

/* Juste avant ts_cfg_tail, comme avant sc_cfg_tail (sc_hooks.S) : « MODS » et la fonction d'horloge, que cm_mods
 * du moniteur CPU trouve par le jmp de 0x4003c99a. */
	.long	0x4d4f4453
	.long	SC_TICK
/* 0x4003c99a : jmp ts_cfg_tail au lieu de jmp sc_cfg_tail (fin du constructeur du Config Menu, a2 = le menu). Ce
 * que fait sc_cfg_tail (la ligne Mods, sa page, les lignes du sidechain), puis notre ligne, puis l'épilogue. */
ts_cfg_tail:
	move.l	%a2, -(%sp)
	jsr	MODS_MENU_ADD
	jsr	SC_MENU_ADD
	jsr	ts_menu_add
	addq.l	#4, %sp
	movem.l	-104(%fp), %d2-%d7/%a2-%a5
	unlk	%fp
	rts

/* 0x4001d370 (6 o) : jmp ts_pad au lieu de addq.l #4,sp ; tst.b d7 ; beq.s 0x4001d34e, dans le consommateur des
 * pads (PadsView, 0x4001d180), juste après la sélection de la piste (0x40023c90). d7 : TRK tenu (0x4007faf4(2)).
 * L'OS joue le son si TRK n'est pas tenu (0x4001d34e), sinon va en 0x4001d376 (RETRIG...). Trk Trig OFF : d7 inversé,
 * la piste est choisie sans son, et TRK + piste joue. d0-d1/a0-a1 sont libres ici (après un appel C). */
ts_pad:
	addq.l	#4, %sp
	jsr	ts_quiet
	tst.l	%d0
	beq.s	1f
	tst.b	%d7
	seq	%d7				/* octet bas : 0 <-> 0xff (d7 vaut 0 ou 1 en octet bas, après neg.l) */
1:	tst.b	%d7
	beq.s	2f
	jmp	0x4001d376
2:	jmp	0x4001d34e

	.section .text.ts_label, "ax"

/* Libellé de la ligne, comme sc_label : la std::string rendue est construite en a0. */
ts_label:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	ts_text
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
ts_text:
	.asciz	"Trk Trg"
