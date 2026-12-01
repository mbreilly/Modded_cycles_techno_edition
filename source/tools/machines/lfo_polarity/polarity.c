/* Polarité du LFO (notes/81 §1, refaite le 28/10/2026) : comme le Supermodel d'AveyCole (binaire seulement, sans
 * licence : seule l'idée est reprise, tout est écrit ici), une ligne « Pol » de plus dans le menu LFO Setup de l'OS
 * (FUNC + LFO, après Rst, Fde et Sph) : BI (la forme de l'OS, défaut) ou UNI, pour chaque piste. UNI : la forme
 * rendue unipolaire, (forme + 1) / 2 sous le fondu ; avec DEP positif le paramètre ne fait que monter depuis sa
 * valeur, avec DEP négatif que descendre. EXP et RMP le sont déjà : rien ne change pour elles. WAVE garde ses sept
 * formes d'origine.
 *
 * Réglage : octet 9 de l'enregistrement de Mod Settings (0x404e9b80 + 5 + 9, masque des pistes + 1 : bit t = piste
 * t + 1 en UNI ; 0 = défaut, toutes en BI), écrit comme mc_put (machine_click.c), sauvé avec les réglages de la
 * machine. Le code audio lit une copie (pol_mask), posée par le menu, le MIDI ou la première lecture valide de
 * l'enregistrement. MIDI : NRPN 1:56 sur le canal FX, valeur = le masque (0..63), sauvé par sc_tick du sidechain
 * 0,5 s après (comme ses NRPN 1:50..1:55).
 */
typedef unsigned char u8;
typedef unsigned short u16;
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
#define SAVE_SETTINGS ((void (*)(void))0x400449b8)
#define PRINTF        ((void (*)(void *, void *, s32, s32, u32, const char *, ...))0x40071a04)
#define CTX           ((u32 (*)(void))0x400cf866)
#define SEQ_OF        ((u32 (*)(u32))0x4000eb90)
#define TRACK_OF      ((u32 (*)(u32))0x40012412)                     /* piste choisie */
/* la valeur des lignes Fde et Sph (0x40027076) : police {0x401117e0, 0x40140ab0} (0x40072260), en x + 24, drapeau 4 */
#define FONT_VT       0x401117e0
#define VALUE_FONT    0x40140ab0
/* -D SC_S : l'état S du sidechain (63-sidechain.json) ; mdirty en +51, blk en +52, mlast en +54 (sidechain.c) */
#define SC_MDIRTY     (*(volatile u8 *)(SC_S + 51))
#define SC_BLK        (*(volatile u16 *)(SC_S + 52))
#define SC_MLAST      (*(volatile u16 *)(SC_S + 54))

void pol_label(void);                         /* pol_hooks.S */

#define REC     ((volatile u8 *)0x404e9b80)
#define MAGIC   0x4d4f4453                    /* « MODS » */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1, K_POL = 9 };

/* Zéro dans l'image : rechargés à chaque démarrage. */
u8 pol_mask;                                  /* bit t : piste t en UNI */
u8 pol_ready;                                 /* pol_mask lu d'un enregistrement valide, ou posé */
static u8 pol_tries;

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

/* Le masque rangé dans l'enregistrement (valide) : octet + 1, 0 = défaut. */
__attribute__((noinline)) static u32 rec_mask(void)
{
	u32 v = REC[R_SET + K_POL];

	return v && v <= 64 ? v - 1 : 0;
}

/* Appelée par pol_apply (dans les LFO, pour chaque piste) tant que pol_ready est nul : l'enregistrement est relu
 * une fois sur 64 jusqu'à en trouver un valide (les réglages de la machine sont chargés au démarrage, peut-être
 * après les premiers blocs). */
void pol_load(void)
{
	if (++pol_tries & 63 || !rec_ok())
		return;
	pol_mask = rec_mask();
	pol_ready = 1;
}

__attribute__((noinline)) static void pol_put(u32 m)
{
	u32 i;

	if (!rec_ok()) {
		*(volatile u32 *)REC = MAGIC;
		REC[R_VER] = VERSION;
		for (i = 0; i < R_N; i++)
			REC[R_SET + i] = 0;
	}
	REC[R_SET + K_POL] = m + 1;
	REC[R_CHK] = rec_sum();
	pol_mask = m;
	pol_ready = 1;
}

/* Le masque à montrer : la copie, ou l'enregistrement si la copie n'est pas encore lue. */
__attribute__((noinline)) static u32 pol_now(void)
{
	if (pol_ready || !rec_ok())
		return pol_mask;
	return rec_mask();
}

__attribute__((noinline)) static u32 pol_track(void)
{
	return TRACK_OF(SEQ_OF(CTX()));
}

/* LEVEL/DATA sur la ligne : BI / UNI pour la piste choisie, sauvé tout de suite (comme Rst, qui bascule sans
 * édition). La fermeture garde le menu : redessin de sa vue (menu + 56, comme 0x40026694). */
void pol_press(void **st, void *item)
{
	u32 t = pol_track();

	(void)item;
	if (t < 6) {
		pol_put(pol_now() ^ 1 << t);
		SAVE_SETTINGS();
	}
	VIEW_REDRAW((u8 *)*(void **)*st + 56);
}

/* Molette : rien (une ligne à deux valeurs, comme Rst). */
void pol_change(void **st, void *item, s32 delta)
{
	(void)st;
	(void)item;
	(void)delta;
}

void pol_draw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	u32 font[2] = { FONT_VT, VALUE_FONT }, t = pol_track();

	(void)st;
	(void)item;
	PRINTF(canvas, font, x + 24, y, 4, t < 6 && pol_now() >> t & 1 ? "UNI" : "BI");
}

/* NRPN 1:56 sur le canal FX (pol_nrpn, pol_hooks.S), valeur 14 bits : MSB = le masque (0..63, bit 0 = T1), au-delà
 * ignoré. Dans la réception MIDI : appliqué tout de suite, jamais d'écriture en flash ici ; le sidechain le sauve
 * (sc_tick, horloge de l'interface) 0,5 s après, comme ses propres NRPN. */
void pol_midi(u32 v)
{
	v >>= 7;
	if (v > 63)
		return;
	pol_put(v);
	SC_MLAST = SC_BLK;
	SC_MDIRTY = 1;
}

/* Fin du constructeur du menu LFO Setup (pol_setup_tail, a2 = le menu), après Rst, Fde et Sph : notre ligne. Le
 * menu est construit à chaque ouverture (FUNC + LFO) : la ligne aussi. Quatre fermetures de 4 o qui gardent le
 * menu, gestionnaire générique (comme mods.c). */
void pol_menu_add(void *menu)
{
	static void *const INV[4] = { pol_label, pol_press, pol_draw, pol_change };
	fn_t f[4];
	u32 i, item;

	for (i = 0; i < 4; i++) {
		void **p = (void **)NEW(4);

		*p = menu;
		f[i].st0 = p;
		f[i].st1 = 0;
		f[i].mgr = FN_MANAGER;
		f[i].inv = INV[i];
	}
	item = NEW(0x54);
	ITEM((void *)item, &f[0], &f[1], &f[2], &f[3], -1, 8);
	APPEND(menu, (void *)item);
	for (i = 0; i < 4; i++)
		FN_DTOR(&f[i]);
}
