/* Touches de piste sans son (notes/85) : une ligne « Trk Trig » dans SETTINGS › CONFIG › Mods. ON (défaut) : comme
 * l'OS, une touche de piste choisit la piste et joue son son. OFF : elle choisit seulement la piste ; TRK tenu, elle
 * joue (l'inverse de l'OS, où TRK + piste choisit sans jouer). Demande de m_reilly (27/10/2026), écrit ici.
 *
 * Réglage : octet 7 de l'enregistrement de Mod Settings (0x404e9b80 + 5 + 7, valeur + 1, 0 = défaut ON), écrit comme
 * sc_put (sidechain.c), sauvé avec les réglages de la machine. Lu à chaque appui par ts_pad (ts_hooks.S).
 */
typedef unsigned char u8;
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
#define VIEW_REDRAW   ((void (*)(u32))0x40076082)
#define VALUE_TEXT    ((void (*)(void *, u32, s32, s32, u32, u32, u32, const char *, ...))0x40071c10)
#define SAVE_SETTINGS ((void (*)(void))0x400449b8)
/* -D PAGE_H : page_h de Mod Settings (pointeur partagé vers sa page, + 56), tools/gen_track_select.py */

void ts_label(void);                          /* ts_hooks.S */

#define REC     ((volatile u8 *)0x404e9b80)
#define MAGIC   0x4d4f4453                    /* « MODS » */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1, K_TRK = 7 };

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

/* 1 : les touches de piste choisissent seulement (Trk Trig OFF). Sans enregistrement valide : 0, comme l'OS. */
u32 ts_quiet(void)
{
	return rec_ok() && REC[R_SET + K_TRK] == 2;
}

/* Comme sc_put (sidechain.c) : l'enregistrement remis d'aplomb s'il ne l'est pas, la valeur, la somme refaite. */
__attribute__((noinline)) static void ts_put(u32 v)
{
	u32 i;

	if (!rec_ok()) {
		*(volatile u32 *)REC = MAGIC;
		REC[R_VER] = VERSION;
		for (i = 0; i < R_N; i++)
			REC[R_SET + i] = 0;
	}
	REC[R_SET + K_TRK] = v + 1;
	REC[R_CHK] = rec_sum();
}

/* LEVEL/DATA sur la ligne : ON / OFF, sauvé tout de suite (comme les lignes Duck du sidechain). */
void ts_press(void **st, void *item)
{
	(void)st;
	(void)item;
	ts_put(!ts_quiet());
	SAVE_SETTINGS();
	VIEW_REDRAW(*(volatile u32 *)PAGE_H);
}

/* Molette : rien (une ligne ON / OFF). */
void ts_change(void **st, void *item, s32 delta)
{
	(void)st;
	(void)item;
	(void)delta;
}

void ts_draw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	(void)st;
	(void)item;
	VALUE_TEXT(canvas, 0x401429ec, x, y - 12, 1, 0, 0x401301e6, ts_quiet() ? "OFF" : "ON");
}

/* Les quatre fonctions de la ligne (libellé, appui, valeur, molette), chacune avec une fermeture de 4 o (comme
 * mods.c). */
__attribute__((noinline)) static void ts_fns(fn_t *f)
{
	static void *const INV[4] = { ts_label, ts_press, ts_draw, ts_change };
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

/* Fin du constructeur du Config Menu (ts_cfg_tail), après les lignes du sidechain : la nôtre, une fois. */
void ts_menu_add(void)
{
	static u8 added;
	u32 h = *(volatile u32 *)PAGE_H, i, item;
	fn_t f[4];

	if (added || !h)
		return;
	ts_fns(f);
	item = NEW(0x54);
	ITEM((void *)item, &f[0], &f[1], &f[2], &f[3], -1, 8);
	APPEND((void *)(h - 56), (void *)item);
	for (i = 0; i < 4; i++)
		FN_DTOR(&f[i]);
	added = 1;
}
