/* Sidechain (notes/81 §2) : une piste source (T1..T6) fait baisser le volume des pistes choisies à chacun de ses
 * trigs, avec une enveloppe attaque / maintien / relâchement, puis le niveau revient. Écrit ici, rien de repris
 * (le firmware d'AveyCole n'a ni source ni licence).
 *
 * Son : sc_run(trig) à chaque bloc de 32 trames, après le filtre de piste et avant le mixeur (sc_post,
 * sc_hooks.S), sur les tampons mono des six pistes (0x80001858 + 128 t, 32 x int32). trig : le masque des trigs du
 * bloc (bit t = piste t), celui que reçoit la boucle des voix. Calcul entier (pas d'EMAC : son état est celui des
 * voix et du filtre) ; le gain passe en rampe sur les 32 trames, de celui du bloc précédent à celui de ce bloc.
 * Source sur OFF et aucune piste encore baissée : rien n'est calculé.
 *
 * Réglages : octets 1..6 de l'enregistrement de Mod Settings (0x404e9b80, mods.c : « MODS », version, octets de
 * réglage, somme), valeur + 1 (0 = défaut), sauvés avec les réglages de la machine. Page SETTINGS › CONFIG › Mods :
 * onze lignes ajoutées après USB Audio (sc_menu_add). MIDI : NRPN 1:50..1:55 sur le canal FX (sc_midi, à côté de
 * 1:47 de Mod Settings), sauvés 0,5 s après le dernier changement par l'horloge de l'interface (sc_tick).
 */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef int s32;

#define NOINLINE __attribute__((noinline))         /* une fonction par masque : chacune tient en 104..192 o */

/* -D PAGE_H : page_h de Mod Settings (pointeur partagé vers sa page, + 56), tools/gen_sidechain.py */

typedef struct {                              /* std::function de l'OS : stockage, gestionnaire, appel */
	void *st0, *st1;
	u32 mgr;
	void *inv;
} fn_t;

/* fonctions de l'OS qui rendent un pointeur : déclarées en u32 (d0, quel que soit le compilateur) */
#define NEW(n)        ((u32 (*)(u32))0x400802e0)(n)
#define ITEM          ((void (*)(void *, fn_t *, fn_t *, fn_t *, fn_t *, s32, s32))0x400734b0)
#define APPEND        ((void (*)(void *, void *))0x40072ce6)
#define FN_DTOR       ((void (*)(fn_t *))0x400cf044)
#define FN_MANAGER    0x4002cf00              /* gestionnaire d'une fermeture de 4 o */
#define EDITING       ((u32 (*)(void *))0x400732f8)          /* item + 80 : en édition (la molette change la valeur) */
#define SET_EDITING   ((void (*)(void *, u32))0x400732ec)
#define VIEW_REDRAW   ((void (*)(u32))0x40076082)
#define VALUE_TEXT    ((void (*)(void *, u32, s32, s32, u32, u32, u32, const char *, ...))0x40071c10)
#define SAVE_SETTINGS ((void (*)(void))0x400449b8)

void sc_label(void);                          /* sc_hooks.S */

/* --- réglages --- */
#define REC     ((volatile u8 *)0x404e9b80)
#define MAGIC   0x4d4f4453                    /* « MODS » */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1 };
enum { K_SRC = 1, K_DUCK = 2 };               /* puis K_DEPTH, K_ATK, K_HOLD, K_REL = 3..6 */
enum { ROWS = 11, VALUES = 5 };               /* lignes : 5 valeurs (source, profondeur, A, H, R), 6 pistes */

static const u8 KEY[VALUES] = { K_SRC, 3, 4, 5, 6 };
static const u8 COUNT[VALUES] = { 7, 21, 7, 6, 14 };
static const u8 DEFAULT[VALUES] = { 0, 16, 1, 2, 6 };          /* OFF, 80 %, 1 ms, 20 ms, 150 ms */
static const u16 ATK_MS[7] = { 0, 1, 2, 5, 10, 20, 50 };
static const u16 HOLD_MS[6] = { 0, 10, 20, 40, 80, 160 };
static const u16 REL_MS[14] = { 10, 20, 30, 50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 800 };
#define UNIT       65536                                      /* gain 1.0, enveloppe pleine : Q16 */
#define BLOCKS(ms) ((ms) * 3 / 2)                             /* 1 500 blocs par seconde */
#define STEP(ms)   (BLOCKS(ms) ? UNIT / BLOCKS(ms) : UNIT)    /* pas de l'enveloppe par bloc */
static const u32 ATK_STEP[7] = { STEP(0), STEP(1), STEP(2), STEP(5), STEP(10), STEP(20), STEP(50) };
static const u32 REL_STEP[14] = { STEP(10), STEP(20), STEP(30), STEP(50), STEP(75), STEP(100), STEP(150), STEP(200),
				  STEP(250), STEP(300), STEP(400), STEP(500), STEP(600), STEP(800) };

