/* Arpégiateur étendu (notes/125), dans la charge utile du firmware sans le Syntakt (tools/gen_machines.py,
 * ARP_HOOKS ; EMPTY le compile avec ses autres sources). Il remplace le tweak « arp » (notes/32, tools/machines/arp/
 * arp.c, de Maxime / 18nelli18, MIT) aux mêmes accroches, avec le même comportement en jeu direct et en live rec, et :
 *   - le séquenceur : un trig avec retrig sur une piste dont l'arpège n'est pas OFF arpège sa note (notes de l'accord
 *     choisi, octaves) au rythme du retrig, pendant la longueur du retrig ;
 *   - Chd : un accord de la liste d'ATMOS et d'UBSAW (chords.h) appliqué à chaque note tenue (OFF : la note seule) ;
 *   - Gat : longueur de chaque note de l'arpège, de 1/8 à 8/8 de l'écart entre deux notes (8/8 : comme d'origine) ;
 *   - Lat : en jeu direct, l'arpège continue quand on lâche les touches ; les touches suivantes le remplacent ; Lat
 *     sur OFF l'arrête.
 * Réglages : octet +512 de la piste du pattern (notes/32 §4 : bits 0-2 sens, 3-4 octaves - 1 ; bit 5 : l'octet
 * d'en-tête ci-dessous est valable) et un octet par piste dans les réserves de l'en-tête du pattern (B+30642 + 29, 30,
 * 31, 36, 37, 39 ; bits 0-3 accord, 4-6 Gat (0 = 8/8), 7 Lat), recopié au chargement (arp_hdr_load). Les deux côtés
 * les lisent dans les objets du projet de l'interface, comme chord_keys (notes/42 §5) : plus de copie pour l'audio.
 *
 * MIT License, Copyright (c) 2026 Modded Cycles contributors ; d'après arp.c (Copyright (c) 2026 18nelli18, MIT).
 */
#include "../chords/chords.h"

typedef unsigned char u8;
typedef signed char s8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef int s32;

enum { M_UP, M_DOWN, M_UPDN, M_RAND, M_PLAY, M_OFF, M_COUNT };
#define MAXN 12                                   /* notes tenues par piste */
#define EXT  0x20                                 /* +512, bit 5 : octet d'en-tête valable */

/* --- événement de note (0x4005894a, 0x400548ce) --- */
#define EV_TYPE    0                              /* 0 : note */
#define EV_ONOFF   4                              /* 1 : note, 2 : fin de note */
#define EV_TRACK   8
#define EV_SRC     12                             /* 1 : séquenceur ; 2 : jeu en direct ; -1 : l'OS l'ignore */
#define EV_NOTE    28
#define EV_FLAGS   40
#define EV_LEN     52                             /* longueur de la note (trig avec F_LEN), décomptée en 0x800017b4 */
#define EV_RATE    56                             /* vitesse du retrig, 0..16 */
#define F_LEN      0x80                           /* la note a une longueur (séquenceur) */
#define F_RETRIG   0x8000
#define F_REPEAT   0x40000                        /* répétition produite par le retrig */

#define I32(p, o)  (*(volatile s32 *)((u8 *)(p) + (o)))
#define RTG(t, o)  I32(0x40a78d58 + 28 * (t), o)  /* état du retrig : +4 fin (-1 : sans fin), +20 copie rejouée */
#define CUR_SRC(t) I32(0x40fe4c9c, 4 * (t))       /* source de la note en cours de la piste */
#define CUR_NOTE(t) I32(0x40fe4cb4, 4 * (t))      /* note en cours de la piste */
#define LEN_LEFT(t) I32(0x800017b4, 4 * (t))      /* reste de la longueur de la note (fin de note à zéro) */
/* Les fonctions de l'OS rendent leurs pointeurs dans d0 (ABI de l'OS) : déclarées u32 ici, quel que soit le
 * compilateur (m68k-linux-gnu-gcc, lui, attend un pointeur rendu dans a0). */
#define OSP(T, f, ...) ((T)((u32 (*)())(f))(__VA_ARGS__))
#define NEW(n)     OSP(void *, 0x400802e0, (u32)(n))

