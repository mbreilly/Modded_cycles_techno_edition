/*
 * Budget de CPU de l'écran MACHINES (demande de m_reilly du 30/10/2026, notes/100), dans la charge utile du firmware sans
 * le Syntakt : chaque machine a une charge fixe (son coût tenu le plus lourd mesuré en émulation, en dixièmes de % d'un
 * bloc audio, CG_CHARGES de tools/gen_machines.py CHARGES), chaque piste ajoute son filtre et son FX d'insert. Sur
 * l'écran MACHINES (machine-click, notes/88), une machine dont la charge ferait passer les six pistes au-dessus du
 * budget est grisée (nom à moitié allumé) et le curseur la saute ; le titre montre la charge avec la machine montrée
 * sur la piste. Une machine qui n'augmente pas la charge est toujours permise : un vieux projet au-dessus du budget
 * n'est jamais bloqué.
 *
 * Budget : SETTINGS > CONFIG > Mods, ligne « CPU Lim » (70 % par défaut, 75, 80, 85, 90, 95, OFF, 60, 65 ;
 * LEVEL/DATA fait le tour), charge totale : le reste de l'OS (CG_BASE, ~31 %, mesuré sur la machine) compris,
 * plus CG_USB quand l'ordinateur lit l'audio USB (notes/108), moins ce que rendent le delay et la reverb arrêtés
 * (fx_load, notes/110 §3) ;
 * bits 2..5 de l'octet 8 de l'enregistrement Mod Settings (bits 0..1 : Mach Clk et Knob Lyr, machine_click.c).
 *
 * machine-click trouve ces fonctions par cg_tab (cg_hooks.S : « CGX1 » et son adresse juste avant cg_default, la
 * cible du jmp écrit en 0x4005a79c, la machine par défaut d'une piste d'un kit neuf : EMPTY).
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef unsigned char u8;
typedef short s16;
typedef int s32;
typedef unsigned int u32;

typedef struct {                              /* std::function de l'OS : stockage, gestionnaire, appel */
	void *st0, *st1;
	u32 mgr;
	void *inv;
} fn_t;

#define CTX           ((u32 (*)(void))0x400cf866)
#define SEQ_OF        ((u32 (*)(u32))0x4000eb90)
#define TRACK_OF      ((u32 (*)(u32))0x40012412)                     /* la piste choisie */
#define KIT_OF        ((u32 (*)(u32))0x4000eb9c)
#define SOUND_OF      ((u32 (*)(u32, u32))0x40009c1a)                /* (kit, track) */
#define MACHINE_OF    ((s32 (*)(u32))0x40014042)                     /* machine du son d'une piste */
#define KEY_HELD      ((u32 (*)(u32))0x4007faf4)                     /* touche logique tenue (2 : TRK) */
#define TRIGS         ((u32 (*)(void))0x400cf9a8)
#define TRIG_HELD     ((u8 (*)(u32))0x4006bdfe)                      /* un trig tenu : verrou de machine */
#define DS_SELECT     ((void (*)(void *, s32, u32))0x400a2712)       /* (vue, pas, TRK tenu) : change la machine */
#define MAX_MACHINE   (*(volatile signed char *)0x400148ab)          /* « moveq #N-1,d1 » de 0x4001488a */
#define SMOOTH        ((volatile s16 *)0x8000100c)                   /* mots lissés : + 7 + 33 t + k */
#define PRINTF        ((void (*)(void *, u32, s32, s32, u32, const char *, ...))0x40071a04)
#define ROUND         ((void (*)(void *, s32, s32, s32, s32, s32))0x40070efc)
#define FONT_H        ((s32 (*)(u32))0x40072296)
#define FONT          0x40ea14cc
#define NEW(n)        ((u32 (*)(u32))0x400802e0)(n)
#define ITEM          ((void (*)(void *, fn_t *, fn_t *, fn_t *, fn_t *, s32, s32))0x400734b0)
#define APPEND        ((void (*)(void *, void *))0x40072ce6)
#define FN_DTOR       ((void (*)(fn_t *))0x400cf044)
#define FN_MANAGER    0x4002cf00
#define VIEW_REDRAW   ((void (*)(void *))0x40076082)
#define VALUE_TEXT    ((void (*)(void *, u32, s32, s32, u32, u32, u32, const char *, ...))0x40071c10)
#define SAVE_SETTINGS ((void (*)(void))0x400449b8)
/* -D CG_BASE (le reste de l'OS, dixièmes de %), CG_USB (l'audio USB quand l'hôte le lit), CG_CHARGES (une par machine,
 * dixièmes de %), CG_N, PAGE_H, ML_ROWS, ML_Y0, ML_DY, ML_X_NAME, ML_X_ARROW : de
 * tools/gen_machines.py */

