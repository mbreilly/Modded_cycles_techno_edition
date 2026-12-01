/* Choix de la machine au clic (notes/88) : une ligne « Mach Clk » dans SETTINGS › CONFIG › Mods. ON (défaut) : sur
 * l'écran MACHINES, tourner LEVEL/DATA ne fait que déplacer le « > » dans la liste ; un appui sur LEVEL/DATA charge la
 * machine montrée (la machine chargée garde sa boîte inversée tant que le « > » est ailleurs). OFF : comme l'OS, tourner
 * change la machine tout de suite. Demande de m_reilly (27/10/2026), écrit ici.
 *
 * Réglage : octet 8 de l'enregistrement de Mod Settings (0x404e9b80 + 5 + 8, valeur + 1, 0 = défaut ON), écrit comme
 * ts_put (track_select.c), sauvé avec les réglages de la machine. Lu à chaque événement de l'écran MACHINES.
 *
 * Couche des potards (notes/88 §6 à §8, demandes de m_reilly du 29/10/2026) : les potards donnent les paramètres de
 * MACHINES tenu + potard (filtre, paramètres de plus, effets) sans tenir MACHINES. Ligne « Knob Lyr » : PUNCH (défaut)
 * : deux appuis courts sur PUNCH allument / éteignent la couche, la LED de PUNCH clignote ; un appui long allume /
 * éteint PUNCH ; FUNC + PUNCH reste à l'OS. MACH : tant que l'écran MACHINES est ouvert, et PUNCH comme l'OS.
 * mk_held (mc_hooks.S) répond « MACHINES tenu » à 0x4007faf4(5), que seul notre code demande. Bit 1 de l'octet 8.
 *
 * Couche de l'EQ master (notes/101, demande de m_reilly du 30/10/2026) : deux appuis courts sur GATE, la LED de GATE
 * clignote ; un appui long allume / éteint GATE. Toujours là (pas de réglage). L'EQ (dans la charge utile du firmware
 * sans le Syntakt) lit gk_layer. Les deux couches s'excluent.
 */
typedef unsigned char u8;
typedef signed char s8;
typedef unsigned int u32;
typedef int s32;

typedef struct {                              /* std::function de l'OS : stockage, gestionnaire, appel */
	void *st0, *st1;
	u32 mgr;
	void *inv;
} fn_t;

#define NEW(n)        ((u32 (*)(u32))0x400802e0)(n)
#define ITEM          ((void (*)(void *, fn_t *, fn_t *, fn_t *, fn_t *, s32, s32))0x400734b0)
#define APPEND        ((void (*)(void *, void *))0x40072ce6)
#define FN_DTOR       ((void (*)(fn_t *))0x400cf044)
#define FN_MANAGER    0x4002cf00              /* gestionnaire d'une fermeture de 4 o */
#define VIEW_REDRAW   ((void (*)(void *))0x40076082)
#define VALUE_TEXT    ((void (*)(void *, u32, s32, s32, u32, u32, u32, const char *, ...))0x40071c10)
#ifndef KL_DY
#define KL_DY 6                   /* police moyenne : centrée sur la hauteur des chiffres de la grande (notes/102) */
#endif
#define KL_Y (y - KL_DY)
#define SAVE_SETTINGS ((void (*)(void))0x400449b8)
/* -D PAGE_H : page_h de Mod Settings (pointeur partagé vers sa page, + 56), tools/gen_machine_click.py */