struct trk {
	u8 held[MAXN];                                /* notes tenues, dans l'ordre de jeu */
	u8 n, last, pos;                              /* nombre ; dernière note jouée ; position (ordre de jeu, hasard) */
	s8 dir;                                       /* aller-retour : +1 monte, -1 descend */
	u8 rnote, rmode;                              /* live rec : note envoyée à l'interface ; 0 aucune, 1 avec retrig,
						         2 sans */
	u8 seq;                                       /* la liste vient d'un trig du séquenceur */
	u8 down;                                      /* touches enfoncées (Lat) */
	u32 t0;                                       /* heure de l'envoi de rnote (0x8000184c) */
};
static struct trk arpx_st[6];
static u32 seed = 0x2545f491;
static volatile u8 arpx_unlatch[6];                    /* Lat passé sur OFF dans le menu : l'arpège tenu s'arrête */
static u8 *arpx_ring;                                  /* live rec : 8 messages de 32 o pour l'interface (alloués par
						     arp_rate, côté interface) */
static u8 arpx_ring_i;

/* Octet d'en-tête de chaque piste : les réserves que l'OS ne lit ni n'écrit (chargement 0x4005b3b4 : champs 0..28 et
 * 38 ; chord_keys prend 32..35 et 40..63). */
static const u8 HDR_OFF[6] = { 29, 30, 31, 36, 37, 39 };

/* Vitesses du retrig : 1/n de mesure (960 tics de 90 000 en heure musicale, 0x40058736) */
static const u8 RATE_N[17] = { 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64, 80 };

/* ---------------------------------------------------------------------------------------------------------------
 * Réglages : les objets du projet de l'interface (singleton *0x40fe4228, tableau de 96 patterns en +5192, 732 o
 * chacun ; 0x4000c5d0 relie l'en-tête en +44 à B+30642, données en +60, et la piste t en +112 + 88 t à B + 722 t,
 * données en +128 + 88 t). Côté audio : le pattern joué (*0x40a7887c, identité en +30706), comme ck_audio_config.
 */
static u8 *pat_obj(u32 p)
{
	u8 *root = *(u8 *volatile *)0x40fe4228;

	return root && p < 96 ? root + 5192 + 732 * p : 0;
}

static u32 cfg_of(u8 *po, u32 t)                  /* +512 | octet d'en-tête << 8 ; 0 sans projet */
{
	u8 *d, *h;
	u32 c;

	if (!po || t > 5)
		return 0;
	d = *(u8 *volatile *)(po + 128 + 88 * t);
	if (!d)
		return 0;
	c = d[512];
	h = *(u8 *volatile *)(po + 60);
	if ((c & EXT) && h)
		c |= h[HDR_OFF[t]] << 8;
	return c;
}

static u32 audio_cfg(u32 t)
{
	u8 *active = *(u8 *volatile *)0x40a7887c;

	return active ? cfg_of(pat_obj(*(u32 *)(active + 30706)), t) : 0;
}

#define MODE(c)    mode_of(c)
#define OCTS(c)    ((((c) >> 3) & 3) + 1)
#define CHORD(c)   (((c) >> 8) & 15)              /* 0 OFF, 1..12 : MC_CHORD[c - 1] */
#define GATE(c)    (((c) >> 12) & 7)              /* 0 : 8/8, g : (8 - g)/8 */
#define LATCH(c)   (((c) >> 15) & 1)

static int mode_of(int c)
{
	c &= 7;
	return c < M_COUNT ? c : M_UP;
}

/* Les intervalles de l'accord, triés, sans doublon (0 seul sans accord) ; rend leur nombre */
static int chord_iv(u32 c, s8 *iv)
{
	int k = CHORD(c), m = 0, i, j;

	if (!k || k > MC_NCHORD) {
		iv[0] = 0;
		return 1;
	}
	for (i = 0; i < 4; i++) {
		s8 v = MC_CHORD[k - 1][i];

		for (j = 0; j < m && iv[j] < v; j++)
			;
		if (j < m && iv[j] == v)
			continue;
		for (int q = m; q > j; q--)
			iv[q] = iv[q - 1];
		iv[j] = v;
		m++;
	}
	return m;
}

