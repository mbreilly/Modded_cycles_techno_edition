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

	.globl	smp_getentry, smp_parse, smp_bmark, smp_entry_hash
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