static u8 rec_sum(void)
{
	u8 s = 0x5a;
	u32 i;

	for (i = R_VER; i < R_CHK; i++)
		s += REC[i];
	return s;
}

static u32 rec_ok(void)
{
	return *(volatile u32 *)REC == MAGIC && REC[R_CHK] == rec_sum();
}

/* Valeur de la ligne r (0..4) : l'index dans sa liste ; hors liste ou sans enregistrement, son défaut. */
static u32 sc_value(u32 r)
{
	u32 v = rec_ok() ? REC[R_SET + KEY[r]] : 0;

	return v && v <= COUNT[r] ? v - 1 : DEFAULT[r];
}

static u32 sc_ducked(void)                    /* pistes à baisser, bit t = piste t ; défaut : toutes */
{
	u32 v = rec_ok() ? REC[R_SET + K_DUCK] : 0;

	return v && v <= 64 ? v - 1 : 0x3f;
}

/* Comme mods_put (mods.c), sans sauver : l'enregistrement remis d'aplomb s'il ne l'est pas, la somme refaite. */
static void sc_put(u32 k, u32 v)
{
	u32 i;

	if (!rec_ok()) {
		*(volatile u32 *)REC = MAGIC;
		REC[R_VER] = VERSION;
		for (i = 0; i < R_N; i++)
			REC[R_SET + i] = 0;
	}
	REC[R_SET + k] = v + 1;
	REC[R_CHK] = rec_sum();
}

/* --- son --- */
#define BUF     ((volatile s32 *)0x80001858)

static struct {
	u32 env;                              /* enveloppe, Q16 (0..65536) */
	u32 depth_q;                          /* profondeur, Q12 (4096 = 100 %) */
	u32 atk_step, rel_step;               /* pas de l'enveloppe par bloc, Q16 */
	u32 att[6];                           /* baisse appliquée au dernier bloc, Q16 (0 = gain 1) */
	u16 hold_n, cnt;                      /* maintien, en blocs */
	u8 src;                               /* 0 = OFF, 1..6 = piste source */
	u8 duck;                              /* pistes à baisser (la source jamais) */
	u8 loaded;                            /* réglages lus d'un enregistrement valide */
	u8 stage;                             /* 0 repos, 1 attaque, 2 maintien, 3 relâchement */
	u8 tick;
	u8 dirty;                             /* menu : changé depuis la dernière sauvegarde */
	u8 added;                             /* menu : lignes ajoutées */
	u8 mdirty;                            /* MIDI : changé, pas encore sauvé */
	u16 blk;                              /* blocs audio, pour attendre 0,5 s après le dernier changement MIDI */
	u16 mlast;
	u8 trk;                               /* piste envoyée par CC 119, + 1, et canal FX << 3 ; 0 = rien encore */
} S;

/* L'état par un registre d'adresse (d16(An)) plutôt qu'en adresses absolues : du code plus court, chaque fonction
 * tient dans un masque. */
#define STATE(s) typeof(&S) s = &S; __asm__("" : "+a"(s))

void sc_load(void)
{
	STATE(s);

	s->loaded = rec_ok();
	s->src = sc_value(0);
	s->duck = sc_ducked();
	s->depth_q = sc_value(1) * 1024 / 5;              /* 5 % par pas */
	s->atk_step = ATK_STEP[sc_value(2)];
	s->hold_n = BLOCKS(HOLD_MS[sc_value(3)]);
	s->rel_step = REL_STEP[sc_value(4)];
}

/* x * g / 65536 sur toute la plage de x (g <= 65536) : deux produits 16 x 17 bits. */
static s32 gain(s32 x, u32 g)
{
	return (x >> 16) * (s32)g + (s32)(((u32)x & 0xffff) * g >> 16);
}

/* Les 32 trames de la piste p, gain de UNIT - a0 à UNIT - a1 en rampe ; la dernière exactement à UNIT - a1. */
NOINLINE static void sc_track(volatile s32 *p, s32 a0, s32 a1)
{
	s32 step = (a0 - a1) >> 5;
	u32 g = UNIT - a0;
	u32 i;

	for (i = 0; i < 31; i++) {
		g += step;
		p[i] = gain(p[i], g);
	}
	p[31] = gain(p[31], UNIT - a1);
}

