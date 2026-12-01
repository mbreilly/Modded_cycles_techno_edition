/* Crochets de Mach Clk (notes/88), liés avec machine_click.c dans des masques de sprites libérés
 * (tools/gen_machine_click.py). -D MODS_MENU_ADD, SC_MENU_ADD, TS_MENU_ADD, SC_TICK : symboles de Mod Settings, du
 * sidechain et de Trk Trig. */
	.globl	mc_cfg_tail, mc_ctor, mc_dtor, mk_held, pk_hook, gk_hook, pk_frame, pk_flash, mc_show, mc_enc_th, mc_label, kl_label

	.section .text.mc_hooks, "ax"

/* Juste avant mc_cfg_tail, comme avant ts_cfg_tail (ts_hooks.S) : « MODS » et la fonction d'horloge, que cm_mods
 * du moniteur CPU trouve par le jmp de 0x4003c99a. */
	.long	0x4d4f4453
	.long	SC_TICK
/* 0x4003c99a : jmp mc_cfg_tail au lieu de jmp ts_cfg_tail (fin du constructeur du Config Menu, a2 = le menu). Ce
 * que fait ts_cfg_tail (la ligne Mods, sa page, les lignes du sidechain, Trk Trig), puis notre ligne, puis
 * l'épilogue. */
mc_cfg_tail:
	move.l	%a2, -(%sp)
	jsr	MODS_MENU_ADD
	jsr	SC_MENU_ADD
	jsr	TS_MENU_ADD
	jsr	mc_menu_add
	addq.l	#4, %sp
	movem.l	-104(%fp), %d2-%d7/%a2-%a5
	unlk	%fp
	rts

/* 0x400a22b0 (8 o) : jmp mc_ctor ; nop au lieu de lea -36(sp),sp ; movem.l d2-d3/a2-a4,(sp), début du constructeur
 * de l'écran MACHINES (DrumSelect, appelé à chaque ouverture) : plus de machine montrée. d0 est libre (début de
 * fonction). */
mc_ctor:
	moveq	#-1, %d0
	move.l	%d0, mc_cur
	addq.l	#1, mc_open			/* un écran MACHINES de plus (Mach Knb) */
	lea	-36(%sp), %sp
	movem.l	%d2-%d3/%a2-%a4, (%sp)
	jmp	0x400a22b8

	.section .text.mk_hooks, "ax"

/* 0x400f43ca (8 o) : jmp mc_dtor ; nop au lieu de lea -16(sp),sp ; movem.l d2/a2-a4,(sp), début du destructeur de
 * DrumSelect, par où passent ses quatre destructeurs (0x400f4472, 0x400f447c, 0x400f4486 et ses relais) : un écran
 * de moins. Aucun registre touché. */
mc_dtor:
	tst.l	mc_open
	ble.s	1f
	subq.l	#1, mc_open
1:	lea	-16(%sp), %sp
	movem.l	%d2/%a2-%a4, (%sp)
	jmp	0x400f43d2

/* 0x4007faf4 (6 o) : jmp mk_held au lieu de move.l d2,-(sp) ; move.l 8(sp),d0, début de « touche logique tenue ? »
 * (code) -> 0 / 1. L'OS ne demande jamais le code 5 (MACHINES) : seuls nos potards (filtre, paramètres de plus,
 * effets) le font. Code 5 et mk_layer (un écran MACHINES ouvert et Mach Knb ON, ou la couche de PUNCH) : 1. Sinon la
 * fonction de l'OS. Comme elle, ne change que d0, d1 et a0 (a1 sauvé autour de mk_layer, compilé). */
mk_held:
	moveq	#5, %d0
	cmp.l	4(%sp), %d0
	bne.s	1f
	move.l	%a1, -(%sp)
	jsr	mk_layer
	movea.l	(%sp)+, %a1
	tst.l	%d0
	beq.s	1f
	moveq	#1, %d0
	rts
1:	move.l	%d2, -(%sp)
	move.l	8(%sp), %d0
	jmp	0x4007fafa

	.section .text.pk_hooks, "ax"

/* 0x4001c2ae (8 o) : jmp pk_hook ; nop au lieu de move.l d3,-(sp) ; jsr 0x400724a0, le cas PUNCH (code 6) des touches
 * de la page des paramètres (table de sauts 0x4001c100) ; d3 = l'événement, a2 = la page, fp = son cadre. pk_key :
 * -1 : la suite de l'OS ; 1 : traitée (0x4001c2a8, d2 = 1) ; 0 : à la vue de base (0x4001c608), comme l'OS. */
pk_hook:
	move.l	%d3, -(%sp)
	move.l	%a2, -(%sp)
	jsr	pk_key
	addq.l	#8, %sp
	tst.l	%d0
	bmi.s	1f
	beq.s	2f
	jmp	0x4001c2a8
2:	jmp	0x4001c608
1:	move.l	%d3, -(%sp)
	jsr	0x400724a0
	jmp	0x4001c2b6

