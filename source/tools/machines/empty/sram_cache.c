/*
 * Cache de code en SRAM interne (demande de m_reilly du 31/10/2026, notes/107), dans la charge utile du firmware sans le
 * Syntakt (avec EMPTY) : le code chaud des machines ajoutées qui jouent est recopié dans la SRAM interne du
 * MCF54415 (un cycle par accès, hors du cache d'instructions de 8 Ko), à la place des tables d'ondes de CHORD, que le
 * crochet de démarrage a recopiées en SDRAM (stub.S, CHORD_KEEP_AT).
 *
 * La table (SC_TAB, rangée par tools/sram_cache.py) décrit, pour chaque machine ajoutée, son image : des morceaux de
 * son code en SDRAM (fonctions entières) et les mots à réécrire (appels d'une fonction recopiée vers une autre, qui
 * visent alors la copie). Tout le reste (tables, variables, fonctions non recopiées) garde son adresse en SDRAM :
 * copie ou pas, la machine fait exactement la même chose.
 *
 * L'OS appelle les machines ajoutées par leur relais (SC_TAB, un par machine et par fonction) : il note l'horloge des
 * blocs (render seulement), puis saute à la copie en SRAM si elle est prête (pointeur non nul), sinon au code en SDRAM.
 * sc_tick, à IPL 0 depuis la tâche de l'interface (smp_tick), charge les machines qui jouent, à la première place libre
 * des deux zones, la plus petite d'abord (pour en charger le plus possible) ; s'il n'y a pas de place, il chasse la
 * machine la moins récemment jouée parmi celles qui ne jouent plus depuis SC_IDLE blocs. Pendant une copie, les pointeurs de la machine sont à zéro : si le bloc audio arrive au
 * milieu, il joue la machine depuis la SDRAM. Le bloc audio n'est jamais interrompu par sc_tick (IPL 0), donc aucune
 * voix n'exécute une copie qu'on réécrit.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef int s32;
typedef unsigned int u32;

#define CLOCK       (*(volatile u32 *)0x8000184c)                    /* blocs audio */
#define SC_MAGIC    0x53434331                                       /* « SCC1 » */
#ifndef SC_TAB
#define SC_TAB      0x430f8000
#endif
enum { SC_PLAY = 256, SC_IDLE = 1500 };                              /* en blocs : 0,17 s ; 1 s */

struct sc_mach {                /* une machine ajoutée (tools/sram_cache.py) */
	u32 size;               /* octets de l'image, multiple de 4 ; 0 : pas de copie */
	u32 nchunk;
	const u32 *chunk;       /* (source en SDRAM, décalage dans l'image, longueur en octets : paire) x nchunk */
	u32 nrel;
	const u32 *rel;         /* (décalage du mot dans l'image, décalage de la cible dans l'image) x nrel */
	u32 upd_off, rnd_off;   /* points d'entrée dans l'image ; ~0 : celui-là reste en SDRAM */
};

struct sc_hdr {
	u32 magic, n;
	const struct sc_mach *m;
	volatile u32 *upd, *rnd;        /* pointeurs lus par les relais : la copie, ou 0 */
	volatile u32 *last;             /* horloge du dernier render, notée par le relais */
	u32 *at;                        /* place de la machine en SRAM, ou 0 */
	u32 zone[2][2];                 /* les deux zones libérées par CHORD : [début, fin) */
	u32 cacr;                       /* CACR de l'OS, sans invalidation des caches, avec celle du cache de branchements */
};

#define H ((const struct sc_hdr *)SC_TAB)

static void sc_drop(u32 i)
{
	H->rnd[i] = 0;
	H->upd[i] = 0;
	H->at[i] = 0;
}

/* première place libre de taille sz dans les deux zones, compte tenu des machines chargées ; 0 sinon */
static u32 sc_place(u32 sz)
{
	u32 z, i;

	for (z = 0; z < 2; z++) {
		u32 a = H->zone[z][0];
		for (;;) {
			u32 moved = 0;
			if (a + sz > H->zone[z][1])
				break;
			for (i = 0; i < H->n; i++) {
				u32 b = H->at[i];
				if (b && b < a + sz && a < b + H->m[i].size) {
					a = b + H->m[i].size;
					moved = 1;
				}
			}
			if (!moved)
				return a;
		}
	}
	return 0;
}