/* La longueur d'une note de l'arpège, 0 avec Gat 8/8. Unité de 0x800017b4 : la moitié de l'heure musicale (un pas =
 * 2 700 000) ; écart entre deux répétitions de vitesse 1/N : 21 600 000 / N (mesuré, test_arpx.py). */
static s32 gate_len(u32 c, u8 *ev)
{
	u32 g = GATE(c), r = I32(ev, EV_RATE);

	if (!g)
		return 0;
	return (s32)((8 - g) * (2700000u / RATE_N[r > 16 ? 16 : r]));
}

/* La note ev va jouer : sa longueur suit Gat. Séquenceur (F_LEN) : la longueur de l'événement, que l'OS met en
 * 0x800017b4 ; jeu en direct : 0x800017b4 tout de suite (l'OS ne l'écrit pas sans F_LEN). */
static void gate(u32 t, u32 c, u8 *ev)
{
	s32 l = gate_len(c, ev);

	if (!l)
		return;
	if (I32(ev, EV_FLAGS) & F_LEN)
		I32(ev, EV_LEN) = l;
	else
		LEN_LEFT(t) = l;
}

/* ---------------------------------------------------------------------------------------------------------------
 * Côté interface
 */
static u8 *track_data(void *obj)
{
	return obj ? OSP(u8 *, (*(void ***)obj)[10], obj) : 0;
}

/* À la place de jsr 0x40016086 (Rte de la piste) quand une note est jouée : le même résultat (l'octet +514 des
 * données, 0 sans données). Alloue aussi les tampons du live rec (new est permis ici, pas sous l'interruption). */
u32 arp_rate(void *obj, u32 track)
{
	u8 *d = track_data(obj);

	(void)track;
	if (!arpx_ring)
		arpx_ring = NEW(8 * 32);
	return d ? d[514] : 0;
}

/* Live rec en cours, comme 0x4006ba76 */
static int live_rec(void)
{
	u8 *ui = *(u8 **)0x40fe4218;

	return ui && ui[359] && (*(s32 *)0x40a78874 | *(s32 *)0x40a7883c) == 1;
}

/* Un message de note pour l'interface, comme ceux de 0x4008171e et 0x4008145e (notes/32 §11) */
static void post(u32 t, u32 kind, u32 note, s32 val, u32 vel)
{
	u8 *m = arpx_ring, pos[4];
	u32 i;

	if (!m)
		return;
	m += 32 * (arpx_ring_i++ & 7);
	for (i = 0; i < 32; i += 4)
		I32(m, i) = 0;
	((void (*)(u32, s32, u8 *))0x40056178)(*(u32 *)0x8000184c, t, pos);
	m[0] = 12;
	m[7] = kind;
	m[8] = t;
	m[15] = 0x40;
	m[16] = note;
	if (kind) {
		I32(m, 20) = val;
		m[24] = 1;
	} else {
		m[17] = vel;
		m[18] = 1;
		m[19] = 0xff;
		m[20] = val;
	}
	*(short *)(m + 28) = (s8)pos[0];
	*(short *)(m + 30) = (s8)pos[1];
	((void (*)(u32, u8 *))0x40001fba)(*(u32 *)0x40149250, m);
}

/* Live rec : l'arpège joue la note v sur la piste t (-1 : il s'arrête) ; len = notes de sa suite (notes/32 §11) */
static void rec(u32 t, int v, int len, u8 *ev)
{
	struct trk *s = &arpx_st[t];
	u32 now = *(u32 *)0x8000184c;

	if (s->rmode) {
		if (s->rmode == 1 && v == s->rnote)
			return;
		post(t, 1, s->rnote, (now >> 1) - (s->t0 >> 1), 0);
		s->rmode = 0;
	}
	if (v < 0 || s->seq || !live_rec())
		return;
	s->rmode = len == 1 ? 1 : 2;
	s->rnote = v;
	s->t0 = now;
	post(t, 0, v, len == 1 ? I32(ev, 56) : -1, ev[22]);
}

