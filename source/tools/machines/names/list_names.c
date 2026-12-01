/*
 * Noms sur les potards qui parcourent une liste (demande de m_reilly du 24/10/2026, notes/73) : la fenêtre de valeur
 * montre trois caractères au lieu du numéro, comme le SHAPE de MACRO (macro_names.c). Chaque descripteur
 * reçoit son propre objet d'interface, une copie de celui du SHAPE de SNARE avec sa fonction de texte ; state_at et
 * state_connect (nos détours, dictionnaire ui) y envoient ces seuls descripteurs.
 *
 *   LN_606 : SHAPE du 606 (voix)              BD SD LT HT CH OH CY
 *   LN_909 : SHAPE de « 909 » (voix)          LT MT HT RIM CLP CH OH RD CR (SD en plus dans la version publique)
 *   LN_707 : SHAPE du 707 (partie)            CB TB CP RS CR RD (demande de m_reilly du 19/11/2026, notes/120)
 *   LN_UB  : SWEEP d'UBSAW (accord)           OFF puis les accords d'ATMOS (chords.h, 19/11/2026, notes/123)
 *   LN_SM  : SWEEP de SMP (lecture)           FWD REV LOP PNG SLD SLR (SLD le 17/11/2026, notes/115 ; SLR le 23/11/2026, notes/127)
 *   LN_DX  : COLOR de DX (son)                BEL TUB GNG ... VOX (tools/machines/dx/dx_names.h, notes/82)
 *   LN_DA  : CONTOUR de DX (algorithme)       PAT (celui du son), A1 .. A32
 *   LN_XR  : SHAPE de XMOD (rapport, par crans) 0.25 0.5 1 1.5 2 2.5 3 4 5 6 7 (xmod.c : (knob x 11) >> 15)
 * Potards qui fondent d'un choix au suivant : le nom au cran entier le plus proche de chaque choix pur (à 2 % près),
 * le numéro de l'OS entre deux (le son y est un mélange) ; le son ne change pas.
 *   LN_VW  : CONTOUR de VACF (forme)          SAW SQR PLS (vacf.c : 0..16383 scie -> carré, puis impulsion)
 *   LN_XW  : SWEEP de XMOD (onde du modulateur) et LN_XC : Car Wave de XMOD (MACHINES + PITCH) : SIN TRI SAW SQR
 *   LN_XA  : CONTOUR de XMOD (algorithme)     XFD FLD DIO RNG XOR CMP (xmod.c : algo x 5)
 *   LN_MS  : COLOR de METL2 (matière)         STR PIP SHT PLT BEL BAR (metal2.c : struc x 5)
 *   LN_AT  : SHAPE d'ATMOS (accord, par crans) OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU (atmos.c : AT_CHORD, notes/99)
 * Demande de m_reilly du 31/10/2026 (notes/102 §6) : les potards centrés (64 = le son d'origine, les deux côtés font
 * l'inverse) affichent -64..63, 0 au milieu, comme les potards centrés de l'OS ; le son ne change pas.
 *   LN_S0..LN_S4 : SHAPE (Brightness) et SWEEP (Env Time) de DX, DECAY et COLOR du 606, COLOR du 808
 * Version publique, machine MIDI (notes/113) : LN_M0..LN_M3, numéros de CC de COLOR..CONTOUR (MACHINES + PITCH /
 * DECAY / COLOR / SHAPE) : 0 = le CC par défaut de ce potard (MO_DEF, son numéro affiché), 120..127 = OFF.
 * Les numéros de descripteurs sont passés par le générateur (-D, 0 : absent). Capitales et chiffres seulement (la
 * grande police de la fenêtre de valeur). Appelé par le code de l'interface de l'OS, pas par l'interruption audio.
 *
 * ln_text (demande de m_reilly du 31/10/2026, notes/102) : la grande police de la fenêtre de valeur n'a la place que pour
 * trois caractères ; au quatrième (0.25), l'OS n'en dessinait que trois. Le dessin du texte de la
 * fenêtre (jsr 0x40071a04 en 0x4001d8d6) passe par ln_text : trois caractères ou moins, le même appel ; au-delà, la
 * police moyenne, centrée au même x et 6 points plus haut (le milieu des chiffres de la grande police). Tous les crans
 * de XMOD SHAPE en police moyenne, pas seulement les longs.
 */
