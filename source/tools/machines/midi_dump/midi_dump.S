/* GET du greffon (notes/94) : sur demande (NRPN 1:57 sur le canal FX), la machine renvoie la valeur de chaque
 * paramètre des six pistes et des effets, par les mêmes CC et NRPN que ses potards, puis NRPN 1:58 (fin). Le greffon
 * se remet ainsi d'aplomb sur le projet chargé ; rien ne change sur la machine.
 *
 * Où l'OS range ces valeurs (p = 0x400cf866(), l'objet du projet ; son kit en p + 116) : les cibles MIDI du kit en
 * p + 620 + 8 t (le son de la piste t, vt 0x400fd134) et p + 736 (les effets, vt 0x400fd19c) ; celles du pattern en
 * cours, 0x4000f26c(p, t) (Note, Chance, Swing..., vt 0x400fd204). Chacune : vt[0x58] la machine, vt[0x1c] la valeur
 * d'un descripteur (8.8). Un CC reçu va au descripteur 0x4005a8ce(piste, machine, cc) (piste 6 : les effets), que
 * chaque cible ne prend que pour ses types (0x4000b624 : 0..9 et 17 ; 0x4000b752 : 18 ; 0x4000b6b8 : 10, 11 et 17 ;
 * le LFO, 17, reçu sur le canal FX va au LFO de T6 : pas renvoyé pour les effets) ; un potard tourné (0x4000b942) envoie CC 0x4005a7f8(desc) et valeur >> 8,
 * sinon CC 0x4005a81a(desc) et valeur >> 1. On fait de même pour chaque CC 0..127, sur le canal de la piste
 * (d[24 + t], d = les réglages MIDI, vt[10] de p + 48, soit *(p + 64)) et non celui de la piste choisie, sans regarder ENCODER DEST
 * (la demande vient du greffon). Puis Level (CC 95, mot 8 + t de vt[13] du kit, comme 0x4000a3ae) et Mute (CC 94,
 * bit t de d[5], comme 0x4001381c) ; sur le canal FX (d[30]), le sidechain (NRPN 1:50..1:55) et Pol (1:56) lus dans
 * l'enregistrement de Mod Settings comme sidechain.c et polarity.c.
 *
 * Rythme : un groupe (une piste, les effets, la fin) tous les 75 blocs audio (50 ms, cm_blk du moniteur CPU), depuis
 * l'horloge de l'interface (md_tick, IPL 0) : au plus ~150 o par groupe, sous le débit du DIN MIDI. Sans projet
 * chargé (d nul) : rien, la demande est oubliée.
 *
 * Une section par masque de sprites libéré (104 o au plus, tools/gen_midi_dump.py). -D POL_NRPN, SC_TICK, CM_BLK :
 * pol_nrpn de lfo-polarity, sc_tick du sidechain, cm_blk du moniteur CPU. */
	.equ	APP, 0x400cf866			/* l'objet du projet */
	.equ	PTRK, 0x4000f26c		/* (p, t) : cible MIDI de la piste t du pattern en cours */
	.equ	DESC, 0x4005a8ce		/* (piste, machine, cc) : descripteur, 0 = aucun */
	.equ	CCMSB, 0x4005a7f8		/* (desc) : CC du potard, < 0 = aucun */
	.equ	CCLSB, 0x4005a81a		/* (desc) : CC de l'octet bas */
	.equ	OS_CC, 0x40082800		/* (canal, cc, valeur) : sorties MIDI réglées ; rien si canal > 15 */
	.equ	OS_NRPN, 0x40082848		/* (canal, numéro, valeur 14 bits) */
	.equ	DTAB, 0x4000b662		/* l'adresse des descripteurs (56 o, le type en tête), lue dans le lea de la
					   réception (0x4010dce0 ; ailleurs quand les machines ajoutées l'agrandissent) */
	.equ	REC, 0x404e9b80			/* enregistrement de Mod Settings : « MODS », version, réglages + 1, somme */
	.equ	GAP, 75				/* blocs entre deux groupes */

	.equ	NRPN_FX, 0x4000b442		/* méthode NRPN des effets (vt[0x4c] de p + 736) */
	.equ	LOAD_GO, 0x40014892		/* 0x4001488a (son, pas, piste, 0), après ses deux instructions */
	.equ	SETTLE, 150			/* blocs (100 ms) entre la dernière machine chargée et son envoi */

	.globl	md_nrpn, md_tick, md_run, md_step, md_go, md_rx, md_load, md_one

	.section .text.md_hooks, "ax"

