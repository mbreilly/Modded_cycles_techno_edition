/* LFO 2 : un deuxième LFO par piste (demande de m_reilly du 19/11/2026, notes/120).
 *
 * Sur la page LFO, un deuxième appui sur [LFO] passe à LFO 2 (un grand « 2 » dans le cadre de gauche) ; le troisième
 * ferme la page. LFO 2 a ses SPD, MULT, WAVE, DEST, DEP ; FADE, SPH, MODE (et le retrig) sont ceux de LFO 1. Même
 * calcul que LFO 1 : la vraie fonction des LFO de l'OS (0x40091ab2), avec son état à part (moteur repris de lfo-plus,
 * notes/56 §3.3.1, écrit dans ce projet).
 *
 * Rangement : plus aucun mot k n'est libre (notes/117 §2). LFO 2 vit dans les octets bas de quatre mots de LFO 1,
 * dont l'OS ne lit que l'octet haut (0x40091ab2 : mvs.b de MULT, DEST, WAVE ; MODE >> 8) :
 *   k2 (MULT)  bits 0-6 : SPD2 XOR 0x70          bit 7 : libre
 *   k5 (WAVE)  bits 0-3 : WAVE2 (0..14 : les 7 formes de l'OS et celles de Turing)   bits 4-7 : MULT2 bits 0-3
 *   k4 (DEST)  bits 0-5 : DEST2 (k, 0 = aucune)  bit 6 : MULT2 bit 4    bit 7 : libre
 *   k7 (MODE)  bits 0-6 : DEP2 XOR 0x40          bit 7 : libre
 * MULT2 est rangé XOR 4. Tout à zéro = les défauts du LFO d'origine (SPD 0x7000, MULT 4, TRI, aucune destination,
 * DEP 0x4000) : un son d'avant, ou sauvé par l'OS d'origine, a LFO 2 éteint ; l'OS d'origine relit nos sons sans
 * changer LFO 1. Ces mots sont sauvés entiers avec le son et dans les p-locks, sauf k4, dont la sauvegarde ne garde
 * que l'octet haut (converti) : son octet bas va dans l'octet +37 de l'enregistrement (toujours 0 jusqu'ici).
 *
 * Les réglages passent par le get/set de la piste (vtable 0x400fd134 [28]/[92], déjà enveloppés par att_get/att_set
 * de track-filter-soft, qu'on appelle ensuite) :
 *   - les quatre mots hôtes lus par l'OS (ids 0x1e MULT, 0x20 DEST, 0x21 WAVE, 0x23 MODE) : get rend l'octet haut,
 *     set ne change que l'octet haut ;
 *   - page LFO 2 ouverte : les ids de SPD, MULT, WAVE, DEST, DEP (0x1d, 0x1e, 0x21, 0x20, 0x24) lisent et écrivent les
 *     champs de LFO 2, au format de ceux de LFO 1 ; l'écriture se fait sur le mot hôte, par le set de l'OS sous l'id
 *     de ce mot : notification et p-lock (trig tenu) comme pour n'importe quel réglage.
 *
 * Mémoire de travail (états de LFO 1 et 2, faux obj) : SCR, au-dessus du BSS de l'OS (comme lfo-plus, qui ne
 * s'installe pas avec ce mod). Convention de l'OS : arguments sur la pile, résultat dans d0, d0-d1/a0-a1 libres. */

	.equ	LFO_FN, 0x40091ab2		/* (obj, tempo, masque des retrigs) : les 6 LFO de l'OS */
	.equ	LFO_ST, 0x40fde838		/* leur état, 6 × 32 o : +16 destination, +20 quantité */
	.equ	NEEDS_REDRAW, 0x40076082	/* View::setNeedsRedraw(vue) */
	.equ	KEY_CODE, 0x4007240c		/* code de la touche d'un événement */
	.equ	FILL_RECT, 0x40070dea		/* (bitmap, x0, y0, x1, y1, couleur) ; couleur < 0 : inverse */
	.equ	TEXT, 0x40071a04		/* (bitmap, police, x, y, drapeaux, format, ...) ; 2 = centré */
	.equ	TITLE_FONT, 0x40ea14d4		/* police du nom de la page (cadre de gauche) */

	.equ	DESC, 0x4010dce0		/* table des descripteurs de l'OS, 0x38 o par entrée */
	.equ	DESC_OP, 0x4005a2de		/* opérande de lea DESC,a4 dans 0x4005a274 (table déplacée par les machines
						   ajoutées : une copie dans leur charge utile) */
	.equ	KNOB_CC, 0x4000b942		/* vt[72] (obj, id) : le CC d'un réglage changé, envoyé */
	.equ	D_LFO2, 9			/* nos descripteurs : 9 SPD2, 10 MULT2, 11 WAVE2, 12 DEST2, 13 DEP2 */
	.equ	S_LFO1, SCR			/* état de LFO 1 pendant LFO 2 */
	.equ	S_ST2, SCR + 192		/* état de LFO 2 */
	.equ	S_FOBJ, SCR + 384		/* faux obj : 14 + 6 × 66 = 410 o */
	.equ	S_END, SCR + 794

	.globl	lfo2_audio, lfo2_get, lfo2_set, lfo2_key, lfo2_draw, lfo2_ctor, lfo2_dtor, lfo2_save, lfo2_load
	.globl	page, eat, ready, view, l2_run, copy192, l2_field, lfo2_boot, lfo2_cc
	.globl	lfo2_lget, lfo2_lset, lfo2_lclr, l2_lkw, l2_lkapply, own, lkm
	.globl	l2_n_spd, l2_n_mul, l2_n_wav, l2_n_dst, l2_n_dep, l2_s_spd, l2_s_mul, l2_s_wav, l2_s_dst, l2_s_dep

/* ================================================================== moteur, interruption audio ============ */

	.section .text.audio, "ax"

/* 0x400597c6, dans la fonction audio (0x4005979e) : jsr lfo2_audio à la place de jsr 0x40091ab2(obj, tempo,
 * masque). a3 = l'argument de la fonction audio : (a3) = les cibles des paramètres (même forme que obj), lues ici
 * (exactes, sans le lissage). Rend comme l'appel d'origine (d2-d7/a2-a6 gardés). */
