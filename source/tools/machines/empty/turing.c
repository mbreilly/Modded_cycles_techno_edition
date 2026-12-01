/*
 * LFO « Turing Machine » (demande de m_reilly du 19/11/2026, notes/119) : huit formes de plus dans WAVE du LFO de chaque
 * piste, T3 T4 T5 T6 T7 T8 T12 T16 (WAVE 7..14), une boucle de hasard qui se répète et mute, pour des mélodies
 * générées à la volée. L'idée est celle du Turing Machine de Music Thing Modular (Tom Whitwell) et de son portage en
 * LFO dans le firmware alternatif de Peaks : un registre à décalage de 16 bits ; à chaque pas, le bit qui sort à la
 * position longueur - 1 revient en tête, inversé avec une probabilité réglable ; la sortie est l'octet bas du registre.
 * Rien n'est repris d'un code existant : écrit ici à partir de cette description.
 *
 * Réglages (ceux du LFO, sauvés avec le son, p-lockables) :
 *  - WAVE T3..T16 : la longueur de la boucle (3 à 16 pas) ;
 *  - SPH (FUNC + LFO, ligne Sph) : la mutation, 0 = boucle figée, 127 = tout au hasard (un bit sur deux inversé) ;
 *    la phase de départ ne compte pas pour ces formes ;
 *  - SPD, MULT : seize pas par cycle du LFO, comme RND tire seize valeurs par cycle (0x40091cb6 : 1/16 de cycle) ;
 *    MODE autre que FREE : un trig fait aussi avancer d'un pas et repart du début du seizième (SPD lent : un pas par
 *    trig) ; HLD, ONE, HLF : comme RND (l'OS tient la valeur) ;
 *  - DEP, DEST : comme les autres formes ; la modulation est arrondie au cran entier du paramètre (tm_quant) : sur
 *    PITCH, des demi-tons ; Pol (UNI) la rend unipolaire comme RND.
 *
 * État : dans le bloc de 32 o du LFO de la piste (0x40fde838 + 32 t), que l'OS ne remet pas à zéro ici : +12
 * (« dernière phase tirée » de RND, inutilisée par ces formes) = drapeaux + le compteur de phase / 2, +30 (u16, jamais
 * touché par l'OS) = le registre. Un LFO 2 qui échange ces blocs (lfo-plus) a donc sa propre boucle.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef int s32;
typedef unsigned int u32;

#define CYCLE    1382400000u                  /* un cycle de phase du LFO (0x40091ba4) */
#define STEP     (CYCLE / 16)                 /* un pas : 1/16 de cycle, le rythme de RND (v1.20 ; avant : un cycle,
                                                 seize fois plus lent que RND, « sans variation » pour un utilisateur) */
#define F_ON     0x80000000u                  /* +12 : registre en service (sinon : nouveau tirage) */
#define F_WRAP   0x40000000u                  /* +12 : le dernier pas vient de la fin d'un seizième de cycle */
#define GUARD    8                            /* blocs : un trig si peu après la fin d'un cycle = le même pas */

static const u8 LEN[8] = { 3, 4, 5, 6, 7, 8, 12, 16 };

u32 tm_seed = 0x6d2b79f5;                     /* xorshift32, à part du générateur de l'OS (RND) */

__attribute__((noinline)) static u32 tm_rand(void)
{
	u32 x = tm_seed;

	x ^= x << 13;
	x ^= x >> 17;
	x ^= x << 5;
	tm_seed = x;
	return x;
}

/* Appelée par tm_rnd (tm_hooks.S) à la place du chemin de RND, pour une piste dont WAVE vaut 7..14, à chaque bloc où
 * l'OS calcule le LFO : st = le bloc d'état de la piste, k = WAVE - 7, mode = MODE (0 FREE), trig = le trig de la
 * piste dans ce bloc, inc = le pas de phase du bloc (signé), sph = le mot SPH (0..0x7f00), held = la sortie tenue
 * (4(a2)). Rend la sortie, avant le fondu : l'octet bas du registre, -0x7f800000..0x7f800000. */
s32 tm_step(u8 *st, u32 k, s32 mode, s32 trig, s32 inc, s32 sph, s32 held)
{
	u32 a = *(volatile u32 *)(st + 12), acc, ai = inc < 0 ? -(u32)inc : (u32)inc, step = 0;
	volatile u16 *reg = (volatile u16 *)(st + 30);

	if (!(a & F_ON)) {                        /* première fois (ou retour depuis une autre forme) : un registre neuf */
		*reg = tm_rand();
		a = F_ON;
		step = 1;
	}
	acc = (a & 0x3fffffff) << 1;
	if (mode && trig) {                       /* retrig : repart du début du cycle, un pas */
		if (!(a & F_WRAP) || acc >= GUARD * ai)
			step = 1;
		a &= ~F_WRAP;
		acc = 0;
	} else {
		acc += ai;
		if (acc >= STEP) {
			acc %= STEP;
			a |= F_WRAP;
			step = 1;
		}
	}
	if (step) {
		u32 r = *reg, n = LEN[k & 7], bit = r >> (n - 1) & 1;

		if (sph > 0 && (tm_rand() & 0xffff) * 0x7f00u < (u32)sph << 15)
			bit ^= 1;
		r = (r << 1 | bit) & 0xffff;
		*reg = r;
		held = (s32)(((r & 0xff) << 24) + 0x80800000u);
	}
	*(volatile u32 *)(st + 12) = (a & (F_ON | F_WRAP)) | acc >> 1;
	return held;
}
