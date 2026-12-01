/* Identité Transfer CYC / SMP (notes/74) : Device Config › Transfer. En SMP, le Model:Cycles répond à Elektron
 * Transfer comme un Model:Samples, qui lui envoie alors des échantillons (fichiers du +Drive). Chaque démarrage repart
 * en CYC. En SMP : Transfer pour les échantillons seulement, jamais de mise à jour de l'OS.
 *
 * Repris de Model-TG (TinyGregAudio, MIT, https://github.com/TinyGregAudio/Model-TG, commit 70b39dd, src/model_tg.s :
 * id_hook, id_hook2, rpc_type, qry_take, rpc_ot, id_lab/id_val/id_rot/id_press, gm_lab, gm_val, new_slot2_invoker et
 * leurs données), sans changement de leur code ; sa licence est dans tweaks/model-cycles_OS1.13/LICENSE-Model-TG :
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
 *   IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
 *
 * Changé : la liste annoncée en SMP s'arrête avant Query (9) : Transfer ne demande pas la stéréo et envoie du mono,
 * comme à un vrai Model:Samples (nos machines sont mono). À nous : st_cfg (la ligne, à un autre endroit que Model-TG, dont la fin du constructeur est au moniteur de charge)
 * et st_add_row (cm_add_row du moniteur de charge, notes/61). Accroches : gen_md_combos.SMP_HOOKS.
 * Lié dans la charge utile du firmware sans le Syntakt (bloc haut, compile_hi). */

	.equ	ALLOC, 0x40080064
	.equ	FREE_CLOSURE, 0x400cf044
	.equ	MENUITEM_CTOR, 0x400734b0
	.equ	MENUVIEW_ADDITEM, 0x40072ce6
	.equ	FORMAT_STRING, 0x400f980c
	.equ	SLOT2_MANAGER, 0x4002f188
	.equ	GENERIC_MANAGER, 0x4002f136
	.equ	TINYSTR_WRAP, 0x400f85bc
	.equ	DRAW_FMT_A, 0x40072260
	.equ	DRAW_FMT_B, 0x40072080
	.equ	DRAW_TEXT, 0x40071a04
	.equ	FREE_TINYSTR, 0x400f7d5c

	.globl	id_hook, id_hook2, rpc_type, rpc_ot, id_namebuf, id_mode, st_cfg
	.globl	id_row, id_lab, id_val, id_rot, id_press, qry_pend, st_add_row

	.text
/* ---- la ligne de Device Config ------------------------------------------------------------------------------------
 * Fin du constructeur de Device Config (0x40032726) : move.l d5,-(sp) ; jsr (a4) ; move.l d4,-(sp) en 0x40032ae6
 * (rendu des fermetures de la dernière ligne d'origine) -> jmp st_cfg. Le menu est en a2 ; d0-d1/a0-a1 sont libres
 * (détruits par le jsr d'avant, pas relus). La ligne Transfer, puis les trois instructions et la suite (0x40032aec,
 * où le moniteur de charge ajoute la sienne).
 * Juste avant : « SMPN » et smp_nrpn (NRPN 1:59..1:62 du greffon, notes/93), puis « SMPT » et smp_tick (smp.c, absent : 0). Le moniteur de charge (cm_led) suit le jmp de 0x40032ae6
 * jusqu'ici et appelle smp_tick, l'horloge de l'interface du chargement des échantillons (notes/74 §7). */
	.weak	smp_tick
	.weak	smp_nrpn
	.long	0x534d504e
	.long	smp_nrpn
	.long	0x534d5054
	.long	smp_tick
st_cfg:
	pea	id_row
	move.l	%a2, -(%sp)
	jsr	st_add_row
	addq.l	#8, %sp
	move.l	%d5, -(%sp)
	jsr	(%a4)
	move.l	%d4, -(%sp)
	jmp	0x40032aec

/* st_add_row(menu, ligne) : cm_add_row du moniteur de charge ; ligne = {libellé, appui, valeur, tour} */
st_add_row:
	link.w	%fp, #-64
	lea	-12(%sp), %sp
	movem.l	%d2/%a3/%a5, (%sp)
	move.l	12(%fp), %a3
	lea	-64(%fp), %a5
	moveq	#0, %d2
1:	moveq	#1, %d0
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
	move.l	8(%fp), (%a0)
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