NOINLINE static void sc_env(u32 trig)
{
	STATE(s);

	s->blk++;
	if (s->src && (trig >> (s->src - 1) & 1)) {   /* un trig de la source : l'attaque repart du niveau atteint */
		s->stage = 1;
		s->cnt = s->hold_n;
	}
	switch (s->stage) {
	case 1:
		s->env += s->atk_step;
		if (s->env >= UNIT) {
			s->env = UNIT;
			s->stage = 2;
		}
		break;
	case 2:
		if (s->cnt)
			s->cnt--;
		else
			s->stage = 3;
		break;
	case 3:
		if (s->env > s->rel_step) {
			s->env -= s->rel_step;
		} else {
			s->env = 0;
			s->stage = 0;
		}
		break;
	}
}

void sc_run(u32 trig)
{
	STATE(s);
	u32 t, mask, a;

	if (!s->loaded && !(s->tick++ & 63))        /* jusqu'au chargement des réglages au démarrage, puis par le menu */
		sc_load();
	sc_env(trig);
	mask = s->src ? s->duck & ~(1u << (s->src - 1)) : 0;
	a = s->env * s->depth_q >> 12;
	for (t = 0; t < 6; t++) {
		u32 goal = mask >> t & 1 ? a : 0;

		if (goal | s->att[t]) {
			sc_track(BUF + 32 * t, s->att[t], goal);
			s->att[t] = goal;
		}
	}
}

/* --- menu --- */
const char *const sc_labels[ROWS] = {           /* sc_label (sc_hooks.S) */
	"SC Src", "SC Amt", "SC Atk", "SC Hold", "SC Rel",            /* 7 caractères au plus : à 8, les    */
	"Duck T1", "Duck T2", "Duck T3", "Duck T4", "Duck T5", "Duck T6",  /* flèches les touchent (notes/102)  */
};

static u32 sc_row(void **st)
{
	return **(u32 **)st;
}

static void sc_save(void)
{
	STATE(s);
	SAVE_SETTINGS();                          /* comme l'OS après chaque réglage (0x40044e74) */
	s->dirty = 0;
	s->mdirty = 0;
}

/* NRPN 1:50..1:55 (n = 178..183) sur le canal FX, valeur 14 bits (MSB = v >> 7) : 1:50 SC Src (0 OFF, 1..6),
 * 1:51 pistes baissées (masque 0..63, bit 0 = T1), 1:52 profondeur en % (0..100, par 5), 1:53 attaque, 1:54
 * maintien, 1:55 relâchement (index dans leur liste). Hors plage : ignoré. Appelé par sc_nrpn dans la réception
 * MIDI : réglage appliqué tout de suite, sauvé plus tard par sc_tick (jamais d'écriture en flash ici). */
void sc_midi(u32 i, u32 v)
{
	static const u8 KEYS[6] = { K_SRC, K_DUCK, 3, 4, 5, 6 };
	static const u8 MAX[6] = { 6, 63, 100, 6, 5, 13 };
	STATE(s);

	v >>= 7;
	if (v > MAX[i])
		return;
	if (i == 2)
		v /= 5;
	sc_put(KEYS[i], v);
	sc_load();
	s->mlast = s->blk;
	s->mdirty = 1;
}

/* Piste sélectionnée vers le plug-in (notes/81 §2.7) : CC 119 = piste (0..5 = T1..T6) sur le canal FX, quand la
 * piste ou le canal FX change. Objet des réglages : m = 0x4000eb90(0x400cf866()), ses données d = vt[10](m) (nulles
 * tant qu'aucun projet n'est chargé : rien) ; d[1] la piste sélectionnée (comme 0x40012412, notes/32), d[24 + k] le
 * canal MIDI de la piste k, k = 6 le canal FX (comme 0x40012e82(m, 6) dans l'envoi des paramètres FX, 0x4000ba08).
 * Envoi par 0x40082800(canal, CC, valeur), celui des paramètres : sorties MIDI réglées (DIN, USB) ; rend 0 sans rien
 * envoyer si le canal est OFF (> 15) ou le MIDI pas prêt : réessayé au tick suivant. */
#define OS_APP     ((u32 (*)(void))0x400cf866)
#define OS_MIDI    ((u32 (*)(u32))0x4000eb90)
#define OS_CC      ((u32 (*)(u32, u32, u32))0x40082800)