typedef unsigned int u32;
typedef int s32;

#define UI_REC      0x40a71754                       /* objets d'interface des descripteurs (100 o) ; 51..55 : SNARE */
#define UI_SHAPE    (UI_REC + 100 * 52)              /* objet d'interface du SHAPE de SNARE (100 o) */
#define OS_SPRINTF  ((int (*)(char *, const char *, ...))0x40000e6e)
#define DRAW_TEXT   ((void (*)(void *, void *, s32, s32, u32, const char *, ...))0x40071a04)
#define FONT_CTOR   ((void (*)(void *, u32))0x40072260)
#define FONT_DTOR   ((void (*)(void *))0x40072080)
#define FONT_MEDIUM 0x4014120c                       /* police moyenne de l'OS */
#define LN_TEXT_DY  6

/* le texte de la fenêtre de valeur (0x4001d818) : (écran, police, x, y, alignement, « %s », texte) */

static const char n606[7][4] = { "BD", "SD", "LT", "HT", "CH", "OH", "CY" };
static const char n909[10][4] = { "LT", "MT", "HT", "RIM", "CLP", "CH", "OH", "RD", "CR", "SD" };
#define N909        10
static const char n707[6][4] = { "CB", "TB", "CP", "RS", "CR", "RD" };
static const char nub[13][4] = { "OFF", "OCT", "5TH", "MIN", "MI7", "MI9", "M11", "SU2", "SU4", "MAJ", "MA7", "DRK",
				 "CLU" };
static const char nsm[6][4] = { "FWD", "REV", "LOP", "PNG", "SLD", "SLR" };
#include "../dx/dx_names.h"                          /* ndx[32], nda[33] (gen_dx_tables.py) */

static int put(char *buf, const char (*t)[4], s32 n, s32 k)
{
	return OS_SPRINTF(buf, "%s", t[k < 0 ? 0 : (k >= n ? n - 1 : k)]);
}

int ln_fmt_606(void *fn, s32 v, char *buf) { (void)fn; return put(buf, n606, 7, v >> 8); }
int ln_fmt_909(void *fn, s32 v, char *buf) { (void)fn; return put(buf, n909, N909, v >> 8); }
int ln_fmt_707(void *fn, s32 v, char *buf) { (void)fn; return put(buf, n707, 6, v >> 8); }
int ln_fmt_ub(void *fn, s32 v, char *buf) { (void)fn; return put(buf, nub, 13, v >> 8); }
int ln_fmt_sm(void *fn, s32 v, char *buf) { (void)fn; return put(buf, nsm, 6, v >> 8); }
int ln_fmt_dx(void *fn, s32 v, char *buf) { (void)fn; return put(buf, ndx, 32, v >> 8); }
static const char nat[12][4] = { "OCT", "5TH", "MIN", "MI7", "MI9", "M11", "SU2", "SU4", "MAJ", "MA7", "DRK", "CLU" };
int ln_fmt_at(void *fn, s32 v, char *buf) { (void)fn; return put(buf, nat, 12, v >> 8); }
int ln_fmt_da(void *fn, s32 v, char *buf) { (void)fn; return put(buf, nda, 33, v >> 8); }

/* le potard comme les machines le lisent : 8.8, 0..127 -> 0..32766 (mi_common.h) */
static s32 kn(s32 v)
{
	v = v < 0 ? 0 : (v > 0x7f00 ? 0x7f00 : v);
	return v + (v >> 7);
}