/* L'écran MACHINES (DrumSelect, notes/59) et ce qu'il appelle, OS 1.13 */
#define DS_DRAW       ((u32 (*)(void *, void *))0x400a24ca)          /* dessin (vt +0x18 du groupe 0x40117918) */
#define DS_KEY        ((u32 (*)(void *, void *))0x400a292c)          /* touches (vt +0x10) */
#define DS_ENC        ((u32 (*)(void *, void *))0x400a28b4)          /* potards (vt +0x4c) */
#define DS_SELECT     ((void (*)(void *, s32, u32))0x400a2712)       /* (vue, pas, TRK tenu) : change la machine */
#define CTX           ((u32 (*)(void))0x400cf866)
#define SEQ_OF        ((u32 (*)(u32))0x4000eb90)
#define TRACK_OF      ((u32 (*)(u32))0x40012412)                     /* piste choisie */
#define KIT_OF        ((u32 (*)(u32))0x4000eb9c)
#define SOUND_OF      ((u32 (*)(u32, u32))0x40009c1a)                /* (kit, piste) */
#define MACHINE_OF    ((s32 (*)(u32))0x40014042)                     /* machine du son de la piste */
#define TRIGS         ((u32 (*)(void))0x400cf9a8)
#define TRIG_HELD     ((u8 (*)(u32))0x4006bdfe)                      /* un trig tenu : verrou de machine */
#define KEY_HELD      ((u32 (*)(u32))0x4007faf4)                     /* touche logique tenue (2 : TRK) */
#define IS_DATA       ((u8 (*)(void *))0x4006f6ce)                   /* l'événement vient de LEVEL/DATA */
#define ENC_DELTA     ((s32 (*)(void *, s32, s32))0x4006f73a)        /* son pas, comme 0x400a2900 */
#define KEY_CODE      ((s32 (*)(void *))0x4007240c)
#define MAX_MACHINE   (*(volatile s8 *)0x400148ab)                   /* « moveq #N-1,d1 » de 0x4001488a */
#define PRINTF        ((void (*)(void *, u32, s32, s32, u32, const char *, ...))0x40071a04)
#define BOX           ((void (*)(void *, s32, s32, s32, s32, s32))0x40070f6e)
#define FONT_H        ((s32 (*)(u32))0x40072296)
#define FONT          0x40ea14cc
enum { KEY_DATA = 32, K_TRK_KEY = 2, LIST_MIN = 8 };
/* Géométrie de la liste (tools/machine_list.py), passée par gen_machine_click.py : ML_ROWS lignes, la 1re en ML_Y0,
 * ML_DY plus bas à chaque ligne, noms en ML_X_NAME, flèches en ML_X_ARROW. */

void mc_label(void), kl_label(void);         /* mc_hooks.S */

#define REC     ((volatile u8 *)0x404e9b80)
#define MAGIC   0x4d4f4453                    /* « MODS » */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1, K_MC = 8 };

/* PUNCH (code 6) : le paramètre 0x2c, basculé par 0x4001ac4a(page, 0x2c) (TRK tenu : les 6 pistes) ; sa LED logique
 * 0x13, posée à chaque image par 0x4001cbfe (1 éteinte, 2 allumée ; 3 : le clignotement de l'OS, 0x40005efc). GATE
 * (code 7) : le paramètre 0x2d, sa LED 0x14. */
#define TIMER         (*(volatile u32 *)0xfc07000c)                  /* minuteur DMA 0, 135,168 MHz */
#define EV_FLAGS(ev)  (*(volatile u32 *)((u8 *)(ev) + 16))           /* bit 0 enfoncée, 1 FUNC, 3 répétition, 5 long */
#define PARAM_TOGGLE  ((void (*)(void *, u32))0x4001ac4a)
#define LED_OBJ       ((u32 (*)(void))0x400cfaf4)
#define LED_SET       ((void (*)(u32, u32, u32, u32))0x40005f86)    /* (objet, LED, état, base) : le premier gagne */
enum { P_PUNCH = 0x2c, P_GATE = 0x2d, LED_PUNCH = 0x13, LED_GATE = 0x14, LED_BLINK = 3, LED_BASE = 0x404a8cb8 };
#define T_LONG        (135168u * 400)                                /* appui long : 400 ms */
#define T_DOUBLE      (135168u * 400)                                /* deux appuis : relâchés à moins de 400 ms */

/* La machine montrée par le « > » (-1 : aucune, l'écran montre la machine chargée), sa vue et sa piste. Remise à -1
 * par le constructeur de l'écran (mc_ctor, mc_hooks.S) et après un chargement. */
s32 mc_cur = -1;
static void *mc_view;
static u32 mc_trk;
static s32 mc_loaded = -1;                    /* machine chargée, posée par le dernier dessin qui montrait mc_cur */

