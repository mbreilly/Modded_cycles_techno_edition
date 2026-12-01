/*
 * EQ master « DJ » à trois bandes (demande de m_reilly du 30/10/2026, notes/101), dans la charge utile du firmware sans le
 * Syntakt (avec EMPTY et le budget de CPU) : LOW, MID et HIGH sur le mix stéréo complet (les six pistes, le delay et
 * la reverb), juste avant le volume master, la sortie et l'USB.
 *
 * Bandes : deux séparations Linkwitz-Riley de 2e ordre (12 dB/oct) à 250 Hz et 2,5 kHz, faites de passe-bas du 1er
 * ordre trapézoïdaux (transformée bilinéaire) : les trois bandes au même gain rendent le signal à 0,13 dB près
 * (passe-tout de la 1re séparation, la 2e sans compensation sur la bande basse). Gains par
 * bande : valeur 0..127, 64 = 0 dB, 127 = +6 dB, au-dessous (v / 64)^2 (-12 dB à 32, -24 dB à 16), 0 = coupée (kill).
 * Les gains glissent sur chaque bloc (pas de zip). Tant que les trois valeurs sont à 64, rien n'est calculé : le mix
 * sort tel quel, au bit près ; à la première valeur qui bouge, les filtres repartent de zéro et le son passe du sec à
 * l'EQ en EQ_NF blocs ; revenu à plat, l'EQ repasse au sec EQ_HOLD blocs plus tard.
 *
 * Réglage : la couche de GATE (deux appuis courts, machine-click, gk_layer lu par « EQL1 » juste avant gk_hook) ; sur
 * la page des paramètres, PITCH / DECAY / COLOR = LOW / MID / HIGH (un cran d'arrêt à 64), l'écran montre l'EQ. Les
 * autres potards restent ceux de la piste. NRPN 1:63 / 1:64 / 1:65 sur le canal FX (valeur 14 bits, MSB = 0..127), et
 * la machine les renvoie quand un potard les change ou que le greffon demande les samples (1:62). Gardé avec le
 * projet : octets +50..+56 du bloc de réglages du fichier (après ceux du sidechain, notes/86).
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef unsigned char u8;
typedef int s32;
typedef unsigned int u32;

#define MIX           ((volatile s32 *)0x8000b990)                   /* mix stéréo : L, R entrelacés, 32 trames, Q31 */
#define VIEW_REDRAW   ((void (*)(void *))0x40076082)
#define PP_ENC        ((u32 (*)(void *, void *))0x4001f4f0)          /* potards de la page des paramètres (vt +0x44) */
#define PP_DRAW       ((u32 (*)(void *, void *))0x4001e40a)          /* son dessin (vt +0x10, l'écran entier) */
#define ENC_DELTA     ((s32 (*)(void *, s32, s32))0x4006f73a)        /* (événement, pas lent, pas rapide) */
#define EV_ENC(ev)    (*(volatile s32 *)((u8 *)(ev) + 12))          /* 1 LEVEL/DATA, 2 + n : potard n (PITCH = 2) */
#define ROUND         ((void (*)(void *, s32, s32, s32, s32, s32))0x40070efc)
#define FILL          ((void (*)(void *, s32, s32, s32, s32, s32))0x40070dea)
#define TEXT          ((void (*)(void *, u32, s32, s32, u32, const char *, ...))0x40071a04)
#define FONT          0x40ea14cc
#define OS_APP        ((u32 (*)(void))0x400cf866)
#define OS_MIDI       ((u32 (*)(u32))0x4000eb90)
#define OS_CC         ((u32 (*)(u32, u32, u32))0x40082800)
#define GK_HOOK       0x4001c326                                     /* jmp gk_hook (machine-click) */
#define EQ_MAGIC      0x45514c31                                     /* « EQL1 » */

enum { N = 32, EQ_NF = 8, EQ_HOLD = 750, K_LOW = 2, K_LAST = 7, NRPN0 = 191, P_AT = 50, P_N = 7 };

/* passe-bas du 1er ordre trapézoïdal : G = g / (1 + g), g = tan(pi fc / 48000), Q31 */
#define G_A 34575465      /* 250 Hz */
#define G_B 304309314     /* 2,5 kHz */

