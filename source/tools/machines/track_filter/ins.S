/* Effets par piste (notes/83), version douce du filtre par piste seulement (SOFT) : un effet après le filtre de chaque
 * piste, avant le sidechain et le mixeur. FX Type (k 0, 0 = OFF, 1..6 = Drive, Bitcrush, Fold, Ring, Resonator, RAT) et FX
 * Amount (k 32, 0..127) sont deux descripteurs (6 et 7, tools/gen_track_filter.py) : MACHINES tenu + SWING / CHANCE,
 * CC 27 / 28, NRPN 1:48 / 1:49. Le timbre de chaque effet est fixe ; Amount en règle la dose.
 *
 *   ins_track : appelé par tf_post après tf_track, pour chaque piste ; d0 = compteur de tf_post (6..1, piste 6 - d0),
 *               a0 = le bloc (32 trames Q31, en place), a5 = les mots lissés de la piste (FX Amount, k 32) ; FX Type
 *               vient des cibles (ins_tgt, posé par tf_post), que ni le LFO ni la vélocité ne modulent. MACSR = 0xa0 (tf_post) ;
 *               acc0..acc2 restent à zéro (movclr). Détruit d0-d7, a1-a3 ; garde a4-a6. OFF : une douzaine
 *               d'instructions.
 *   ins_store : dans le récepteur des changements d'un son (0x4001461c, notes/47 §4.4), à la place de son écriture
 *               dans l'enregistrement par emplacements : l'OS y range un k >= 23 dans l'emplacement 0, celui de k 0,
 *               désormais FX Type ; on saute l'écriture pour k >= 23 (pour l'OS, elle ne servait à rien).
 * Chaque section a son masque (192 o) ; appels et sauts absolus de l'une à l'autre ; étiquettes de code à des
 * adresses paires (.balign 2 après les données). */

	.globl	ins_track, ins_store, ins_fmt_type, ins_s_typ, ins_s_ftyp, ins_s_amt, ins_s_famt, ins_st, ins_tgt

	.equ	C427, 318145726			/* 4/27, Q31 */
	.equ	F1, 67462414			/* 2 sin(pi 240 / 48000), Q31 */
	.equ	F2, 727350581			/* 2 sin(pi 2600 / 48000), Q31 */
	.equ	C23, 1431655765			/* 2/3, Q31 */
	.equ	DMIN, 3221225			/* 0,0015, Q31 : amortissement / 2 au plus fort (Q ~ 330) */
	.equ	RING_INC, 26843546		/* 300 Hz, phase 32 bits */
	.equ	C20, 5622099			/* Drive : passe-haut 20 Hz, 2 pi f / 48000, Q31 */
	.equ	C60, 16866297			/* et + 60 Hz x a */
	.equ	DCR, 2144672598			/* bloqueur de continu, 10 Hz */
	.equ	SPRINTF, 0x40000e6e
	.equ	ST, 28				/* état par piste : 7 longs */

/* ---- aiguillage ------------------------------------------------------------------------------------------------ */
	.section .text.ins_run, "ax"
ins_track:
	moveq	#6, %d3
	sub.l	%d0, %d3			/* piste 0..5 */
	move.l	%d3, %d4
	mulu.w	#66, %d4
	movea.l	ins_tgt, %a1
	mvs.w	14(%a1,%d4.l), %d1		/* FX Type : k 0 des cibles (+14 + 66 t, là où 0x400583da l'écrit), le son,
						 * ses p-locks, avant LFO et
						 * vélocité (qui écrivent les mots lissés : « None » de leurs destinations
						 * vise k 0, 0x40056e24 et 0x40091ab2) */
	asr.l	#8, %d1
	beq.s	9f				/* OFF */
	subq.l	#1, %d1
	moveq	#5, %d5
	cmp.l	%d1, %d5
	bcs.s	9f				/* au-delà de RAT : rien */
	mvs.w	64(%a5), %d2			/* FX Amount (k 32, lissé ; ni LFO ni vélocité), 0..0x7f00 */
	bpl.s	1f
	moveq	#0, %d2
1:	swap	%d2
	clr.w	%d2				/* a, Q31 : 0 .. 0.99 */
	mulu.w	#ST, %d3
	lea	ins_st, %a1
	adda.l	%d3, %a1			/* son état */
	lea	ins_jt, %a2
	movea.l	(%a2,%d1.l*4), %a2
	jmp	(%a2)
