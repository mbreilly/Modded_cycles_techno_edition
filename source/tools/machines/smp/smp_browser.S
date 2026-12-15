/* Échantillons par le navigateur de presets (notes/74 §7) : sur une piste SMP, ouvrir un fichier d'échantillon
 * (FUNC + PRESET) le charge sur la piste (smp_pick, smp.c), comme Model-TG. Deux accroches, gen_md_combos.SMP_HOOKS :
 *   - 0x400a659e : jsr 0x4007cdd4 (getEntry(&handle, dossier, index)) -> jsr smp_getentry, qui retient l'empreinte
 *     du fichier sous le curseur (smp_sel_hash) ;
 *   - 0x400a6732 : jsr 0x400a51fa (lecture comme preset, 4 octets relatifs) + move.l d3,-(sp) -> jsr smp_parse ;
 *     quand la lecture échoue, smp_pick(piste) charge l'échantillon et écrit le texte de la fenêtre dans smp_msg, que
 *     la pea de 0x400a6752 montre à la place de « Error loading\npreset ». La lecture reste en échec : l'OS
 *     n'applique jamais un échantillon comme un preset.
 *   - 0x400a57fe : jsr 0x400cf9a8 (l'état de l'interface, d'où l'OS tire le son chargé d'une piste tenue) -> jsr
 *     smp_bmark : sur une piste SAMPLER, GRANULAR ou WAVETABLE, le fichier de l'échantillon de la piste est le « son
 *     chargé » (d7) du navigateur, que l'OS (ou le navigateur multiligne) inverse autour de son nom, comme la machine
 *     chargée dans la liste MACHINES (notes/107) ; ailleurs, l'OS décide comme avant.
 * Écoute des samples dans le navigateur (m_reilly, 01/12/2026, notes/130 ; d'après la version Model-TG de notes/46, dont
 * ces trois accroches reprennent la place et la forme, sur notre chargeur) :
 *   - 0x400a6426 : jsr 0x400a3052 (lecture du preset sous le curseur, dans 0x400a63ac) -> jsr smp_pvparse : sur une
 *     piste SAMPLER, GRANULAR ou WAVETABLE, un fichier qui n'est pas un preset est désigné pour l'écoute comme une
 *     copie du son de la piste nommée « SMP » + empreinte (smp_pv_kind, smp_pv_sound) ;
 *   - 0x4008171e : link.w fp,#-104 ; moveq #127,d0 (entrée de la note jouée) -> jmp smp_pvnote : le pad de la piste
 *     active sur un son désigné qui nomme un sample le charge d'abord dans la case d'écoute (smp_pv_note), ou se tait ;
 *   - 0x4005910e : tst.l 48(a2) ; beq.s ; move.l d2,d0 (boucle des événements de l'interruption audio) -> jsr
 *     smp_pvev ; bra.s 0x40059120 : l'effacement d'origine, plus le sample que nomme le son d'écoute de la note
 *     (smp_pv_tok), que smp_src fait jouer depuis la case d'écoute.
 * Verrous de samples (m_reilly, 01/12/2026, notes/131 ; d'après le pool_store_hook de Model-TG, notes/46, sur notre
 * chargeur) :
 *   - 0x400a6816 : movea.l 80(a0),a0 ; jsr (a0) (l'enregistrement d'un preset dans le pool de sons du pattern, chemin
 *     du trig tenu) -> jsr smp_lkstore : en échec, smp_lk_make (smp.c) met le sample en mémoire et fait enregistrer
 *     une copie du son de la piste nommée « SMP » + empreinte ;
 *   - 0x400a6828 : pea « Error loading\npreset » (la fenêtre d'échec de ce chemin) -> pea smp_lkmsg.
 *   - 0x400590b4 : movea.l 48(a2),a5 ; tst.l a5 ; bne.s (le son de la note dans la boucle des événements) -> jsr
 *     smp_lkev ; bra.s 0x400590ce : un pas verrouillé sur un sample joue le son de la piste, seul le sample change
 *     (15/12/2026, notes/131 §5).
 * Plus smp_tick_vec, juste avant st_cfg (smp_transfer.S) : le moniteur de charge (cm_led) y trouve smp_tick.
 *
 * Repris de Model-TG (TinyGregAudio, MIT, commit 70b39dd, src/model_tg.s : getentry_hook, preset_fail_hook), le code
 * de getentry_hook sans changement, celui de preset_fail_hook réduit à son appel (le reste est smp_pick, en C) ; sa
 * licence est dans tweaks/model-cycles_OS1.13/LICENSE-Model-TG :
 *
 *   MIT License, Copyright (c) 2026 TinyGregAudio. Permission is hereby granted, free of charge, to any person
 *   obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software
 *   without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute,
 *   sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so,
 *   subject to the following conditions: The above copyright notice and this permission notice shall be included in
 *   all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
 *   KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A
 *   PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
 *   CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR
 *   IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE. */

	.globl	smp_getentry, smp_parse, smp_bmark, smp_entry_hash, smp_pvparse, smp_pvnote, smp_pvev, smp_lkstore
	.globl	smp_lkev
	.text