static void sc_load(u32 i, u32 a)
{
	const struct sc_mach *m = &H->m[i];
	const u32 *c = m->chunk;
	u32 k;

	for (k = 0; k < m->nchunk; k++, c += 3) {
		const u16 *s = (const u16 *)c[0];
		u16 *d = (u16 *)(a + c[1]);
		u32 n = c[2] >> 1;
		while (n--)
			*d++ = *s++;
	}
	for (k = 0; k < m->nrel; k++) {
		u16 *w = (u16 *)(a + m->rel[2 * k]);   /* opérande d'instruction : aligné sur 2 seulement */
		u32 v = a + m->rel[2 * k + 1];
		w[0] = v >> 16;
		w[1] = v;
	}
	/* le cache de branchements peut encore prédire le code qui était à ces adresses : invalidé (BCINVA) ; le cache
	 * d'instructions aussi (ICINVA, notes/107 §9) : rien dans le CACR ni les ACR de l'OS n'exclut la SRAM des lectures
	 * d'instructions, et une ligne de l'image chassée ferait tourner l'ancien code dans la nouvelle. Le reste du CACR
	 * comme l'OS l'a mis (0x40000548), sans DCINVA. */
	__asm__ volatile("nop\n\tmovec %0,%%cacr\n\tnop" : : "d"(H->cacr) : "memory");
	H->at[i] = a;
	if (m->upd_off != ~0u)
		H->upd[i] = a + m->upd_off;
	if (m->rnd_off != ~0u)
		H->rnd[i] = a + m->rnd_off;
}

/* une machine qui joue (render appelé depuis SC_PLAY blocs), pas encore en SRAM, qui a une image et n'a pas déjà été
 * essayée à ce tour (tried) : la plus petite, pour en charger le plus possible ; ~0 s'il n'y en a pas */
static u32 sc_next(u32 now, const u32 *tried)
{
	u32 i, best = ~0u, sz = ~0u;

	for (i = 0; i < H->n; i++) {
		u32 s = H->m[i].size;
		if (H->at[i] || !s || !H->last[i] || (s32)(now - H->last[i]) > SC_PLAY || (tried[i >> 5] >> (i & 31) & 1))
			continue;
		if (s < sz) {
			sz = s;
			best = i;
		}
	}
	return best;
}

/* Une seule copie de sc_tick à la fois (notes/107 §8) : cm_led, qui appelle smp_tick, est aussi appelé ailleurs que
 * dans la tâche de l'interface (plusieurs emplacements de LedHandler) ; deux sc_tick qui se coupent chargeraient deux
 * machines au même endroit (at[] n'est noté qu'après la copie). Pris et testé à IPL 7, le temps de deux instructions. */
static volatile u8 sc_busy;

static u32 sc_enter(void)
{
	u32 sr, got;

	__asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");
	got = !sc_busy;
	if (got)
		sc_busy = 1;
	__asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
	return got;
}

static void sc_run(void);

void sc_tick(void)
{
	if (H->magic != SC_MAGIC || H->n > 64 || !sc_enter())
		return;
	sc_run();
	sc_busy = 0;
}

static void sc_run(void)
{
	u32 i, now = CLOCK, tried[2] = { 0, 0 };

	while ((i = sc_next(now, tried)) != ~0u) {
		u32 a, sz = H->m[i].size;
		tried[i >> 5] |= 1u << (i & 31);
		while (!(a = sc_place(sz))) {
			u32 j, jo = ~0u, t = CLOCK;
			s32 old = 0;
			for (j = 0; j < H->n; j++) {
				s32 d = (s32)(t - H->last[j]);   /* signé : un render noté après la lecture de t compte comme joué */
				if (H->at[j] && d > SC_IDLE && d >= old) {
					old = d;
					jo = j;
				}
			}
			if (jo == ~0u)
				break;
			sc_drop(jo);
		}
		if (a)
			sc_load(i, a);
	}
}
