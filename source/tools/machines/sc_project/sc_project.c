/* Sidechain gardé avec le projet (notes/86) : les six réglages du sidechain (octets 1..6 de l'enregistrement de Mod
 * Settings, notes/81 §2.3) vont dans le bloc de réglages du projet (64 o) quand l'OS l'écrit dans le fichier, et en
 * reviennent quand l'OS le relit. Demande de m_reilly (27/10/2026), écrit ici.
 *
 * Bloc du projet : le fichier en +14736, la mémoire en +30642 ; l'OS l'écrit tel quel (0x4005ba32, 64 o) et n'en relit
 * que +0..+28 et +38 (0x4005b3b4) ; +40..+63 ne sont lus ni écrits par aucun code de l'OS. Les nôtres : +40 « SC »,
 * +42 version, +43..+48 les six octets tels qu'ils sont dans l'enregistrement (valeur + 1, 0 = défaut), +49 somme.
 * Un projet sans ces octets (enregistré avant le mod) se charge sidechain sur OFF (défauts).
 */
typedef unsigned char u8;
typedef unsigned int u32;

#define REC     ((volatile u8 *)0x404e9b80)
#define MAGIC   0x4d4f4453                    /* « MODS » */
enum { R_VER = 4, R_SET = 5, R_N = 10, R_CHK = 15, VERSION = 1, K_SC = 1, N_SC = 6 };
enum { P_AT = 40, P_VER = 2, P_SET = 3, P_CHK = 9, P_VERSION = 1 };
/* -D SC_LOAD : sc_load du sidechain (relit ses réglages de l'enregistrement), tools/gen_sc_project.py */

__attribute__((noinline)) static u8 sum(volatile u8 *p, u32 from, u32 to)
{
	u8 s = 0x5a;
	u32 i;

	for (i = from; i < to; i++)
		s += p[i];
	return s;
}

__attribute__((noinline)) static u32 rec_ok(void)
{
	return *(volatile u32 *)REC == MAGIC && REC[R_CHK] == sum(REC, R_VER, R_CHK);
}

/* Comme sc_put (sidechain.c) : l'enregistrement remis d'aplomb s'il n'est pas valide. */
__attribute__((noinline, optimize("no-peel-loops", "no-unroll-loops"))) static void rec_fix(void)
{
	u32 i;

	if (rec_ok())
		return;
	*(volatile u32 *)REC = MAGIC;
	REC[R_VER] = VERSION;
	for (i = 0; i < R_N; i++)
		REC[R_SET + i] = 0;
}

/* n octets de s vers d (s nul : des zéros). Une boucle, pas six copies : chaque fonction tient dans un masque. */
__attribute__((noinline, optimize("no-peel-loops", "no-unroll-loops"))) static void copy6(volatile u8 *d,
											 const volatile u8 *s)
{
	u32 i;

	for (i = 0; i < N_SC; i++)
		d[i] = s ? s[i] : 0;
}

/* Écriture du projet, après la copie du bloc (blk : le bloc dans le fichier) : nos octets, depuis l'enregistrement
 * (des zéros, donc les défauts, s'il n'est pas valide). */
void sp_put(u8 *blk)
{
	u8 *p = blk + P_AT;
	u32 ok = rec_ok();

	p[0] = 'S';
	p[1] = 'C';
	p[P_VER] = P_VERSION;
	copy6(p + P_SET, ok ? REC + R_SET + K_SC : 0);
	p[P_CHK] = sum(p, P_VER, P_CHK);
}

/* Lecture du projet (blk : le bloc dans le fichier) : nos octets dans l'enregistrement (remis d'aplomb s'il ne l'est
 * pas, comme sc_put), ou des zéros s'il n'y en a pas, puis le sidechain les relit. Rien n'est écrit en flash ici : la
 * page Mods sauve à son prochain changement, le projet garde les siens. */
void sp_get(const u8 *blk)
{
	const u8 *p = blk + P_AT;
	u32 ok = p[0] == 'S' && p[1] == 'C' && p[P_VER] == P_VERSION && p[P_CHK] == sum((volatile u8 *)p, P_VER, P_CHK);

	rec_fix();
	copy6(REC + R_SET + K_SC, ok ? p + P_SET : 0);
	REC[R_CHK] = sum(REC, R_VER, R_CHK);
	((void (*)(void))SC_LOAD)();
}