9:	rts
	.balign	4
ins_jt:	.long	ins_drv, ins_crs, ins_fld, ins_rng, ins_res, ins_rat

/* ins_store : 0x400146d0 (8 o), jmp ins_store ; nop à la place de move.w d0,(0x1c,a3,d2.l*2) ; bra.w 0x40014774.
 * a4 = la description du changement (+4 = k), a3 = l'enregistrement par emplacements, d2 = l'emplacement, d0 = la
 * valeur. */
ins_store:
	moveq	#22, %d1
	cmp.l	4(%a4), %d1
	bcs.s	1f				/* k >= 23 : rien */
	move.w	%d0, (0x1c, %a3, %d2.l*2)
1:	jmp	0x40014774

/* ---- Drive : un passe-haut avant (20 .. 80 Hz avec Amount : le grave d'un kick reste serré), gain 1 .. 16
 * (1 + 15 a^2), un biais 0,125 a (asymétrie : harmoniques paires), écrêtage cubique doux (x - 4 x^3 / 27 jusqu'à 1,5),
 * bloqueur de continu à 10 Hz, compensé (1 - 0,35 a). D'après la référence de distorsion de m_reilly (Grinder : pré-EQ,
 * biais, DC blocker), 28/10/2026 (notes/89). États dans ins_dst (ins_dset, ins_dcb : masque de ins_crs). ---- */
	.section .text.ins_drv, "ax"
ins_drv:
	jsr	ins_dset			/* a2 = l'état, a3 = coefficient du passe-haut, a1 = biais / 2 */
	mac.l	%d2, %d2, %acc0
	movclr.l %acc0, %d3			/* a^2 */
	move.l	#15 << 27, %d4
	mac.l	%d3, %d4, %acc0
	movclr.l %acc0, %d4
	addi.l	#1 << 27, %d4			/* g, Q27 */
	move.l	#751619277, %d5			/* 0.35 */
	mac.l	%d2, %d5, %acc0
	movclr.l %acc0, %d5
	move.l	#0x7fffffff, %d6
	sub.l	%d5, %d6			/* compensation, Q31 */
	moveq	#32, %d7
1:	move.l	(%a0), %d0
	asr.l	#1, %d0
	move.l	(%a2), %d1			/* lp, demi-échelle */
	sub.l	%d1, %d0			/* passe-haut */
	mac.l	%d0, %a3, %acc0
	movclr.l %acc0, %d5
	add.l	%d5, %d1
	move.l	%d1, (%a2)
	mac.l	%d0, %d4, %acc0
	movclr.l %acc0, %d0			/* x g / 2, Q27 */
	add.l	%a1, %d0			/* + biais / 2 */
	move.l	#3 << 25, %d1			/* +-1,5 / 2 */
	cmp.l	%d1, %d0
	ble.s	2f
	move.l	%d1, %d0
2:	neg.l	%d1
	cmp.l	%d1, %d0
	bge.s	3f
	move.l	%d1, %d0
3:	lsl.l	#3, %d0				/* Q29 */
	move.l	%d0, %d1
	add.l	%d1, %d1			/* Q30 */
	mac.l	%d1, %d1, %acc0
	movclr.l %acc0, %d3
	mac.l	%d3, %d1, %acc0
	movclr.l %acc0, %d3
	move.l	#C427, %d5
	mac.l	%d3, %d5, %acc0
	movclr.l %acc0, %d3
	add.l	%d3, %d3
	sub.l	%d3, %d0			/* |y| <= 1, Q29 */
	jsr	ins_dcb				/* bloqueur de continu, borné, Q31 */
	mac.l	%d0, %d6, %acc0
	movclr.l %acc0, %d0
	move.l	%d0, (%a0)+
	subq.l	#1, %d7
	bne.s	1b
	rts

/* ---- Bitcrush : 16 .. 3 bits, et chaque valeur tenue 1 .. 16 trames (1 + 15 a^2) ----------------------------------- */
	.section .text.ins_crs, "ax"