/* rapport de XMOD (xmod.c, RATIO) */
static const char nxr[11][5] = { "0.25", "0.5", "1", "1.5", "2", "2.5", "3", "4", "5", "6", "7" };
int ln_fmt_xr(void *fn, s32 v, char *buf)
{
	s32 i = (kn(v) * 11) >> 15;

	(void)fn;
	return OS_SPRINTF(buf, "%s", nxr[i > 10 ? 10 : i]);
}

/* potards qui fondent : n choix purs aux multiples de 32768 / (n - 1) de kn(v) x (n - 1) ; le nom si v (entier) est le
 * cran le plus proche d'un choix pur, sinon le texte de l'OS (la fonction de l'objet du SHAPE de SNARE) */
static s32 dist(s32 k, s32 n)
{
	s32 r = (kn(k << 8) * (n - 1)) & 32767;

	return r < 16384 ? r : 32768 - r;
}

static int anchor(void *fn, s32 v, char *buf, const char (*t)[4], s32 n)
{
	s32 k = v >> 8, d;

	if (k >= 0 && k <= 127 && !(v & 0xff)) {
		d = dist(k, n);
		if ((k == 0 || d < dist(k - 1, n)) && (k == 127 || d <= dist(k + 1, n)))
			return OS_SPRINTF(buf, "%s", t[(kn(v) * (n - 1) + 16384) >> 15]);
	}
	return ((int (*)(void *, s32, char *))((const u32 *)UI_SHAPE)[8])(fn, v, buf);
}

static const char nvw[3][4] = { "SAW", "SQR", "PLS" };
static const char nxw[4][4] = { "SIN", "TRI", "SAW", "SQR" };
static const char nxa[6][4] = { "XFD", "FLD", "DIO", "RNG", "XOR", "CMP" };
static const char nms[6][4] = { "STR", "PIP", "SHT", "PLT", "BEL", "BAR" };
int ln_fmt_vw(void *fn, s32 v, char *buf) { return anchor(fn, v, buf, nvw, 3); }
int ln_fmt_xw(void *fn, s32 v, char *buf) { return anchor(fn, v, buf, nxw, 4); }
int ln_fmt_xa(void *fn, s32 v, char *buf) { return anchor(fn, v, buf, nxa, 6); }
int ln_fmt_ms(void *fn, s32 v, char *buf) { return anchor(fn, v, buf, nms, 6); }

#define X7_N    1
#define X7_DESC LN_707,
#define X7_FMT  ln_fmt_707,

static const unsigned char mo_def[4] = { MO_DEF };

static int mo_fmt(s32 v, char *buf, int k)
{
	s32 c = v >> 8;

	c = c < 0 ? 0 : (c > 127 ? 127 : c);
	if (c >= 120)
		return OS_SPRINTF(buf, "%s", "OFF");
	return OS_SPRINTF(buf, "%d", c ? c : mo_def[k]);
}
int ln_fmt_m0(void *fn, s32 v, char *buf) { (void)fn; return mo_fmt(v, buf, 0); }
int ln_fmt_m1(void *fn, s32 v, char *buf) { (void)fn; return mo_fmt(v, buf, 1); }
int ln_fmt_m2(void *fn, s32 v, char *buf) { (void)fn; return mo_fmt(v, buf, 2); }
int ln_fmt_m3(void *fn, s32 v, char *buf) { (void)fn; return mo_fmt(v, buf, 3); }
#define MO_N    4
#define MO_DESC LN_M0, LN_M1, LN_M2, LN_M3,
#define MO_FMT  ln_fmt_m0, ln_fmt_m1, ln_fmt_m2, ln_fmt_m3,

/* potard centré : 64 -> 0, 0 -> -64, 127 -> 63 */
int ln_fmt_sg(void *fn, s32 v, char *buf)
{
	s32 c = v >> 8;

	(void)fn;
	c = c < 0 ? 0 : (c > 127 ? 127 : c);
	return OS_SPRINTF(buf, "%d", c - 64);
}

