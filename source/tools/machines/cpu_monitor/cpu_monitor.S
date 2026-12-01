/* Moniteur de charge du processeur (notes/61) : la page System de Model-TG (TinyGregAudio, MIT, LICENSE-Model-TG,
 * src/model_tg.s : « AUDIO LOAD PROFILE », « System: CPU and RAM on a page of their own », lm_add_row, mm_open),
 * sans Model-TG et sans la mémoire des échantillons (RAM, FREE) ni la part de chaque piste. Lié par cpu_monitor.ld
 * dans des masques de sprites 48x22 libérés ; les écritures sur l'OS sont dans tools/gen_cpu_monitor.py (HOOKS,
 * POINTERS).
 *
 *   Mesure : l'interruption audio (un bloc de 32 échantillons, 0x40058c5e sur le vecteur 0x400002fc) passe d'abord
 *   par cm_isr, qui note le compteur du minuteur DMA 2 (0xfc07800c, celui que note aussi l'interruption du
 *   séquenceur 0x400589c0) ; cm_out, à la place de l'appel de l'étage de sortie (mix, effets d'envoi, master) dans la
 *   fonction audio, le note de nouveau. Temps occupé sur temps entre deux débuts de bloc = la part du processeur que
 *   prend l'audio, quelle que soit la vitesse du minuteur. CPU : sommes des deux, divisées par 2 ensemble quand la
 *   seconde dépasse 2^24 (une moyenne glissante) ; PEAK : le pire bloc depuis l'ouverture de la page.
 *   Page : une ligne « CPU » après les autres dans Device Config ; un appui ouvre une page plein écran, la page des
 *   machines de l'OS (DrumSelect) avec notre dessin, nos touches, notre molette (vtable recopiée, cm_vt). Return la
 *   ferme ; elle se redessine toutes les CM_REDRAW blocs (horloge de l'interface : les emplacements vides de
 *   LedHandler, comme Model-TG).
 *   Part de chaque piste (29/10/2026, la seconde page de Model-TG, sys_r2) : cm_vs et cm_ve au début et à la fin de
 *   chaque tour de la boucle des 6 voix (0x400a7d96, 0x400a7e38 : tout le travail d'une piste, machine, changement
 *   de machine, passerelle des machines ajoutées, prise 6CH) ajoutent sa durée à cm_trk[piste], divisées par 2 avec
 *   cm_per. DATA à droite : la page des pistes (T1..T6, TRACKS leur somme, OTHER le reste : filtre et FX de piste,
 *   mixeur, effets d'envoi, sortie, TOTAL = CPU), en dixièmes de % ; DATA à gauche : CPU et PEAK. */

	.equ	DTIM2, 0xfc07800c		/* compteur du minuteur DMA 2 */
	.equ	ISR_AUDIO, 0x40058c5e		/* l'interruption audio d'origine */
	.equ	OUT_STAGE, 0x400567ba		/* étage de sortie (sortie, état), appelé en 0x40059872 */
	.equ	ALLOC, 0x40080064
	.equ	FREE_CLOSURE, 0x400cf044
	.equ	MENUITEM_CTOR, 0x400734b0
	.equ	MENUVIEW_ADDITEM, 0x40072ce6
	.equ	FORMAT_STRING, 0x400f980c
	.equ	SLOT2_MANAGER, 0x4002f188
	.equ	GENERIC_MANAGER, 0x4002f136
	.equ	CFG_RESUME, 0x40032af4		/* après le moveml de la fin du constructeur de Device Config */
	.equ	VIEWS_UP, 0x40fe4178		/* non nul quand les vues sont prêtes */
	.equ	VT_SRC, 0x40117918		/* groupe des vtables de DrumSelect */
	.equ	VT_LEN, 0xb0
	.equ	PAGE_SIZE, 0xd0
	.equ	PAGE_CTOR, 0x400a22b0		/* constructeur de DrumSelect */
	.equ	OP_NEW, 0x400802e0
	.equ	REF_VT, 0x401000c4		/* le porteur de la référence, comme l'ouvre 0x4001ca40 */
	.equ	DTOR0, 0x400f43ca
	.equ	DTOR1, 0x400f4486
	.equ	KEY_CODE, 0x4007240c		/* (événement) -> code */
	.equ	KEY_CLICK, 0x40072434		/* (événement) -> bit 4 */
	.equ	KEY_STOCK, 0x40075f3c		/* aiguillage des touches de la vue */
	.equ	KEY_RETURN, 12
	.equ	IS_DATA, 0x4006f6ce		/* (événement) -> la molette DATA ? */
	.equ	ENC_BASE, 0x4006fb90
	.equ	REDRAW, 0x40076082		/* (vue) : à redessiner */
	.equ	FILL, 0x40070dea		/* (écran, x0, y0, x1, y1, couleur) */
	.equ	TEXT, 0x40071a04		/* (écran, police, x, y, drapeaux, format, ...) */
	.equ	FONT, 0x40ea14cc		/* petite police */
	.equ	S_FMT_S, 0x40124b58		/* "%s" */
	.equ	CM_REDRAW, 750			/* blocs : une demi-seconde */
	.equ	VL_START, 0x400a7d9c		/* boucle des voix : après move.l d5,d0 ; asr.l d2,d0 ; moveq #1,d1 */
	.equ	VL_NEXT, 0x400a7e40		/* boucle des voix : après addq.l #1,d2 ; addi.l #128,d3 */
	.equ	ENC_STEP, 0x4006f73a		/* (événement, 1, 8) -> pas de la molette */

	.globl	cm_isr, cm_out, cm_cfg, cm_led, cm_row, cm_lab, cm_press, cm_nop, cm_open, cm_add_row
	.globl	cm_render, cm_key, cm_enc, cm_enc_th, cm_dtor0, cm_dtor1, cm_pct, cm_bar
	.globl	cm_vt, cm_obj, cm_t0, cm_prev, cm_busy, cm_per, cm_max, cm_blk, cm_last
	.globl	cm_vs, cm_ve, cm_th, cm_dturn, cm_r2, cm_t10, cm_trk, cm_ts, cm_pg