ins_crs:
	move.l	%d2, %d3
	moveq	#27, %d4
	lsr.l	%d4, %d3			/* 0..15 */
	addi.l	#15, %d3			/* décalage 15..30 : 17 .. 2 bits */
	cmpi.l	#28, %d3
	ble.s	1f
	moveq	#28, %d3			/* au plus 28 : 4 bits */
1:	mac.l	%d2, %d2, %acc0
	movclr.l %acc0, %d4
	moveq	#27, %d5
	lsr.l	%d5, %d4			/* a^2 : 0..15 */
	addq.l	#1, %d4				/* tenue 1..16 */
	move.l	(%a1), %d5			/* compteur */
	move.l	4(%a1), %d6			/* valeur tenue */
	moveq	#32, %d7
2:	move.l	(%a0), %d0
	subq.l	#1, %d5
	bpl.s	3f
	asr.l	%d3, %d0
	lsl.l	%d3, %d0
	move.l	%d0, %d6
	move.l	%d4, %d5
	subq.l	#1, %d5
3:	move.l	%d6, (%a0)+
	subq.l	#1, %d7
	bne.s	2b
	move.l	%d5, (%a1)
	move.l	%d6, 4(%a1)
	rts

/* ins_dset (Drive) : a2 = ins_dst + 16 x piste (d0 = 6 - piste), a3 = 20 Hz + 60 a Hz (2 pi f / 48000, Q31),
 * a1 = biais / 2 = 0,0625 a, Q27. Détruit d1. */
ins_dset:
	moveq	#6, %d1
	sub.l	%d0, %d1
	lsl.l	#4, %d1
	lea	ins_dst, %a2
	adda.l	%d1, %a2
	move.l	#C60, %d1
	mac.l	%d2, %d1, %acc0
	movclr.l %acc0, %d1
	addi.l	#C20, %d1
	movea.l	%d1, %a3
	move.l	#1 << 24, %d1
	mac.l	%d2, %d1, %acc0
	movclr.l %acc0, %d1
	movea.l	%d1, %a1
	rts

/* ins_dcb (Drive) : d0 = y (Q29) -> y - x1 + R y1 (10 Hz), borné à +-1 juste en dessous, Q31. États 4(a2), 8(a2).
 * Détruit d1, d5. */
ins_dcb:
	move.l	4(%a2), %d1
	move.l	%d0, 4(%a2)
	sub.l	%d1, %d0
	move.l	8(%a2), %d1
	move.l	#DCR, %d5
	mac.l	%d1, %d5, %acc0
	movclr.l %acc0, %d1
	add.l	%d1, %d0
	move.l	%d0, 8(%a2)
	cmpi.l	#0x1fffffff, %d0
	ble.s	1f
	move.l	#0x1fffffff, %d0		/* 1,0 tout juste : un pas en dessous (sinon -1 en Q31) */
1:	cmpi.l	#-0x1fffffff, %d0
	bge.s	2f
	move.l	#-0x1fffffff, %d0
2:	lsl.l	#2, %d0
	rts

/* ---- Fold : gain 1 .. 8 (1 + 7 a), repli en triangle dans +-1 mêlé au repli en sinus (a : plus doux, moins de
 * repliement de spectre ; référence de distorsion de m_reilly, 28/10/2026) ------------------------------------------------------ */
	.section .text.ins_fld, "ax"
ins_fld:
	move.l	#7 << 27, %d4
	mac.l	%d2, %d4, %acc0
	movclr.l %acc0, %d4
	addi.l	#1 << 27, %d4			/* g, Q27 */
	moveq	#32, %d7
1:	move.l	(%a0), %d0
	mac.l	%d0, %d4, %acc0
	movclr.l %acc0, %d0			/* x g, Q27 (|x g| <= 8) */
	lsl.l	#3, %d0				/* phase : (x g + 1) / 4 cycle */
	move.l	%d0, %d5			/* x g / 4 cycle : la phase du repli en sinus */
	addi.l	#0x40000000, %d0
	subi.l	#0x80000000, %d0
	bpl.s	2f
	neg.l	%d0				/* |.| ; 0x80000000 reste négatif : 1 - 2 = -1 */
	bmi.s	3f
2:	move.l	#0x40000000, %d1
	sub.l	%d0, %d1			/* 1 - |4 w - 2|, Q30 */
	add.l	%d1, %d1
	bvc.s	4f
	move.l	#0x7fffffff, %d1
	bra.s	4f
