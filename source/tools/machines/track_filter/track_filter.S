/* Filtre par piste (notes/47) : un filtre 2 pôles bipolaire, passe-bas à gauche, rien au centre, passe-haut à droite,
 * avec résonance et une enveloppe (quantité, decay) relancée à chaque note. Lié par track_filter.ld dans des masques de
 * sprites 35x35 libérés (tools/sprites.py) ; les écritures sur l'OS sont dans tools/gen_track_filter.py (HOOKS). Les
 * tables (tf_gtab, tf_ntab, tf_ktab, tf_dtab) sont calculées par le générateur et incluses depuis tables.inc.
 *
 * Paramètres : quatre descripteurs (1 à 4, des emplacements « Error » inutilisés) du groupe 7, donc de toutes les
 * machines, sur les mots k = 28 à 31 de chaque piste :
 *   k28 Filter Cutoff  0..0x7f00, centre 0x4000 = OFF ; à gauche LP, à droite HP, fréquence 5 Hz x 4400^(|C-centre|/0x4000)
 *                      (la loi du Model:Samples), plafonnée à 20 kHz ;
 *   k29 Filter Reso    Q = 0,5 x 100^(R/32512), de 0,5 à 50 (tf_ktab), réduit sous 30 Hz et vers 20 kHz (tf_ntab) ;
 *   k30 Filter Env     quantité de l'enveloppe, bipolaire (centre = 0) : déplace la fréquence vers le haut ou le bas,
 *                      sans changer de côté ;
 *   k31 Env Decay      constante de temps de 5 ms à 10 s.
 * Le filtre lit les mots lissés (a2 + 14 + 66 t + 2 k) une fois par bloc de 32 trames : potards glissés par l'OS,
 * p-locks, LFO et vélocité compris.
 *
 * DSP : SVF trapézoïdal (Zavalishin), écrit en espace d'état pour que toutes les sommes se fassent dans les
 * accumulateurs de l'EMAC (MACSR 0xa0 : fractionnaire, saturé) :
 *   ic1' = b1 ic1 + b2 (x - ic2)            b1 = 2 a1 - 1, b2 = 2 a2
 *   ic2' = c2 ic2 + b2 ic1 + 2 a3 x          c2 = 1 - 2 a3
 *   sortie = gx x + hl (ic2 + ic2') + hb (ic1 + ic1')
 *   a1 = 1/(1 + g (g + k)), a2 = g a1, a3 = g a2, g = tan(pi fc / 48000), k = 1/Q.
 *   LP : gx = 0, hl = 1/2, hb = 0 ; HP = x - k BP - LP : gx = 1, hl = -1/2, hb = -k/2.
 * Sur le pas de potard voisin du centre, la sortie passe de l'entrée au filtre (w de 0 à 1, dans gx/hl/hb : rien de
 * plus par trame) ; au centre exact, la piste n'est pas touchée (bit pour bit) et l'état est oublié. */

	.equ	TRK, 0x80001858			/* 6 x 32 x int32, sortie des voix */
	.equ	VOLDIST, 0x40056f58		/* Volume + Dist de l'OS (TRK, paramètres lissés) */
	.equ	OFF_C, 56			/* trackData + 2 k : k28 Filter Cutoff */
	.equ	OFF_R, 58			/* k29 Filter Reso */
	.equ	OFF_A, 60			/* k30 Filter Env */
	.equ	OFF_D, 62			/* k31 Env Decay */
	.equ	OFF_T, 46			/* k23 Filter Type (SOFT) : 0 OFF, 1 LP, 2 HP, 3 BP (8.8) */
	.equ	KSZ, 40				/* tf_kst : ic1 ic2 b1 b2 c2 a3 gx/2 hl hb sat */
	.equ	K_SAT, 36
	.equ	KBSZ, 24			/* tf_kstb (LP24 / HP24) : s1 s2 b1 b2 c2 a3 du second étage */
	.equ	K_GX, 24
	.equ	K_HL, 28
	.equ	K_HB, 32
	.equ	CSZ, 20				/* tf_cst : clé (C<<16|R), décalage de l'enveloppe, en marche, enveloppe, côté */
	.equ	C_KEY2, 4
	.equ	C_ON, 8
	.equ	C_ENV, 12
	.equ	C_MODE, 16

	.globl	tf_post, tf_track, tf_kern, tf_coef, tf_coef2, tf_interp
	.globl	tf_kst, tf_cst, tf_trig, tf_gtab, tf_ntab, tf_ktab, tf_dtab
	.globl	att_track, att_st, att_tab

	.include "tables.inc"			/* macros TABLE_G, TABLE_N, TABLE_K, TABLE_D (65 longs chacune) */