/* getEntry, puis : un handle valable {id, empreinte, taille, ...} -> smp_sel_hash. d0 (le handle) et a0 rendus. */
smp_getentry:
	move.l	8(%sp), -(%sp)			/* index */
	move.l	8(%sp), -(%sp)			/* dossier */
	jsr	0x4007cdd4			/* a0 (retour de la structure) intact */
	lea	8(%sp), %sp
	lea	-8(%sp), %sp
	move.l	%d1, (%sp)
	move.l	%a0, 4(%sp)
	tst.l	%d0
	beq.s	9f				/* pas de handle */
	move.l	%d0, %a0
	move.l	(%a0), %d1
	cmpi.l	#-1, %d1
	beq.s	9f				/* invalide : la sélection d'avant reste */
	move.l	4(%a0), %d1
	beq.s	9f				/* pas d'empreinte */
	move.l	8(%a0), %d1
	beq.s	9f				/* pas de taille */
	move.l	4(%a0), %d1
	move.l	%d1, smp_sel_hash
9:	move.l	(%sp), %d1
	move.l	4(%sp), %a0
	lea	8(%sp), %sp
	rts

/* lecture comme preset (a, b, piste) ; en échec, smp_pick(piste). Rend d0 ; refait le move.l d3,-(sp) recouvert. */
smp_parse:
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	0x400a51fa
	lea	12(%sp), %sp
	tst.l	%d0
	beq.s	9f				/* un vrai preset */
	lea	-16(%sp), %sp
	movem.l	%d0-%d1/%a0-%a1, (%sp)
	move.l	28(%sp), -(%sp)			/* 3e argument : la piste */
	jsr	smp_pick
	addq.l	#4, %sp
	movem.l	(%sp), %d0-%d1/%a0-%a1
	lea	16(%sp), %sp
9:	move.l	(%sp)+, %a1			/* adresse de retour (0x400a6738) ; a1 rechargé en 0x400a6746 */
	move.l	%d3, -(%sp)			/* refait */
	jmp	(%a1)

/* 0x400a57fe, dans le dessin du navigateur (0x400a539c), pour une ligne qui n'est pas un dossier : a2 = le navigateur,
 * a4 = l'index de la ligne dans sa liste. smp_mark (smp.c) : -1 = pas une piste d'échantillon -> l'appel d'origine,
 * qui revient en 0x400a5804 (l'OS décide de d7) ; 0 ou 1 -> d7 = 0 ou -1 (comme le seq/neg de 0x400a5874), et suite
 * en 0x400a577e comme après 0x400a5878. d0, d1, a0, a1 changent, comme avec l'appel d'origine. */
smp_bmark:
	move.l	%a4, -(%sp)
	move.l	%a2, -(%sp)
	jsr	smp_mark
	addq.l	#8, %sp
	tst.l	%d0
	bmi.s	1f
	addq.l	#4, %sp				/* l'adresse de retour (0x400a5804) */
	move.l	%d0, %d7
	neg.l	%d7
	jmp	0x400a577e
1:	jmp	0x400cf9a8

/* smp_entry_hash(dossier, index) : getEntry(&handle, dossier, index) (0x4007cdd4, handle rendu par a0) ; l'empreinte
 * d'un handle valable {id, empreinte, taille, ...} (mêmes tests que smp_getentry), sinon 0. */
smp_entry_hash:
	link	%fp, #-16
	move.l	12(%fp), -(%sp)			/* index */
	move.l	8(%fp), -(%sp)			/* dossier */
	lea	-16(%fp), %a0
	jsr	0x4007cdd4
	addq.l	#8, %sp
	moveq	#0, %d0
	moveq	#-1, %d1
	cmp.l	-16(%fp), %d1
	beq.s	1f				/* invalide */
	tst.l	-8(%fp)
	beq.s	1f				/* pas de taille */
	move.l	-12(%fp), %d0