3:	move.l	#0x80000001, %d1
4:	move.l	%d5, %d3			/* repli en sinus, sin(pi/2 x g) ~ 4 t (1 - |t|) */
	bpl.s	5f
	neg.l	%d3
	bpl.s	5f
	move.l	#0x7fffffff, %d3
5:	move.l	#0x7fffffff, %d6
	sub.l	%d3, %d6
	mac.l	%d5, %d6, %acc0
	movclr.l %acc0, %d5
	lsl.l	#2, %d5				/* s */
	mac.l	%d1, %d2, %acc0
	movclr.l %acc0, %d3
	sub.l	%d3, %d1			/* triangle x (1 - a) */
	mac.l	%d5, %d2, %acc0
	movclr.l %acc0, %d3
	add.l	%d3, %d1			/* + sinus x a */
	move.l	%d1, (%a0)+
	subq.l	#1, %d7
	bne.s	1b
	rts

/* ---- Ring : x (1 - a) + x s a, s = sinus parabolique à 300 Hz (crête 0,75) ------------------------------------------------------- */
	.section .text.ins_rng, "ax"
ins_rng:
	move.l	8(%a1), %d6			/* phase */
	move.l	#0x7fffffff, %d5
	sub.l	%d2, %d5			/* 1 - a */
	moveq	#32, %d7
1:	addi.l	#RING_INC, %d6
	move.l	%d6, %d1			/* t, -1..1 = -pi..pi */
	move.l	%d1, %d3
	bpl.s	2f
	neg.l	%d3
	bpl.s	2f
	move.l	#0x7fffffff, %d3
2:	move.l	#0x7fffffff, %d4
	sub.l	%d3, %d4			/* 1 - |t| */
	mac.l	%d1, %d4, %acc0
	movclr.l %acc0, %d1			/* t (1 - |t|) : +-0,25 */
	move.l	%d1, %d3
	add.l	%d1, %d1
	add.l	%d3, %d1			/* s = 3 t (1 - |t|), +-0,75 */
	move.l	(%a0), %d0
	mac.l	%d0, %d1, %acc0
	movclr.l %acc0, %d1			/* x s */
	mac.l	%d1, %d2, %acc0
	mac.l	%d0, %d5, %acc0
	movclr.l %acc0, %d0			/* x s a + x (1 - a) */
	move.l	%d0, (%a0)+
	subq.l	#1, %d7
	bne.s	1b
	move.l	%d6, 8(%a1)
	rts

/* ---- Resonator : deux filtres d'état (Chamberlin) en passe-bande, 240 Hz et 2,6 kHz, gain de crête Q (« constant
 * skirt »). Plus fort (m_reilly, 26/10/2026 : « res is still too weak ») : amortissement / 2 = (1 - a)^3 / 4 + 0,0015
 * (Q de 2 à ~330 : presque l'auto-oscillation à 127), entrée / 512 ; s = x (1 - a/2) + a (4096 bp1 + 1024 bp2) (le
 * grave x 4 : un kick le fait sonner autant qu'un charleston l'aigu), puis
 * u = 2/3 s borné à +-1 et y = 1,5 u - 0,5 u^3 : jamais d'écrêtage dur, gain 1 pour les petits signaux.
 * États : lp1 bp1 (+12), lp2 bp2 (+20). */
	.section .text.ins_res, "ax"
ins_res:
	jsr	ins_rset			/* d4 = amortissement / 2, d2 = 2/3 a, ins_rc1 = 2/3 (1 - a/2) */
	moveq	#32, %d7
1:	move.l	(%a0), %d6
	asr.l	#8, %d6
	asr.l	#1, %d6				/* entrée / 512 */
	lea	12(%a1), %a2
	move.l	#F1, %d5
	jsr	ins_svf
	move.l	%d1, -(%sp)
	lea	20(%a1), %a2
	move.l	#F2, %d5
	jsr	ins_svf
	move.l	(%sp)+, %d0
	asr.l	#2, %d1
	add.l	%d0, %d1			/* bp1 + bp2 / 4 */
	mac.l	%d1, %d2, %acc0
	movclr.l %acc0, %d1
	cmpi.l	#0x0007ffff, %d1
	ble.s	2f
	move.l	#0x0007ffff, %d1