/* ---- repris de Model-TG ------------------------------------------------------------------------------------------ */
| ======================= Transfer identity: CYC / SMP ======================
| Elektron Transfer decides what a device can do from its identity reply
| (message 0x01): a product number, the list of message types it answers, and
| a name. The two firmwares' dispatch tables (the factory switch at 0x4009247c)
| map every type to the same handler - the sample file-system commands
| 0x10-0x12, 0x20-0x23, 0x30/0x32/0x36 and 0x40-0x42/0x46 included - and differ
| only in what they ADVERTISE. So SMP answers as a Model:Samples does:
|   product 25 (not 27), its 35-entry list (from the Samples image at
|   0x4010da48), and "Model Samples".
| id_mode is set from the Transfer row in the device config menu and starts at
| CYC on every boot. Takes effect the next time Transfer asks - reconnect it.
|
| id_hook replaces 0x40084b8e..0x40084bdc of the reply builder (from
| `pea 0x22` to the list copy): the same instructions with the count and the
| list chosen by id_mode, and the name copied into id_namebuf, which the
| `pea "Model Cycles"` at 0x40084be0 now points at. a4/a5/d6/d7 are loaded by
| this very block, so they are free as scratch until then.
id_hook:
    movea.l %a0,%a5               | 0x400845de, the allocator (lea'd above)
    lea.l   id_n_cyc,%a4
    moveq   #0x22,%d6
    tstl    id_mode
    beqs    ih_n
    lea.l   id_n_smp,%a4
    moveq   #0x23,%d6             | ours: 35, without Query (mono only)
ih_n:
    lea.l   id_namebuf,%a1
ih_c:
    moveb   %a4@+,%d7
    moveb   %d7,%a1@+
    bnes    ih_c
    movel   %d6,%sp@-             | as `pea 0x22`: the list's length
    movel   %a5,%fp@(-96)
    clrl    %fp@(-36)
    clrl    %fp@(-32)
    clrl    %fp@(-28)
    jsr     %a5@
    lea.l   0x400e9c0a,%a4
    movel   %fp,%d6
    addil   #-44,%d6
    movel   %fp,%d7
    addil   #-68,%d7
    lea.l   0x400f980c,%a5
    movel   %d0,%sp@-
    movea.l %d0,%a1
    tstl    id_mode
    bnes    ih_smp
    pea     0x40112d62            | Cycles' own list
    lea.l   %a1@(34),%a1
    pea     0x40112d40
    bras    ih_cp
ih_smp:
    pea     id_smp_list+35
    lea.l   %a1@(35),%a1
    pea     id_smp_list
ih_cp:
    movel   %a1,%fp@(-28)
    movel   %d0,%fp@(-36)
    jsr     %a4@
    jmp     0x40084bde

| replaces `moveq #27,%d1 ; lea %sp@(40),%sp` at 0x40084c14: the product
id_hook2:
    moveq   #27,%d1
    tstl    id_mode
    beqs    ih2
    moveq   #25,%d1
ih2:
    lea.l   %sp@(40),%sp
    jmp     0x40084c1a

| ---- SMP: the sample file-system commands, answered by the raw ones ----
| The Cycles firmware parses every command but only HANDLES the raw file-system
| family (0x14.., 0x24.., 0x33.., 0x43..): nothing in it answers the sample
| family a Model:Samples advertises (0x10.., 0x20.., 0x30.., 0x40..), so
| Transfer waited forever. The two families parse identically (0x10 and 0x14
| build the same object from the same fields - 0x400f1c00 / 0x400f2522), so in
| SMP a sample-family request is relabelled to its raw twin on the way in, and
| the raw reply relabelled back on the way out. Transfer never sends the raw
| family in SMP (it is not advertised), so every raw reply then is one of ours.
|   in:  rpc_type replaces the factory's `jsr 0x400949d8` (the type byte, msg
|        +8) at 0x4009249a and rewrites +8 - the request object copies it
|   out: rpc_ot replaces `mvzb %a2@(8),%d0 ; lea %sp@(32),%sp` at 0x40094c9a,
|        where the reply header's type byte is written
| Every incoming type also goes into rpc_log, shown by pressing the Transfer row.
rpc_type:
    movea.l %sp@(4),%a0
    moveq   #0,%d0
    moveb   %a0@(8),%d0
    lea.l   rpc_logn,%a1          | log it: the last 16 types
    movel   %a1@,%d1
    addql   #1,%a1@
    andil   #15,%d1
    lea.l   rpc_log,%a1
    moveb   %d0,%a1@(0,%d1:l)
    tstl    id_mode
    beqs    rt3_out
    moveq   #9,%d1                | Query: see qry_take
    cmpl    %d1,%d0
    beqw    qry_take
    lea.l   rpc_map,%a1           | pairs: sample type, raw type; 0 ends
rt3_l:
    moveq   #0,%d1
    moveb   %a1@,%d1
    beqs    rt3_out
    cmpl    %d1,%d0
    beqs    rt3_hit
    addql   #2,%a1
    bras    rt3_l