/* À la place de l'envoi à l'interface du message d'une note jouée (0x40081908) : en live rec, une note avec retrig
 * sur une piste dont l'arpège n'est pas OFF n'est pas envoyée (l'arpège enregistre ses notes, rec). */
void arp_ui_post(u8 *m, u32 held)
{
	u32 t = m[8];

	if (held || (s8)m[20] < 0 || t > 5 || mode_of(audio_cfg(t)) == M_OFF || !live_rec())
		((void (*)(u8 *))0x40080bf6)(m);
}

/* ---------------------------------------------------------------------------------------------------------------
 * Côté audio
 */

/* Taille de la suite : notes tenues x notes de l'accord x octaves */
static int seq_len(struct trk *s, int m, u32 c)
{
	return s->n * m * OCTS(c);
}

/* La note d'indice p de la suite (octave, puis note tenue, puis note de l'accord) ; -1 hors de 0..127 */
static int note_at(struct trk *s, const s8 *iv, int m, int p)
{
	int nm = s->n * m, v;

	v = s->held[(p % nm) / m] + iv[p % m] + 12 * (p / nm);
	return v < 0 || v > 127 ? -1 : v;
}

/* Plus petite (up) ou plus grande (!up) note de la suite strictement au-delà de ref ; -1 s'il n'y en a pas */
static int beyond(struct trk *s, const s8 *iv, int m, int len, int ref, int up)
{
	int i, v, best = -1;

	for (i = 0; i < len; i++) {
		v = note_at(s, iv, m, i);
		if (v >= 0 && (up ? v > ref && (best < 0 || v < best) : v < ref && v > best))
			best = v;
	}
	return best;
}

/* La 1re note de la suite pour la note jouée n : la note jouée elle-même (le retrig d'origine démarre avec elle) */
static void start(struct trk *s, u32 n, int seq)
{
	s->last = n;
	s->dir = 1;
	s->pos = 0;
	s->held[0] = n;
	s->n = 1;
	s->seq = seq;
}

/* Arrêt d'un arpège tenu (Lat) : le retrig sans fin s'arrête (comme 0x400588c8) */
static void stop_rtg(u32 t)
{
	if (RTG(t, 4) < 0)
		((void (*)(u32))0x40058530)(0x40a78d58 + 28 * t);
}

void arp_filter(u8 *ev)
{
	u32 t = I32(ev, EV_TRACK), n, i, c;
	s32 src = I32(ev, EV_SRC);
	struct trk *s;

	if (I32(ev, EV_TYPE) != 0 || t > 5 || (src != 1 && src != 2))
		return;
	s = &arpx_st[t];
	if (!RTG(t, 4) || !RTG(t, 20)) {              /* plus de retrig sur la piste : liste périmée */
		s->n = 0;
		s->seq = 0;
	}
	if (!s->n)
		rec(t, -1, 0, ev);                        /* plus d'arpège : sa dernière note enregistrée se termine */
	c = audio_cfg(t);
	n = I32(ev, EV_NOTE);
	if (src == 1) {                               /* séquenceur */
		if (I32(ev, EV_ONOFF) != 1 || (I32(ev, EV_FLAGS) & F_REPEAT) || n > 127 || CUR_SRC(t) > 1)
			return;                               /* (une note en direct tient la piste : l'OS l'ignore) */
		if (!(I32(ev, EV_FLAGS) & F_RETRIG) || mode_of(c) == M_OFF) {
			if (s->seq)
				s->n = 0;                         /* l'OS arrête le retrig ou le remplace */
			return;
		}
		start(s, n, 1);
		gate(t, c, ev);
		return;
	}
	if (I32(ev, EV_ONOFF) == 1) {
		if ((I32(ev, EV_FLAGS) & (F_RETRIG | F_REPEAT)) != F_RETRIG || n > 127)
			return;
		if (mode_of(c) == M_OFF) {                /* sens OFF : le retrig d'origine */
			s->n = 0;
			return;
		}
		if (!s->n || s->seq) {                    /* 1re note : le retrig d'origine démarre avec elle */
			s8 iv[4];

			start(s, n, 0);
			s->down = 1;
			arpx_unlatch[t] = 0;
			gate(t, c, ev);
			rec(t, n, chord_iv(c, iv) * OCTS(c), ev);
			return;
		}
		I32(ev, EV_SRC) = -1;                     /* l'arpège tourne : la note y entre, le rythme continue */
		if (!s->down) {                           /* Lat : nouvelles touches après les avoir toutes lâchées */
			s->n = 0;
			s->pos = 0;
		}
		if (s->down < 255)
			s->down++;
		for (i = 0; i < s->n; i++)
			if (s->held[i] == n)
				return;
		if (s->n < MAXN)
			s->held[s->n++] = n;
		return;
	}
	if (s->seq)                                   /* fin de note : seulement en direct */
		return;
	if (s->down)
		s->down--;
	if (LATCH(c) && s->n) {                       /* Lat : les notes restent */
		I32(ev, EV_SRC) = -1;
		return;
	}
	for (i = 0; i < s->n; i++)                    /* retirée de la liste */
		if (s->held[i] == n) {
			for (s->n--; i < s->n; i++)
				s->held[i] = s->held[i + 1];
			if (s->n && s->down)
				I32(ev, EV_SRC) = -1;             /* d'autres notes restent tenues : on continue */
			else {                                /* la dernière (ou plus aucune touche, après Lat) */
				s->n = 0;
				I32(ev, EV_NOTE) = CUR_NOTE(t);   /* fin de la note en cours, l'OS arrête tout */
				stop_rtg(t);                      /* (même si Gat a déjà fini la note : source effacée) */
				rec(t, -1, 0, ev);
			}
			return;
		}
	if (s->n && !s->down) {                       /* une touche hors de la liste, plus aucune tenue (après Lat) */
		s->n = 0;
		I32(ev, EV_NOTE) = CUR_NOTE(t);
		stop_rtg(t);
		rec(t, -1, 0, ev);
	}
}