/* ln_text : le descripteur dessiné est dans d2 (0x4001d828, gardé jusqu'au jsr 0x4001d8d6) ; le relais le note */
s32 ln_cur;
void ln_text_c(void *bmp, void *font, s32 x, s32 y, u32 al, const char *fmt, const char *s)
{
	u32 fo[8];
	int n = 0;

	while (s[n])
		n++;
	/* plus de 3 caractères, ou un potard dont un des choix en a plus (tous ses crans en petit, demande de m_reilly) */
	if (n <= 3 && !(ln_cur && ln_cur == LN_XR)) {
		DRAW_TEXT(bmp, font, x, y, al, fmt, s);
		return;
	}
	FONT_CTOR(fo, FONT_MEDIUM);
	DRAW_TEXT(bmp, fo, x, y + LN_TEXT_DY, al, fmt, s);
	FONT_DTOR(fo);
}

__asm__(
"	.text\n"
"	.globl	ln_text\n"
"ln_text:\n"
"	move.l	%d2, ln_cur\n"
"	jmp	ln_text_c\n"
);

#define N_LISTS (18 + X7_N + MO_N)
#define K_S0    13                                   /* LN_S0 dans ln_desc */
static const s32 ln_desc[N_LISTS] = { LN_606, LN_909, LN_UB, LN_SM, LN_DX, LN_DA, LN_XR, LN_VW, LN_XW, LN_XC, LN_XA,
				      LN_MS, LN_AT, LN_S0, LN_S1, LN_S2, LN_S3, LN_S4, X7_DESC MO_DESC };
static int (*const ln_fmt[N_LISTS])(void *, s32, char *) = { ln_fmt_606, ln_fmt_909, ln_fmt_ub, ln_fmt_sm,
								 ln_fmt_dx, ln_fmt_da, ln_fmt_xr, ln_fmt_vw, ln_fmt_xw,
								 ln_fmt_xw, ln_fmt_xa, ln_fmt_ms, ln_fmt_at, ln_fmt_sg,
								 ln_fmt_sg, ln_fmt_sg, ln_fmt_sg, ln_fmt_sg, X7_FMT MO_FMT };
static u32 ln_obj[N_LISTS][25];
static unsigned char ln_ready[N_LISTS];

/* l'objet d'interface du descripteur desc : construit au premier appel, après ceux de l'OS (0x400de244) */
u32 ln_state_at(s32 desc)
{
	int k;

	for (k = 0; k < N_LISTS - 1 && ln_desc[k] != desc; k++)
		;
	if (!ln_ready[k]) {
		const u32 *shape = (const u32 *)UI_SHAPE;
		int i;

		if (k >= K_S0 && k < K_S0 + 5)                  /* potard centré : l'objet du même potard de SNARE (son image) */
			shape = (const u32 *)(UI_REC + 100 * (51 + (desc - 76) % 5));

		for (i = 0; i < 25; i++)
			ln_obj[k][i] = shape[i];
		ln_obj[k][8] = (u32)ln_fmt[k];                   /* +0x20 : la fonction de texte */
		ln_ready[k] = 1;
	}
	return (u32)ln_obj[k];
}

__asm__(
"	.text\n"
/* state_connect pour ces descripteurs : le texte de la valeur dans le tampon 0x40a71500, par la fonction de texte de
 * notre objet (+0x14), appelée par 0x400ddf60 (fn, valeur, tampon), comme macro_state_connect */
"	.globl	ln_state_connect\n"
"ln_state_connect:\n"
"	move.l	4(%sp), -(%sp)\n"
"	jsr	ln_state_at\n"
"	addq.l	#4, %sp\n"
"	addi.l	#0x14, %d0\n"
"	pea	0x40a71500\n"
"	move.l	12(%sp), -(%sp)\n"
"	move.l	%d0, -(%sp)\n"
"	jsr	0x400ddf60\n"
"	lea	12(%sp), %sp\n"
"	move.l	#0x40a71500, %d0\n"
"	rts\n"
);