1:	unlk	%fp
	rts

/* ---- écoute des samples (notes/130) ---------------------------------------------------------------------------- */
#define ACTIVE	0x40a700c4		/* piste active, celle des notes d'écoute (0x40081760) */
#define ARMED	0x40fb5a04		/* son désigné pour l'écoute, ou 0 */
#define PARSE	0x400a3052		/* lit un preset : (a0 = &résultat, &handle) */

/* 0x400a6426, dans 0x400a63ac : à la place de jsr 0x400a3052. Entrée : a0 = &résultat (fp-24 : son, compteur),
 * 4(sp) = &handle {id, empreinte, taille, ...}. Sortie comme l'original : le résultat rempli, d0 = a0 = &résultat,
 * d2-d7/a2-a6 gardés. Un compteur nul est sans danger (0x400cf23c ne fait rien sur un compteur nul, notes/46 §5.2). */
smp_pvparse:
	lea	-8(%sp), %sp
	movem.l	%d2/%a2, (%sp)
	movea.l	%a0, %a2		/* &résultat */
	move.l	12(%sp), -(%sp)		/* &handle */
	jsr	smp_pv_kind
	addq.l	#4, %sp
	move.l	%d0, %d2
	beq.s	.Lorig_out		/* pas une piste d'échantillon : l'original */
	subq.l	#1, %d2
	bne.s	.Lsample		/* pas un preset (taille hors de 48..160 o) */
	bsr.s	.Lorig
	tst.l	(%a2)
	bne.s	.Lout			/* un preset : son écoute d'origine */
.Lsample:
	move.l	12(%sp), -(%sp)
	jsr	smp_pv_sound		/* une copie du son de la piste nommée d'après le fichier, ou 0 */
	addq.l	#4, %sp
	move.l	%d0, (%a2)
	clr.l	4(%a2)
	bra.s	.Lout
.Lorig_out:
	bsr.s	.Lorig
.Lout:
	move.l	%a2, %d0
	movea.l	%a2, %a0
	movem.l	(%sp), %d2/%a2
	lea	8(%sp), %sp
	rts
/* l'original : 0x400a3052(a0 = &résultat, &handle). Pile : retour d'ici, 8 o gardés, retour de smp_pvparse, &handle */
.Lorig:
	move.l	16(%sp), -(%sp)
	movea.l	%a2, %a0
	jsr	PARSE
	addq.l	#4, %sp
	rts

/* 0x4008171e, entrée de la note jouée en direct (piste, note, vélocité, source, sans envoi, -1, vitesse) : jmp
 * smp_pvnote. Le filtre de l'OS pour emporter le son désigné (0x40081760, 0x4008180e), et seulement la source 0x40
 * (pads et touches, tâche de l'interface) ; smp_pv_note dit si la note joue (1) ou se tait (0 : « sans envoi » = 1,
 * l'OS ne l'envoie pas au moteur audio). Puis les deux instructions recouvertes, et la suite en 0x40081724. */
smp_pvnote:
	move.l	ARMED, %d0
	beq.s	.Lgo
	moveq	#0x40, %d1
	cmp.l	16(%sp), %d1
	bne.s	.Lgo
	tst.l	20(%sp)
	bne.s	.Lgo
	move.l	4(%sp), %d1
	cmp.l	ACTIVE, %d1
	bne.s	.Lgo
	lea	-16(%sp), %sp
	movem.l	%d0-%d1/%a0-%a1, (%sp)
	move.l	%d0, -(%sp)
	jsr	smp_pv_note
	addq.l	#4, %sp
	tst.l	%d0
	movem.l	(%sp), %d0-%d1/%a0-%a1	/* movem ne touche pas aux codes de condition */
	lea	16(%sp), %sp
	bne.s	.Lgo
	moveq	#1, %d0			/* « sans envoi » : rien ne joue, plutôt que le sample de la piste */
	move.l	%d0, 20(%sp)
.Lgo:
	link.w	%fp, #-104
	moveq	#127, %d0
	jmp	0x40081724