/* a x b (+ c x d + e x f), Q31, dans ACC0 (MACSR 0xa0 de l'étage de sortie : signé, fractionnaire), laissé vide */
#ifdef __mcoldfire__
static inline s32 qm3(s32 a, s32 b, s32 c, s32 d, s32 e, s32 f)
{
	s32 r;
	__asm__("mac.l %1,%2,%%acc0\n\tmac.l %3,%4,%%acc0\n\tmac.l %5,%6,%%acc0\n\tmovclr.l %%acc0,%0"
		: "=r"(r) : "r"(a), "r"(b), "r"(c), "r"(d), "r"(e), "r"(f));
	return r;
}

static inline s32 qm(s32 a, s32 b)
{
	s32 r;
	__asm__("mac.l %1,%2,%%acc0\n\tmovclr.l %%acc0,%0" : "=r"(r) : "r"(a), "r"(b));
	return r;
}
#endif

/* Les valeurs (64 = 0 dB), les gains Q30 qu'elles visent et ceux du bloc, l'état des filtres (L puis R : les deux
 * passe-bas de A, les deux de B), le fondu sec -> EQ (0..EQ_NF), les blocs à plat. */
volatile u8 eq_v[3] = { 64, 64, 64 };
static s32 eq_g[3] = { 1 << 30, 1 << 30, 1 << 30 };
static s32 eq_st[2][4];
static s32 eq_w, eq_flat;
static volatile u8 eq_send, eq_redraw;
static void *eq_view;
static s32 eq_layer_was;

/* v 0..127 -> gain Q30 : (v / 64)^2 jusqu'à 64, puis droit jusqu'à +6 dB (1,995) à 127 */
static s32 eq_gain(u32 v)
{
	if (v > 127)
		v = 127;
	if (v <= 64)
		return (s32)(v * v << 18);
	return (1 << 30) + (s32)(v - 64) * 16958467;
}

/* Un canal (pas de 2 dans MIX) : g0 gains au début du bloc, dg leur pas par trame, w0 / dw le fondu Q31 (w0 < 0 : pas
 * de fondu, l'EQ seul). Séparation LR2 = deux passe-bas du 1er ordre en série (l1, puis lo) ; passe-haut du 2e ordre
 * = x - 2 l1 + lo (HP1(LP1(x)) = l1 - lo), pris avec le signe opposé pour que la somme soit un passe-tout. A sur le
 * mix (LOW, et le reste), B sur le reste (MID, HIGH). Calcul à x / 8 (la place pour les sommes), gains Q30 : la somme
 * sort à x / 16. */
__attribute__((noinline)) static void eq_chan(volatile s32 *x, s32 *s, const s32 *g0, const s32 *dg, s32 w0, s32 dw)
{
	s32 s0 = s[0], s1 = s[1], s2 = s[2], s3 = s[3];
	s32 gl = g0[0], gm = g0[1], gh = g0[2], w = w0;
	s32 i;

	for (i = 0; i < N; i++, x += 2) {
		s32 xs = *x >> 3, t, l1, low, rest, mid, high, y;

		t = qm(G_A, xs - s0);                   /* A : 250 Hz */
		l1 = t + s0;
		s0 = l1 + t;
		t = qm(G_A, l1 - s1);
		low = t + s1;
		s1 = low + t;
		rest = 2 * l1 - low - xs;               /* - passe-haut */
		t = qm(G_B, rest - s2);                 /* B : 2,5 kHz */
		l1 = t + s2;
		s2 = l1 + t;
		t = qm(G_B, l1 - s3);
		mid = t + s3;
		s3 = mid + t;
		high = 2 * l1 - mid - rest;             /* - passe-haut */
		y = qm3(gl, low, gm, mid, gh, high);    /* x / 16 */
		gl += dg[0];
		gm += dg[1];
		gh += dg[2];
		if (w >= 0) {
			s32 d = *x >> 4;

			y = d + qm(y - d, w);
			w += dw;
		}
		if (y > 0x07ffffff)
			y = 0x07ffffff;
		else if (y < -0x08000000)
			y = -0x08000000;
		*x = y << 4;
	}
	s[0] = s0;
	s[1] = s1;
	s[2] = s2;
	s[3] = s3;
}