/* À la place de jsr 0x40091f20(copie, événement gardé) dans le traitement d'une répétition (0x40058736) */
void arp_copy(u8 *dst, u8 *src)
{
	u32 t, p, c;
	int mode, v, up, m, len;
	s8 iv[4];
	struct trk *s;

	((void (*)(u8 *, u8 *))0x40091f20)(dst, src);
	t = I32(dst, EV_TRACK);
	if (t > 5 || !arpx_st[t].n)
		return;
	s = &arpx_st[t];
	c = audio_cfg(t);
	mode = mode_of(c);
	if (mode == M_OFF)
		return;
	if (!s->seq && arpx_unlatch[t] && !s->down) {      /* Lat passé sur OFF, aucune touche : l'arpège tenu s'arrête */
		arpx_unlatch[t] = 0;
		s->n = 0;
		stop_rtg(t);
		I32(dst, EV_ONOFF) = 2;                   /* cette répétition devient la fin de la note en cours */
		I32(dst, EV_NOTE) = CUR_NOTE(t);
		rec(t, -1, 0, dst);
		return;
	}
	m = chord_iv(c, iv);
	len = seq_len(s, m, c);
	if (mode >= M_RAND) {                         /* hasard, ordre de jeu : par position */
		if (mode == M_RAND) {
			seed = seed * 1103515245 + 12345;
			p = (seed >> 16) % len;
			if (len > 1 && p == s->pos)           /* pas deux fois la même de suite */
				p = (p + 1) % len;
		} else
			p = (s->pos + 1) % len;
		s->pos = p;
		v = note_at(s, iv, m, p);
		if (v < 0)
			v = s->last;
	} else {                                      /* montant, descendant, aller-retour : d'après la dernière note */
		up = mode == M_UPDN ? s->dir > 0 : mode == M_UP;
		v = beyond(s, iv, m, len, s->last, up);
		if (v < 0 && mode == M_UPDN) {            /* au bout : demi-tour, sans rejouer la note du bout */
			s->dir = -s->dir;
			up = !up;
			v = beyond(s, iv, m, len, s->last, up);
		}
		if (v < 0 && mode != M_UPDN)              /* au bout : on repart de l'autre bout */
			v = beyond(s, iv, m, len, up ? -1 : 128, up);
		if (v < 0)
			v = s->last;
	}
	s->last = v;
	I32(dst, EV_NOTE) = v;
	gate(t, c, dst);
	rec(t, v, len, dst);
}