lfo2_audio:
	movea.l	(%a3), %a0
	lea	14+9(%a0), %a0			/* octet bas de k4 (DEST2) de la piste 0 dans les cibles */
	mvz.b	(%a0), %d0
	mvz.b	66(%a0), %d1
	or.l	%d1, %d0
	mvz.b	132(%a0), %d1
	or.l	%d1, %d0
	mvz.b	198(%a0), %d1
	or.l	%d1, %d0
	mvz.b	264(%a0), %d1
	or.l	%d1, %d0
	mvz.b	330(%a0), %d1
	or.l	%d1, %d0
	andi.l	#0x3f, %d0
	bne.s	2f
	jmp	LFO_FN				/* aucune piste n'a de destination pour LFO 2 : LFO 1 seul */
2:	lea	-44(%sp), %sp
	movem.l	%d2-%d7/%a2-%a6, (%sp)		/* obj 48(sp), tempo 52(sp), masque 56(sp) */
	movea.l	48(%sp), %a4
	move.l	52(%sp), %d6
	move.l	56(%sp), %d7
	tst.b	ready
	bne.s	3f
	lea	S_ST2, %a0			/* premier usage depuis le démarrage : état à zéro */
	moveq	#48, %d0
4:	clr.l	(%a0)+
	subq.l	#1, %d0
	bne.s	4b
	moveq	#1, %d0
	move.b	%d0, ready
3:	lea	LFO_ST, %a0
	lea	S_LFO1, %a1
	jsr	copy192
	movea.l	(%a3), %a0
	jsr	l2_run
	lea	S_LFO1, %a0
	lea	LFO_ST, %a1
	jsr	copy192
	movem.l	(%sp), %d2-%d7/%a2-%a6		/* LFO 1 : l'appel d'origine, mêmes arguments */
	lea	44(%sp), %sp
	jmp	LFO_FN

	.section .text.run, "ax"

/* LFO 2 des 6 pistes. a0 = cibles, a4 = obj, d6 = tempo, d7 = masque. Détruit d0-d5/a0-a3/a5. */
l2_run:
	lea	S_FOBJ+14, %a1
	lea	14(%a4), %a2
	lea	14(%a0), %a3
	moveq	#6, %d5
1:	moveq	#0, %d0
	move.b	5(%a3), %d0			/* k2 bas : SPD2 */
	moveq	#0x7f, %d1
	and.l	%d1, %d0
	eori.l	#0x70, %d0
	lsl.l	#8, %d0
	move.w	%d0, 2(%a1)			/* k1 */
	moveq	#0, %d0
	move.b	15(%a3), %d0			/* k7 bas : DEP2 */
	and.l	%d1, %d0
	eori.l	#0x40, %d0
	lsl.l	#8, %d0
	move.w	%d0, 16(%a1)			/* k8 */
	moveq	#0, %d0
	move.b	11(%a3), %d0			/* k5 bas : WAVE2, MULT2 bits 0-3 */
	moveq	#0, %d2
	move.b	9(%a3), %d2			/* k4 bas : DEST2, MULT2 bit 4 */
	moveq	#0x0f, %d1
	and.l	%d0, %d1
	lsl.l	#8, %d1
	move.w	%d1, 10(%a1)			/* k5 */
	lsr.l	#4, %d0
	move.l	%d2, %d1
	lsr.l	#2, %d1
	andi.l	#0x10, %d1
	or.l	%d1, %d0
	eori.l	#4, %d0
	lsl.l	#8, %d0
	move.w	%d0, 4(%a1)			/* k2 */
	andi.l	#0x3f, %d2
	lsl.l	#8, %d2
	move.w	%d2, 8(%a1)			/* k4 */
	move.w	6(%a2), 6(%a1)			/* k3 fondu, k6 phase de départ, k7 mode : ceux de LFO 1 */
	move.l	12(%a2), 12(%a1)
	lea	66(%a1), %a1
	lea	66(%a2), %a2
	lea	66(%a3), %a3
	subq.l	#1, %d5
	bne.w	1b
	lea	S_ST2, %a0
	lea	LFO_ST, %a1
	jsr	copy192
	move.l	%d7, -(%sp)
	move.l	%d6, -(%sp)
	pea	S_FOBJ
	jsr	LFO_FN
	lea	12(%sp), %sp
	lea	LFO_ST, %a0
	lea	S_ST2, %a1
	jsr	copy192
	jmp	l2_apply

	.section .text.apply, "ax"

	/* la modulation, comme l'OS l'applique (0x40091cda..0x40091d1c), aux vrais mots de la piste ; LFO 1 l'ajoute
	 * ensuite à la sienne si c'est la même destination. a4 = obj. */
l2_apply:
	lea	S_ST2, %a5
	lea	14(%a4), %a2
	moveq	#6, %d5
2:	move.l	16(%a5), %d0			/* destination calculée (0 : aucune) */
	beq.s	3f
	moveq	#32, %d1
	cmp.l	%d0, %d1
	bcs.s	3f				/* > 32 (non signé) : aucune */
	add.l	%d0, %d0
	mvs.w	(%a2, %d0.l), %d1
	add.l	20(%a5), %d1
	bpl.s	4f
	moveq	#0, %d1
4:	cmpi.l	#0x7f00, %d1
	ble.s	5f
	move.l	#0x7f00, %d1
5:	move.w	%d1, (%a2, %d0.l)
3:	lea	32(%a5), %a5
	lea	66(%a2), %a2
	subq.l	#1, %d5
	bne.s	2b
	rts

	.section .text.copy192, "ax"

/* 192 o de a0 vers a1 (6 × 32). Détruit d0-d5/a2-a3. */
copy192:
	lea	-8(%sp), %sp
	movem.l	%a2-%a3, (%sp)
	moveq	#5, %d0
1:	movem.l	(%a0), %d1-%d5/%a2-%a3
	movem.l	%d1-%d5/%a2-%a3, (%a1)
	move.l	28(%a0), 28(%a1)
	lea	32(%a0), %a0
	lea	32(%a1), %a1
	subq.l	#1, %d0
	bpl.s	1b
	movem.l	(%sp), %a2-%a3
	addq.l	#8, %sp
	rts

/* ================================================================== réglages : get/set =================== */

	.section .text.get, "ax"

/* d0 = id -> d0 = rang du champ de LFO 2 (0 SPD, 1 MULT, 2 WAVE, 3 DEST, 4 DEP) : ids 9..13 (nos descripteurs, CC
 * 111..115) toujours ; ids de LFO 1 si la page LFO 2 est ouverte ; sinon -1 (N à 1). Détruit a0. */