/* ---- mesure -------------------------------------------------------------------------------------------------------
 * cm_isr : sur le vecteur de l'interruption audio (0x4005966c : l'adresse rangée en 0x400002fc). Rien d'autre que d0,
 * rendu ; le SR est dans la pile de l'exception. */
	.section .text.isr, "ax"
cm_isr:
	move.l	%d0, -(%sp)
	move.l	DTIM2, %d0
	move.l	%d0, cm_t0
	move.l	(%sp)+, %d0
	jmp	ISR_AUDIO

/* cm_out(sortie, état) : 0x40059872, jsr cm_out à la place de jsr OUT_STAGE. L'étage de sortie avec les mêmes
 * arguments, puis la durée du bloc. d0, d1, a0, a1 détruits (l'appelant ne les relit pas : 0x40059878 dépile et rend
 * a2, a3). */
cm_out:
	move.l	8(%sp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	OUT_STAGE
	addq.l	#8, %sp
	addq.l	#1, cm_blk
	move.l	DTIM2, %d0
	sub.l	cm_t0, %d0			/* occupé */
	bmi.s	2f
	move.l	cm_t0, %d1
	tst.l	cm_prev
	beq.s	1f
	sub.l	cm_prev, %d1			/* période */
	ble.s	1f
	add.l	%d0, cm_busy
	add.l	%d1, cm_per
	lea	cm_c100, %a1
	mulu.l	(%a1), %d0
	divu.l	%d1, %d0			/* ce bloc, en % */
	cmp.l	cm_max, %d0
	bls.s	3f
	move.l	%d0, cm_max
3:	move.l	cm_per, %d0			/* les deux assez petits pour x 100 */
	andi.l	#0xff000000, %d0
	beq.s	1f
	move.l	cm_per, %d0
	lsr.l	#1, %d0
	move.l	%d0, cm_per
	move.l	cm_busy, %d0
	lsr.l	#1, %d0
	move.l	%d0, cm_busy
	jsr	cm_th				/* et les pistes */
1:	move.l	cm_t0, %d0
	move.l	%d0, cm_prev
2:	rts

/* ---- la ligne dans Device Config ----------------------------------------------------------------------------------
 * Le constructeur de Device Config (DeviceSettingsMenuView, 0x40032726 : USB mode, LCD, LED, Contrast) finit par
 * moveml 24(sp),d2-d6/a2-fp en 0x40032aee, le menu dans a2 : jmp cm_cfg à la place. Une ligne de plus, puis la fin
 * d'origine. */
	.section .text.cfg, "ax"
cm_cfg:
	lea	-16(%sp), %sp
	movem.l	%d0-%d1/%a0-%a1, (%sp)
	pea	cm_row
	move.l	%a2, -(%sp)
	jsr	cm_add_row
	addq.l	#8, %sp
	movem.l	(%sp), %d0-%d1/%a0-%a1
	lea	16(%sp), %sp
	movem.l	24(%sp), %d2-%d6/%a2-%fp
	jmp	CFG_RESUME

/* les fermetures de la ligne. Libellé : a0 = la String de sortie. */
cm_lab:
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	pea	cm_s_row
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	FORMAT_STRING
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
cm_nop:
	moveq	#0, %d0
	rts

/* cm_ext : l'horloge de l'interface (cm_led) prêtée au chargement des échantillons de SMP (notes/74 §7). Si
 * 0x40032ae6 est un jmp (firmware sans le Syntakt avec la ligne Transfer : st_cfg) dont la cible est précédée de
 * « SMPT » et d'un pointeur non nul, ce pointeur est appelé, à IPL 0 seulement. Ces octets-là sont écrits dans l'image à
 * chaque démarrage : sans ce firmware, rien n'est appelé. Avant, cm_mods (Mod Settings, notes/78).
 * d0-d1/a0-a1 détruits. */
cm_ext:
	moveq	#0, %d0
	move.w	%sr, %d0
	andi.l	#0x0700, %d0
	bne.s	1f
	jsr	cm_mods
	move.w	0x40032ae6, %d0
	cmpi.w	#0x4ef9, %d0
	bne.s	1f
	move.l	0x40032ae8, %a0
	move.l	-8(%a0), %d0
	cmpi.l	#0x534d5054, %d0
	bne.s	1f
	move.l	-4(%a0), %d0
	beq.s	1f
	move.l	%d0, %a0
	jmp	(%a0)
1:	rts
cm_press:
	clr.l	cm_max				/* PEAK compte depuis l'ouverture */
	clr.l	cm_pg				/* la page CPU d'abord */
	move.l	cm_blk, %d0
	move.l	%d0, cm_last
	jsr	cm_open
	moveq	#0, %d0
	rts

/* ---- cm_add_row(menu, ligne) : une ligne de menu depuis {libellé, appui, valeur, tour} (lm_add_row de Model-TG) --
 * Quatre fermetures de 16 o {stockage, 0, gestionnaire, appel} : libellé et valeur avec GENERIC_MANAGER et 1 o de
 * stockage, appui et tour avec SLOT2_MANAGER et le menu en stockage ; puis MENUITEM_CTOR et MENUVIEW_ADDITEM, et les
 * quatre fermetures rendues (l'élément en a fait des copies). */
	.section .text.row, "ax"
cm_add_row:
	link.w	%fp, #-64
	lea	-12(%sp), %sp
	movem.l	%d2/%a3/%a5, (%sp)
	move.l	12(%fp), %a3			/* la ligne */
	lea	-64(%fp), %a5
	moveq	#0, %d2
1:	moveq	#1, %d0				/* 0, 2 : 1 o ; 1, 3 : 4 o */
	btst	#0, %d2
	beq.s	2f
	moveq	#4, %d0
2:	move.l	%d0, -(%sp)
	jsr	ALLOC
	addq.l	#4, %sp
	move.l	%d0, (%a5)+
	clr.l	(%a5)+
	move.l	#GENERIC_MANAGER, %d1
	btst	#0, %d2
	beq.s	3f
	move.l	%d0, %a0
	move.l	8(%fp), (%a0)			/* le menu */
	move.l	#SLOT2_MANAGER, %d1
3:	move.l	%d1, (%a5)+
	move.l	(%a3)+, (%a5)+
	addq.l	#1, %d2
	moveq	#4, %d0
	cmp.l	%d0, %d2
	blt.s	1b
	lea	-64(%fp), %a5
	pea	0x54
	jsr	ALLOC
	addq.l	#4, %sp
	move.l	%d0, %a3
	pea	0x8
	pea	-1
	pea	48(%a5)
	pea	32(%a5)
	pea	16(%a5)
	move.l	%a5, -(%sp)
	move.l	%a3, -(%sp)
	jsr	MENUITEM_CTOR
	lea	28(%sp), %sp
	move.l	%a3, -(%sp)
	move.l	8(%fp), -(%sp)
	jsr	MENUVIEW_ADDITEM
	addq.l	#8, %sp
	moveq	#48, %d2
4:	pea	0(%a5, %d2.l)
	jsr	FREE_CLOSURE
	addq.l	#4, %sp
	moveq	#16, %d0
	sub.l	%d0, %d2
	bpl.s	4b
	movem.l	-76(%fp), %d2/%a3/%a5
	unlk	%fp
	rts

/* ---- la page ------------------------------------------------------------------------------------------------------
 * cm_open : construite par le constructeur de la page des machines (0xd0 o), avec ses deux premiers pointeurs de
 * vtable sur une copie du groupe (cm_vt, refaite à chaque ouverture) où seules ses entrées propres sont remplacées :
 *   +0x08 / +0x0c destructeurs -> cm_dtor0 / cm_dtor1 (oublier la page) ; +0x10 touches (0x400a292c) -> cm_key ;
 *   +0x18 dessin (0x400a24ca) -> cm_render ; +0x4c molette (0x400a28b4) -> cm_enc ; +0x60 son relais pour la base
 *   en +4 (0x400a2926) -> cm_enc_th.
 * Poussée comme l'OS pousse une vue (porteur de référence, 0x400d0974, 0x400060d8, présentation 0x4007700e).
 * Seulement depuis l'interface (IPL 0), une seule à la fois, et quand les vues sont prêtes. */
	.section .text.open, "ax"
/* cm_mods : l'horloge de l'interface prêtée à Mod Settings (notes/78). Si 0x4003c99a est un jmp (la ligne Mods,
 * cfg_tail) dont la cible est précédée de « MODS » et d'un pointeur non nul (mods_hooks.S), ce pointeur (mods_tick :
 * le mode audio USB demandé par NRPN 1:47) est appelé. Appelé par cm_ext, à IPL 0 seulement. Sans Mod Settings, ces
 * octets sont ceux de l'OS : rien n'est appelé. d0-d1/a0-a1 détruits. */
cm_mods:
	move.w	0x4003c99a, %d0
	cmpi.w	#0x4ef9, %d0
	bne.s	1f
	move.l	0x4003c99c, %a0
	move.l	-8(%a0), %d0
	cmpi.l	#0x4d4f4453, %d0
	bne.s	1f
	move.l	-4(%a0), %d0
	beq.s	1f
	move.l	%d0, %a0
	jmp	(%a0)
1:	rts
cm_open:
	lea	-12(%sp), %sp
	movem.l	%d2/%a3-%a4, (%sp)
	moveq	#0, %d0
	move.w	%sr, %d0
	andi.l	#0x0700, %d0
	bne.w	9f
	tst.l	cm_obj
	bne.w	9f
	tst.l	VIEWS_UP
	beq.w	9f
	lea	VT_SRC, %a0
	lea	cm_vt, %a1
	moveq	#VT_LEN / 4 - 1, %d0
1:	move.l	(%a0)+, (%a1)+
	subq.l	#1, %d0
	bpl.s	1b
	lea	cm_vt, %a1
	lea	cm_slots, %a0			/* {décalage, fonction} x 6 */
	moveq	#5, %d2
2:	move.l	(%a0)+, %d0
	move.l	(%a0)+, 0(%a1, %d0.l)
	subq.l	#1, %d2
	bpl.s	2b
	lea	OP_NEW, %a3
	pea	PAGE_SIZE
	jsr	(%a3)
	addq.l	#4, %sp
	tst.l	%d0
	beq.s	9f
	move.l	%d0, %a4
	move.l	%a4, -(%sp)
	jsr	PAGE_CTOR
	addq.l	#4, %sp
	jmp	cm_open2
9:	jmp	cm_open_out

	.section .text.open2, "ax"
cm_open2:
	lea	cm_vt + 8, %a0
	move.l	%a0, (%a4)			/* vtable principale */
	lea	cm_vt + 0x58, %a0
	move.l	%a0, 4(%a4)			/* la base en +4 (événements de la molette) */
	move.l	%a4, cm_obj
	pea	0x10				/* le porteur de la référence */
	jsr	(%a3)
	addq.l	#4, %sp
	move.l	%d0, %a0
	moveq	#1, %d1
	move.l	#REF_VT, %d0
	move.l	%d0, (%a0)
	move.l	%d1, 4(%a0)
	move.l	%d1, 8(%a0)
	move.l	%a4, 12(%a0)
	move.l	%a0, -(%sp)			/* {page, porteur} sur la pile, le porteur au-dessus */
	move.l	%a4, -(%sp)
	jsr	0x400d0974
	move.l	%d0, -(%sp)
	jsr	0x400060d8
	addq.l	#4, %sp
	move.l	%sp, %a0
	clr.l	-(%sp)
	move.l	%a0, -(%sp)
	move.l	%d0, -(%sp)
	jsr	0x4007700e			/* présentation */
	lea	12(%sp), %sp
	pea	4(%sp)				/* notre référence au porteur rendue */
	jsr	0x400cf23c
	lea	12(%sp), %sp			/* ce pea, et la paire */
cm_open_out:
	movem.l	(%sp), %d2/%a3-%a4
	lea	12(%sp), %sp
	rts

/* destructeurs : la page oubliée, puis ceux d'origine */
cm_dtor0:
	clr.l	cm_obj
	jmp	DTOR0
cm_dtor1:
	clr.l	cm_obj
	jmp	DTOR1

/* cm_key(page, événement) : Return (code 12) ferme comme la page des machines (0x400a292c : si le bit 4 de
 * l'événement, 0x40072434) et la touche est prise dans les deux cas ; les autres vont à l'aiguillage de la vue. */
	.section .text.key, "ax"
cm_key:
	lea	-8(%sp), %sp
	movem.l	%d2/%a2, (%sp)
	move.l	12(%sp), %a2
	move.l	16(%sp), %d2
	move.l	%d2, -(%sp)
	jsr	KEY_CODE
	addq.l	#4, %sp
	moveq	#KEY_RETURN, %d1
	cmp.l	%d0, %d1
	beq.s	1f
	move.l	%d2, -(%sp)
	move.l	%a2, -(%sp)
	jsr	KEY_STOCK
	addq.l	#8, %sp
	bra.s	3f
1:	move.l	%d2, -(%sp)
	jsr	KEY_CLICK
	addq.l	#4, %sp
	tst.b	%d0
	beq.s	2f
	move.l	(%a2), %a0
	move.l	%a2, -(%sp)
	move.l	0x28(%a0), %a0			/* fermer, comme la page d'origine */
	jsr	(%a0)
	addq.l	#4, %sp
2:	moveq	#1, %d0
3:	movem.l	(%sp), %d2/%a2
	addq.l	#8, %sp
	rts

/* cm_enc(page, événement) : la molette DATA ne fait rien (elle changerait la machine de la piste) ; les autres
 * potards vont à la base, comme dans 0x400a28b4. cm_enc_th : depuis la base en +4, comme 0x400a2926. */
cm_enc_th:
	subq.l	#4, 4(%sp)
cm_enc:
	move.l	8(%sp), -(%sp)
	jsr	IS_DATA
	addq.l	#4, %sp
	tst.b	%d0
	bne.s	1f
	addq.l	#4, 4(%sp)
	jmp	ENC_BASE
1:	jmp	cm_dturn

/* cm_led : à la place des emplacements vides de LedHandler (0x400d7648, rts), appelés par l'interface. D'abord cm_ext.
 * La page ouverte, à IPL 0, toutes les CM_REDRAW blocs : à redessiner. d0, d1, a0, a1 détruits, comme l'appel le permet. */
cm_led:
	jsr	cm_ext
	tst.l	cm_obj
	beq.s	1f
	moveq	#0, %d0
	move.w	%sr, %d0
	andi.l	#0x0700, %d0
	bne.s	1f
	move.l	cm_blk, %d0
	move.l	%d0, %d1
	sub.l	cm_last, %d0
	cmpi.l	#CM_REDRAW, %d0
	bcs.s	1f
	move.l	%d1, cm_last
	move.l	cm_obj, -(%sp)
	jsr	REDRAW
	addq.l	#4, %sp
1:	rts

/* ---- dessin -------------------------------------------------------------------------------------------------------
 * cm_render(page, écran) : tout l'écran.
 *   CPU   la charge moyenne, et sa barre
 *   PEAK  le pire bloc depuis l'ouverture, et sa barre
 * L'axe y de l'écran monte : une ligne de 9 px dont le haut est à la rangée r depuis le haut est en y = 55 - r. */
	.section .text.render, "ax"
cm_render:
	lea	-12(%sp), %sp
	movem.l	%d2-%d3/%a2, (%sp)
	move.l	20(%sp), %d2			/* écran */
	clr.l	-(%sp)				/* tout effacer */
	pea	63
	pea	127
	clr.l	-(%sp)
	clr.l	-(%sp)
	move.l	%d2, -(%sp)
	jsr	FILL
	lea	24(%sp), %sp
	tst.l	cm_pg
	beq.s	4f
	jsr	cm_r2				/* la page des pistes */
	bra.s	5f
4:	jsr	cm_pct				/* CPU */
	move.l	%d0, %d3
	lea	cm_s_cpu, %a2
	moveq	#3, %d1
	bsr.s	cm_line
	move.l	cm_max, %d3			/* PEAK */
	lea	cm_s_peak, %a2
	moveq	#31, %d1
	bsr.s	cm_line
5:	movem.l	(%sp), %d2-%d3/%a2
	lea	12(%sp), %sp
	rts

/* cm_line(d1 = rangée, d2 = écran, d3 = %, a2 = libellé) : le libellé à gauche, « n% » à droite, la barre sous eux.
 * Rend d2, d3, a2. */
cm_line:
	move.l	%d4, -(%sp)
	moveq	#55, %d4
	sub.l	%d1, %d4			/* y du texte */
	move.l	%a2, -(%sp)
	pea	S_FMT_S
	pea	0x10				/* à gauche, fond effacé */
	move.l	%d4, -(%sp)
	pea	2
	pea	FONT
	move.l	%d2, -(%sp)
	jsr	TEXT
	lea	28(%sp), %sp
	move.l	%d3, -(%sp)
	pea	cm_s_pct
	pea	0x14				/* calé à droite, fond effacé */
	move.l	%d4, -(%sp)
	pea	125
	pea	FONT
	move.l	%d2, -(%sp)
	jsr	TEXT
	lea	28(%sp), %sp
	moveq	#-7, %d1
	add.l	%d4, %d1			/* la barre : 11 rangées sous le haut du texte */
	move.l	(%sp)+, %d4
	jmp	cm_bar

/* cm_bar(d1 = y du bas, d2 = écran, d3 = %) : barre de 5 px de haut sur toute la largeur, contour puis remplie à
 * d3 % (121 px à 100 %). Rend d2, d3, d4, d5, a3. */
	.section .text.bar, "ax"
cm_bar:
	lea	-12(%sp), %sp
	movem.l	%d4-%d5/%a3, (%sp)
	move.l	%d1, %a3			/* y0 */
	move.l	%d3, %d5
	cmpi.l	#100, %d5
	bls.s	1f
	moveq	#100, %d5
1:	pea	1				/* le contour : plein, puis son intérieur effacé */
	pea	4(%a3)
	pea	125
	move.l	%a3, -(%sp)
	pea	2
	move.l	%d2, -(%sp)
	jsr	FILL
	lea	24(%sp), %sp
	clr.l	-(%sp)
	pea	3(%a3)
	pea	124
	pea	1(%a3)
	pea	3
	move.l	%d2, -(%sp)
	jsr	FILL
	lea	24(%sp), %sp
	moveq	#121, %d4			/* le remplissage */
	mulu.l	%d5, %d4
	moveq	#100, %d1
	divu.l	%d1, %d4
	tst.l	%d4
	beq.s	2f
	addq.l	#2, %d4				/* son bord droit */
	pea	1
	pea	3(%a3)
	move.l	%d4, -(%sp)
	pea	1(%a3)
	pea	3
	move.l	%d2, -(%sp)
	jsr	FILL
	lea	24(%sp), %sp
2:	movem.l	(%sp), %d4-%d5/%a3
	lea	12(%sp), %sp
	rts

/* cm_pct -> d0 = la charge moyenne, en %. d1, a0 détruits. */
cm_pct:
	move.l	cm_per, %d1
	lsr.l	#8, %d1
	beq.s	1f
	move.l	cm_busy, %d0
	lsr.l	#8, %d0
	lea	cm_c100, %a0
	mulu.l	(%a0), %d0
	divu.l	%d1, %d0
	rts
1:	moveq	#0, %d0
	rts

/* ---- état et chaînes (écrits dans l'image : pas remis à zéro au démarrage) ---------------------------------------- */
	.section .data.cm, "aw"
	.balign	4
cm_obj:		.long	0		/* la page, tant qu'elle est ouverte */
cm_t0:		.long	0		/* début du bloc (DTIM2) */
cm_prev:	.long	0		/* début du bloc précédent */
cm_busy:	.long	0		/* somme des temps occupés */
cm_per:		.long	0		/* somme des périodes */
cm_max:		.long	0		/* pire bloc, en % */
cm_blk:		.long	0		/* blocs depuis le démarrage */
cm_last:	.long	0		/* dernier dessin demandé */
cm_c100:	.long	100
cm_c1000:	.long	1000
cm_trk:		.long	0, 0, 0, 0, 0, 0	/* somme des durées de chaque piste */
cm_ts:		.long	0		/* début du tour de la piste (DTIM2) */
cm_pg:		.long	0		/* 0 : CPU et PEAK ; 1 : les pistes */
cm_row:		.long	cm_lab, cm_press, cm_nop, cm_nop
cm_slots:	.long	0x08, cm_dtor0, 0x0c, cm_dtor1, 0x10, cm_key, 0x18, cm_render, 0x4c, cm_enc, 0x60, cm_enc_th
cm_s_row:
cm_s_cpu:	.asciz	"CPU"
cm_s_peak:	.asciz	"PEAK"
cm_s_pct:	.asciz	"%d%%"
cm_s_t:		.asciz	"T%d"
cm_s_p10:	.asciz	"%d.%d%%"
cm_s_trks:	.asciz	"TRACKS"
cm_s_oth:	.asciz	"OTHER"
cm_s_tot:	.asciz	"TOTAL"

	.section .data.vt, "aw"
	.balign	4
cm_vt:		.space	VT_LEN		/* copie du groupe des vtables de DrumSelect */

/* ---- part de chaque piste (29/10/2026) ------------------------------------------------------------------------------
 * cm_vs : 0x400a7d96, le début d'un tour de la boucle des voix (aussi la cible de son bne.w), jmp cm_vs à la place de
 * move.l d5,d0 ; asr.l d2,d0 ; moveq #1,d1 : note le minuteur, refait les trois instructions. */
	.section .text.vl, "ax"
cm_vs:
	move.l	DTIM2, %d0
	move.l	%d0, cm_ts
	move.l	%d5, %d0
	asr.l	%d2, %d0
	moveq	#1, %d1
	jmp	VL_START

/* cm_ve : 0x400a7e38, la fin du tour (d2 = la piste), jmp cm_ve ; nop à la place de addq.l #1,d2 ; addi.l #128,d3 :
 * la durée du tour ajoutée à cm_trk[d2], puis les deux instructions. d0 et a0 ne sont pas relus (0x400a7e40 : moveq
 * #6,d0 ; a0 rechargé en 0x400a7dc2 / 0x400a7df0 avant toute lecture). */
cm_ve:
	move.l	DTIM2, %d0
	sub.l	cm_ts, %d0
	bmi.s	1f
	lea	cm_trk, %a0
	add.l	%d0, 0(%a0, %d2.l*4)
1:	addq.l	#1, %d2
	addi.l	#128, %d3
	jmp	VL_NEXT

/* cm_th : cm_trk divisées par 2 avec cm_busy et cm_per (depuis cm_out). d0, d1, a0 détruits. */
cm_th:
	lea	cm_trk, %a0
	moveq	#5, %d1
1:	move.l	(%a0), %d0
	lsr.l	#1, %d0
	move.l	%d0, (%a0)+
	subq.l	#1, %d1
	bpl.s	1b
	rts

/* cm_dturn(page, événement) : DATA tourné (depuis cm_enc) : à droite la page des pistes, à gauche CPU et PEAK ; la
 * page redessinée si elle change. Prise dans tous les cas. */
	.section .text.turn, "ax"
cm_dturn:
	pea	8
	pea	1
	move.l	16(%sp), -(%sp)
	jsr	ENC_STEP
	lea	12(%sp), %sp
	tst.l	%d0
	beq.s	9f
	moveq	#1, %d1
	tst.l	%d0
	bgt.s	1f
	moveq	#0, %d1
1:	cmp.l	cm_pg, %d1
	beq.s	9f
	move.l	%d1, cm_pg
	move.l	4(%sp), -(%sp)
	jsr	REDRAW
	addq.l	#4, %sp
9:	moveq	#1, %d0
	rts

/* cm_r2(d2 = écran) : la page des pistes, sur l'écran effacé. T1..T3 à gauche, T4..T6 à droite (rangées 1, 11, 21),
 * puis TRACKS, OTHER et TOTAL (rangées 33, 43, 53), en dixièmes de % (sys_r2 de Model-TG). Rend d2-d7/a2-a6. */
cm_r2:
	lea	-24(%sp), %sp
	movem.l	%d3-%d7/%a2, (%sp)
	moveq	#0, %d3				/* la piste */
	moveq	#0, %d4				/* la somme des pistes */
	jmp	cm_r2l

	.section .text.r2l, "ax"
cm_r2l:
	lea	cm_trk, %a0
	move.l	0(%a0, %d3.l*4), %d0
	add.l	%d0, %d4
	jsr	cm_t10
	move.l	%d0, %d7
	move.l	%d3, %d0
	moveq	#2, %d5				/* x du libellé */
	moveq	#60, %d6			/* x de la valeur (calée à droite) */
	moveq	#3, %d1
	cmp.l	%d1, %d0
	blt.s	1f
	sub.l	%d1, %d0
	moveq	#68, %d5
	moveq	#125, %d6
1:	moveq	#10, %d1
	mulu.l	%d1, %d0
	moveq	#54, %d1
	sub.l	%d0, %d1
	move.l	%d1, %a2			/* y */
	move.l	%d3, %d0
	addq.l	#1, %d0
	lea	cm_s_t, %a0
	jsr	cm_lbl
	move.l	%d6, %d5
	move.l	%d7, %d0
	jsr	cm_val
	addq.l	#1, %d3
	moveq	#6, %d0
	cmp.l	%d0, %d3
	blt.s	cm_r2l
	jmp	cm_r2t

	.section .text.r2t, "ax"
cm_r2t:
	move.w	#22, %a2
	lea	cm_s_trks, %a0
	move.l	%d4, %d0
	bsr.s	cm_row2
	move.w	#12, %a2
	lea	cm_s_oth, %a0
	move.l	cm_busy, %d0
	sub.l	%d4, %d0
	bpl.s	1f
	moveq	#0, %d0
1:	bsr.s	cm_row2
	move.w	#2, %a2
	lea	cm_s_tot, %a0
	move.l	cm_busy, %d0
	bsr.s	cm_row2
	movem.l	(%sp), %d3-%d7/%a2
	lea	24(%sp), %sp
	rts
/* cm_row2(a0 = libellé, a2 = y, d0 = durée) : le libellé à gauche, la part en dixièmes de % à droite. */
cm_row2:
	move.l	%d0, -(%sp)
	moveq	#2, %d5
	jsr	cm_lbl
	move.l	(%sp)+, %d0
	jsr	cm_t10
	moveq	#125, %d5
	jmp	cm_val

/* cm_txt(d2 = écran, d5 = x, a2 = y, a1 = drapeaux, a0 = format, d0, d1 = ses arguments) ; cm_lbl : à gauche
 * (0x10) ; cm_val(d0 = dixièmes) : « n.n% » calé à droite (0x14). d0, d1, a0, a1 détruits. */
	.section .text.r2h, "ax"
cm_lbl:
	move.w	#0x10, %a1
cm_txt:
	move.l	%d1, -(%sp)
	move.l	%d0, -(%sp)
	move.l	%a0, -(%sp)
	move.l	%a1, -(%sp)
	move.l	%a2, -(%sp)
	move.l	%d5, -(%sp)
	pea	FONT
	move.l	%d2, -(%sp)
	jsr	TEXT
	lea	32(%sp), %sp
	rts
cm_val:
	move.l	%d3, -(%sp)
	moveq	#10, %d1
	remu.l	%d1, %d3:%d0
	divu.l	%d1, %d0
	move.l	%d3, %d1
	move.l	(%sp)+, %d3
	lea	cm_s_p10, %a0
	move.w	#0x14, %a1
	bra.s	cm_txt
/* cm_t10(d0 = durée) -> d0 = sa part de cm_per en dixièmes de %. d1, a0 détruits. */
cm_t10:
	move.l	cm_per, %d1
	lsr.l	#8, %d1
	beq.s	1f
	lsr.l	#8, %d0
	lea	cm_c1000, %a0
	mulu.l	(%a0), %d0
	divu.l	%d1, %d0
	rts
1:	moveq	#0, %d0
	rts