/* 0x4001cbfe (8 o) : jmp pk_frame ; nop au lieu de link.w fp,#-60 ; movem.l d2-d7/a2-a5,(sp), début de l'image des
 * LED de la page des paramètres : pk_led (ne touche que d0, d1, a0, a1, libres au début d'une fonction), puis l'OS. */
pk_frame:
	jsr	pk_led
	link.w	%fp, #-60
	movem.l	%d2-%d7/%a2-%a5, (%sp)
	jmp	0x4001cc06

/* 0x40005f22 (10 o) : move.l d2,-(sp) ; jsr pk_flash ; addq.l #4,sp au lieu de pea 6 ; move.l d2,-(sp) ;
 * jsr (a3) ; addq.l #8,sp, dans le clignotement de l'OS (0x40005efc, 2 Hz, minuteurs des LED) : une LED en état 3
 * s'allume 6 ticks de 120 Hz à chaque passage. Celle de PUNCH (0x13) pendant sa couche, celle de GATE (0x14) pendant
 * la couche de l'EQ : un passage sur deux seulement (la phase 0x404a90f4, 0..3, impaire : rien), donc 1 Hz (demande
 * de m_reilly du 29/10/2026 : moitié moins vite). Le reste : 0x4008e8c4(LED, 6), comme l'OS (a3). */
	.section .text.pk_flash, "ax"
pk_flash:
	move.l	4(%sp), %d0
	moveq	#0x13, %d1
	cmp.l	%d0, %d1
	bne.s	3f
	tst.l	pk_layer
	bra.s	4f
3:	moveq	#0x14, %d1
	cmp.l	%d0, %d1
	bne.s	1f
	tst.l	gk_layer
4:	beq.s	1f
	move.l	0x404a90f4, %d1
	btst	#0, %d1
	bne.s	2f
1:	pea	6
	move.l	%d0, -(%sp)
	jsr	0x4008e8c4
	addq.l	#8, %sp
2:	rts

/* « EQL1 » et l'adresse de gk_layer juste avant gk_hook, la cible du jmp de 0x4001c326 : l'EQ master de la charge
 * utile (master_eq.c) y lit la couche. */
	.section .text.gk_hooks, "ax"
	.long	0x45514c31
	.long	gk_layer
/* 0x4001c326 (8 o) : jmp gk_hook ; nop au lieu de move.l d3,-(sp) ; jsr 0x40072434, le cas GATE (code 7) des touches
 * de la page des paramètres (table de sauts 0x4001c100) ; d3 = l'événement, a2 = la page. gk_key : -1 : la suite de
 * l'OS (FUNC + GATE) ; sinon traitée (0x4001c2a8, d2 = 1) : sans FUNC, l'OS ne fait rien non plus d'un relâchement. */
gk_hook:
	move.l	%d3, -(%sp)
	move.l	%a2, -(%sp)
	jsr	gk_key
	addq.l	#8, %sp
	tst.l	%d0
	bmi.s	1f
	jmp	0x4001c2a8
1:	move.l	%d3, -(%sp)
	jsr	0x40072434
	jmp	0x4001c32e

	.section .text.mc_hooks2, "ax"

/* 0x400a25cc (6 o) : jmp mc_show au lieu de movea.l (a3),a0 ; pea 0x29, dans le dessin de l'écran MACHINES, hors
 * verrou sur un trig : l'OS lit la machine de la piste (vt[28](son, 0x29) >> 8) dans d3, puis 0x400a25e0 la borne et
 * la dessine (la liste de notes/59 compris). d3 devient la machine montrée par mc_shown. a2 = la vue, d5 = la piste ;
 * d0, d1, a0, a1 sont réécrits après 0x400a25e0 avant d'être lus. */
mc_show:
	movea.l	(%a3), %a0
	pea	0x29
	move.l	%a3, -(%sp)
	movea.l	28(%a0), %a0
	jsr	(%a0)
	addq.l	#8, %sp
	move.l	%d0, %d3
	asr.l	#8, %d3
	move.l	%a2, -(%sp)
	move.l	%d5, -(%sp)
	move.l	%d3, -(%sp)
	jsr	mc_shown
	lea	12(%sp), %sp
	move.l	%d0, %d3
	jmp	0x400a25e0

/* Relais de la 2e table (vt +0x60 du groupe 0x40117918, 0x400a2926 dans l'OS : subq.l #4,4(sp) ; bra potards). */
mc_enc_th:
	subq.l	#4, 4(%sp)
	jmp	mc_enc

	.section .text.mc_label, "ax"

/* Libellé de la ligne, comme ts_label : la std::string rendue est construite en a0. */
mc_label:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	mc_text
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
mc_text:
	.asciz	"Mch Clk"
	.balign	2

/* Libellé de la ligne Knob Lyr, comme mc_label. */
kl_label:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	kl_text
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
kl_text:
	.asciz	"Knb Lyr"
