/* Accroches de l'arpégiateur étendu (notes/125, arpx.c), écrites par le firmware sans le Syntakt
 * (tools/gen_machines.py, ARP_HOOKS) : celles du tweak « arp » (notes/32, arp_hooks.S), plus le chargement de
 * l'en-tête du pattern. MIT License, Copyright (c) 2026 Modded Cycles contributors ; d'après arp_hooks.S
 * (Copyright (c) 2026 18nelli18, MIT). */
	.globl	arpx_filter_hook, arpx_rate_d3, arpx_rate_d2, arpx_menu_tail, arpx_item_label, arpx_post_on, arpx_hdr_hook

	.section .text.arpx_hooks, "ax"

/* 0x40058e28 (10 o) : jsr arpx_filter_hook ; nop ; nop. a2 = l'événement de note. arp_filter (C) garde d2-d7/a2-a6 ;
 * puis on refait les trois instructions remplacées, et le traitement reprend en 0x40058e32 (cmp.l d0,d1). */
arpx_filter_hook:
	move.l	%a2, -(%sp)
	jsr	arp_filter
	addq.l	#4, %sp
	moveq	#-1, %d1
	move.l	8(%a2), %d2
	move.l	12(%a2), %d0
	rts

/* 0x4001a1c4 et 0x4001d25e (6 o chacun) : à la place de jsr 0x40016086 (Rte de la piste) quand une note est jouée.
 * L'objet de la piste est en 4(sp) ; son numéro dans d3 (0x4001a0xx) ou d2 (0x4001d1xx). */
arpx_rate_d3:
	move.l	%d3, -(%sp)
	bra.s	1f
arpx_rate_d2:
	move.l	%d2, -(%sp)
1:	move.l	8(%sp), -(%sp)
	jsr	arp_rate
	addq.l	#8, %sp
	rts

/* 0x400587f6 (6 o) : jsr arp_copy à la place de jsr 0x40091f20 (copie de l'événement gardé, à chaque répétition) :
 * arp_copy est appelée directement (mêmes arguments sur la pile). */

/* 0x40081908 (6 o), dans 0x4008171e : jsr arpx_post_on à la place de jsr 0x40080bf6 ; addq.l #4,sp. 24(fp) : 5e
 * argument de 0x4008171e (pas tenus). d0-d1/a0-a1 sont libres ensuite. */
arpx_post_on:
	move.l	24(%fp), -(%sp)
	move.l	8(%sp), -(%sp)
	jsr	arp_ui_post
	addq.l	#8, %sp
	movea.l	(%sp)+, %a0
	addq.l	#4, %sp
	jmp	(%a0)

/* 0x4002d480 (6 o) : jmp arpx_menu_tail, à la place de movem.l 24(sp),d2-d6/a2-a6, en fin du constructeur de
 * RetrigPadsMenuView ; a2 = le menu. Nos lignes, puis l'épilogue d'origine. */
arpx_menu_tail:
	move.l	%a2, -(%sp)
	jsr	arp_menu_add
	addq.l	#4, %sp
	movem.l	24(%sp), %d2-%d6/%a2-%a6
	lea	128(%sp), %sp
	rts

/* 0x4005b4b0 (6 o), dans le chargement de l'en-tête du pattern 0x4005b3b4 : jsr arpx_hdr_hook à la place de
 * move.b 38(a3),38(a2) (a2 : en-tête B, a3 : en-tête A). On la refait, puis nos six octets ; d0 (= 1, le résultat)
 * est gardé. */
arpx_hdr_hook:
	move.b	38(%a3), 38(%a2)
	move.l	%d0, -(%sp)
	move.l	%a3, -(%sp)
	move.l	%a2, -(%sp)
	jsr	arp_hdr_load
	addq.l	#8, %sp
	move.l	(%sp)+, %d0
	rts

/* Libellé d'une ligne, comme 0x4002cc44 : la chaîne rendue (std::string) est construite à l'adresse de a0, depuis le
 * texte gardé dans la fermeture de la std::function (4(sp) : son stockage ; arpx.c, arp_menu_add). */
arpx_item_label:
	movea.l	4(%sp), %a1
	movea.l	(%a1), %a1
	link.w	%fp, #-4
	move.l	%d2, -(%sp)
	pea	-1(%fp)
	move.l	(%a1), -(%sp)
	move.l	%a0, %d2
	move.l	%a0, -(%sp)
	jsr	0x400f980c
	lea	12(%sp), %sp
	move.l	%d2, %d0
	move.l	-8(%fp), %d2
	unlk	%fp
	rts
