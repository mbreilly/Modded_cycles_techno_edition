/*
 * Delay et reverb arrêtés tant qu'aucune piste ne leur envoie rien (demande de m_reilly du 02/11/2026, notes/110), dans la
 * charge utile du firmware sans le Syntakt (avec EMPTY, la lecture du delay avancée et l'EQ master).
 *
 * L'OS calcule le delay (0x40057488, ~2,5 % d'un bloc) et la reverb (0x400579c4, ~7,6 %) à chaque bloc, qu'on leur
 * envoie quelque chose ou non. Comme dans Model-TG (fx_off de src/model_tg.s, MIT License, Copyright (c) 2026
 * TinyGregAudio), tout ce qui est à eux est sauté une fois qu'ils n'ont plus rien à faire depuis FX_HOLD blocs : le
 * réglage 0x4005802e (en tête du bloc, fx_early.S), le delay, la reverb, le pas des anneaux de la reverb 0x40057942
 * et la réécriture par DMA 0x400573fa. Rien des leurs ne bouge (anneaux, positions, lissages, modulation) ; leurs
 * sorties (0x8000ba90, 0x8000bb90) sont du silence. Le premier bloc où quelque chose leur arrive les relance tous de
 * là, comme après une pause (le réglage en retard, avec l'attente d'origine du DMA, s'il a été sauté en tête).
 *
 * Différence avec Model-TG : il attend que les six pistes soient muettes (donc presque seulement à l'arrêt) ; ici,
 * ce qui compte est ce qui entre dans les effets. Delay : le bus d'envoi lui-même (0x8000b990, déjà mixé quand le
 * delay est appelé). Reverb : son bus n'est mixé qu'après le delay ; une piste ne lui envoie rien quand son REVERB SEND
 * est à 0 (mot k 21 du réglage du bloc, +56 + 66 t) et que son gain d'envoi glissant (0x40a78b9c, 0x40a78b80) est déjà
 * retombé à ~0, ou quand la piste est muette. Les pistes jouent donc sans eux tant que leurs envois sont à 0.
 *
 * Arrêt : FX_HOLD = 16 384 blocs de suite (10,9 s, un tour de l'anneau du delay, comme Model-TG) sans rien qui entre
 * et avec les deux sorties sous SIL (2 LSB en 16 bits). Relance : dès le premier bloc qui leur envoie un son.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef int s32;
typedef unsigned int u32;
typedef short s16;
typedef unsigned char u8;

#define VOICES   ((const s32 *)0x80001858)     /* les 6 pistes après Volume + Dist, filtre et effets : 32 Q31 chacune */
#define BUS      ((const s32 *)0x8000b990)     /* bus d'envoi, L et R entrelacés, 32 trames */
#define DLY_OUT  ((const s32 *)0x8000ba90)     /* sortie du delay (avant son volume), 32 trames stéréo */
#define REV_OUT  ((const s32 *)0x8000bb90)     /* sortie de la reverb, 32 trames stéréo */
#define REV_GL   ((const s32 *)0x40a78b9c)     /* gains d'envoi vers la reverb (début du bloc), piste 0..5, L */
#define REV_GR   ((const s32 *)0x40a78b80)     /* ... R */

#define FX_HOLD  16384
#define SIL      0x10000                       /* |x| < SIL : silence (Model-TG, SIL_LVL) */
#define FX_SAVE  80                            /* rendu au budget de CPU Lim tant qu'ils sont arrêtés (dixièmes de %) */
#define GAIN_SIL 0x100                         /* gain d'envoi retombé à ~0 (le glissement laisse |g| < 32) */

/* lus et écrits aussi par fx_hooks.S et fx_early.S */
s32 fx_off;      /* les effets sont arrêtés */
s32 fx_skip;     /* ... et sautés à ce bloc */
s32 fx_setup;    /* 0x4005802e a tourné en tête de ce bloc */
static s32 fx_in_quiet;   /* rien n'entre dans les effets à ce bloc */
s32 fx_cnt;               /* blocs de suite sans rien en entrée ni en sortie */

static int quiet(const s32 *p, int n)
{
    while (n--) {
        if ((u32)(*p++ + (SIL - 1)) > (u32)(2 * SIL - 2))
            return 0;
    }
    return 1;
}

/* rien n'entre dans la reverb depuis les pistes à ce bloc (st : le réglage du bloc, a3 de l'étage de sortie) */
static int rev_quiet(const u8 *st)
{
    for (int t = 0; t < 6; t++) {
        s16 w = *(const s16 *)(st + 56 + 66 * t);
        s32 l = REV_GL[t], r = REV_GR[t];
        if (w == 0 && (u32)(l + GAIN_SIL - 1) <= 2 * GAIN_SIL - 2 && (u32)(r + GAIN_SIL - 1) <= 2 * GAIN_SIL - 2)
            continue;
        if (!quiet(VOICES + 32 * t, 32))
            return 0;
    }
    return 1;
}

/* À la place de jsr 0x40057488 (fx_dly) : st428 = son 3e argument (réglage du bloc + 428). Rend 0 : sauter les deux
 * effets à ce bloc ; 1 : lancer le delay ; 2 : le réglage d'abord (sauté en tête), puis le delay. */
s32 fxi_dly(const u8 *st428)
{
    fx_in_quiet = quiet(BUS, 64) && rev_quiet(st428 - 428);
    if (fx_off) {
        if (fx_in_quiet) {
            fx_skip = 1;
            return 0;
        }
        fx_off = 0;
        fx_cnt = 0;
    }
    fx_skip = 0;
    return fx_setup ? 1 : 2;
}

/* Après la reverb (qui a tourné) : compte les blocs sans rien, arrête les effets au bout de FX_HOLD. */
void fxi_count(void)
{
    if (fx_in_quiet && quiet(DLY_OUT, 64) && quiet(REV_OUT, 64)) {
        if (++fx_cnt >= FX_HOLD)
            fx_off = 1;
    } else {
        fx_cnt = 0;
    }
}

/* Pour le budget de l'écran MACHINES (cpu_grey.c) : ce que l'arrêt rend, en dixièmes de % (notes/110 §3). */
s32 fx_load(void)
{
    return fx_off ? -FX_SAVE : 0;
}