/* Chargement d'un pattern (0x4005b3b4, accroche 0x4005b4b0) : l'OS ne recopie pas les réserves de l'en-tête ; nos
 * six octets, oui (B <- A). */
void arp_hdr_load(u8 *b, const u8 *a)
{
	int t;

	for (t = 0; t < 6; t++)
		b[HDR_OFF[t]] = a[HDR_OFF[t]];
}

/* ---------------------------------------------------------------------------------------------------------------
 * Menu FUNC + RETRIG (notes/32 §9) : cinq lignes de plus, Arp, Oct, Chd, Gat, Lat. La fermeture de chaque
 * std::function (gestionnaire 0x4002cf00 de l'OS, 4 o) garde le libellé, le menu, ou le numéro de la ligne.
 */
typedef struct {
	void *st0, *st1;
	u32 mgr;
	void *inv;
} fn_t;

#define APP()        OSP(void *, 0x400cf866, )
#define TRACK_OBJ()  OSP(void *, 0x4000f23e, APP())
#define SEL_TRACK()  OSP(u32, 0x40012412, OSP(void *, 0x4000eb90, APP()))
#define NROW 5

extern char arpx_item_label[];                         /* arpx_hooks.S */
static const char *const MODE_NAME[M_COUNT] = { "UP", "DOWN", "UPDN", "RAND", "PLAY", "OFF" };
static const char *const CHORD_NAME[MC_NCHORD + 1] = { "OFF", "OCT", "5TH", "MIN", "MI7", "MI9", "M11", "SU2", "SU4",
						       "MAJ", "MA7", "DRK", "CLU" };
static const char *const GATE_NAME[8] = { "8/8", "7/8", "6/8", "5/8", "4/8", "3/8", "2/8", "1/8" };
static const char *const ONOFF[2] = { "OFF", "ON" };

/* Données de la piste sélectionnée et en-tête de son pattern (sélectionné), comme Rte et Len (0x4001611a) */
static u8 *ui_track(void **objp, u8 **hp, void **hobjp, u32 *tp)
{
	void *obj = TRACK_OBJ();
	u8 *po = OSP(u8 *, 0x4000f208, APP());

	*objp = obj;
	*hobjp = po ? po + 44 : 0;
	*hp = po ? *(u8 **)(po + 60) : 0;
	*tp = SEL_TRACK();
	return track_data(obj);
}

static int row_value(u32 c, u32 k)
{
	switch (k) {
	case 0: return mode_of(c);
	case 1: return OCTS(c);
	case 2: return CHORD(c) > MC_NCHORD ? 0 : CHORD(c);
	case 3: return GATE(c);
	default: return LATCH(c);
	}
}

/* L'affichage de la valeur, comme 0x4002d768 */
void arpx_item_draw(u32 **functor, u32 a, u32 canvas, u8 *item, u32 b)
{
	void *obj, *hobj;
	u8 *h, *d;
	u32 t, k = **functor, c = 0, buf[2];
	const char *txt;
	int v;

	d = ui_track(&obj, &h, &hobj, &t);
	if (d && t < 6) {
		c = d[512];
		if ((c & EXT) && h)
			c |= h[HDR_OFF[t]] << 8;
	}
	(void)a;
	v = row_value(c, k);
	((void (*)(u32 *, u32))0x40072260)(buf, 0x40140ab0);
	if (k == 1)
		((void (*)(u32, u32 *, u8 *, u32, u32, u32, int))0x40071a04)(canvas, buf, item + 24, b, 4, 0x40126f6e, v);
	else {
		txt = k == 0 ? MODE_NAME[v] : k == 2 ? CHORD_NAME[v] : k == 3 ? GATE_NAME[v] : ONOFF[v];
		((void (*)(u32, u32 *, u8 *, u32, u32, u32, const char *))0x40071a04)(canvas, buf, item + 24, b, 4,
										      0x40124b58, txt);
	}
	((void (*)(u32 *))0x40072080)(buf);
}