l2_field:
	subi.l	#D_LFO2, %d0
	cmpi.l	#4, %d0
	bls.s	2f
	addi.l	#D_LFO2, %d0
	tst.b	page
	beq.s	1f
	subi.l	#0x1d, %d0
	cmpi.l	#7, %d0
	bhi.s	1f
	lea	slots, %a0
	mvs.b	(%a0, %d0.l), %d0
	rts
1:	moveq	#-1, %d0
2:	rts

/* d0 = id -> Z = 1 si c'est un des quatre mots hôtes (0x1e, 0x20, 0x21, 0x23). */
l2_host:
	cmpi.l	#0x1e, %d0
	beq.s	1f
	cmpi.l	#0x20, %d0
	beq.s	1f
	cmpi.l	#0x21, %d0
	beq.s	1f
	cmpi.l	#0x23, %d0
1:	rts

/* get(this, id) (pointeur 0x400fd150). Page LFO 2 : le champ de LFO 2 au format de LFO 1 (valeur << 8). Mots hôtes :
 * l'octet haut seulement. Le reste : la fonction d'avant (att_get de track-filter-soft). */
lfo2_get:
	move.l	8(%sp), %d0
	bsr.s	l2_field
	tst.l	%d0
	bpl.s	5f
	move.l	8(%sp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	PREV_GET
	addq.l	#8, %sp
	move.l	%d0, %d1
	move.l	8(%sp), %d0
	bsr.s	l2_host
	bne.s	1f
	andi.l	#0xff00, %d1
1:	move.l	%d1, %d0
	rts
5:	move.l	%d2, -(%sp)
	move.l	%d0, %d2
	move.l	8(%sp), -(%sp)			/* this */
	jsr	l2_words			/* d0 = k2 bas | k5 bas << 8 | k4 bas << 16 | k7 bas << 24 */
	addq.l	#4, %sp
	jsr	l2_decode			/* champ d2 de d0 -> d0 (0..127) */
	lsl.l	#8, %d0
	move.l	(%sp)+, %d2
	rts

	.section .text.dec, "ax"

/* d0 = les quatre octets bas (l2_words), d2 = rang -> d0 = valeur du champ (0..127). Détruit d1. */
l2_decode:
	move.l	%d0, %d1
	tst.l	%d2
	bne.s	1f
	andi.l	#0x7f, %d0			/* SPD2 */
	eori.l	#0x70, %d0
	rts
1:	subq.l	#1, %d2
	bne.s	2f
	lsr.l	#8, %d0				/* MULT2 */
	lsr.l	#4, %d0
	andi.l	#0x0f, %d0
	swap	%d1
	lsr.l	#2, %d1
	andi.l	#0x10, %d1
	or.l	%d1, %d0
	eori.l	#4, %d0
	addq.l	#1, %d2
	rts
2:	subq.l	#1, %d2
	bne.s	3f
	lsr.l	#8, %d0				/* WAVE2 */
	andi.l	#0x0f, %d0
	addq.l	#2, %d2
	rts
3:	subq.l	#1, %d2
	bne.s	4f
	swap	%d0				/* DEST2 */
	andi.l	#0x3f, %d0
	addq.l	#3, %d2
	rts
4:	swap	%d0				/* DEP2 */
	lsr.l	#8, %d0
	andi.l	#0x7f, %d0
	eori.l	#0x40, %d0
	addq.l	#4, %d2
	rts

	.section .text.words, "ax"

/* l2_words(this) -> d0 = octet bas de k2 | de k5 << 8 | de k4 << 16 | de k7 << 24, lus par la fonction d'avant. */
l2_words:
	lea	-8(%sp), %sp
	movem.l	%d2-%d3, (%sp)
	moveq	#0, %d3
	lea	hosts, %a0
	moveq	#3, %d2
1:	lsl.l	#8, %d3
	move.l	(%a0)+, -(%sp)			/* les ids hôtes : MODE, DEST, WAVE, MULT */
	move.l	16(%sp), -(%sp)			/* this */
	move.l	%a0, -(%sp)
	jsr	l2_rawget
	movea.l	(%sp)+, %a0
	addq.l	#8, %sp
	andi.l	#0xff, %d0
	or.l	%d0, %d3
	subq.l	#1, %d2
	bpl.s	1b
	move.l	%d3, %d0
	movem.l	(%sp), %d2-%d3
	addq.l	#8, %sp
	rts

/* l2_rawget(sauvé, this, id) : le mot entier, par la fonction d'avant. */
l2_rawget:
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	PREV_GET
	addq.l	#8, %sp
	rts

	.section .text.set, "ax"

/* set(this, id, valeur, x, drapeau) (pointeur 0x400fd190). Page LFO 2 : le champ de LFO 2, écrit dans son ou ses
 * mots hôtes par la fonction d'avant sous l'id du mot. Mots hôtes : l'octet bas gardé. Le reste : la fonction
 * d'avant (att_set). */
lfo2_set:
	move.l	8(%sp), %d0
	bsr.s	l2_field_s
	tst.l	%d0
	bpl.s	5f
	move.l	8(%sp), %d0
	jsr	l2_host
	bne.s	9f
	move.l	8(%sp), -(%sp)			/* mot hôte : octet bas gardé */
	move.l	8(%sp), -(%sp)
	jsr	PREV_GET
	addq.l	#8, %sp
	andi.l	#0xff, %d0
	move.l	12(%sp), %d1
	andi.l	#0xff00, %d1
	or.l	%d0, %d1
	move.l	%d1, 12(%sp)
	move.l	#0xff00, %d0
	move.w	%d0, own			/* enregistrement en direct : l'octet haut seul (l2_lkw) */
	moveq	#4, %d0
1:	move.l	20(%sp), -(%sp)			/* les 5 arguments, recopiés */
	subq.l	#1, %d0
	bpl.s	1b
	jsr	PREV_SET
	lea	20(%sp), %sp
	clr.w	own
	rts
9:	jmp	PREV_SET
l2_field_s:
	jmp	l2_field
5:	lea	-20(%sp), %sp
	movem.l	%d2-%d5/%a2, (%sp)		/* this 24(sp), id 28, valeur 32, x 36, drapeau 40 */
	lea	24(%sp), %a2			/* a2 -> les arguments (l2_put) */
	move.l	%d0, %d2			/* rang */
	jsr	l2_round			/* d3 = nouvelle valeur 0..127 */
	move.l	%d2, %d0
	lsl.l	#2, %d0
	lea	enc, %a0
	movea.l	(%a0, %d0.l), %a0
	jsr	(%a0)
	movem.l	(%sp), %d2-%d5/%a2
	lea	20(%sp), %sp
	rts

	.section .text.round, "ax"

/* d2 = rang, a2 -> les arguments de lfo2_set (this, id, valeur, x, drapeau) -> d3 = nouvelle valeur du champ (0..127).
 * Détruit d0-d1/a0-a1. LFO 1 range SPD et DEP au 1/256 d'unité (mot entier) et le potard les fait avancer à petits
 * pas (moins de 0x100) ; LFO 2 n'a que des unités (valeur >> 8). La troncature perdait chaque petit pas vers le haut :
 * potard tourné lentement, SPD2 et DEP2 ne montaient pas (seulement vite ou avec [DATA] enfoncé ; vers le bas, la
 * troncature descend déjà d'une unité). Pour SPD et DEP, une valeur au-dessus de l'actuelle est donc arrondie à
 * l'unité au-dessus (un cran = une unité au moins, comme lofi_step de notes/55) ; les valeurs entières (CC, p-locks,
 * molette) ne changent pas. MULT, WAVE, DEST : la troncature d'avant (leurs CC ne tombent pas sur des unités). */
l2_round:
	move.l	8(%a2), %d3
	bpl.s	1f
	moveq	#0, %d3
1:	tst.l	%d2
	beq.s	2f				/* SPD */
	moveq	#4, %d0
	cmp.l	%d2, %d0
	bne.s	4f				/* pas DEP : troncature */
2:	move.l	%d2, -(%sp)			/* l2_decode ne rend pas d2 pour DEP */
	move.l	%d3, -(%sp)
	tst.b	lkm
	bne.s	6f
	move.l	(%a2), -(%sp)			/* this */
	jsr	l2_words
	addq.l	#4, %sp
	bra.s	7f
6:	move.l	12(%a2), -(%sp)			/* verrou du pas (lfo2_lset) : sa valeur, sinon celle de la piste */
	move.l	(%a2), -(%sp)
	jsr	l2_lwords
	addq.l	#8, %sp
7:	jsr	l2_decode			/* d0 = valeur actuelle (0..127) */
	move.l	(%sp)+, %d3
	move.l	(%sp)+, %d2
	lsl.l	#8, %d0
	cmp.l	%d0, %d3
	ble.s	4f
	addi.l	#0xff, %d3			/* au-dessus : l'unité au-dessus */
4:	lsr.l	#8, %d3
	moveq	#0x7f, %d0
	cmp.l	%d3, %d0
	bcc.s	5f
	move.l	%d0, %d3
5:	rts

	.section .text.set2, "ax"

/* Écrit dans un mot hôte : d0 = id hôte, d4 = masque des bits du champ dans l'octet bas, d5 = leurs nouveaux bits,
 * a2 -> les arguments de lfo2_set (this, id, valeur, x, drapeau). Lit le mot par la fonction d'avant ; s'il change,
 * l'écrit par la fonction d'avant sous l'id hôte (x et drapeau de l'appel). Détruit d0-d2/a0-a1. */
l2_put:
	tst.b	lkm
	beq.s	1f
	jmp	l2_lput				/* lfo2_lset : le verrou du pas */
1:
	move.l	%d0, -(%sp)			/* id */
	move.l	%d0, -(%sp)
	move.l	(%a2), -(%sp)			/* this */
	jsr	PREV_GET
	addq.l	#8, %sp
	move.l	(%sp)+, %d1			/* id */
	move.l	%d0, %d2
	andi.l	#0xffff, %d2
	move.l	%d4, %d0
	not.l	%d0
	and.l	%d2, %d0
	or.l	%d5, %d0
	cmp.l	%d2, %d0
	beq.s	1f
	move.w	%d4, own			/* enregistrement en direct : seuls ces bits du verrou (l2_lkw) */
	move.l	16(%a2), -(%sp)			/* drapeau */
	move.l	12(%a2), -(%sp)			/* x */
	move.l	%d0, -(%sp)
	move.l	%d1, -(%sp)
	move.l	(%a2), -(%sp)			/* this */
	jsr	PREV_SET
	lea	20(%sp), %sp
	clr.w	own
1:	rts

/* enc_* : d3 = nouvelle valeur du champ (0..127), a2 -> les arguments de lfo2_set. */
enc_spd:
	moveq	#0x7f, %d4
	move.l	%d3, %d5
	eori.l	#0x70, %d5
	moveq	#0x1e, %d0
	bra.w	l2_put
enc_dep:
	moveq	#0x7f, %d4
	move.l	%d3, %d5
	eori.l	#0x40, %d5
	moveq	#0x23, %d0
	bra.w	l2_put
enc_wave:
	moveq	#14, %d0
	cmp.l	%d3, %d0
	bcc.s	1f
	move.l	%d0, %d3
1:	moveq	#0x0f, %d4
	move.l	%d3, %d5
	moveq	#0x21, %d0
	bra.w	l2_put
enc_dest:
	moveq	#32, %d0			/* k 0..32 (0 : aucune) */
	cmp.l	%d3, %d0
	bcc.s	1f
	move.l	%d0, %d3
1:	moveq	#0x3f, %d4
	move.l	%d3, %d5
	moveq	#0x20, %d0
	bra.w	l2_put
enc_mult:
	moveq	#23, %d0
	cmp.l	%d3, %d0
	bcc.s	1f
	move.l	%d0, %d3
1:	eori.l	#4, %d3
	moveq	#-16, %d4
	andi.l	#0xf0, %d4
	move.l	%d3, %d5
	lsl.l	#4, %d5
	andi.l	#0xf0, %d5
	moveq	#0x21, %d0
	bsr.w	l2_put
	moveq	#0x40, %d4
	move.l	%d3, %d5
	lsl.l	#2, %d5
	and.l	%d4, %d5
	moveq	#0x20, %d0
	bsr.w	l2_put
	rts

/* ================================================================== la page LFO ============================ */

	.section .text.view, "ax"

/* Pointeur 0x401016e4 (vtable de la vue LFO 0x401016dc [2], 0x40024e86) : touche(vue, événement). Code 8 (la
 * touche [LFO]), sans FUNC, page LFO 1 : l'appui passe à LFO 2 et son relâchement est avalé. Sur LFO 2, l'appui va
 * à l'original (le relâchement ferme la page, comme d'origine). La répétition automatique va à l'original (qui
 * l'avale). Indicateurs de l'événement (+16) : bit 0 enfoncée, bit 1 FUNC, bit 3 répétition. */
lfo2_key:
	move.l	8(%sp), -(%sp)
	jsr	KEY_CODE
	addq.l	#4, %sp
	moveq	#8, %d1
	cmp.l	%d0, %d1
	bne.s	9f
	movea.l	8(%sp), %a0
	move.l	16(%a0), %d1
	btst	#1, %d1
	bne.s	9f
	btst	#0, %d1
	bne.s	1f
	tst.b	eat				/* relâchement */
	beq.s	9f
	clr.b	eat
	bra.s	8f
1:	btst	#3, %d1
	bne.s	9f
	tst.b	page
	bne.s	9f
	moveq	#1, %d0
	move.b	%d0, page
	move.b	%d0, eat
	move.l	4(%sp), -(%sp)
	jsr	NEEDS_REDRAW
	addq.l	#4, %sp
8:	moveq	#1, %d0
	rts
9:	jmp	0x40024e86

/* Pointeur 0x401016ec (même vtable [4], 0x400426fa) : dessin(vue, bitmap). L'original, puis sur LFO 2 un « 2 » au
 * milieu du cadre inversé de gauche, avec la police du nom de la page : cadre désinversé, chiffre, cadre réinversé. */
lfo2_draw:
	move.l	8(%sp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	0x400426fa
	addq.l	#8, %sp
	tst.b	page
	beq.s	9f
	pea	digit
	bsr.s	box
	pea	2
	pea	34
	pea	32
	pea	TITLE_FONT
	move.l	28(%sp), -(%sp)
	jsr	TEXT
	lea	20(%sp), %sp
	bsr.s	box
	addq.l	#4, %sp
9:	rts

/* Inverse le cadre de gauche (0, 0)-(63, 63) du bitmap (bitmap en 12(sp) de lfo2_draw). */
box:
	pea	-1
	pea	63
	pea	63
	clr.l	-(%sp)
	clr.l	-(%sp)
	move.l	36(%sp), -(%sp)
	jsr	FILL_RECT
	lea	24(%sp), %sp
	rts

	.section .text.view2, "ax"

/* 0x4001c3dc : jsr lfo2_ctor à la place de jsr 0x40025798 (constructeur de la vue LFO, seul appel). Page LFO 1 ;
 * la vue (objet + 56, comme 0x4001c3ea) est notée (0 si l'allocation a échoué). */
lfo2_ctor:
	move.l	4(%sp), %d0
	beq.s	1f
	addi.l	#56, %d0
1:	move.l	%d0, view
	clr.b	page
	clr.b	eat
	jmp	0x40025798

/* 0x400d97f8, fin du destructeur de la vue LFO (0x400d979a ; a2 = l'objet) : jmp lfo2_dtor à la place de
 * move.l a2,8(sp) ; movea.l (sp)+,a2. Si c'est notre vue : page LFO 1, plus de vue. Puis les deux instructions et
 * la suite en 0x400d97fe. */
lfo2_dtor:
	lea	56(%a2), %a0
	cmpa.l	view, %a0
	bne.s	1f
	clr.l	view
	clr.b	page
	clr.b	eat
1:	move.l	%a2, 8(%sp)
	movea.l	(%sp)+, %a2
	jmp	0x400d97fe

/* ================================================================== p-locks : LFO 1 et LFO 2 à part ======= */

/* Rapport d'un utilisateur de la Techno Edition (GitHub, 04/12/2026) : trig tenu, un potard tourné sur la page LFO 2
 * réglait le verrou de LFO 1, et un verrou d'un LFO gardait l'autre. Les verrous d'un trig tenu passent par trois
 * autres méthodes de l'accesseur de la piste (vtable 0x400fd134) : [36] lecture (this, id, pas) -> mot ou -1, [40]
 * écriture (this, id, valeur, pas), [44] effacement (this, id, pas) ; [48] (pas du potard) les appelle. Sans elles,
 * l'id de SPD sur la page LFO 2 était celui de LFO 1 (et la valeur de départ, lue par [28], celle de LFO 2).
 *
 * Un verrou d'un mot hôte (k2, k4, k5, k7) porte deux moitiés, chacune verrouillée ou non :
 *   octet haut (LFO 1) : 0x80 = pas de verrou (aucune valeur de LFO 1 n'a le bit 7) ;
 *   octet bas (LFO 2)  : 0x80 = pas de verrou (bit 7 libre) ; k5 : 0xff (WAVE2 15 n'existe pas).
 * Les deux à la fois : pas de verrou du tout (-1). À la lecture du trig (l2_lkapply), une moitié sans verrou prend
 * celle du son, comme un réglage sans verrou. L'OS d'origine lit 0x80 en haut comme -128 : MULT, WAVE, MODE bornés à
 * 0, DEST « aucune » (sans danger). */

	.equ	LK_GET, 0x4000bb30		/* vt[36] d'origine */
	.equ	LK_SET, 0x4000bb94		/* vt[40] d'origine (-> 0x4001646a) */
	.equ	LK_CLR, 0x4000bc00		/* vt[44] d'origine */
	.equ	LK_READ, 0x4001591e		/* (motif de piste, pas, k) -> le mot du verrou (signé), -1 sans */

	.section .text.lget, "ax"

/* l2_lwords(this, pas) -> d0 = octets bas comme l2_words, ceux des verrous du pas quand leur moitié basse est
 * verrouillée, sinon ceux de la piste ; d1 = ces moitiés verrouillées (bit 0 k2, 1 k5, 2 k4, 3 k7). */
l2_lwords:
	lea	-20(%sp), %sp
	movem.l	%d2-%d5/%a2, (%sp)		/* this 24(sp), pas 28 */
	moveq	#0, %d3
	moveq	#0, %d4
	lea	hosts, %a2
	moveq	#3, %d2
1:	lsl.l	#8, %d3
	add.l	%d4, %d4
	move.l	(%a2)+, %d5			/* id hôte */
	move.l	28(%sp), -(%sp)
	move.l	%d5, -(%sp)
	move.l	32(%sp), -(%sp)
	jsr	LK_GET
	lea	12(%sp), %sp
	andi.l	#0xffff, %d0
	cmpi.l	#0xffff, %d0
	beq.s	4f				/* pas de verrou */
	andi.l	#0xff, %d0
	lea	marks, %a0
	mvz.b	(%a0, %d2.l), %d1
	cmp.l	%d1, %d0
	beq.s	4f				/* moitié basse sans verrou */
	or.l	%d0, %d3
	addq.l	#1, %d4
	bra.s	3f
4:	move.l	%d5, -(%sp)			/* la piste */
	move.l	28(%sp), -(%sp)
	jsr	PREV_GET
	addq.l	#8, %sp
	andi.l	#0xff, %d0
	or.l	%d0, %d3
3:	subq.l	#1, %d2
	bpl.s	1b
	move.l	%d3, %d0
	move.l	%d4, %d1
	movem.l	(%sp), %d2-%d5/%a2
	lea	20(%sp), %sp
	rts

	.section .text.lget2, "ax"

/* Pointeur 0x400fd158 (vt[36]) : lfo2_lget(this, id, pas). Champ de LFO 2 : sa valeur << 8 si l'octet bas de son mot
 * hôte est verrouillé, sinon -1. Mot hôte (LFO 1) : l'octet haut << 8 s'il est verrouillé, sinon -1. Le reste :
 * l'original. */
lfo2_lget:
	move.l	8(%sp), %d0
	jsr	l2_field
	tst.l	%d0
	bpl.s	5f
	move.l	8(%sp), %d0
	jsr	l2_host
	bne.s	9f
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	LK_GET
	lea	12(%sp), %sp
	cmpi.l	#-1, %d0
	beq.s	8f
	andi.l	#0xff00, %d0
	cmpi.l	#0x8000, %d0
	bne.s	8f
	moveq	#-1, %d0
8:	rts
9:	jmp	LK_GET
5:	lea	-8(%sp), %sp
	movem.l	%d2-%d3, (%sp)			/* this 12(sp), id 16, pas 20 */
	move.l	%d0, %d2
	move.l	20(%sp), -(%sp)
	move.l	16(%sp), -(%sp)
	jsr	l2_lwords
	addq.l	#8, %sp
	lea	fhost, %a0
	mvz.b	(%a0, %d2.l), %d3
	btst	%d3, %d1
	beq.s	6f
	jsr	l2_decode
	lsl.l	#8, %d0
	bra.s	7f
6:	moveq	#-1, %d0
7:	movem.l	(%sp), %d2-%d3
	addq.l	#8, %sp
	rts

	.section .text.lset, "ax"

/* Pointeur 0x400fd15c (vt[40]) : lfo2_lset(this, id, valeur, pas). Champ de LFO 2 : écrit comme lfo2_set (arrondi,
 * bornes, un ou deux mots hôtes) mais dans le verrou du pas (l2_lput). Mot hôte : l'octet haut seul (l2_lkw). Le
 * reste : l'original. Rend d0 ≠ 0 si le verrou est posé (0 : mémoire des verrous pleine, comme l'original). */
lfo2_lset:
	move.l	8(%sp), %d0
	jsr	l2_field
	tst.l	%d0
	bpl.s	5f
	move.l	8(%sp), %d0
	jsr	l2_host
	bne.s	9f
	move.l	#0xff00, %d0
	move.w	%d0, own
	moveq	#3, %d0
1:	move.l	16(%sp), -(%sp)
	subq.l	#1, %d0
	bpl.s	1b
	jsr	LK_SET
	lea	16(%sp), %sp
	clr.w	own
	rts
9:	jmp	LK_SET
5:	lea	-20(%sp), %sp
	movem.l	%d2-%d5/%a2, (%sp)		/* this 24(sp), id 28, valeur 32, pas 36 */
	lea	24(%sp), %a2
	move.l	%d0, %d2
	moveq	#1, %d0
	move.b	%d0, lkm
	jsr	l2_round			/* d3 = nouvelle valeur (0..127), depuis celle du verrou */
	move.l	%d2, %d0
	lsl.l	#2, %d0
	lea	enc, %a0
	movea.l	(%a0, %d0.l), %a0
	jsr	(%a0)				/* -> l2_put -> l2_lput : d0 = le résultat de LK_SET */
	clr.b	lkm
	movem.l	(%sp), %d2-%d5/%a2
	lea	20(%sp), %sp
	rts

	.section .text.lput, "ax"

/* l2_put en mode verrou : d0 = id hôte, d4 = masque du champ dans l'octet bas, d5 = ses bits, a2 -> (this, id,
 * valeur, pas). Le mot de la piste, champ remplacé, écrit par LK_SET avec own = d4 : l2_lkw ne prend de ce mot que
 * l'octet bas (le champ, et le reste de l'octet si la moitié basse n'avait pas de verrou). Détruit d0-d2/a0-a1. */
l2_lput:
	move.l	%d0, -(%sp)
	move.l	%d0, -(%sp)
	move.l	(%a2), -(%sp)
	jsr	PREV_GET
	addq.l	#8, %sp
	move.l	(%sp)+, %d1
	andi.l	#0xffff, %d0
	move.l	%d4, %d2
	not.l	%d2
	and.l	%d2, %d0
	or.l	%d5, %d0
	move.w	%d4, own
	move.l	12(%a2), -(%sp)			/* pas */
	move.l	%d0, -(%sp)
	move.l	%d1, -(%sp)
	move.l	(%a2), -(%sp)
	jsr	LK_SET
	lea	16(%sp), %sp
	clr.w	own
	rts

	.section .text.lkw, "ax"

/* 0x4001646a (écriture d'un verrou (motif de piste, pas, k, valeur) : vt[40], enregistrement en direct
 * 0x4000f4b8) : jmp l2_lkw à la place de move.l a2,-(sp) ; move.l d2,-(sp) ; movea.l 12(sp),a2. Quand own ≠ 0 et k
 * est un mot hôte, la valeur est composée avec le verrou déjà posé : own = 0xff00, l'octet haut seul (LFO 1),
 * l'octet bas du verrou gardé ou, sans verrou, le marqueur ; sinon own = bits de LFO 2 dans l'octet bas : ces
 * bits, le reste de l'octet bas du verrou s'il est verrouillé (sinon celui de la valeur, la piste), l'octet haut du
 * verrou gardé ou 0x80. Puis l'original. */
l2_lkw:
	mvz.w	own, %d0
	tst.l	%d0
	beq.w	9f
	move.l	12(%sp), %d1			/* k */
	moveq	#7, %d0
	cmp.l	%d1, %d0
	bcs.w	9f
	move.l	#0xb4, %d0			/* k 2, 4, 5, 7 */
	btst	%d1, %d0
	beq.w	9f
	lea	-20(%sp), %sp
	movem.l	%d2-%d6, (%sp)			/* motif 24(sp), pas 28, k 32, valeur 36 */
	move.l	#0x80, %d6			/* marqueur bas */
	moveq	#5, %d0
	cmp.l	%d0, %d1
	bne.s	2f
	move.l	#0xff, %d6
2:	move.l	%d1, -(%sp)
	move.l	32(%sp), -(%sp)
	move.l	32(%sp), -(%sp)
	jsr	LK_READ
	lea	12(%sp), %sp
	andi.l	#0xffff, %d0
	move.l	%d0, %d2			/* verrou d'avant (0xffff : aucun) */
	move.l	%d0, %d3
	andi.l	#0xff, %d3			/* son octet bas, d4 son octet haut */
	move.l	%d0, %d4
	lsr.l	#8, %d4
	cmpi.l	#0xffff, %d2
	bne.s	3f
	move.l	%d6, %d3			/* aucun : les deux marqueurs */
	move.l	#0x80, %d4
3:	move.l	36(%sp), %d1			/* valeur */
	andi.l	#0xffff, %d1
	mvz.w	own, %d0
	tst.b	lkc
	beq.s	2f
	move.l	%d6, %d1			/* effacement : la moitié own prend son marqueur */
	ori.l	#0x8000, %d1
2:	cmpi.l	#0xff00, %d0
	bne.s	4f
	move.l	%d1, %d4			/* LFO 1 : l'octet haut de la valeur */
	lsr.l	#8, %d4
	bra.s	6f
4:	cmp.l	%d6, %d3			/* LFO 2 : octet bas sans verrou -> celui de la valeur */
	bne.s	5f
	move.l	%d1, %d3
	andi.l	#0xff, %d3
5:	move.l	%d0, %d5
	not.l	%d5
	and.l	%d5, %d3
	and.l	%d0, %d1
	or.l	%d1, %d3
	cmp.l	%d6, %d3
	beq.s	6f				/* (effacement : le marqueur) */
	cmpi.l	#0xff, %d6
	beq.s	6f
	andi.l	#0x7f, %d3			/* k2, k4, k7 : bit 7 libre, jamais le marqueur */
6:	moveq	#0, %d5
	cmpi.l	#0x80, %d4
	bne.s	7f
	cmp.l	%d6, %d3
	bne.s	7f
	moveq	#1, %d5				/* plus aucune moitié verrouillée : effacer */
7:	lsl.l	#8, %d4
	or.l	%d4, %d3
	move.l	%d3, 36(%sp)
	tst.l	%d5
	movem.l	(%sp), %d2-%d6
	lea	20(%sp), %sp
	beq.s	9f
	jmp	0x400164b0			/* effacement du verrou (motif de piste, pas, k) */
9:	move.l	%a2, -(%sp)			/* les instructions remplacées, puis la suite */
	move.l	%d2, -(%sp)
	movea.l	12(%sp), %a2
	jmp	0x40016472

	.section .text.lclr, "ax"

/* Pointeur 0x400fd160 (vt[44]) : lfo2_lclr(this, id, pas). Champ de LFO 2 : l'octet bas de son ou ses mots hôtes
 * remis au marqueur ; mot hôte : l'octet haut remis à 0x80. Par LK_SET avec lkc = 1 : l2_lkw compose, et efface le
 * verrou entier quand l'autre moitié n'en a pas non plus. Le reste : l'original. */
lfo2_lclr:
	move.l	8(%sp), %d0
	jsr	l2_field
	tst.l	%d0
	bpl.s	5f
	move.l	8(%sp), %d0
	jsr	l2_host
	bne.s	9f
	move.l	8(%sp), %d0
	move.l	#0xff00, %d1			/* la moitié haute */
	lea	4(%sp), %a1
	jmp	l2_half
9:	jmp	LK_CLR
5:	lea	clrh, %a0
	move.l	%d0, -(%sp)
	mvz.b	(%a0, %d0.l), %d0		/* id hôte du champ */
	move.l	#0xff, %d1			/* la moitié basse */
	lea	8(%sp), %a1
	jsr	l2_half
	move.l	(%sp)+, %d0
	subq.l	#1, %d0
	bne.s	8f
	moveq	#0x20, %d0			/* MULT2 : aussi son bit dans DEST */
	move.l	#0xff, %d1
	lea	4(%sp), %a1
	jmp	l2_half
8:	rts

	.section .text.lhalf, "ax"

/* d0 = id hôte, d1 = moitié (own), a1 -> (this, id, pas) de lfo2_lclr. */
l2_half:
	move.w	%d1, own
	moveq	#1, %d1
	move.b	%d1, lkc
	move.l	8(%a1), -(%sp)			/* pas */
	clr.l	-(%sp)
	move.l	%d0, -(%sp)
	move.l	(%a1), -(%sp)			/* this */
	jsr	LK_SET
	lea	16(%sp), %sp
	clr.w	own
	clr.b	lkc
	rts

	.section .text.lkapply, "ax"

/* 0x40058450, application des verrous d'un trig (0x400583da, interruption audio ; d0 = k de la paire, fp -> sa
 * valeur, a2 = les cibles, a3 = 33 × piste, d2 + d5 = indice du lissage, a4 = le lissage) : jsr l2_lkapply à la
 * place de lea 6(a3,d0.l),a5 ; move.l d2,d0 ; add.l d5,d0 (puis bra.w vers la paire suivante). Les cibles viennent
 * d'être remises au son du trig : une moitié sans verrou (marqueur) y est prise. Puis comme l'original : la cible
 * et le lissage (valeur << 16). Rend a5, d0 et d3 comme l'original ; garde d1, d4, d6-d7, a0-a1. */
l2_lkapply:
	lea	6(%a3, %d0.l), %a5
	move.l	%d2, %d0
	add.l	%d5, %d0
	move.w	(%fp), %d3
	mvz.w	%d3, %d3
	moveq	#7, %d6
	cmp.l	%d5, %d6
	bcs.s	8f
	move.l	#0xb4, %d6			/* k 2, 4, 5, 7 */
	btst	%d5, %d6
	beq.s	8f
	move.l	%d1, -(%sp)
	move.l	#0x80, %d1
	moveq	#5, %d6
	cmp.l	%d5, %d6
	bne.s	2f
	move.l	#0xff, %d1
2:	mvz.w	2(%a2, %a5.l*2), %d6		/* la cible : le son du trig */
	move.l	%d3, -(%sp)
	andi.l	#0xff, %d3
	cmp.l	%d1, %d3
	movem.l	(%sp), %d3			/* (sans toucher aux codes) */
	bne.s	3f
	andi.l	#0xff00, %d3			/* octet bas sans verrou : celui du son */
	move.l	%d6, %d1
	andi.l	#0xff, %d1
	or.l	%d1, %d3
3:	move.l	%d3, %d1
	andi.l	#0xff00, %d1
	cmpi.l	#0x8000, %d1
	bne.s	4f
	andi.l	#0xff, %d3			/* octet haut sans verrou : celui du son */
	andi.l	#0xff00, %d6
	or.l	%d6, %d3
4:	addq.l	#4, %sp
	move.l	(%sp)+, %d1
8:	move.w	%d3, 2(%a2, %a5.l*2)
	swap	%d3
	clr.w	%d3
	move.l	%d3, (%a4, %d0.l*4)
	rts

/* ================================================================== son =================================== */

	.section .text.store, "ax"

/* 0x4005b028 (sauvegarde du son, format 2) et 0x4005b0dc (format 1) : jsr lfo2_save à la place de
 * move.w 94(a3),92(a2). a2 = l'enregistrement (100 o), a3 = le son. L'instruction, puis l'octet bas de k4 (DEST2,
 * MULT2 bit 4 ; son + 29) dans l'octet +37 de l'enregistrement, que l'OS laisse à 0 (il ne range que l'octet haut de
 * DEST, converti). Garde tout. */
lfo2_save:
	move.w	94(%a3), 92(%a2)
	move.b	29(%a3), 37(%a2)
	rts

/* 0x4005af4c, chargement du son (0x4005aecc ; a2 = le son, a3 = l'enregistrement), juste après l'écriture de DEST
 * (son + 28, octet bas à 0) : jsr lfo2_load à la place de move.w 92(a3),d0 ; mvz.w d0,d1. L'octet +37 de
 * l'enregistrement revient dans l'octet bas de k4, puis les deux instructions (d0, d1 servent ensuite). */
lfo2_load:
	move.b	37(%a3), 29(%a2)
	move.w	92(%a3), %d0
	mvz.w	%d0, %d1
	rts

/* ================================================================== données (masques, image) ============== */

	.section .text.midi, "ax"

/* Pointeur 0x400fd17c (vt[72] : CC sortant d'un réglage changé, appelé par l'écriture 0x4000b274). Page LFO 2 : un
 * champ de LFO 2 changé sous l'id de LFO 1 part sous son propre descripteur (CC 111..115, sa valeur), pas sous
 * celui de LFO 1. */
lfo2_cc:
	tst.b	page
	beq.s	9f
	move.l	8(%sp), %d0
	subi.l	#0x1d, %d0
	cmpi.l	#7, %d0
	bhi.s	9f
	lea	slots, %a0
	mvs.b	(%a0, %d0.l), %d0
	bmi.s	9f
	addi.l	#D_LFO2, %d0
	move.l	%d0, 8(%sp)
9:	jmp	KNOB_CC

/* 0x4004486c : jsr lfo2_boot à la place de jsr tf_boot (track-filter-soft), une fois au démarrage, avant la
 * construction des tables des paramètres (CC, LFO). Si la table des descripteurs a été déplacée (machines ajoutées),
 * on y recopie nos cinq entrées (9..13), puis tf_boot (les siennes, 1..8, puis la construction). */
lfo2_boot:
	movea.l	DESC_OP, %a0
	cmpa.l	#DESC, %a0
	beq.s	2f
	lea	D_LFO2 * 0x38(%a0), %a0
	lea	DESC + D_LFO2 * 0x38, %a1
	moveq	#70, %d0			/* 5 entrées de 14 longs */
1:	move.l	(%a1)+, (%a0)+
	subq.l	#1, %d0
	bne.s	1b
2:	jmp	TF_BOOT

	.section .data.names, "aw"
l2_n_spd:	.asciz	"LFO2 Speed"
l2_n_mul:	.asciz	"LFO2 Multiplier"
l2_n_wav:	.asciz	"LFO2 Waveform"
l2_n_dst:	.asciz	"LFO2 Destination"
l2_n_dep:	.asciz	"LFO2 Depth"
l2_s_spd:	.asciz	"SPD2"
l2_s_mul:	.asciz	"MUL2"
l2_s_wav:	.asciz	"WAV2"
l2_s_dst:	.asciz	"DST2"
l2_s_dep:	.asciz	"DEP2"

	.section .data.lfo2, "aw"
	.balign	4
view:	.long	0				/* la vue LFO ouverte (objet + 56), 0 sinon */
/* encodeurs des champs, par rang */
enc:	.long	enc_spd, enc_mult, enc_wave, enc_dest, enc_dep
/* ids des mots hôtes, dans l'ordre de l2_words : MODE (k7), DEST (k4), WAVE (k5), MULT (k2) */
hosts:	.long	0x23, 0x20, 0x21, 0x1e

	.section .data.lfo2b, "aw"
page:	.byte	0				/* 0 : LFO 1 affiché, 1 : LFO 2 */
eat:	.byte	0				/* avaler le relâchement de [LFO] */
ready:	.byte	0				/* état de LFO 2 (SCR) mis à zéro depuis le démarrage */
/* id 0x1d..0x24 -> rang du champ : SPD, MULT, (FADE), DEST, WAVE, (SPH), (MODE), DEP */
slots:	.byte	0, 1, -1, 3, 2, -1, -1, 4
digit:	.asciz	"2"
/* p-locks : marqueur de l'octet bas par octet de l2_words (k2, k5, k4, k7) ; octet de l2_words par rang de champ ;
 * id hôte par rang de champ (effacement) */
marks:	.byte	0x80, 0xff, 0x80, 0x80
fhost:	.byte	0, 1, 1, 2, 3
clrh:	.byte	0x1e, 0x21, 0x21, 0x20, 0x23
lkm:	.byte	0				/* lfo2_lset en cours : l2_put écrit le verrou du pas */
lkc:	.byte	0				/* lfo2_lclr en cours : l2_lkw efface la moitié own */
	.balign	2
own:	.word	0				/* écriture d'un verrou en cours : bits possédés (l2_lkw) */