2:	cmpi.l	#-0x0007ffff, %d1
	bge.s	3f
	move.l	#-0x0007ffff, %d1
3:	moveq	#12, %d0
	asl.l	%d0, %d1			/* 2/3 a (4096 bp1 + 1024 bp2), borné à +-1 */
	move.l	ins_rc1, %d3
	move.l	(%a0), %d0
	mac.l	%d0, %d3, %acc0
	movclr.l %acc0, %d0			/* 2/3 x (1 - a/2) */
	add.l	%d1, %d0
	bvc.s	4f
	move.l	#0x7fffffff, %d0
	tst.l	%d1
	bpl.s	4f
	move.l	#0x80000001, %d0
4:	mac.l	%d0, %d0, %acc0
	movclr.l %acc0, %d3			/* u^2 */
	asr.l	#2, %d3
	move.l	#0x60000000, %d1
	sub.l	%d3, %d1			/* 0,75 - u^2 / 4 */
	mac.l	%d0, %d1, %acc0			/* deux fois u (0,75 - u^2 / 4) : le facteur d'échelle << n'agit pas sur */
	mac.l	%d0, %d1, %acc0			/* la machine en mode fractionnaire (notes/75 §9) */
	movclr.l %acc0, %d0			/* 2 u (0,75 - u^2 / 4) = 1,5 u - 0,5 u^3 */
	move.l	%d0, (%a0)+
	subq.l	#1, %d7
	bne.w	1b
	rts

/* ins_rset : les réglages du Resonator pour un bloc, de d2 = a : d4 = amortissement / 2, d2 = 2/3 a, ins_rc1.
 * Détruit d0, d3. (Dans le masque de ins_svf : celui de ins_res est plein.) */
	.section .text.ins_svf, "ax"
ins_rset:
	move.l	#0x7fffffff, %d3
	sub.l	%d2, %d3			/* b = 1 - a */
	mac.l	%d3, %d3, %acc0
	movclr.l %acc0, %d4
	mac.l	%d4, %d3, %acc0
	movclr.l %acc0, %d4			/* b^3 */
	asr.l	#2, %d4
	addi.l	#DMIN, %d4			/* amortissement / 2 */
	move.l	%d2, %d0
	asr.l	#1, %d0
	move.l	#0x7fffffff, %d3
	sub.l	%d0, %d3			/* 1 - a/2 */
	move.l	#C23, %d0
	mac.l	%d3, %d0, %acc0
	movclr.l %acc0, %d3
	move.l	%d3, ins_rc1			/* sec : 2/3 (1 - a/2) */
	mac.l	%d2, %d0, %acc0
	movclr.l %acc0, %d2			/* humide : 2/3 a */
	rts

/* un passe-bande de Chamberlin : d6 = entrée, d5 = f, d4 = amortissement / 2, a2 = (lp, bp) ; rend d1 = bp.
 * Détruit d0, d3, a3. */
	.section .text.ins_svf, "ax"
ins_svf:
	move.l	(%a2), %d3			/* lp */
	move.l	4(%a2), %d1			/* bp */
	mac.l	%d5, %d1, %acc0
	movclr.l %acc0, %a3
	add.l	%a3, %d3			/* lp += f bp */
	mac.l	%d4, %d1, %acc0
	movclr.l %acc0, %a3			/* (amortissement / 2) bp */
	move.l	%d6, %d0
	sub.l	%d3, %d0
	sub.l	%a3, %d0
	sub.l	%a3, %d0			/* hp = x - lp - amortissement bp */
	mac.l	%d5, %d0, %acc0
	movclr.l %acc0, %a3
	add.l	%a3, %d1			/* bp += f hp */
	move.l	%d3, (%a2)
	move.l	%d1, 4(%a2)
	rts