/* ---- 0x40059852 : jsr tf_post à la place de jsr 0x40056f58 (Volume + Dist) -------------------------------------
 * Pile : 4(sp) = TRK, 8(sp) = a2 (paramètres lissés, 0x8000100c), comme pour l'appel remplacé. a3 = le contexte de la
 * fonction audio 0x4005979e : +16 = les pistes déclenchées dans ce bloc (3e argument de la boucle des voix).
 * Volume + Dist d'abord, puis le filtre (l'ordre d'une table de mixage DJ, celui du Model:Samples). Garde d2-d7/a2-a6
 * et MACSR ; rend acc0-acc2 à zéro (0x40056ea8 accumule ensuite sans les vider). */
	.section .text.post, "ax"
tf_post:
	move.l	8(%sp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	VOLDIST
	addq.l	#8, %sp
	lea	-48(%sp), %sp
	movem.l	%d2-%d7/%a2-%a6, (%sp)
	move.l	%macsr, %d0
	move.l	%d0, 44(%sp)
	move.l	#0xa0, %macsr
	move.l	#0, %acc0
	move.l	#0, %acc1
	move.l	#0, %acc2
	move.l	16(%a3), %d0			/* pistes déclenchées dans ce bloc (bit t) */
	move.l	%d0, tf_trig
	move.l	(%a3), ins_tgt			/* les cibles des pistes (avant LFO et vélocité) : FX Type (notes/83) */
	lea	14(%a2), %a5			/* trackData de la piste 0 */
	lea	TRK, %a0
	lea	tf_kst, %a4
	lea	tf_cst, %a6
	moveq	#6, %d0
	move.l	%d0, -(%sp)
1:	move.l	%a0, -(%sp)
	jsr	tf_track
	movea.l	(%sp)+, %a0
	move.l	(%sp), %d0			/* compteur 6..1 : piste 6 - d0 */
	move.l	%a0, -(%sp)
	jsr	ins_track			/* l'effet de la piste (ins.S, notes/83) */
	movea.l	(%sp)+, %a0
	move.l	(%sp), %d0
	move.l	%a0, -(%sp)
	jsr	att_track			/* puis l'Attack de la piste (notes/117) */
	movea.l	(%sp)+, %a0
	lea	128(%a0), %a0
	lea	KSZ(%a4), %a4
	lea	CSZ(%a6), %a6
	lea	66(%a5), %a5
	move.l	tf_trig, %d0
	lsr.l	#1, %d0
	move.l	%d0, tf_trig
	subq.l	#1, (%sp)
	bne.s	1b
	addq.l	#4, %sp
	move.l	44(%sp), %d0
	move.l	%d0, %macsr
	movem.l	(%sp), %d2-%d7/%a2-%a6
	lea	48(%sp), %sp
	rts

/* ---- une piste : a5 = ses mots lissés, a0 = son bloc, a4 = son état (tf_kst), a6 = sa commande (tf_cst) ----------
 * Bit 0 de tf_trig : une note est partie sur cette piste dans ce bloc. Détruit d0-d7, a1-a3 ; garde a4-a6. */
	.section .text.track, "ax"
tf_track:
	move.l	C_ENV(%a6), %d4			/* e, Q31 */
	lea	tf_trig+3, %a1
	btst	#0, (%a1)
	beq.s	1f
	move.l	#0x7fffffff, %d4		/* une note relance l'enveloppe */
	bra.s	3f
1:	tst.l	%d4
	beq.s	4f
	mvs.w	OFF_D(%a5), %d0
	bpl.s	2f
	moveq	#0, %d0
2:	lea	tf_dtab, %a1
	moveq	#9, %d1
	jsr	tf_interp			/* d0 = c(D), décroissance par bloc */
	mac.l	%d0, %d4, %acc0
	movclr.l %acc0, %d4
	cmpi.l	#0x10000, %d4
	bcc.s	3f
	moveq	#0, %d4				/* fin de l'enveloppe */
3:	move.l	%d4, C_ENV(%a6)
4:	moveq	#0, %d6				/* décalage de fréquence de l'enveloppe, en pas d'index */
	tst.l	%d4
	beq.s	5f
	mvs.w	OFF_A(%a5), %d0
	subi.l	#0x4000, %d0			/* quantité, -0x4000..0x3fff */
	mac.l	%d0, %d4, %acc0
	movclr.l %acc0, %d6
	add.l	%d6, %d6			/* pleine course : l'enveloppe couvre toute la plage */
5:	mvs.w	OFF_T(%a5), %d5
	asr.l	#8, %d5
	moveq	#7, %d0
	and.l	%d0, %d5			/* Filter Type : 0 OFF, 1 LP, 2 HP, 3 BP, 4 LP24, 5 HP24 */
	bne.s	6f
	clr.l	C_ON(%a6)			/* OFF : la piste reste telle quelle, l'état est oublié */
	rts
6:	mvs.w	OFF_C(%a5), %d0
	move.l	%d0, %d2			/* C, 0..0x7f00 */
	mvs.w	OFF_R(%a5), %d1
	swap	%d0
	move.w	%d1, %d0			/* clé = C << 16 | R ; clé 2 = enveloppe ^ type << 24 */
	move.l	%d5, %d3
	moveq	#24, %d4
	lsl.l	%d4, %d3
	eor.l	%d6, %d3
	cmp.l	(%a6), %d0
	bne.s	7f
	cmp.l	C_KEY2(%a6), %d3
	beq.s	8f
7:	move.l	%d0, (%a6)
	move.l	%d3, C_KEY2(%a6)
	jsr	tf_coef
8:	jmp	tf_kern

/* ---- le filtre sur les 32 trames : a0 = le bloc, a4 = tf_kst, a6 = tf_cst. Détruit d0-d7, a1-a3 ---------------- */
	.section .text.kern, "ax"
tf_kern:
	tst.l	K_HL(%a4)			/* hl = 0 et gx = 1 : LP au sommet ou HP en bas, la piste passe telle quelle */
	bne.s	1f				/* (BP : gx = 0) ; l'état est oublié, il repart comme à la mise en marche */
	tst.l	K_GX(%a4)
	beq.s	1f
	clr.l	C_ON(%a6)
	rts
1:
	lea	128(%a0), %a1
	tst.l	C_ON(%a6)
	bne.s	2f
	moveq	#1, %d0				/* départ : le LP garde le niveau continu de l'entrée, le HP part du repos */
	move.l	%d0, C_ON(%a6)
	clr.l	(%a4)
	moveq	#0, %d0
	tst.b	C_MODE+3(%a6)			/* (bit 8 : second étage, LP24 / HP24) */
	bne.s	1f
	move.l	(%a0), %d0
	asr.l	#1, %d0				/* états à la moitié (6 dB de marge, voir la boucle) */
1:	move.l	%d0, 4(%a4)
	bra.s	5f
2:	movea.l	%a0, %a2			/* en marche : un bloc nul avec un état retombé ne coûte rien */
	moveq	#0, %d0
	moveq	#7, %d1
3:	or.l	(%a2)+, %d0
	or.l	(%a2)+, %d0
	or.l	(%a2)+, %d0
	or.l	(%a2)+, %d0
	subq.l	#1, %d1
	bpl.s	3b
	tst.l	%d0
	bne.s	5f
	move.l	(%a4), %d0
	bpl.s	31f
	neg.l	%d0
31:	move.l	4(%a4), %d1
	bpl.s	32f
	neg.l	%d1
32:	or.l	%d1, %d0
	cmpi.l	#0x1000, %d0
	bcc.s	5f
	clr.l	(%a4)				/* retombé : la sortie est l'entrée nulle */
	clr.l	4(%a4)
	rts
5:	movem.l	(%a4), %d1-%d7			/* ic1 ic2 b1 b2 c2 a3 gx/2 */
	movea.l	K_HL(%a4), %a2
	movea.l	K_HB(%a4), %a3
/* Pleine course (essais de m_reilly, 26/10/2026). 1) Une piste forte perdait du niveau et des aigus, Cutoff au maximum :
 * les états ic1/ic2 vont jusqu'à deux fois le signal et saturaient l'EMAC dès -6 dBFS. Ils tournent ici à la moitié
 * de l'entrée (x/2, 6 dB de marge : plus de saturation sous 0 dBFS) ; la sortie les remultiplie par 2 (<<) et seul
 * l'accumulateur de sortie sature, au plein niveau, comme la piste. gx x prend l'entrée entière (a5).
 * 2) « res is too thin » : l'état passe-bande sature en douceur, u - c u^3 (c = R/3 : monotone et borné sur [-1, 1]),
 * comme une diode : une bosse forte se tasse et s'enrichit au lieu de siffler. Reso 0 : linéaire. */
/* 3) Sur la machine, le facteur d'échelle des MAC (<<) n'agit pas en mode fractionnaire (enregistrement de m_reilly,
 * 27/10/2026 : -11,7 dB dès que le filtre se met en marche, exactement le code émulé sans <<, notes/75 §9). La boucle
 * n'en a plus : a2 x à la place de b2 x/2, a3 x à la place de 2 a3 x/2, la sortie calculée à moitié (gx/2, hl, hb) puis
 * doublée avec saturation ; la saturation u (1 - c u^2) sans charger un accumulateur (move.l Rn,ACC non vérifié). */
	move.l	%a5, -(%sp)
	move.l	%a6, -(%sp)
	movea.l	K_SAT(%a4), %a6			/* c : saturation de l'état passe-bande */
	move.l	%a4, -(%sp)
	move.l	%d4, %d0
	asr.l	#1, %d0
	movea.l	%d0, %a4			/* a2 = b2/2 */
6:	movea.l	(%a0), %a5			/* x */
	mac.l	%d3, %d1, %acc0			/* b1 s1 */
	mac.l	%a4, %a5, %acc0			/* + a2 x = b2 x/2 */
	msac.l	%d4, %d2, %acc0			/* - b2 s2             -> s1' (u) */
	mac.l	%d5, %d2, %acc1			/* c2 s2 */
	mac.l	%d4, %d1, %acc1			/* + b2 s1 */
	mac.l	%d6, %a5, %acc1			/* + a3 x = 2 a3 x/2   -> s2' */
	mac.l	%d7, %a5, %acc2			/* y/2 : gx/2 x */
	mac.l	%a2, %d2, %acc2			/* + hl s2 */
	mac.l	%a3, %d1, %acc2			/* + hb s1 */
	movclr.l %acc0, %d1			/* u */
	mac.l	%d1, %d1, %acc0
	movclr.l %acc0, %d0			/* u^2 */
	mac.l	%a6, %d0, %acc0
	movclr.l %acc0, %d0			/* c u^2 */
	not.l	%d0
	bchg	#31, %d0			/* 1 - c u^2 (moins 1 LSB) */
	mac.l	%d1, %d0, %acc0
	movclr.l %acc0, %d1			/* s1' = u (1 - c u^2) (|u| <= 1, c <= 1/3 : monotone, borné à 2/3) */
	movclr.l %acc1, %d2
	mac.l	%a2, %d2, %acc2			/* + hl s2' */
	mac.l	%a3, %d1, %acc2			/* + hb s1' */
	movclr.l %acc2, %d0			/* y/2 */
	add.l	%d0, %d0
	bvc.s	7f
	bmi.s	71f				/* débordement : y/2 >= 1/2 -> +1, y/2 < -1/2 -> -1 */
	move.l	#0x80000000, %d0
	bra.s	7f
71:	move.l	#0x7fffffff, %d0
7:	move.l	%d0, (%a0)+
	cmpa.l	%a1, %a0
	bne.s	6b
	movea.l	(%sp)+, %a4
	movea.l	(%sp)+, %a6
	movea.l	(%sp)+, %a5
	movem.l	%d1-%d2, (%a4)
	btst	#0, C_MODE+2(%a6)
	beq.s	8f
	jmp	tf_kernb			/* LP24 / HP24 : le second étage sur le même bloc */
8:	rts

/* ---- coefficients, quand la clé change. d2 = C - centre (non nul), d1 = R, d6 = décalage de l'enveloppe ---------
 * Écrit tf_kst +8..+32 et le côté (tf_cst +16). Détruit d0-d7, a1-a3. */
	.section .text.coef1, "ax"
tf_coef:
	move.l	%d1, %d7			/* R */
/* pleine course : d2 = C (0..0x7f00), d5 = type 1..3 ; index = C + enveloppe, 0..0x7fff, une loi pour tous les types */
	subq.l	#1, %d5				/* 0 LP, 1 HP, 2 BP, 3 LP24, 4 HP24 */
	move.l	%d5, %d0
	moveq	#3, %d1
	cmp.l	%d1, %d5
	blt.s	1f
	sub.l	%d1, %d5			/* LP24 -> LP, HP24 -> HP */
	move.l	%d5, %d0
	bset	#8, %d0				/* + le second étage (C_MODE bit 8) */
1:	jsr	tf_setmode
	move.l	#0x7fffffff, %d4		/* w = 1 */
	move.l	%d2, %d0
	add.l	%d6, %d0
	bpl.s	4f
	moveq	#0, %d0
4:	cmpi.l	#0x7fff, %d0
	ble.s	5f
	move.l	#0x7fff, %d0
5:	move.l	%d0, %d6
	tst.l	%d5
	bne.s	50f
	cmpi.l	#0x7f00, %d0
	blt.s	51f
	cmpi.l	#0x7f00, %d2			/* le potard, pas l'index : une enveloppe qui monte au sommet filtre toujours */
	blt.s	51f
	bra.s	52f				/* LP au sommet (Cutoff 127, enveloppe au repos ou montante) */
50:	moveq	#1, %d1
	cmp.l	%d5, %d1
	bne.s	51f
	tst.l	%d0
	bne.s	51f
	tst.l	%d2
	bne.s	51f				/* HP en bas (Cutoff 0, enveloppe au repos ou descendante) */
52:	moveq	#0, %d4				/* w = 0 : la piste passe telle quelle, bit pour bit (m_reilly, 26/10/2026) */
51:	lea	tf_gtab, %a1
	moveq	#9, %d1
	bsr.w	tf_interp
	movea.l	%d0, %a2			/* G = g/4 */
	move.l	%d6, %d0
	lea	tf_ntab, %a1
	moveq	#9, %d1
	bsr.w	tf_interp			/* réduction de la résonance aux deux bouts */
	tst.l	%d7
	bpl.s	6f
	moveq	#0, %d7
6:	mac.l	%d0, %d7, %acc0
	movclr.l %acc0, %d0
	move.l	%d0, %d1			/* R effectif, 0..32512 */
	move.l	#SAT_MUL, %d2
	mulu.l	%d2, %d1
	move.l	%d1, K_SAT(%a4)			/* c = SAT x R / 32512, Q31 (SAT_MUL : tables.inc) */
	lea	tf_ktab, %a1
62:	moveq	#9, %d1
	bsr.w	tf_interp			/* (hors de portée de bsr.s avec les tests du côté HP) */
	movea.l	%d0, %a3			/* K = k/2 = 1/(2Q) ; côté LP : kLin/4 */
	btst	#0, C_MODE+2(%a6)
	beq.s	9f
	jmp	tf_coef24
9:	jmp	tf_coef2

/* a1 = table de 65 longs, d0 = index >= 0, d1 = s : rend T[j] + (T[j+1] - T[j]) f, j = d0 >> s, f = les s bits du bas.
 * Détruit d1-d3. */
tf_interp:
	move.l	%d0, %d2
	asr.l	%d1, %d2
	move.l	(%a1,%d2.l*4), %d3
	move.l	4(%a1,%d2.l*4), %d2
	sub.l	%d3, %d2
	neg.l	%d1
	addi.l	#31, %d1
	lsl.l	%d1, %d0
	bclr	#31, %d0			/* f en Q31 */
	mac.l	%d2, %d0, %acc0
	movclr.l %acc0, %d0
	add.l	%d3, %d0
	rts

/* a2 = G = g/4, a3 = K = k/2, d4 = w, d5 = côté. a1 = 1/(1 + g(g + k)) par normalisation et trois pas de Newton. */
	.section .text.coef2, "ax"
tf_coef2:
	move.l	%a2, %d0
	asr.l	#1, %d0
	move.l	%a3, %d1
	asr.l	#2, %d1
	add.l	%d1, %d0			/* t = G/2 + K/4 */
	move.l	%a2, %d1
	mac.l	%d1, %d0, %acc0
	movclr.l %acc0, %d0			/* G t = g (g + k) / 32 */
	addi.l	#0x04000000, %d0		/* X = (1 + g (g + k)) / 32 */
	moveq	#0, %d1
1:	cmpi.l	#0x40000000, %d0		/* X = M 2^-s, M dans [1/2, 1) */
	bge.s	2f
	add.l	%d0, %d0
	addq.l	#1, %d1
	bra.s	1b
2:	move.l	%d0, %d2
	asr.l	#1, %d2
	move.l	#0x5d413ccd, %d3
	sub.l	%d2, %d3
	add.l	%d3, %d3			/* H0 ~ 1/(2M) */
	moveq	#2, %d6
3:	mac.l	%d0, %d3, %acc0			/* H = 2 H (1 - M H) */
	movclr.l %acc0, %d2
	move.l	#0x80000000, %d7
	sub.l	%d2, %d7
	mac.l	%d3, %d7, %acc0
	movclr.l %acc0, %d3
	add.l	%d3, %d3			/* x 2 (le facteur << n'agit pas sur la machine, notes/75 §9) */
	bvc.s	31f
	move.l	#0x7fffffff, %d3
31:
	subq.l	#1, %d6
	bpl.s	3b
	moveq	#4, %d2
	sub.l	%d1, %d2
	asr.l	%d2, %d3			/* a1 = 2^(s-4) H */
	move.l	#0x80000000, %d0
	sub.l	%d3, %d0			/* 1 - a1 */
	move.l	%d3, %d1
	sub.l	%d0, %d1			/* b1 = 2 a1 - 1 */
	move.l	%d1, 8(%a4)
	move.l	%a2, %d0
	mac.l	%d0, %d3, %acc0
	movclr.l %acc0, %d0
	asl.l	#3, %d0				/* b2 = 2 a2 = 8 G a1 */
	move.l	%d0, 12(%a4)
	move.l	%a2, %d1
	mac.l	%d1, %d0, %acc0
	movclr.l %acc0, %d1
	add.l	%d1, %d1			/* a3 = 2 G b2 = g a2 (< 1) */
	move.l	%d1, 20(%a4)
	move.l	#0x80000000, %d0
	sub.l	%d1, %d0
	sub.l	%d1, %d0			/* c2 = 1 - 2 a3 */
	move.l	%d0, 16(%a4)
	move.l	%d4, %d1
	asr.l	#1, %d1				/* w/2 */
	tst.l	%d5
	bne.s	5f
	move.l	#0x80000000, %d0		/* LP : (1 - w) x + w LP */
	sub.l	%d4, %d0
	lsr.l	#1, %d0
	move.l	%d0, K_GX(%a4)
	move.l	%d1, K_HL(%a4)
	clr.l	K_HB(%a4)
	rts
5:
	moveq	#2, %d0
	cmp.l	%d5, %d0
	bne.s	6f
	clr.l	K_GX(%a4)			/* BP : w k BP (gain 1 à la coupure) */
	clr.l	K_HL(%a4)
	move.l	%a3, %d0
	mac.l	%d4, %d0, %acc0
	movclr.l %acc0, %d0
	move.l	%d0, K_HB(%a4)
	rts
6:
	move.l	#0x40000000, %d0		/* HP : x - w (LP + k BP) */
	move.l	%d0, K_GX(%a4)
	neg.l	%d1
	move.l	%d1, K_HL(%a4)
	move.l	%a3, %d0
	mac.l	%d4, %d0, %acc0
	movclr.l %acc0, %d0
	neg.l	%d0
	move.l	%d0, K_HB(%a4)
	rts

/* LP24 / HP24 (m_reilly, 27/10/2026 : le passe-bas 24 dB d'Ableton) : deux étages au même fc, Butterworth d'ordre 4 à
 * Reso 0 : le premier (résonant, saturé) a Q >= 1,307 (K <= 0,38268), le second Q = 0,5412 (K = 0,92388), ses b1 b2 c2
 * a3 dans tf_kstb (calculés par tf_coef2 dans un tf_kst de passage sur la pile). */
	.section .text.coef24, "ax"
tf_coef24:
	cmpa.l	#0x30fbc54a, %a3
	bls.s	91f
	movea.l	#0x30fbc54a, %a3
91:	jsr	tf_coef2
	move.l	%a4, -(%sp)
	lea	-KSZ(%sp), %sp
	movea.l	%sp, %a4
	movea.l	#0x7641af3d, %a3
	jsr	tf_coef2
	move.l	KSZ(%sp), %d0
	subi.l	#tf_kst, %d0
	divu.w	#KSZ, %d0			/* piste t (reste 0) */
	mulu.w	#KBSZ, %d0
	addi.l	#tf_kstb, %d0
	movea.l	%d0, %a1
	movem.l	8(%sp), %d0-%d3
	movem.l	%d0-%d3, 8(%a1)			/* b1 b2 c2 a3 du second étage */
	lea	KSZ(%sp), %sp
	movea.l	(%sp)+, %a4
	rts
/* HP du second étage (dans le masque de tf_coef24 : celui de tf_kernb est plein) */
tf_kernb_hp:
	move.l	#0x40000000, %d7		/* HP : y/2 = x/2 - (s2 + s2')/2 - K (s1 + s1'), K = 0,92388 */
	movea.l	#0x7641af3d, %a3
6:	movea.l	(%a0), %a5
	mac.l	%d3, %d1, %acc0
	mac.l	%a4, %a5, %acc0
	msac.l	%d4, %d2, %acc0
	mac.l	%d5, %d2, %acc1
	mac.l	%d4, %d1, %acc1
	mac.l	%d6, %a5, %acc1
	mac.l	%d7, %a5, %acc2
	msac.l	%d7, %d2, %acc2
	msac.l	%a3, %d1, %acc2
	movclr.l %acc0, %d1
	movclr.l %acc1, %d2
	msac.l	%d7, %d2, %acc2
	msac.l	%a3, %d1, %acc2
	movclr.l %acc2, %d0
	add.l	%d0, %d0
	bvc.s	7f
	jsr	tf_sat
7:	move.l	%d0, (%a0)+
	cmpa.l	%a1, %a0
	bne.s	6b
	jmp	tf_kernb_end

/* ---- second étage de LP24 / HP24 (m_reilly, 27/10/2026) : SVF linéaire Q 0,5412 sur le bloc que le premier vient d'écrire.
 * Entrée : a1 = fin du bloc, a4 = tf_kst, a6 = tf_cst de la piste. Garde a4-a6. Les états à la moitié comme le premier
 * étage ; au premier bloc après la mise en marche (C_ON = 1), LP : s2 = y/2 (le niveau continu), HP : au repos. */
	.section .text.kernb, "ax"
tf_kernb:
	lea	-128(%a1), %a0
	move.l	%a4, %d0
	subi.l	#tf_kst, %d0
	divu.w	#KSZ, %d0
	mulu.w	#KBSZ, %d0
	addi.l	#tf_kstb, %d0
	move.l	%a4, -(%sp)
	move.l	%a5, -(%sp)
	movea.l	%d0, %a2			/* tf_kstb de la piste */
	moveq	#1, %d0
	cmp.l	C_ON(%a6), %d0
	bne.s	1f
	moveq	#2, %d0
	move.l	%d0, C_ON(%a6)
	moveq	#0, %d0
	clr.l	(%a2)
	tst.b	C_MODE+3(%a6)
	bne.s	2f
	move.l	(%a0), %d0
	asr.l	#1, %d0
2:	move.l	%d0, 4(%a2)
1:	movem.l	(%a2), %d1-%d6			/* s1 s2 b1 b2 c2 a3 */
	move.l	%d4, %d0
	asr.l	#1, %d0
	movea.l	%d0, %a4			/* a2 = b2/2 */
	tst.b	C_MODE+3(%a6)
	bne.s	5f
3:	movea.l	(%a0), %a5			/* LP : y = s2 + s2' */
	mac.l	%d3, %d1, %acc0
	mac.l	%a4, %a5, %acc0
	msac.l	%d4, %d2, %acc0
	mac.l	%d5, %d2, %acc1
	mac.l	%d4, %d1, %acc1
	mac.l	%d6, %a5, %acc1
	move.l	%d2, %d0
	movclr.l %acc0, %d1
	movclr.l %acc1, %d2
	add.l	%d2, %d0
	bvc.s	4f
	bsr.s	tf_sat
4:	move.l	%d0, (%a0)+
	cmpa.l	%a1, %a0
	bne.s	3b
	bra.s	9f
5:	jmp	tf_kernb_hp
	.globl	tf_kernb_end
tf_kernb_end:
9:	movem.l	%d1-%d2, (%a2)
	movea.l	(%sp)+, %a5
	movea.l	(%sp)+, %a4
	rts
/* débordement d'un doublement : d0 a le signe contraire du vrai -> +1 ou -1 plein échelle */
tf_sat:
	bmi.s	1f
	move.l	#0x80000000, %d0
	rts
1:	move.l	#0x7fffffff, %d0
	rts

	.section .data.kstb, "aw"
	.balign	4
tf_kstb:	.space	6*KBSZ

/* ---- le mode du filtre : d0 = C_MODE calculé (bit 8 : le second étage), d5 = côté. Le type 6 (n'arrive pas : Type
 * borné à 5) joue HP24. */
	.section .text.spol, "ax"
tf_setmode:
	cmpi.l	#0x102, %d0
	bne.s	1f
	move.l	#0x101, %d0
	moveq	#1, %d5
1:	move.l	%d0, C_MODE(%a6)
	rts

/* ---- tables (tools/gen_track_filter.py) et état -------------------------------------------------------------- */
	.section .rodata.gtab, "a"
	.balign	4
tf_gtab:	TABLE_G				/* G = tan(pi fc / 48000) / 4, index i = 256 j */
	.section .rodata.ntab, "a"
	.balign	4
tf_ntab:	TABLE_N				/* réduction de la résonance, index i = 256 j */
	.section .rodata.ktab, "a"
	.balign	4
tf_ktab:	TABLE_K				/* K = 1/(2Q), résonance R = 512 j */
	.section .rodata.dtab, "a"
	.balign	4
tf_dtab:	TABLE_D				/* décroissance de l'enveloppe par bloc, Decay D = 512 j */

	.section .data.kst, "aw"
	.balign	4
tf_kst:	.space	6*KSZ				/* écrit à zéro dans l'image : rien n'efface ces zones au démarrage */
	.section .data.cst, "aw"
	.balign	4
tf_cst:
	.rept	6
	.long	-1, 0, 0, 0, 0			/* clé impossible : les coefficients sont calculés au premier bloc */
	.endr
tf_trig:	.long	0

/* ---- Attack (notes/117) : un fondu d'entrée de chaque note, sur la sortie de la piste après le filtre et l'effet ----
 * a = bits 0-6 du mot k0 des cibles (ins_tgt + 14 + 66 t : le son et ses p-locks, ni LFO ni vélocité ; FX Type est
 * dans les bits 8-10). a = 0 : rien (la piste n'est pas touchée, au bit près). Sinon une note partie dans ce bloc
 * (bit 0 de tf_trig) relance le fondu : gain g = 1 - r, r de 1 à 0 en T(a) = T0 2^(a/12), T0 = 1,31 ms (a = 127 :
 * 2 s ; a = 64 : 53 ms), linéaire en amplitude. r (Q31) par piste dans att_st : 0 = plein gain (état de départ, et
 * Attack ramené à 0). d0 = compteur 6..1 de tf_post (piste 6 - d0), a0 = son bloc (32 x int32). MACSR = 0xa0 (tf_post).
 * Détruit d0-d5, a0-a2 ; garde a3-a6. */
	.section .text.att, "ax"
att_track:
	moveq	#6, %d1
	sub.l	%d0, %d1			/* piste */
	move.l	%d1, %d2
	mulu.w	#66, %d2
	movea.l	ins_tgt, %a1
	mvz.w	14(%a1,%d2.l), %d3
	moveq	#0x7f, %d2
	and.l	%d2, %d3			/* a : bits 0-6 du k0 des cibles */
	lea	att_st, %a1
	lea	(%a1,%d1.l*4), %a1
	tst.l	%d3
	bne.s	1f
	clr.l	(%a1)				/* Attack 0 : plein gain */
	rts
1:	moveq	#-1, %d5
	lsr.l	#1, %d5				/* 0x7fffffff */
	move.b	tf_trig+3, %d0
	btst	#0, %d0
	beq.s	2f
	move.l	%d5, (%a1)			/* une note : le fondu repart de 0 */
2:	move.l	(%a1), %d4			/* r */
	beq.s	9f
	divu.w	#12, %d3			/* octave (bas), reste (haut) */
	moveq	#0, %d1
	move.w	%d3, %d1
	clr.w	%d3
	swap	%d3
	lea	att_tab, %a2
	move.l	(%a2,%d3.l*4), %d2
	lsr.l	%d1, %d2			/* pas par trame */
	jmp	att_loop
9:	rts

/* la boucle des trames : d2 = pas, d4 = r, d5 = 0x7fffffff, a0 = le bloc, a1 = &r. Par trame g += pas ; quand g
 * dépasserait 1 (r - pas < 0), le fondu est fini et cette trame et les suivantes passent telles quelles. */
	.section .text.att2, "ax"
att_loop:
	move.l	#0, %acc0
	move.l	%d5, %d0
	sub.l	%d4, %d0			/* g = 1 - r */
	moveq	#32, %d3
5:	add.l	%d2, %d0
	bvs.s	8f				/* g au-delà de 1 : fondu fini, la suite du bloc telle quelle */
	move.l	(%a0), %d1
	mac.l	%d1, %d0, %acc0
	movclr.l %acc0, %d1
	move.l	%d1, (%a0)+
	subq.l	#1, %d3
	bne.s	5b
	sub.l	%d0, %d5			/* r = 1 - g */
	move.l	%d5, (%a1)
	rts
8:	clr.l	(%a1)
	rts
	.section .rodata.att, "a"
	.balign	4
att_tab:	TABLE_A
	.section .data.att, "aw"
	.balign	4
att_st:	.long	0, 0, 0, 0, 0, 0