/* 0x4000b442 : jmp md_nrpn au lieu de jmp pol_nrpn, en tête de la méthode NRPN du canal FX (objet, numéro, valeur
 * 14 bits). 1:57 (185) : le GET demandé, rend 0 comme l'OS pour un NRPN sans paramètre. Tout autre numéro :
 * pol_nrpn (1:56, puis le sidechain, Mod Settings et l'OS). */
md_nrpn:
	move.l	8(%sp), %d0
	subi.l	#185, %d0
	bne.s	1f
	moveq	#1, %d1
	move.b	%d1, md_go
	rts					/* d0 = 0 */
1:	jmp	POL_NRPN

	.section .text.md_tk, "ax"
/* Le pointeur d'horloge juste avant mc_cfg_tail (machine-click), que cm_mods du moniteur CPU appelle à IPL 0 :
 * sc_tick, puis md_one (et md_run). */
md_tick:
	jsr	SC_TICK
	jmp	md_one


	.section .text.md_run, "ax"
/* L'horloge : la demande prise, puis un groupe quand son heure est venue ; le suivant GAP blocs plus tard.
 * d0-d1/a0-a1 détruits. */
md_run:
	moveq	#0, %d0
	move.b	md_go, %d0
	beq.s	1f
	clr.b	md_go
	move.b	%d0, md_step
	move.l	CM_BLK, %d1
	move.l	%d1, md_next
1:	move.b	md_step, %d0
	beq.s	9f
	move.l	CM_BLK, %d1
	sub.l	md_next, %d1
	bmi.s	9f
	jsr	md_grp
	moveq	#0, %d0
	move.b	md_step, %d0
	beq.s	9f
	addq.l	#1, %d0
	move.b	%d0, md_step
	move.l	CM_BLK, %d0
	moveq	#GAP, %d1
	add.l	%d1, %d0
	move.l	%d0, md_next
9:	rts
md_go:		.byte	0		/* demandé, pas encore commencé */
md_step:	.byte	0		/* 0 : rien ; 1..6 piste, 7 effets, 8 fin */

	.section .text.md_grp, "ax"
/* Le groupe md_step - 1 : pistes 0..5, 6 les effets, 7 la fin (md_step remis à 0, comme sans projet). Pour la suite :
 * a5 = p, a4 = d, d2 = le groupe, d3 = son canal. */
md_grp:
	lea	-40(%sp), %sp
	movem.l	%d2-%d7/%a2-%a5, (%sp)
	jsr	APP
	move.l	%d0, %a5
	move.l	64(%a5), %d0			/* vt[10] de p + 48 (0x400d51fc) : *(p + 48 + 16) */
	move.l	%d0, %a4
	beq.s	7f
	moveq	#0, %d2
	move.b	md_step, %d2
	subq.l	#1, %d2
	moveq	#6, %d0
	cmp.l	%d0, %d2
	bcc.s	2f
	move.l	96(%a4,%d2.l*4), %d3
	jsr	md_trk
	jsr	md_lvl
	bra.s	8f
2:	move.l	120(%a4), %d3
	cmp.l	%d0, %d2
	bne.s	3f
	jsr	md_fx
	bra.s	8f
3:	jsr	md_end
7:	clr.b	md_step
8:	movem.l	(%sp), %d2-%d7/%a2-%a5
	lea	40(%sp), %sp
	rts

	.section .text.md_trk, "ax"
/* Piste d2 : le son (sans données de son, pas encore de projet : rien), puis les paramètres du trig. */
md_trk:
	lea	620(%a5), %a2
	move.l	%d2, %d0
	lsl.l	#3, %d0
	adda.l	%d0, %a2
	move.l	4(%a2), %d0
	beq.s	1f
	move.l	%d0, -(%sp)
	move.l	%d0, %a0
	move.l	(%a0), %a0
	move.l	40(%a0), %a0
	jsr	(%a0)
	addq.l	#4, %sp
	tst.l	%d0
	beq.s	1f
	move.l	%d2, %d4
	move.l	#0x203ff, %d5
	jsr	md_obj
1:	move.l	%d2, -(%sp)
	move.l	%a5, -(%sp)
	jsr	PTRK
	addq.l	#8, %sp
	move.l	%d0, %a2
	move.l	%d2, %d4
	move.l	#1 << 18, %d5
	jmp	md_obj

	.section .text.md_lvl, "ax"
/* Piste d2 : Level (CC 95) et Mute (CC 94). */
md_lvl:
	pea	116(%a5)
	move.l	116(%a5), %a0
	move.l	52(%a0), %a0
	jsr	(%a0)
	addq.l	#4, %sp
	move.l	%d0, %a0
	tst.l	%d0				/* données du kit pas encore là : pas de Level */
	beq.s	1f
	move.w	16(%a0,%d2.l*2), %d0
	ext.l	%d0
	asr.l	#8, %d0
	moveq	#95, %d1
	jsr	md_send