__attribute__((noinline)) static u8 rec_sum(void)
{
	u8 s = 0x5a;
	u32 i;

	for (i = R_VER; i < R_CHK; i++)
		s += REC[i];
	return s;
}

__attribute__((noinline)) static u32 rec_ok(void)
{
	return *(volatile u32 *)REC == MAGIC && REC[R_CHK] == rec_sum();
}

/* Budget de CPU de l'écran MACHINES (notes/100), dans la charge utile du firmware sans le Syntakt : 0x4005a79c (la
 * machine par défaut d'un kit neuf) y est un jmp vers cg_default, précédé de « CGX1 » et de l'adresse de cg_tab
 * (tools/machines/empty/cg_hooks.S, cpu_grey.c). Ailleurs : 0, rien ne change. */
typedef struct {
	s32 (*next)(s32 from, s32 d);                 /* d machines permises plus loin, bornées à la liste */
	u32 (*ok)(s32 m);                             /* 1 : m peut être chargée sur la piste */
	void (*draw)(void *screen, s32 shown);        /* grisées et charge dans le titre, après le dessin */
	void (*menu)(u32 h);                          /* la ligne CPU Lim */
	u32 (*step)(void *view, s32 d);               /* Mach Clk OFF : charge la d-ième machine permise, comme l'OS */
} cg_t;

__attribute__((noinline)) static const cg_t *cg(void)
{
	const u32 *t;

	if (*(volatile unsigned short *)0x4005a79c != 0x4ef9)
		return 0;
	t = *(const u32 *volatile *)0x4005a79e;
	return t[-2] == 0x43475831 ? (const cg_t *)t[-1] : 0;
}

/* Écrans MACHINES ouverts : +1 par le constructeur (mc_ctor), -1 par le destructeur (mc_dtor, mc_hooks.S). */
s32 mc_open;

/* Octet 8 : valeur - 1 = bits (0 : Mach Clk OFF, 1 : couche des potards par l'écran MACHINES au lieu de PUNCH, 2..4 :
 * CPU Lim, écrits par cpu_grey.c dans le firmware sans le Syntakt, gardés ici) ;
 * 0 ou enregistrement abîmé : Mach Clk ON, couche par PUNCH. Les valeurs 1 (ON) et 2 (OFF) de la première version
 * gardent leur sens. L'octet 9 est celui de la polarité du LFO (lfo_polarity) : on n'y touche pas. */
__attribute__((noinline)) static u32 mc_bits(void)
{
	u32 v = rec_ok() ? REC[R_SET + K_MC] : 0;

	return v ? v - 1 : 0;
}

/* 1 : il faut cliquer (Mach Clk ON, le défaut, aussi sans enregistrement valide). */
u32 mc_on(void)
{
	return !(mc_bits() & 1);
}

/* 1 : écran MACHINES ouvert = MACHINES tenu pour les potards (Knob Lyr MACH). */
u32 mk_on(void)
{
	return (mc_bits() & 2) != 0;
}

/* 1 : PUNCH double (Knob Lyr PUNCH, le défaut). */
u32 pk_on(void)
{
	return !(mc_bits() & 2);
}

/* La couche des potards (deux appuis sur PUNCH) et celle de l'EQ master (deux appuis sur GATE, notes/101), pas
 * sauvées ; une seule à la fois. Pour chaque touche : l'appui en cours, le dernier appui court. */
s32 pk_layer, gk_layer;
struct tap {
	u32 down, done, t0, tap, last;
};
static struct tap pk_t, gk_t;

/* 0x4007faf4(5) (mk_held, mc_hooks.S) : 1 si un écran MACHINES est ouvert (Mach Knb) ou la couche de PUNCH allumée. */
u32 mk_layer(void)
{
	return (mc_open > 0 && mk_on()) || (pk_layer && pk_on());
}

__attribute__((noinline)) static u32 tk_long(const struct tap *k, u32 f, u32 now)
{
	return (f & 0x20) || now - k->t0 >= T_LONG;
}