/* Écrit la ligne k (valeur v, bornée, comme row_value) de la piste t : obj l'objet de la piste, d ses données, h les
 * données de l'en-tête, hobj son objet ; puis « réglage de piste modifié », comme 0x4001614a (et l'en-tête, comme
 * A.On, 0x4000cd2a, pour Chd, Gat, Lat). Rend la valeur écrite, -1 si rien. Tâche de l'interface seulement. */
static int arp_put(void *obj, u8 *d, u8 *h, void *hobj, u32 t, u32 k, int v)
{
	u32 tag = 0x400ff5ac;
	int c, x, lo = k == 1 ? 1 : 0, hi = k == 0 ? M_OFF : k == 1 ? 4 : k == 2 ? MC_NCHORD : k == 3 ? 7 : 1;

	if (!d || t > 5 || k >= NROW)
		return -1;
	if (v < lo)
		v = lo;
	if (v > hi)
		v = hi;
	c = d[512];
	x = (c & EXT) && h ? h[HDR_OFF[t]] : 0;
	if (k == 0)
		c = (c & ~7) | v;
	else if (k == 1)
		c = (c & ~(3 << 3)) | (v - 1) << 3;
	else {
		if (!h)
			return -1;
		if (k == 2)
			x = (x & ~15) | v;
		else if (k == 3)
			x = (x & ~(7 << 4)) | v << 4;
		else {
			if (!v && (x & 0x80))
				arpx_unlatch[t] = 1;                   /* Lat sur OFF : l'arpège tenu s'arrêtera */
			x = (x & ~0x80) | v << 7;
		}
		c |= EXT;
		h[HDR_OFF[t]] = x;
		if (hobj)
			((void (*)(void *, u32))(*(u32 **)hobj)[4])(hobj, 0);
	}
	d[512] = c;
	if (obj)
		((void (*)(void *, u32 *))(*(void ***)obj)[4])(obj, &tag);
	return v;
}

/* Le changement de valeur, comme 0x4002d4f4 */
void arpx_item_change(u32 **functor, u32 a, s32 delta)
{
	void *obj, *hobj;
	u8 *h, *d;
	u32 t, k = **functor;

	(void)a;
	d = ui_track(&obj, &h, &hobj, &t);
	if (!d || t > 5)
		return;
	if (k == 3)
		delta = -delta;                           /* Gat : vers la droite = plus long */
	arp_put(obj, d, h, hobj, t, k, row_value(d[512] | ((d[512] & EXT) && h ? h[HDR_OFF[t]] : 0) << 8, k) + delta);
}

/* ---------------------------------------------------------------------------------------------------------------
 * Le greffon (notes/125 §9) : NRPN du canal FX 1:74..1:78 (202..206) = Arp, Oct, Chd, Gat, Lat ; valeur sur le CC 6
 * seul (MSB) = piste << 4 | v, v comme le menu : Arp 0..5 (UP DOWN UPDN RAND PLAY OFF), Oct 0..3 (octaves - 1), Chd
 * 0..12, Gat 0..7 (1/8..8/8), Lat 0..1. 1:79 (207), ou 1:62 (190, « tout renvoyer » des samples) : renvoyer tout.
 * Reçus par pol_nrpn -> smp_nrpn (réception MIDI : on note seulement) ; appliqués et renvoyés par arp_tick (tâche de
 * l'interface, smp_tick) sur le pattern de l'interface. Le firmware envoie les mêmes NRPN quand une valeur change (menu,
 * autre pattern), une piste par tick ; pas d'écho de ce qu'il vient de recevoir.
 */
static volatile u8 nr_val[6][NROW];
static volatile u8 nr_pend[6];                         /* bit k : nr_val[t][k] à appliquer */
static volatile u8 nr_all;
static u8 nr_sent[6][NROW], nr_known;                  /* bit t : nr_sent[t] valable */

s32 arp_nrpn(u32 n, u32 v)
{
	u32 m = v >> 7 & 0x7f, t = m >> 4;

	if (n == 190 || n == 207)
		nr_all = 1;
	else if (n >= 202 && n <= 206 && t < 6) {
		nr_val[t][n - 202] = (u8)(m & 15);
		nr_pend[t] |= (u8)(1 << (n - 202));
	}
	return 0;
}