1:	move.l	20(%a4), %d0
	lsr.l	%d2, %d0
	moveq	#1, %d1
	and.l	%d1, %d0
	moveq	#94, %d1
	jmp	md_send

	.section .text.md_obj, "ax"
/* Les CC de la cible a2 (piste d4, 6 = les effets) dont le descripteur est d'un type du masque d5 : md_val pour
 * chacun, de 70 à 127 puis de 0 à 69 (renvoyés tels quels à la machine, les paramètres de la machine suivent la
 * machine). d6 = le CC, d7 = son descripteur. */
md_obj:
	moveq	#70, %d6			/* la machine (CC 70) d'abord : ses paramètres en dépendent */
1:	move.l	(%a2), %a0
	move.l	%a2, -(%sp)
	move.l	0x58(%a0), %a0
	jsr	(%a0)
	move.l	%d6, (%sp)
	move.l	%d0, -(%sp)
	move.l	%d4, -(%sp)
	jsr	DESC
	lea	12(%sp), %sp
	move.l	%d0, %d7
	ble.s	8f
	moveq	#56, %d1
	mulu.l	%d1, %d0
	move.l	DTAB, %a0
	move.l	(%a0,%d0.l), %d0
	moveq	#31, %d1
	cmp.l	%d0, %d1
	bcs.s	8f
	btst	%d0, %d5
	beq.s	8f
	jsr	md_val
8:	addq.l	#1, %d6
	moveq	#127, %d0
	and.l	%d0, %d6
	moveq	#70, %d0
	cmp.l	%d0, %d6
	bne.s	1b
	rts

	.section .text.md_val, "ax"
/* Le descripteur d7 de la cible a2, envoyé comme le potard (0x4000b942) s'il passe bien par le CC d6. */
md_val:
	move.l	%d7, -(%sp)
	move.l	%a2, -(%sp)
	move.l	(%a2), %a0
	move.l	0x1c(%a0), %a0
	jsr	(%a0)
	addq.l	#4, %sp
	move.l	%d0, %a3
	jsr	CCMSB
	tst.l	%d0
	bpl.s	1f
	move.l	%a3, %d0
	lsl.l	#7, %d0
	move.l	%d0, %a3
	jsr	CCLSB
1:	addq.l	#4, %sp
	cmp.l	%d6, %d0
	bne.s	9f
	move.l	%a3, %d0
	asr.l	#8, %d0
	move.l	%d6, %d1
/* CC d1 = d0 sur le canal d3. */
md_send:
	move.l	%d0, -(%sp)
	move.l	%d1, -(%sp)
	move.l	%d3, -(%sp)
	jsr	OS_CC
	lea	12(%sp), %sp
9:	rts

/* La fin : NRPN 1:58 = 0 sur le canal FX (d3). */
md_end:
	clr.l	-(%sp)
	pea	186
	move.l	%d3, -(%sp)
	jsr	OS_NRPN
	lea	12(%sp), %sp
	rts
md_next:	.long	0		/* cm_blk du prochain groupe */

	.section .text.md_fx, "ax"
/* Les effets (canal d3) : Delay et Reverb (types 10 et 11), puis 1:50..1:56 (1:52 en %, l'index x 5). */
md_fx:
	lea	736(%a5), %a2
	moveq	#6, %d4
	move.l	#0xc00, %d5		/* types 10 et 11 */
	jsr	md_obj
	lea	md_tab, %a2
	moveq	#0, %d2
1:	jsr	md_rec
	moveq	#2, %d1
	cmp.l	%d2, %d1
	bne.s	2f
	move.l	%d0, %d1
	lsl.l	#2, %d1
	add.l	%d1, %d0
2:	lsl.l	#7, %d0
	move.l	%d0, -(%sp)
	move.l	%d2, %d0
	addi.l	#178, %d0
	move.l	%d0, -(%sp)
	move.l	%d3, -(%sp)
	jsr	OS_NRPN
	lea	12(%sp), %sp
	addq.l	#3, %a2
	addq.l	#1, %d2
	moveq	#7, %d0
	cmp.l	%d0, %d2
	bcs.s	1b
	rts

	.section .text.md_rec, "ax"
/* Réglage {octet, nombre, défaut} en a2 : l'octet de l'enregistrement s'il est valide et dans la liste (+ 1, 0 =
 * défaut), sinon le défaut, comme sc_value, sc_ducked (sidechain.c) et rec_mask (polarity.c). d5 détruit. */