/* Un appui court relâché : le deuxième à moins de T_DOUBLE du premier bascule la couche (et éteint l'autre). */
__attribute__((noinline)) static void tk_tapped(struct tap *k, s32 *layer, s32 *other, u32 now)
{
	if (k->tap && now - k->last <= T_DOUBLE) {
		*layer = !*layer;
		if (*layer)
			*other = 0;
		k->tap = 0;
	} else {
		k->tap = 1;
		k->last = now;
	}
}

/* Touche PUNCH ou GATE enfoncée : l'appui commence ; répétition (ou appui long signalé) assez tard : le paramètre de
 * la touche tout de suite, une fois. */
__attribute__((noinline)) static s32 tk_dn(struct tap *k, void *page, u32 f, u32 param)
{
	u32 now = TIMER;

	if (!(f & 8)) {
		k->down = 1;
		k->done = 0;
		k->t0 = now;
	} else if (k->down && !k->done && tk_long(k, f, now)) {
		PARAM_TOGGLE(page, param);
		k->done = 1;
	}
	return 1;
}

/* Relâchée : appui long pas encore servi : le paramètre ; court : tk_tapped. 0 : un appui qu'on n'a pas vu. */
__attribute__((noinline)) static s32 tk_up(struct tap *k, s32 *layer, s32 *other, void *page, u32 f, u32 param)
{
	u32 now = TIMER;

	if (!k->down)
		return 0;
	k->down = 0;
	if (k->done)
		return 1;
	if (tk_long(k, f, now)) {
		PARAM_TOGGLE(page, param);
		k->tap = 0;
	} else
		tk_tapped(k, layer, other, now);
	return 1;
}

/* Touche PUNCH ou GATE sur la page des paramètres (f : indicateurs de l'événement). Rend -1 : l'OS (FUNC + touche) ;
 * 1 : traitée ; 0 : un relâchement qu'on n'a pas vu. */
__attribute__((noinline)) static s32 tk_key(struct tap *k, s32 *layer, s32 *other, void *page, u32 f, u32 param)
{
	if (f & 2)
		return -1;
	if (f & 1)
		return tk_dn(k, page, f, param);
	return tk_up(k, layer, other, page, f, param);
}

/* Touche PUNCH sur la page des paramètres (pk_hook, en 0x4001c2ae, d3 = l'événement, a2 = la page). Rend -1 : l'OS
 * (Knob Lyr MACH, FUNC + PUNCH) ; 1 : traitée ; 0 : pas pour nous (relâchement d'un appui qu'on n'a pas vu : l'OS ne
 * fait rien non plus, 0x4001c608). */
s32 pk_key(void *page, void *ev)
{
	if (!pk_on()) {
		pk_layer = 0;
		return -1;
	}
	return tk_key(&pk_t, &pk_layer, &gk_layer, page, EV_FLAGS(ev), P_PUNCH);
}

/* Touche GATE (code 7) sur la page des paramètres (gk_hook, en 0x4001c326) : deux appuis courts allument / éteignent
 * la couche de l'EQ master (gk_layer, lue par l'EQ de la charge utile du firmware sans le Syntakt par « EQL1 » juste
 * avant gk_hook, notes/101) ; un appui long allume / éteint GATE (le paramètre 0x2d) ; FUNC + GATE : l'OS. */
s32 gk_key(void *page, void *ev)
{
	return tk_key(&gk_t, &gk_layer, &pk_layer, page, EV_FLAGS(ev), P_GATE);
}

/* Début de l'image des LED de la page des paramètres (pk_frame, 0x4001cbfe) : couche allumée, la LED de sa touche
 * clignote (posée avant celle de l'OS : le premier état gagne). Un appui court trop vieux est oublié (le minuteur
 * fait le tour en 31,8 s). */
void pk_led(void)
{
	u32 now = TIMER;

	if (pk_t.tap && now - pk_t.last > T_DOUBLE)
		pk_t.tap = 0;
	if (gk_t.tap && now - gk_t.last > T_DOUBLE)
		gk_t.tap = 0;
	if (pk_layer && pk_on())
		LED_SET(LED_OBJ(), LED_PUNCH, LED_BLINK, LED_BASE);
	if (gk_layer)
		LED_SET(LED_OBJ(), LED_GATE, LED_BLINK, LED_BASE);
}