rt3_hit:
    moveb   %a1@(1),%d0
    moveb   %d0,%a0@(8)
rt3_out:
    rts

| ---- SMP: Transfer's stereo question (Query, message 9) -------------------
| Transfer (1.9.5, statically: see findings) asks a device that lists both 9
| and 0x10 for "sample_file.interleaved_stereo_support" - message 9, the key
| and a NUL - and sends stereo files only if the reply, message 0x89, starts
| with 01 01 (kind 1 = bool, true). Any other kind for any other key is taken
| as "no value" (its chunk-size question then falls back to the legacy size).
| The Cycles has no Query class at all, so the request is answered by one it
| does have: it is relabelled SoftwareVersion (2), whose reply the dispatcher
| builds anyway, and rpc_ot sends that reply as 0x89 with our payload instead.
| Transfer waits for each answer before asking anything else, so the next 0x82
| reply is always this one. The message keeps a 5-byte header ahead of its
| payload in the vector at +12/+16 (0x400949e2: payload = end - begin - 5).
qry_take:                         | a0 = message, d0 = 9
    movel   %a2,%sp@-
    movea.l %a0@(12),%a1
    movel   %a0@(16),%d1
    subl    %a1,%d1
    subql   #5,%d1                | payload bytes
    addql   #5,%a1
    lea.l   qry_stereo,%a2
    moveq   #1,%d0                | "no value" unless the key matches
qt_l:
    tstl    %d1
    beqs    qt_end                | payload over: a match only at the NUL
    moveb   %a1@+,%d0
    cmpb    %a2@+,%d0
    bnes    qt_nomatch
    tstb    %d0
    beqs    qt_yes
    subql   #1,%d1
    bras    qt_l
qt_end:
    tstb    %a2@
    bnes    qt_nomatch
qt_yes:
    moveq   #2,%d0                | stereo: 01 01
    bras    qt_set
qt_nomatch:
    moveq   #1,%d0                | anything else: 00
qt_set:
    movel   %d0,qry_pend
    movea.l %sp@+,%a2
    moveq   #2,%d0                | answered as a SoftwareVersion request
    moveb   %d0,%a0@(8)
    rts

rpc_ot:
    moveq   #0,%d0
    moveb   %a2@(8),%d0
    tstl    id_mode
    beqs    ro3_out
    tstl    qry_pend
    beqs    ro3_nq
    cmpil   #0x82,%d0
    bnes    ro3_nq
    | The Query's answer: type 0x89, and the payload - the serializer's fifth
    | argument, sp@(48) once the 32 bytes of its header calls are dropped, d3
    | bytes long - swapped for ours.
    movel   qry_pend,%d1
    clrl    qry_pend
    lea.l   %sp@(32),%sp
    lea.l   qry_yes,%a0
    moveq   #2,%d3
    subql   #2,%d1
    beqs    ro3_qp
    lea.l   qry_none,%a0
    moveq   #1,%d3
ro3_qp:
    movel   %a0,%sp@(48)
    movel   #0x89,%d0
    jmp     0x40094ca2
ro3_nq:
    lea.l   rpc_map,%a1           | a raw reply (request | 0x80) back to the
ro3_l:                            | sample family's
    moveq   #0,%d1
    moveb   %a1@(1),%d1
    beqs    ro3_out
    bset    #7,%d1
    cmpl    %d1,%d0
    beqs    ro3_hit
    addql   #2,%a1
    bras    ro3_l
ro3_hit:
    moveb   %a1@,%d0
    bset    #7,%d0
ro3_out:
    lea.l   %sp@(32),%sp
    jmp     0x40094ca2

| the Transfer row's press: edit as usual, and in SMP show the command log

id_press:
    movel   %sp@(8),%sp@-
    movel   %sp@(8),%sp@-
    jsr     new_slot2_invoker
    addql   #8,%sp
    rts                           | the load is on its own page now (System)

    .align 4
qry_pend:     .long 0          | a Query's answer waits: 2 stereo, 1 none
qry_stereo:   .asciz "sample_file.interleaved_stereo_support"
qry_yes:      .byte 1, 1       | kind 1 (bool), true
qry_none:     .byte 0          | kind 0: no value
    .align 4
rpc_logn:     .long 0
rpc_log:      .space 16
| sample-family type, raw twin (the factory switch at 0x4009247c, both images)
rpc_map:      .byte 0x10,0x14, 0x11,0x15, 0x12,0x16
              .byte 0x20,0x24, 0x21,0x25, 0x22,0x26, 0x23,0x27
              .byte 0x30,0x33, 0x31,0x34, 0x32,0x35, 0x36,0x37
              .byte 0x40,0x43, 0x41,0x44, 0x42,0x45, 0x46,0x47
              .byte 0, 0
    .align 4