/* 0x4005910e, boucle des événements de l'interruption audio, pour chaque note (a2 = l'événement, +48 : son d'écoute
 * ou 0 ; d2 = la piste ; a4 = 0x800015a0) : jsr smp_pvev ; bra.s 0x40059120. L'effacement d'origine du son de la note
 * après une note d'écoute, puis smp_pv_tok[piste] = le sample que nomme le son d'écoute (tok_of), 0 pour une autre
 * note. d0, d1, a0 et a1 sont libres (réécrits après 0x40059120 avant d'être lus, notes/46 §5.4) ; tok_of (C) ne
 * touche qu'à eux. */
smp_pvev:
	move.l	48(%a2), %d0
	beq.s	1f			/* pas une note d'écoute */
	move.l	%d2, %d1
	addi.l	#147, %d1
	clr.l	(%a4, %d1.l*4)		/* l'effacement d'origine */
	move.l	%d0, -(%sp)
	jsr	tok_of
	addq.l	#4, %sp
1:	moveq	#6, %d1
	cmp.l	%d1, %d2
	bcc.s	9f			/* pistes 1 à 6 seulement */
	lea	smp_pv_tok, %a0
	move.l	%d0, (%a0, %d2.l*4)
9:	rts

/* 0x400590b4, boucle des événements de l'interruption audio, pour chaque note (a2 = l'événement, d2 = la piste,
 * a1 = *0x800017e4, le kit côté audio) : jsr smp_lkev ; bra.s 0x400590ce. Remplace le choix d'origine du son de la
 * note (+48 écoute, sinon +44 verrou du séquenceur, sinon le son de la piste, kit + 28 + 100 × piste) par
 * smp_lk_ev(piste, +48, +44, son de la piste) (C) : le même choix, sauf qu'un verrou de sample (son « SMP » +
 * empreinte d'une machine à samples, sur une piste à samples) rend le son de la piste et note le sample dans
 * smp_lk_tok. a5 = le son rendu. d0, d1, a0, a1 libres (réécrits après 0x400590ce avant d'être lus). */
smp_lkev:
	movea.l	0x800017e4, %a1		/* le kit côté audio (déjà dans a1, relu) */
	moveq	#100, %d0
	muls.l	%d2, %d0
	pea	28(%a1, %d0.l)			/* le son de la piste */
	move.l	44(%a2), -(%sp)			/* verrou du séquenceur */
	move.l	48(%a2), -(%sp)			/* son d'écoute */
	move.l	%d2, -(%sp)
	jsr	smp_lk_ev
	lea	16(%sp), %sp
	movea.l	%d0, %a5
	rts

/* 0x400a6816, chemin du trig tenu du navigateur (sound lock) : a0 = l'objet de browser + 628, arguments (pool, son,
 * case) ; rend 0 si enregistré. Repris de pool_store_hook de Model-TG (MIT, voir plus haut) : l'enregistrement
 * d'origine d'abord ; en échec, smp_lk_make(pool) : -1 = l'échec reste (smp_lkmsg dit pourquoi) ; 64 = enregistrer
 * smp_lksnd par la même fonction ; 0..63 = cette case du pool tient déjà ce son : d4 de l'appelant (la case qu'il a
 * réservée, lue en 0x400a687e) devient celle-là, et c'est « enregistré ». d0, d1, a0, a1 libres (fonction C). */
smp_lkstore:
	movea.l	80(%a0), %a0
	move.l	%a0, smp_lk_fn
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	move.l	12(%sp), -(%sp)
	jsr	(%a0)
	lea	12(%sp), %sp
	tst.l	%d0
	beq.s	9f			/* un vrai preset : enregistré */
	move.l	%d0, -(%sp)		/* la réponse d'origine ; pool en 8(sp), son 12, case 16 */
	move.l	8(%sp), -(%sp)
	jsr	smp_lk_make
	addq.l	#4, %sp
	tst.l	%d0
	bmi.s	8f			/* l'échec d'origine */
	moveq	#64, %d1
	cmp.l	%d1, %d0
	bne.s	7f			/* une case qui tient déjà ce son */
	move.l	16(%sp), -(%sp)		/* case */
	pea	smp_lksnd
	move.l	16(%sp), -(%sp)		/* pool */
	movea.l	smp_lk_fn, %a0
	jsr	(%a0)
	lea	12(%sp), %sp
	addq.l	#4, %sp
	rts
7:	move.l	%d0, %d4		/* la case de l'appelant */
	addq.l	#4, %sp
	moveq	#0, %d0
	rts
8:	move.l	(%sp)+, %d0
9:	rts