__attribute__((noinline)) static void mc_put(u32 k, u32 off)
{
	u32 i;

	if (!rec_ok()) {
		*(volatile u32 *)REC = MAGIC;
		REC[R_VER] = VERSION;
		for (i = 0; i < R_N; i++)
			REC[R_SET + i] = 0;
	}
	REC[R_SET + k] = off + 1;
	REC[R_CHK] = rec_sum();
}

/* La piste choisie et la machine de son son, comme 0x400a2712. */
__attribute__((noinline)) static s32 loaded_machine(u32 *track)
{
	u32 ctx = CTX();

	*track = TRACK_OF(SEQ_OF(ctx));
	return MACHINE_OF(SOUND_OF(KIT_OF(ctx), *track));
}

/* Le « > » bouge de d, borné aux machines de la liste ; la première fois, il part de la machine chargée. */
__attribute__((noinline)) static void mc_move(void *self, s32 d)
{
	u32 track;
	s32 m = loaded_machine(&track), max = MAX_MACHINE;

	if (mc_cur < 0 || mc_view != self || mc_trk != track) {
		mc_cur = m;
		mc_view = self;
		mc_trk = track;
	}
	if (cg())
		mc_cur = cg()->next(mc_cur, d);
	else {
		mc_cur += d;
		if (mc_cur > max)
			mc_cur = max;
		if (mc_cur < 0)
			mc_cur = 0;
	}
	VIEW_REDRAW(self);
}

/* Potards de l'écran MACHINES. Mach Clk ON, LEVEL/DATA sans trig tenu : le « > » bouge, rien n'est chargé ; Mach
 * Clk OFF avec le budget de CPU : cg()->step (les grisées sautées). Sinon (autres potards, verrou sur un trig, Mach Clk OFF) : l'OS. */
u32 mc_enc(void *self, void *ev)
{
	s32 d;

	if (!IS_DATA(ev) || TRIG_HELD(TRIGS()))
		return DS_ENC(self, ev);
	d = ENC_DELTA(ev, 1, 8);
	if (!mc_on())
		return cg() && d ? cg()->step(self, d) : DS_ENC(self, ev);
	if (d)
		mc_move(self, d);
	return 1;
}

/* La machine montrée est chargée par la fonction de l'OS (TRK tenu : toutes les pistes, du même pas, comme TRK +
 * molette), sauf si le budget de CPU la refuse ; plus de machine montrée. */
__attribute__((noinline)) static void mc_load(void *self)
{
	u32 track;
	s32 m = loaded_machine(&track);

	if (track == mc_trk && mc_cur != m && (!cg() || cg()->ok(mc_cur)))
		DS_SELECT(self, mc_cur - m, KEY_HELD(K_TRK_KEY) != 0);
	mc_cur = -1;
	VIEW_REDRAW(self);
}

/* Touches de l'écran MACHINES. Mach Clk ON, appui sur LEVEL/DATA sans trig tenu, une machine montrée : elle est
 * chargée, puis l'OS traite l'appui comme d'habitude (il ferme l'écran). */
u32 mc_key(void *self, void *ev)
{
	if (mc_cur >= 0 && mc_view == self && mc_on() && KEY_CODE(ev) == KEY_DATA && !TRIG_HELD(TRIGS()))
		mc_load(self);
	return DS_KEY(self, ev);
}

/* Appelée par mc_show (mc_hooks.S) dans le dessin, là où l'OS a lu la machine de la piste (hors verrou) : la machine
 * à montrer. */
s32 mc_shown(s32 loaded, u32 track, void *self)
{
	if (mc_cur >= 0 && mc_view == self && mc_trk == track && mc_on()) {
		mc_loaded = loaded;
		return mc_cur;
	}
	mc_loaded = -1;
	return loaded;
}

/* Dessin de l'écran MACHINES : celui de l'OS (la liste de notes/59 met « > » sur la machine montrée), puis, si la
 * machine chargée est une autre, sa ligne dans une boîte inversée (comme le son chargé du navigateur). */