/* ---- RAT : d'après le circuit publié de la pédale ProCo RAT (modèle à nous, demande de m_reilly du 31/10/2026, notes/102).
 * Un ampli op non inverseur dont le gain monte avec la fréquence (les deux jambes RC vers la masse : les graves
 * gagnent environ 12 fois moins que les médiums au plus fort), limité par le produit gain x bande de l'ampli op (le son
 * s'assombrit quand le gain monte), puis deux diodes vers la masse (écrêtage dur), le filtre de tonalité (passe-bas
 * RC), un bloqueur de continu. Amount a : gain des médiums g = 1 + 255 a^2, des graves 1 + 21,4 a^2 (séparés par un
 * passe-bas à 1 kHz) ; ampli op : un pôle à 600 kHz / g ; écrêtage : la courbe du Drive (x - 4 x^3 / 27 jusqu'à 1,5,
 * plate au-delà), atteinte à 0 dBFS quand a = 0 ; tonalité : un pôle de c = 0,65 - 0,24 a (8 kHz .. 4 kHz) ; sortie
 * x (1 - 0,4 a). Le calcul se fait en 1/256 (G = g / 256) : le seuil des diodes est à 2^22 (Q31).
 * États : ins_dst (le passe-bas à 1 kHz en 0, le bloqueur de continu en 4 et 8 comme le Drive, l'ampli op en 12) et
 * ins_st + 12 (la tonalité, l'emplacement du Resonator). Quatre morceaux dans les restes de nos masques (sauts
 * absolus), registres a4-a6 sauvés. ---- */
	.equ	RAT_PRE, 263500000		/* 1 - e^(-2 pi 1000 / 48000), Q31 */
	.equ	RAT_GM, 0x7f800000		/* 255 / 256, Q31 */
	.equ	RAT_GB, 0x0ab33333		/* 21,4 / 256, Q31 */
	.equ	RAT_ONE, 0x00800000		/* 1 / 256, Q31 */
	.equ	RAT_GBW, 1317011456		/* 2 pi 600 kHz / 48 kHz x 2^16 x 2^8 : c16 = RAT_GBW / g_Q8 */
	.equ	RAT_T0, 0x53333333		/* tonalité : 0,65 */
	.equ	RAT_TA, 0x1eb851ec		/* - 0,24 a */
	.equ	RAT_OA, 0x33333333		/* sortie : - 0,4 a */
	.equ	RAT_CLIP, 3 << 21		/* 1,5 x 2^22 */

	.section .text.ins_rat, "ax"
	.balign	2
ins_rat:
	lea	-12(%sp), %sp
	movem.l	%a4-%a6, (%sp)
	moveq	#6, %d1
	sub.l	%d0, %d1
	lsl.l	#4, %d1
	lea	ins_dst, %a2
	adda.l	%d1, %a2			/* l'état de la piste dans ins_dst */
	mac.l	%d2, %d2, %acc0
	movclr.l %acc0, %d3			/* a^2 */
	move.l	#RAT_GB, %d4
	mac.l	%d3, %d4, %acc0
	movclr.l %acc0, %d4
	addi.l	#RAT_ONE, %d4			/* Gb = (1 + 21,4 a^2) / 256 */
	move.l	#RAT_GM, %d5
	mac.l	%d3, %d5, %acc0
	movclr.l %acc0, %d3
	addi.l	#RAT_ONE, %d3			/* G = (1 + 255 a^2) / 256 = g x 2^23 */
	jmp	ins_rat2

	.section .text.ins_rat2, "ax"
	.balign	2
ins_rat2:
	move.l	%d3, %d1
	moveq	#15, %d5
	lsr.l	%d5, %d1			/* g, Q8 (256 .. 65536) */
	move.l	#RAT_GBW, %d5
	divu.l	%d1, %d5			/* c16 */
	cmpi.l	#0xffff, %d5
	bls.s	1f
	move.l	#0xffff, %d5			/* un pôle au-delà de la bande : c = 1 */
1:	moveq	#15, %d1
	lsl.l	%d1, %d5
	movea.l	%d5, %a3			/* c de l'ampli op, Q31 */
	move.l	#RAT_TA, %d5
	mac.l	%d2, %d5, %acc0
	movclr.l %acc0, %d5
	move.l	#RAT_T0, %d1
	sub.l	%d5, %d1
	movea.l	%d1, %a4			/* c de la tonalité */
	move.l	#RAT_OA, %d5
	mac.l	%d2, %d5, %acc0
	movclr.l %acc0, %d5
	move.l	#0x7fffffff, %d1
	sub.l	%d5, %d1
	movea.l	%d1, %a5			/* niveau de sortie */
	movea.l	#RAT_PRE, %a6
	moveq	#32, %d7
	jmp	ins_rat3

	.section .text.ins_rat3, "ax"
	.balign	2