static int nr_to_row(u32 k, int v)                     /* valeur du NRPN -> valeur de row_value */
{
	return k == 1 ? v + 1 : k == 3 ? 7 - v : v;
}

static int row_to_nr(u32 k, int v)                     /* et retour */
{
	return k == 1 ? v - 1 : k == 3 ? 7 - v : v;
}

static u32 nr_fx_ch(void)                              /* le canal FX, comme fx_ch de smp.c ; 16 : OFF */
{
	u32 m = OSP(u32, 0x4000eb90, APP());
	volatile u32 *dd = (volatile u32 *)((u32 (**)(u32))*(volatile u32 *)m)[10](m);

	return dd ? dd[30] : 16;
}

static int nr_send(u32 ch, u32 n, u32 v)
{
	return (u8)OSP(u32, 0x40082800, ch, 99, 1) && (u8)OSP(u32, 0x40082800, ch, 98, n & 0x7f)
		&& (u8)OSP(u32, 0x40082800, ch, 6, v & 0x7f);
}

void arp_tick(void)
{
	u8 *po = OSP(u8 *, 0x4000f208, APP()), *h, *d;
	u32 t, k, ch, c;

	if (!po)
		return;
	h = *(u8 *volatile *)(po + 60);
	for (t = 0; t < 6; t++) {
		u32 p = nr_pend[t];

		if (!p)
			continue;
		nr_pend[t] = 0;
		d = *(u8 *volatile *)(po + 128 + 88 * t);
		for (k = 0; k < NROW; k++)
			if (p >> k & 1 && arp_put(po + 112 + 88 * t, d, h, po + 44, t, k, nr_to_row(k, nr_val[t][k])) >= 0)
				nr_sent[t][k] = nr_val[t][k];          /* pas d'écho ; une valeur bornée est renvoyée */
	}
	ch = nr_fx_ch();
	if (ch > 15)
		return;
	if (nr_all) {
		nr_all = 0;
		nr_known = 0;
	}
	for (t = 0; t < 6; t++) {
		u8 now[NROW];

		c = cfg_of(po, t);
		for (k = 0; k < NROW; k++)
			now[k] = (u8)row_to_nr(k, row_value(c, k));
		if (nr_known >> t & 1) {
			for (k = 0; k < NROW && now[k] == nr_sent[t][k]; k++)
				;
			if (k == NROW)
				continue;
		}
		for (k = 0; k < NROW; k++)
			if (!nr_send(ch, 202 + k, t << 4 | now[k]))
				return;                                /* refusé : retenté au tick suivant */
		for (k = 0; k < NROW; k++)
			nr_sent[t][k] = now[k];
		nr_known |= (u8)(1 << t);
		return;                                        /* une piste par tick */
	}
}

/* Fin du constructeur de RetrigPadsMenuView (0x4002d138) : nos lignes, construites comme Len, ajoutées au menu */
void arp_menu_add(void *view)
{
	static const char *const LABEL[NROW] = { "Arp", "Oct", "Chd", "Gat", "Lat" };
	static void *const INV[4] = { arpx_item_label, (void *)0x4002ccd0, arpx_item_draw, arpx_item_change };
	u32 k, i;

	for (k = 0; k < NROW; k++) {
		fn_t f[4];
		void *item;

		for (i = 0; i < 4; i++) {
			u32 *p = NEW(4);

			*p = i == 0 ? (u32)LABEL[k] : i == 1 ? (u32)view : k;
			f[i].st0 = p;
			f[i].st1 = 0;
			f[i].mgr = 0x4002cf00;
			f[i].inv = INV[i];
		}
		item = NEW(0x54);
		((void (*)(void *, fn_t *, fn_t *, fn_t *, fn_t *, s32, s32))0x400734b0)(item, &f[0], &f[1], &f[2],
											 &f[3], -1, 8);
		((void (*)(void *, void *))0x40072ce6)(view, item);
		for (i = 0; i < 4; i++)
			((void (*)(fn_t *))0x400cf044)(&f[i]);
	}
}