__attribute__((noinline)) static void mc_box(void *screen)
{
	s32 n = MAX_MACHINE + 1, top, y, h;

	if (mc_loaded >= 0 && mc_cur >= 0 && mc_loaded != mc_cur && n >= LIST_MIN) {
		top = mc_cur - 1;
		if (top > n - ML_ROWS)
			top = n - ML_ROWS;
		if (top < 0)
			top = 0;
		if (mc_loaded >= top && mc_loaded < top + ML_ROWS) {
			y = ML_Y0 - ML_DY * (mc_loaded - top);
			h = FONT_H(FONT);
			BOX(screen, ML_X_NAME - 2, y - 2, ML_X_ARROW - 2, y + 1 + h, -1);
		}
	}
	mc_loaded = -1;
}

u32 mc_render(void *self, void *screen)
{
	u32 r = DS_DRAW(self, screen);

	if (cg())
		cg()->draw(screen, mc_loaded >= 0 ? mc_cur : -1);
	mc_box(screen);
	return r;
}

__attribute__((noinline)) static void mc_toggle(u32 bit)
{
	mc_put(K_MC, mc_bits() ^ bit);
	if (!pk_on())
		pk_layer = 0;
	SAVE_SETTINGS();
	VIEW_REDRAW(*(void *volatile *)PAGE_H);
}

/* LEVEL/DATA sur la ligne : ON / OFF, sauvé tout de suite (comme Trk Trig). */
void mc_press(void **st, void *item)
{
	(void)st;
	(void)item;
	mc_toggle(1);
}

/* La ligne Knob Lyr : PUNCH (deux appuis) ou MACH (écran MACHINES ouvert) ; MACH éteint la couche de PUNCH. */
void kl_press(void **st, void *item)
{
	(void)st;
	(void)item;
	mc_toggle(2);
}

/* Molette : rien (une ligne ON / OFF). */
void mc_change(void **st, void *item, s32 delta)
{
	(void)st;
	(void)item;
	(void)delta;
}

void mc_draw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	(void)st;
	(void)item;
	VALUE_TEXT(canvas, 0x401429ec, x, y - 12, 1, 0, 0x401301e6, mc_on() ? "ON" : "OFF");
}

void kl_draw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	(void)st;
	(void)item;
	VALUE_TEXT(canvas, 0x4014120c, x, KL_Y, 1, 0, 0x401301e6, pk_on() ? "PUNCH" : "MACH");   /* police moyenne : 5 lettres (notes/102) */
}

/* Les quatre fonctions de la ligne (libellé, appui, valeur, molette), chacune avec une fermeture de 4 o (comme
 * mods.c). */
__attribute__((noinline)) static void mc_fns(fn_t *f, void *const *INV)
{
	u32 i;

	for (i = 0; i < 4; i++) {
		u32 *p = (u32 *)NEW(4);

		*p = 0;
		f[i].st0 = p;
		f[i].st1 = 0;
		f[i].mgr = FN_MANAGER;
		f[i].inv = INV[i];
	}
}

__attribute__((noinline)) static void mc_row(u32 h, void *const *inv)
{
	fn_t f[4];
	u32 i, item;

	mc_fns(f, inv);
	item = NEW(0x54);
	ITEM((void *)item, &f[0], &f[1], &f[2], &f[3], -1, 8);
	APPEND((void *)(h - 56), (void *)item);
	for (i = 0; i < 4; i++)
		FN_DTOR(&f[i]);
}

/* Fin du constructeur du Config Menu (mc_cfg_tail), après la ligne Trk Trig : Mach Clk puis Knob Lyr, une fois. */
void mc_menu_add(void)
{
	static void *const MC[4] = { mc_label, mc_press, mc_draw, mc_change };
	static void *const KL[4] = { kl_label, kl_press, kl_draw, mc_change };
	static u8 added;
	u32 h = *(volatile u32 *)PAGE_H;

	if (added || !h)
		return;
	mc_row(h, MC);
	mc_row(h, KL);
	if (cg())
		cg()->menu(h);
	added = 1;
}