/* Appelée par eq_out (eq_hooks.S) une fois par bloc, dans l'étage de sortie, après la mise à l'échelle du mix. */
void eq_process(void)
{
	s32 t[3], dg[3], g0[3], i, flat = 1, w0, dw;

	for (i = 0; i < 3; i++) {
		u32 v = eq_v[i];

		t[i] = eq_gain(v);
		if (v != 64)
			flat = 0;
	}
	if (flat && !eq_w)
		return;                                  /* le mix tel quel */
	if (!eq_w) {                                     /* départ : filtres à zéro, gains à plat */
		for (i = 0; i < 4; i++)
			eq_st[0][i] = eq_st[1][i] = 0;
		for (i = 0; i < 3; i++)
			eq_g[i] = 1 << 30;
		eq_flat = 0;
	}
	for (i = 0; i < 3; i++) {                        /* un quart du chemin par bloc (~3 ms), droit dans le bloc */
		g0[i] = eq_g[i];
		dg[i] = (t[i] - g0[i]) >> 7;
		eq_g[i] = g0[i] + dg[i] * N;
	}
	eq_flat = flat ? eq_flat + 1 : 0;
	w0 = eq_w;
	if (flat && eq_flat > EQ_HOLD)
		eq_w--;                                  /* à plat depuis un moment : retour au sec */
	else if (!flat && eq_w < EQ_NF)
		eq_w++;
	else if (!flat || eq_w == EQ_NF)
		w0 = -1;
	if (w0 >= 0) {
		w0 = (s32)((u32)w0 * (0x7fffffffu / EQ_NF));
		dw = ((s32)((u32)eq_w * (0x7fffffffu / EQ_NF)) - w0) >> 5;
	} else
		dw = 0;
	eq_chan(MIX, eq_st[0], g0, dg, w0, dw);
	eq_chan(MIX + 1, eq_st[1], g0, dg, w0, dw);
}

/* Charge de l'EQ pour le budget de cpu-grey (dixièmes de %) : en marche, 3,9 % d'un bloc au plus
 * (tools/emu/test_master_eq.py) ; contourné : rien. */
s32 eq_load(void)
{
	return eq_w || eq_v[0] != 64 || eq_v[1] != 64 || eq_v[2] != 64 ? 39 : 0;
}

/* La couche de GATE (machine-click) : 1 si allumée. Sans machine-click (ou une autre version) : jamais. */
static s32 eq_layer(void)
{
	const u32 *t;

	if (*(volatile unsigned short *)GK_HOOK != 0x4ef9)
		return 0;
	t = *(const u32 *volatile *)(GK_HOOK + 2);
	return t[-2] == EQ_MAGIC && *(volatile s32 *)t[-1];
}

/* Potards de la page des paramètres (vt +0x44). Couche de GATE : PITCH, DECAY, COLOR = LOW, MID, HIGH, un cran à 64 ;
 * SHAPE, SWEEP, CONTOUR ne font rien (seuls les potards de l'EQ jouent sur la couche, m_reilly 31/10/2026) ; LEVEL/DATA et
 * couche éteinte : l'OS. */
u32 eq_enc(void *view, void *ev)
{
	s32 k = EV_ENC(ev) - K_LOW, v, d;

	eq_view = view;
	if (k < 0 || k > K_LAST - K_LOW || !eq_layer())
		return PP_ENC(view, ev);
	if (k > 2)
		return 1;
	d = ENC_DELTA(ev, 1, 4);
	v = eq_v[k] + d;
	if ((eq_v[k] < 64 && v > 64) || (eq_v[k] > 64 && v < 64))
		v = 64;
	if (v < 0)
		v = 0;
	if (v > 127)
		v = 127;
	if (v != eq_v[k]) {
		eq_v[k] = (u8)v;
		eq_send |= (u8)(1 << k);
	}
	VIEW_REDRAW(view);
	return 1;
}

/* « -12dB », « KILL », « +3dB » : 20 log10 du gain, arrondi */
static const signed char eq_db[128] = {
	-99, -72, -60, -53, -48, -44, -41, -38, -36, -34, -32, -31, -29, -28, -26, -25,
	-24, -23, -22, -21, -20, -19, -19, -18, -17, -16, -16, -15, -14, -14, -13, -13,
	-12, -12, -11, -10, -10, -10, -9, -9, -8, -8, -7, -7, -7, -6, -6, -5,
	-5, -5, -4, -4, -4, -3, -3, -3, -2, -2, -2, -1, -1, -1, -1, 0,
	0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2,
	2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3,
	4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 5, 5, 5, 5, 5,
	5, 5, 5, 5, 5, 5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 6,
};