md_rec:
	lea	REC, %a0
	moveq	#0x5a, %d1
	moveq	#4, %d0
1:	mvz.b	(%a0,%d0.l), %d5
	add.l	%d5, %d1
	addq.l	#1, %d0
	moveq	#15, %d5
	cmp.l	%d5, %d0
	bcs.s	1b
	mvz.b	%d1, %d1
	mvz.b	15(%a0), %d0
	cmp.l	%d1, %d0
	bne.s	8f
	move.l	(%a0), %d0
	cmpi.l	#0x4d4f4453, %d0
	bne.s	8f
	mvz.b	(%a2), %d0
	mvz.b	5(%a0,%d0.l), %d0
	beq.s	8f
	mvz.b	1(%a2), %d1
	cmp.l	%d0, %d1
	bcs.s	8f
	subq.l	#1, %d0
	rts
8:	mvz.b	2(%a2), %d0
	rts
/* 1:50 source, 1:51 pistes baissées, 1:52 profondeur, 1:53..1:55 A/H/R (sidechain.c), 1:56 Pol (polarity.c) */
md_tab:
	.byte	1, 7, 0,  2, 64, 0x3f,  3, 21, 16,  4, 7, 1,  5, 6, 2,  6, 14, 6,  9, 64, 0

	.section .text.md_rx, "ax"
/* 0x400829b6 : jmp md_rx au lieu de jmp 0x4000ecb6. L'OS assemble les NRPN reçus (CC 99/98/6/38, 0x400829c6) puis les
 * jette : 0x4000ecb6 rend 0 sans rien faire, la méthode NRPN du canal FX (0x4000b442) n'était donc jamais appelée
 * depuis l'entrée MIDI. Pile : p, numéro, valeur 14 bits, piste (6 : le canal FX), drapeau. Canal FX : la méthode
 * NRPN des effets (p + 736 ; 0x4000b442 : GET, Pol, sidechain, Mod Settings, puis l'OS), comme le fait 0x40014ff6 ;
 * une piste : rien, comme l'OS. Appelé deux fois par NRPN (au CC 6 puis au CC 38), comme 0x40082972. */
md_rx:
	moveq	#6, %d0
	cmp.l	16(%sp), %d0
	bne.s	1f
	move.l	#736, %d0
	add.l	%d0, 4(%sp)
	jmp	NRPN_FX
1:	moveq	#0, %d0
	rts

	.section .text.md_load, "ax"
/* 0x4001488a (son, pas, piste, 0), la machine chargée depuis l'écran MACHINES (une piste, ou les six avec TRK) :
 * jmp md_load. La piste est notée (bit t de md_solo) avec l'heure (md_due), puis l'OS. d0-d1/a0 détruits. */
md_load:
	move.l	12(%sp), %d0
	lea	md_solo, %a0
	bset	%d0, (%a0)
	move.l	CM_BLK, %d1
	addi.l	#SETTLE, %d1
	move.l	%d1, md_due
	lea	-16(%sp), %sp
	movem.l	%d2-%d5, (%sp)
	jmp	LOAD_GO
md_due:		.long	0		/* cm_blk de l'envoi : SETTLE après la dernière machine chargée, GAP après un envoi */
md_solo:	.byte	0		/* bit t : machine chargée sur la piste t, pas encore envoyée */

	.section .text.md_one, "ax"
/* L'horloge, avant md_run : sans GET en cours, SETTLE blocs après la dernière machine chargée (le défilement arrêté),
 * une piste notée est envoyée comme un groupe du GET (md_grp : machine CC 70 d'abord, son, trig, Level, Mute), seule,
 * sur son canal ; la suivante GAP blocs plus tard. Sinon md_run. d0-d1/a0-a1 détruits. */
md_one:
	tst.b	md_step
	bne.s	9f
	moveq	#0, %d1
	move.b	md_solo, %d1		/* bits 0..5 seulement (md_load) */
	beq.s	9f
	move.l	CM_BLK, %d0
	sub.l	md_due, %d0
	bmi.s	9f
	ff1	%d1
	moveq	#31, %d0
	sub.l	%d1, %d0			/* la piste notée la plus haute */
	lea	md_solo, %a0
	bclr	%d0, (%a0)
	addq.l	#1, %d0
	move.b	%d0, md_step
	jsr	md_grp
	clr.b	md_step
	move.l	CM_BLK, %d0
	moveq	#GAP, %d1
	add.l	%d1, %d0
	move.l	%d0, md_due
	rts
9:	jmp	md_run