#define REC     ((volatile u8 *)0x404e9b80)
#define USB_ON  (*(volatile u32 *)0x404a0644)       /* l'audio USB part vers l'ordinateur (l'hôte le lit) */
#define MAGIC   0x4d4f4453                    /* "MODS" */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1, K_MC = 8, K_TRK_KEY = 2 };
enum { K_FX = 0, K_FTYPE = 23, NLIM = 9 };

static const u8 cg_charge[CG_N] = { CG_CHARGES };
/* type de filtre OFF LP HP BP LP24 HP24 (6 : HP24) et FX d'insert OFF Drive Bitcrush Fold Ring Resonator RAT, par
 * piste, au pire (notes/83, notes/102), dixièmes de % */
static const u8 cg_filter[7] = { 0, 12, 12, 12, 17, 17, 17 };
static const u8 cg_fx[7] = { 0, 15, 2, 9, 6, 22, 21 };
/* CPU Lim, charge totale (CG_BASE, le reste de l'OS, compris : notes/108), par indice rangé (bits 2..5) ; indice 0
 * (défaut, enregistrement sans les bits) = 80 % depuis le 17/11/2026 (70 % avant : un projet fait sous l'OS d'origine,
 * KICK .. CHORD, compte déjà 74 % et grisait tout ; notes/108 §6), l'indice 2 = 70 % ; 0 = OFF. Les indices 3..8
 * gardent leur sens (un OFF rangé reste OFF) ; cg_after : l'indice suivant quand LEVEL/DATA fait le tour,
 * 60 65 70 75 80 85 90 95 OFF. */
static const u8 cg_lims[NLIM] = { 80, 75, 70, 0, 60, 65, 85, 90, 95 };
static const u8 cg_after[NLIM] = { 6, 0, 1, 4, 5, 2, 7, 8, 3 };

__attribute__((noinline)) static u8 rec_sum(void)
{
	u8 s = 0x5a;
	u32 i;

	for (i = R_VER; i < R_CHK; i++)
		s += REC[i];
	return s;
}

__attribute__((noinline)) static u32 rec_bits(void)
{
	u32 v;

	if (*(volatile u32 *)REC != MAGIC || REC[R_CHK] != rec_sum())
		return 0;
	v = REC[R_SET + K_MC];
	return v ? v - 1 : 0;
}

/* Budget en dixièmes de %, 0 : OFF. */
__attribute__((noinline)) static s32 cg_budget(void)
{
	u32 l = (rec_bits() >> 2) & 15;

	return l < NLIM ? cg_lims[l] * 10 : cg_lims[0] * 10;
}

__attribute__((noinline)) static s32 charge(s32 m)
{
	return m >= 0 && m < CG_N ? cg_charge[m] : 0;
}

/* Le filtre et le FX d'insert de la piste t, d'après les mots lissés (types : 8.8, tenus, pas modulés) */
__attribute__((noinline)) static s32 extras(u32 t)
{
	u32 f = (u8)(SMOOTH[7 + 33 * t + K_FTYPE] >> 8), x = (u8)(SMOOTH[7 + 33 * t + K_FX] >> 8);

	return (f < 7 ? cg_filter[f] : 24) + (x < 7 ? cg_fx[x] : 22);
}

s32 eq_load(void) __attribute__((weak));      /* l'EQ master (master_eq.c, notes/101), en marche */
s32 fx_load(void) __attribute__((weak));      /* delay et reverb arrêtés (fx_idle.c, notes/110) : négatif */