static void eq_column(void *scr, s32 x, const char *name, u32 v)
{
	s32 len = (s32)(v * 36 / 127);

	TEXT(scr, FONT, x, 40, 2, "%s", name);
	if (!v)
		TEXT(scr, FONT, x, 26, 2, "KILL");
	else
		TEXT(scr, FONT, x, 26, 2, eq_db[v] > 0 ? "+%ddB" : "%ddB", eq_db[v]);
	FILL(scr, x - 19, 6, x + 19, 12, 1);         /* la barre : contour, intérieur effacé, rempli jusqu'à v */
	FILL(scr, x - 18, 7, x + 18, 11, 0);
	if (len)
		FILL(scr, x - 18, 7, x - 18 + len, 11, 1);
	FILL(scr, x, 4, x, 14, 1);                   /* le repère de 0 dB */
}

/* Dessin de la page des paramètres (vt +0x14) : celui de l'OS ; couche de GATE : l'EQ par-dessus tout l'écran. */
u32 eq_draw(void *view, void *scr)
{
	u32 r = PP_DRAW(view, scr);

	eq_view = view;
	if (!eq_layer())
		return r;
	FILL(scr, 0, 0, 127, 63, 0);
	TEXT(scr, FONT, 2, 0x35, 0, "MASTER EQ");
	ROUND(scr, 0, 0x3f, 0x7f, 0x33, -1);        /* le titre inversé, comme celui de l'écran MACHINES */
	eq_column(scr, 21, "LOW", eq_v[0]);
	eq_column(scr, 64, "MID", eq_v[1]);
	eq_column(scr, 107, "HIGH", eq_v[2]);
	return r;
}

/* NRPN du canal FX (pol_nrpn -> smp_nrpn, dans la réception MIDI) : 1:63..1:65 les valeurs ; 1:62 : les renvoyer. */
s32 eq_nrpn(u32 n, u32 v)
{
	if (n == NRPN0 - 1)
		eq_send = 7;
	else if (n >= NRPN0 && n < NRPN0 + 3) {
		eq_v[n - NRPN0] = (u8)(v >> 7 & 0x7f);
		eq_redraw = 1;
	}
	return 0;
}

/* Le canal FX comme nr_report (smp.c) : d = vt[10](m), d[30] = canal de la piste 6 */
static void eq_report(void)
{
	u32 m = OS_MIDI(OS_APP()), ch, k;
	volatile u32 *d = (volatile u32 *)((u32 (**)(u32))*(volatile u32 *)m)[10](m);

	if (!d || (ch = d[30]) > 15)
		return;
	for (k = 0; k < 3; k++)
		if (eq_send >> k & 1 && (u8)OS_CC(ch, 99, 1) && (u8)OS_CC(ch, 98, (NRPN0 + k) & 0x7f)
		    && (u8)OS_CC(ch, 6, eq_v[k]))
			eq_send &= (u8)~(1 << k);
}

/* Tâche de l'interface (smp_tick) : la page redessinée quand la couche change ou qu'un NRPN a changé l'EQ ; les
 * valeurs à renvoyer. */
void eq_tick(void)
{
	s32 l = eq_layer();

	if ((l != eq_layer_was || (eq_redraw && l)) && eq_view)
		VIEW_REDRAW(eq_view);
	eq_layer_was = l;
	eq_redraw = 0;
	if (eq_send)
		eq_report();
}

/* Écriture du projet (eq_psave, eq_hooks.S) : b = le bloc de réglages du fichier ; +50 « EQ », version 1, les trois
 * valeurs, somme. */
void eq_put(u8 *b)
{
	u32 i, s = 0x5a;

	b[P_AT] = 'E';
	b[P_AT + 1] = 'Q';
	b[P_AT + 2] = 1;
	for (i = 0; i < 3; i++)
		b[P_AT + 3 + i] = eq_v[i];
	for (i = 0; i < P_N - 1; i++)
		s += b[P_AT + i];
	b[P_AT + P_N - 1] = (u8)s;
}

/* Lecture du projet (eq_pload) : les valeurs du projet, ou à plat (projet d'avant le mod, abîmé) ; renvoyées au
 * greffon. */
void eq_get(const u8 *b)
{
	u32 i, s = 0x5a, ok;

	for (i = 0; i < P_N - 1; i++)
		s += b[P_AT + i];
	ok = b[P_AT] == 'E' && b[P_AT + 1] == 'Q' && b[P_AT + 2] == 1 && b[P_AT + P_N - 1] == (u8)s;
	for (i = 0; i < 3; i++)
		eq_v[i] = ok && b[P_AT + 3 + i] <= 127 ? b[P_AT + 3 + i] : 64;
	eq_send = 7;
	eq_redraw = 1;
}