id_lab:
    lea.l   id_s_lab,%a1
    braw    gm_lab
id_val:
    lea.l   id_mode,%a0
    lea.l   id_names,%a1
    braw    gm_val
| turn (closure, item, delta): right = SMP, left = CYC, then redraw the menu -
| the list's own handler does not redraw a row being edited, and this menu
| has no observer to do it. The closure's data word holds the menu.
id_rot:
    movel   %sp@(12),%d0
    beqs    ir_out
    moveq   #1,%d1
    tstl    %d0
    bgts    ir_set
    moveq   #0,%d1
ir_set:
    lea.l   id_mode,%a1
    movel   %d1,%a1@
    movea.l %sp@(4),%a0           | the closure -> its data -> the menu
    movea.l %a0@,%a0
    movel   %a0@,%d0
    beqs    ir_out
    addil   #0x38,%d0             | the menu's view
    movel   %d0,%sp@-
    jsr     0x40076082
    addql   #4,%sp
ir_out:
    rts


gm_lab:
    link.w  %a6,#-4
    move.l  %d2,-(%a7)
    pea.l   -1(%a6)
    move.l  %a1,-(%a7)
    move.l  %a0,%d2
    move.l  %a0,-(%a7)
    jsr     FORMAT_STRING
    lea.l   0xc(%a7),%a7
    move.l  %d2,%d0
    move.l  -8(%a6),%d2
    unlk    %a6
    rts

gm_val:                           | a0 = &value, a1 = its names
    link.w  %a6,#-0x30
    movem.l %d2-%d4/%a2-%a5,(%a7)
    move.l  (%a0),%d0
    move.l  0(%a1,%d0.l*4),%d0    | the value's name
    move.l  #0x40fe4278,%d1
    move.l  %d1,-0x10(%a6)
    lea.l   FREE_TINYSTR,%a2
    move.l  %a6,%d2
    subq.l  #8,%d2
    move.l  %a6,%d3
    addi.l  #-0x10,%d3
    move.l  %d0,-(%a7)
    move.l  %d3,-(%a7)
    jsr     TINYSTR_WRAP
    addq.l  #8,%a7
    pea.l   0x40140ab0
    move.l  %d2,-(%a7)
    move.l  -0x10(%a6),%d4
    jsr     DRAW_FMT_A
    move.l  %d4,-(%a7)
    movea.l 0x14(%a6),%a0
    pea.l   4
    move.l  0x18(%a6),-(%a7)
    lea.l   0x18(%a0),%a0
    move.l  %a0,-(%a7)
    move.l  %d2,-(%a7)
    move.l  0x10(%a6),-(%a7)
    jsr     DRAW_TEXT
    lea.l   0x1c(%a7),%a7
    move.l  %d2,(%a7)
    jsr     DRAW_FMT_B
    move.l  %d3,-(%a7)
    jsr     (%a2)
    addq.l  #8,%a7
    movem.l -0x30(%a6),%d2-%d4/%a2-%a5
    unlk    %a6
    rts


new_slot2_invoker:
    move.l  %d2,-(%a7)
    move.l  0xc(%a7),%d2
    move.l  %d2,-(%a7)
    jsr     0x400732f8
    addq.l  #4,%a7
    moveq   #1,%d1
    mvz.b   %d0,%d0
    move.l  %d2,8(%a7)
    eor.l   %d0,%d1
    move.l  %d1,12(%a7)
    move.l  (%a7)+,%d2
    jmp     0x400732ec

	.data
	.align	4
id_mode:      .long 0          | 0 = CYC, 1 = SMP; every boot starts at CYC
id_row:       .long id_lab, id_press, id_val, id_rot   | ordre de st_add_row (Model-TG : lab, val, rot, press)
id_names:     .long id_s_cyc, id_s_smp
id_namebuf:   .space 16        | the name the next identity reply carries
id_smp_list:  .byte 0x01,0x02,0x03,0x05,0x04,0x50,0x52,0x51,0x10,0x13,0x11,0x12
              .byte 0x20,0x21,0x22,0x23,0x30,0x31,0x32,0x36,0x40,0x41,0x42,0x46
              .byte 0x53,0x54,0x55,0x56,0x57,0x58,0x59,0x5a,0x5b,0x5c,0x5d
              .byte 0x09          | Model-TG's Query (stereo): not advertised here (35 types)
id_s_lab:     .asciz "Transfer"
id_s_cyc:     .asciz "CYC"
id_s_smp:     .asciz "SMP"
id_n_cyc:     .asciz "Model Cycles"
id_n_smp:     .asciz "Model Samples"
    .align 4