static s32 cg_cur;                            /* charge des six pistes telles quelles (et de l'EQ master) */
static s32 cg_part;                           /* la même sans la machine de la piste choisie (TRK tenu : sans
                                               * aucune machine) */
static s32 cg_mult;                           /* 1, ou 6 avec TRK tenu : m va sur chaque piste */

/* Charge du kit tel quel, et ce qui reste quand la machine de la piste choisie (TRK tenu : les six) change. */
__attribute__((noinline)) static void cg_scan(void)
{
	u32 ctx = CTX(), kit = KIT_OF(ctx), sel = TRACK_OF(SEQ_OF(ctx)), t;
	s32 c, sum = CG_BASE + (USB_ON ? CG_USB : 0) + (eq_load ? eq_load() : 0)
	         + (fx_load ? fx_load() : 0), mach = 0, all = KEY_HELD(K_TRK_KEY) != 0;

	for (t = 0; t < 6; t++) {
		c = charge(MACHINE_OF(SOUND_OF(kit, t)));
		sum += c + extras(t);
		if (all || t == sel)
			mach += c;
	}
	cg_cur = sum;
	cg_part = sum - mach;
	cg_mult = all ? 6 : 1;
}

/* Charge avec la machine m sur la piste choisie (TRK tenu : sur les six) ; cg_scan d'abord. */
__attribute__((noinline)) static s32 with(s32 m)
{
	return cg_part + cg_mult * charge(m);
}

/* 1 : m peut être chargée (budget OFF, sous le budget, ou pas plus lourd que maintenant) ; cg_scan d'abord. */
__attribute__((noinline)) static u32 allowed(s32 m, s32 b)
{
	s32 l = with(m);

	return !b || l <= b || l <= cg_cur;
}

u32 cg_ok(s32 m)
{
	cg_scan();
	return allowed(m, cg_budget());
}

/* Depuis la machine « from », d machines permises plus loin (vers la fin si d > 0), bornées à la liste : une machine
 * grisée est sautée ; s'il n'en reste plus de ce côté, la dernière permise atteinte. */
s32 cg_next(s32 from, s32 d)
{
	s32 max = MAX_MACHINE, b = cg_budget(), s = d < 0 ? -1 : 1, m = from, k;

	cg_scan();
	if (d < 0)
		d = -d;
	while (d--) {
		for (k = m + s; k >= 0 && k <= max && !allowed(k, b); k += s)
			;
		if (k < 0 || k > max)
			break;
		m = k;
	}
	return m;
}

/* Mach Clk OFF : la machine à d pas permis est chargée tout de suite, par la fonction de l'OS, comme tourner LEVEL/DATA. */
u32 cg_step(void *view, s32 d)
{
	u32 ctx = CTX();
	s32 m = MACHINE_OF(SOUND_OF(KIT_OF(ctx), TRACK_OF(SEQ_OF(ctx)))), n = cg_next(m, d);

	if (n != m)
		DS_SELECT(view, n - m, KEY_HELD(K_TRK_KEY) != 0);
	return 1;
}

/* Bitmap de l'écran : + 12 mots par colonne, + 16 données ; pixel (x, y) = bit 31 - (y & 31) du mot x * pas + y / 32,
 * y = 0 en bas (notes/44 §2, smp_view.c). */
__attribute__((noinline)) static void dim(void *scr, s32 x0, s32 x1, s32 y0, s32 y1, u32 all)
{
	u32 *d = *(u32 **)((u8 *)scr + 16), st = *(u32 *)((u8 *)scr + 12);
	s32 x, y;

	for (x = x0; x <= x1; x++)
		for (y = y0; y <= y1; y++)
			if (x >= 0 && x < 128 && y >= 0 && y < 64 && (all || ((x + y) & 1)))
				d[(u32)x * st + ((u32)y >> 5)] &= ~(1u << (31 - (y & 31)));
}

/* Après le dessin de l'écran MACHINES (mc_render) : shown = la machine sous « > » (-1 : la chargée). Les lignes des
 * machines grisées sont à moitié allumées ; le compteur du titre devient la charge avec la machine montrée sur la piste. */