ins_rat3:
	move.l	(%a0), %d0
	asr.l	#1, %d0				/* x / 2 */
	move.l	(%a2), %d1
	move.l	%d0, %d5
	sub.l	%d1, %d5
	mac.l	%d5, %a6, %acc0
	movclr.l %acc0, %d5
	add.l	%d5, %d1
	move.l	%d1, (%a2)			/* graves : passe-bas à 1 kHz */
	sub.l	%d1, %d0			/* médiums et aigus */
	mac.l	%d0, %d3, %acc0
	mac.l	%d1, %d4, %acc0
	movclr.l %acc0, %d0			/* s = (hi g + lo gb) / 256 */
	move.l	12(%a2), %d1
	sub.l	%d1, %d0
	mac.l	%d0, %a3, %acc0
	movclr.l %acc0, %d5
	add.l	%d5, %d1
	move.l	%d1, 12(%a2)			/* ampli op : un pôle à 600 kHz / g */
	move.l	#RAT_CLIP, %d0
	cmp.l	%d0, %d1
	ble.s	2f
	move.l	%d0, %d1
2:	neg.l	%d0
	cmp.l	%d0, %d1
	bge.s	3f
	move.l	%d0, %d1
3:	lsl.l	#7, %d1				/* Q29, |v| <= 1,5 */
	jmp	ins_rat4

	.section .text.ins_rat4, "ax"
	.balign	2
ins_rat4:
	move.l	%d1, %d0
	add.l	%d1, %d1			/* Q30 */
	mac.l	%d1, %d1, %acc0
	movclr.l %acc0, %d6
	mac.l	%d6, %d1, %acc0
	movclr.l %acc0, %d6
	move.l	#C427, %d5
	mac.l	%d6, %d5, %acc0
	movclr.l %acc0, %d6
	add.l	%d6, %d6
	sub.l	%d6, %d0			/* diodes : |y| <= 1, Q29 */
	move.l	12(%a1), %d1
	sub.l	%d1, %d0
	mac.l	%d0, %a4, %acc0
	movclr.l %acc0, %d5
	add.l	%d5, %d1
	move.l	%d1, 12(%a1)			/* tonalité */
	move.l	%d1, %d0
	jsr	ins_dcb				/* bloqueur de continu, borné, Q31 */
	mac.l	%d0, %a5, %acc0
	movclr.l %acc0, %d0
	move.l	%d0, (%a0)+
	subq.l	#1, %d7
	beq.s	9f
	jmp	ins_rat3
9:	movem.l	(%sp), %a4-%a6
	lea	12(%sp), %sp
	rts

/* ---- texte : FX Type ------------------------------------------------------------------------------------------- */
	.section .text.ins_fmt, "ax"
ins_fmt_type:
	move.l	8(%sp), %d0
	asr.l	#8, %d0
	moveq	#6, %d1
	cmp.l	%d0, %d1
	bcc.s	1f
	moveq	#0, %d0
1:	lea	ins_s_types, %a0
	lea	(%a0,%d0.l*4), %a0
	move.l	%a0, -(%sp)
	move.l	16(%sp), -(%sp)
	jsr	SPRINTF
	addq.l	#8, %sp
	rts
ins_s_types:	.asciz	"OFF", "DRV", "CRS", "FLD", "RNG", "RES", "RAT"
ins_s_typ:	.asciz	"FX Type"
ins_s_ftyp:	.asciz	"FXTY"
ins_s_amt:	.asciz	"FX Amount"
ins_s_famt:	.asciz	"FXAM"
	.balign	2

/* ---- état : 6 pistes x 7 longs (compteur et valeur du Bitcrush, phase du Ring, lp1 bp1 lp2 bp2 du Resonator) -- */
	.section .data.ins_st, "aw"
	.balign	4
ins_st:	.space	6 * ST

/* ---- état du Drive : 6 pistes x 4 longs (lp du passe-haut, x1 et y1 du bloqueur de continu, libre) -------------- */
	.section .data.ins_dst, "aw"
	.balign	4
ins_dst:	.space	6 * 16
ins_tgt:	.long	0
ins_rc1:	.long	0			/* Resonator : 2/3 (1 - a/2) du bloc */			/* les cibles des pistes, posées par tf_post à chaque bloc */