NOINLINE static void sc_trk(void)
{
	STATE(s);
	u32 m = OS_MIDI(OS_APP()), t, ch, k;
	volatile u32 *d = (volatile u32 *)((u32 (**)(u32))*(volatile u32 *)m)[10](m);

	if (!d)
		return;
	t = d[1];
	ch = d[30];
	k = (t + 1) | ch << 3;
	if (t < 6 && (u8)k != s->trk && (u8)OS_CC(ch, 119, t))
		s->trk = k;
}

/* Horloge de l'interface (cm_mods du moniteur CPU, IPL 0) : mods_tick de Mod Settings, la sauvegarde d'un
 * changement MIDI, 750 blocs (0,5 s) après le dernier, puis la piste sélectionnée (CC 119). */
void sc_tick(void)
{
	STATE(s);

	((void (*)(void))MODS_TICK)();
	if (s->mdirty && (u16)(s->blk - s->mlast) > 750)
		sc_save();
	sc_trk();
}

static void sc_redraw(void)
{
	VIEW_REDRAW(*(volatile u32 *)PAGE_H);    /* la vue de la page (page + 56) */
}

/* LEVEL/DATA : lignes de valeur, entrer / sortir de l'édition (sauvé en sortant) ; lignes de piste, ON / OFF. */
void sc_press(void **st, void *item)
{
	STATE(s);
	u32 r = sc_row(st);

	if (r < VALUES) {
		u32 on = EDITING(item) & 0xff;

		SET_EDITING(item, !on);
		if (on && s->dirty)
			sc_save();
	} else if (r - VALUES + 1 != s->src) {
		sc_put(K_DUCK, sc_ducked() ^ 1u << (r - VALUES));
		sc_load();
		sc_save();
	}
	sc_redraw();
}

/* Molette en édition : la valeur suivante ou précédente, bornée, affichée tout de suite. */
void sc_change(void **st, void *item, s32 delta)
{
	STATE(s);
	u32 r = sc_row(st);
	s32 v;

	(void)item;
	if (r >= VALUES)
		return;
	v = (s32)sc_value(r) + delta;
	if (v < 0)
		v = 0;
	if (v >= COUNT[r])
		v = COUNT[r] - 1;
	sc_put(KEY[r], v);
	sc_load();
	s->dirty = 1;
	sc_redraw();                          /* la page ne se redessine pas seule : nos valeurs ne sont pas celles de l'OS */
}

/* Texte de la ligne r : un format, et sa valeur dans *v. */
NOINLINE static const char *sc_text(u32 r, u32 *v)
{
	u32 x = r < VALUES ? sc_value(r) : 0;

	switch (r) {
	case 0:
		*v = x;
		return x ? "T%d" : "OFF";
	case 1:
		x *= 5;
		break;
	case 2:
		x = ATK_MS[x];
		break;
	case 3:
		x = HOLD_MS[x];
		break;
	case 4:
		x = REL_MS[x];
		break;
	default:
		return r - VALUES + 1 == sc_value(0) ? "SRC" : sc_ducked() >> (r - VALUES) & 1 ? "ON" : "OFF";
	}
	*v = x;
	return "%d";
}

void sc_draw(void **st, void *item, void *canvas, s32 x, s32 y)
{
	u32 v = 0;
	const char *fmt = sc_text(sc_row(st), &v);

	VALUE_TEXT(canvas, 0x401429ec, x, y - 12, 1, EDITING(item) & 0xff, 0x401301e6, fmt, v);
}

/* Une ligne : libellé, appui, valeur, molette ; chacun avec une fermeture de 4 o (comme mods.c) qui garde le numéro
 * de la ligne. */
NOINLINE static void sc_item(void *view, u32 r)
{
	static void *const INV[4] = { sc_label, sc_press, sc_draw, sc_change };
	fn_t f[4];
	u32 i, item;

	for (i = 0; i < 4; i++) {
		u32 *p = (u32 *)NEW(4);

		*p = r;
		f[i].st0 = p;
		f[i].st1 = 0;
		f[i].mgr = FN_MANAGER;
		f[i].inv = INV[i];
	}
	item = NEW(0x54);
	ITEM((void *)item, &f[0], &f[1], &f[2], &f[3], -1, 8);
	APPEND(view, (void *)item);
	for (i = 0; i < 4; i++)
		FN_DTOR(&f[i]);
}

/* Fin du constructeur du Config Menu, après mods_menu_add (sc_cfg_tail) : les lignes, une fois, dans la page. */
void sc_menu_add(void)
{
	STATE(s);
	u32 h = *(volatile u32 *)PAGE_H, r;

	if (s->added || !h)
		return;
	for (r = 0; r < ROWS; r++)
		sc_item((void *)(h - 56), r);
	s->added = 1;
}