void cg_draw(void *scr, s32 shown)
{
	u32 ctx = CTX();
	s32 n = MAX_MACHINE + 1, b = cg_budget(), top, i, y, h, l;

	if (TRIG_HELD(TRIGS()))                                    /* verrou de trig : l'écran de l'OS tel quel */
		return;
	if (shown < 0)
		shown = MACHINE_OF(SOUND_OF(KIT_OF(ctx), TRACK_OF(SEQ_OF(ctx))));
	cg_scan();
	l = with(shown);
	ROUND(scr, 0, 0x3f, 0x7f, 0x33, -1);                      /* le titre remis à l'endroit, son compteur effacé */
	dim(scr, 72, 127, 0x33, 0x3f, 1);
	PRINTF(scr, FONT, 125, 0x35, 4, "%d%%", (l + 5) / 10);
	ROUND(scr, 0, 0x3f, 0x7f, 0x33, -1);
	if (!b)
		return;
	top = shown - 1;
	if (top > n - ML_ROWS)
		top = n - ML_ROWS;
	if (top < 0)
		top = 0;
	h = FONT_H(FONT);
	for (i = 0; i < ML_ROWS; i++)
		if (!allowed(top + i, b)) {
			y = ML_Y0 - ML_DY * i;
			dim(scr, ML_X_NAME - 8, ML_X_ARROW - 2, y - 1, y + h, 0);
		}
}

/* La ligne CPU Lim de SETTINGS > CONFIG > Mods, après Knob Lyr (mc_menu_add de machine-click appelle cg_menu). */
void cg_label(void);                          /* cg_hooks.S */

__attribute__((noinline)) static void cg_put(u32 bits)
{
	u32 i;

	if (*(volatile u32 *)REC != MAGIC || REC[R_CHK] != rec_sum()) {
		*(volatile u32 *)REC = MAGIC;
		REC[R_VER] = VERSION;
		for (i = 0; i < R_N; i++)
			REC[R_SET + i] = 0;
	}
	REC[R_SET + K_MC] = bits + 1;
	REC[R_CHK] = rec_sum();
}

/* LEVEL/DATA sur la ligne : la limite suivante, sauvée tout de suite. */
void cg_press(void **st, void *item)
{
	u32 b = rec_bits(), l = (b >> 2) & 15;

	(void)st;
	(void)item;
	l = l < NLIM ? cg_after[l] : 0;
	cg_put((b & ~0x3cu) | l << 2);
	SAVE_SETTINGS();
	VIEW_REDRAW(*(void *volatile *)PAGE_H);
}

void cg_change(void **st, void *item, s32 delta)
{
	(void)st;
	(void)item;
	(void)delta;
}

void cg_vdraw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	s32 b = cg_budget() / 10;
	char t[4] = "OFF";

	(void)st;
	(void)item;
	if (b) {
		t[0] = '0' + b / 10;
		t[1] = '0' + b % 10;
		t[2] = '%';
	}
	VALUE_TEXT(canvas, 0x401429ec, x, y - 12, 1, 0, 0x401301e6, t);
}

void cg_menu(u32 h)
{
	static void *const INV[4] = { cg_label, cg_press, cg_vdraw, cg_change };
	fn_t f[4];
	u32 i, item;

	for (i = 0; i < 4; i++) {
		u32 *p = (u32 *)NEW(4);

		*p = 0;
		f[i].st0 = p;
		f[i].st1 = 0;
		f[i].mgr = FN_MANAGER;
		f[i].inv = INV[i];
	}
	item = NEW(0x54);
	ITEM((void *)item, &f[0], &f[1], &f[2], &f[3], -1, 8);
	APPEND((void *)(h - 56), (void *)item);
	for (i = 0; i < 4; i++)
		FN_DTOR(&f[i]);
}

/* Ce qu'appelle machine-click (cg_hooks.S met son adresse avant cg_default). */
const struct {
	s32 (*next)(s32, s32);
	u32 (*ok)(s32);
	void (*draw)(void *, s32);
	void (*menu)(u32);
	u32 (*step)(void *, s32);
} cg_tab = { cg_next, cg_ok, cg_draw, cg_menu, cg_step };
