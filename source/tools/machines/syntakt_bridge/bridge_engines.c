/*
 * Passerelle Model:Cycles -> moteurs audio du Syntakt, N moteurs (notes/20) : bridge_multi.c (notes/19)
 * generalise. Pour chaque moteur du Syntakt E (6..10) compile, -DUPD_E=adresse -DRND_E=adresse (adresses du
 * Syntakt, section 7) donnent ses update/render ; les entrees bridge_update_E / bridge_render_E sont
 * appelees par la boucle des voix du Cycles pour la machine ajoutee correspondante.
 *
 * Les vrais moteurs du Syntakt (fonctions update/render de son processeur audio, et tout ce qu'elles
 * appellent) sont extraits AU BUILD du Syntakt_OS1.41.syx de l'utilisateur, relocalises et charges en
 * SDRAM a 0x43000000 (tools/payload.py, tools/build.py --syntakt). Aucun octet Elektron n'est
 * dans ce depot : ce fichier est notre seul code.
 *
 * Disposition en memoire (layout() de tools/payload.py) :
 *   0x43000000  zone de transit : les fonctions atteintes du Syntakt (blocs tasses) et ses tables les plus lues,
 *               recopiees au demarrage (stub.S) en SRAM interne (0x80001c5c, a la place des tables d'ondes de
 *               CHORD, qui passent dans la charge utile, notes/28), ou elles s'executent ; puis les autres tables
 *   0x43020000  replique de sa SRAM (0x80000000..0x8000ffff) : voix de 1 800 o, tables, tampons ; sauf
 *               ses tampons de travail (0x80008c60..0x80009ea8), dans la zone de travail des machines
 *               d'origine en SRAM interne (0x8000beb8..0x8000c8e8), et sa table de sinus, identique a celle
 *               du Cycles (0x8000eee4) : SRAM_MAP de payload.py (notes/26)
 *   0x43030000  fenetre de son BSS (0x4404f000..0x4404ffff) : graine aleatoire 0x4404f954
 *   0x43031000  cette passerelle, puis ses donnees (0x43032000)
 *
 * La passerelle reproduit pour chaque voix la sequence de la boucle des voix du Syntakt
 * (0x40004324 : changement de machine -> remise a zero, GATE -> voix+0x3ec, 0x4000255e, update,
 * render, +0x38 <- +0x34) et traduit les parametres du Cycles dans la disposition du Syntakt
 * (emplacements 18..26 a p + 2*emplacement) : PITCH=TUNE, COLOR..CONTOUR = p1..p4 du moteur,
 * PUNCH=emplacement 23 (PNCH), GATE=GATE, DECAY=DEC. FINE s'ajoute a la note (sans effet a 64).
 * OVER n'a pas de potard : 0, comme le defaut du Syntakt.
 */
typedef short s16;
typedef int s32;
typedef unsigned int u32;

/* Regulateur de charge (notes/25). Le minuteur DMA 0 du Cycles compte a 135,168 MHz (l'OS divise ses ticks par
 * 135 168 pour des millisecondes) : un bloc de 32 echantillons dure 90 112 ticks. La sonde de la fonction audio
 * (0x4005979e, appelee par l'interruption, detours) appelle audio_end() a chaque bloc ; le detour de la boucle
 * des voix appelle voice_gate() avant update/render de chaque piste et voice_after() apres.
 *  - Une voix restee sous le seuil pendant `NEED` blocs, sans trig, n'est plus calculee (sortie a zero) :
 *    -108 dB et 64 blocs d'ordinaire ; -66 dB et 16 blocs quand la charge moyenne depasse PRESSURE.
 *  - Le cout de chaque voix (update + render) est mesure a chaque bloc ou elle est calculee.
 *  - Surcharge : charge soutenue (moyenne lente, environ 170 ms) au-dessus de STEAL, qui priverait l'interface de
 *    temps (on revient a TARGET) ; ou un bloc au-dessus de PEAK, qui pourrait faire craquer le son (on revient a
 *    PEAK - GOV_MARGIN). On eteint par un fondu autant de voix calculees qu'il faut, des plus faibles aux
 *    plus fortes (depuis notes/30, les voix du Syntakt ne comptent plus pour moitie : elles coutent autant qu'une
 *    voix d'origine). Fondu de 8 blocs (5 ms) et
 *    notes d'au moins 16 blocs ; en surcharge severe (un bloc au-dessus de SEVERE) : 2 blocs et 4 blocs.
 *    Au plus 2 voix par bloc : la charge est remesuree au bloc suivant (les voix en cours de fondu comptent).
 *    Une voix eteinte n'est plus calculee jusqu'a son prochain trig.
 * Charges en 1/256 de la duree d'un bloc. Toutes les variables sont en BSS (a zero au demarrage) : la charge
 * utile ne recopie pas de donnees initialisees. */
#define TIMER (*(volatile u32 *)0xfc07000c)
#define NT 6
/* seuils en % (GOV_* : payload.py, notes/30) */
#define PCT(x) ((x) * 256 / 100)
#define PRESSURE PCT(72)
#define STEAL PCT(GOV_STEAL)       /* charge soutenue (gov_slow) : l'interface manquerait de temps */
#define TARGET PCT(GOV_TARGET)
#define PEAK PCT(GOV_PEAK)         /* un bloc trop long : le son pourrait craquer */
#define PEAK_TO PCT(GOV_PEAK - GOV_MARGIN)
#define SEVERE PCT(GOV_SEVERE)
u32 gov_ret_audio, gov_t0_audio, gov_load, gov_avg, gov_period;    /* dernier bloc, moyenne glissante (1/8) */
u32 gov_slow;                      /* moyenne glissante lente (1/2^GOV_SLOW, environ 170 ms) */
static u32 last_t0, vt0;
u32 gov_pressure;
unsigned char gov_quiet[NT], gov_fading[NT], gov_flen[NT], gov_stolen[NT], gov_st[NT];
unsigned short gov_age[NT];
s32 gov_peak[NT];
u32 gov_cost[NT];                 /* cout mesure d'update + render, en ticks (moyenne glissante 1/4) */
#define THR ((u32)(gov_pressure ? 1 << 20 : IDLE_THR))
#define NEED (gov_pressure ? 16 : IDLE_BLOCKS)

/* avant update/render d'une piste : 1 = ne pas la calculer (sortie a zero) */
int voice_gate(int t, int trig, int engine)
{
	gov_st[t] = engine >= 6;
	if (trig) {
		gov_quiet[t] = gov_fading[t] = gov_stolen[t] = 0;
		gov_age[t] = 0;
	} else {
		if (gov_age[t] < 0xffff)
			gov_age[t]++;
		if (gov_stolen[t] || gov_quiet[t] >= NEED)
			return 1;
	}
	vt0 = TIMER;
	return 0;
}

/* apres render : cout, fondu eventuel, crete, compteur de blocs faibles */
void voice_after(int t, s32 *out)
{
	s32 pk = 0, x;
	int k;

	gov_cost[t] += ((s32)(TIMER - vt0) - (s32)gov_cost[t]) >> 2;
	if (gov_fading[t]) {
		u32 n = 32 * gov_flen[t];                        /* echantillons du fondu : 64 ou 256 */
		u32 p = (gov_flen[t] - gov_fading[t]) * 32;      /* position dans le fondu */
		u32 step = 65536 / n;
		for (k = 0; k < 32; k++, p++)
			out[k] = (out[k] >> 16) * (s32)((n - p) * step);
		if (--gov_fading[t] == 0)
			gov_stolen[t] = 1;
	}
	for (k = 0; k < 32; k++) {
		x = out[k] < 0 ? -out[k] : out[k];
		if (x > pk)
			pk = x;
	}
	gov_peak[t] = pk;
	if ((u32)pk < THR) {
		if (gov_quiet[t] < 255)
			gov_quiet[t]++;
	} else
		gov_quiet[t] = 0;
}

static void govern(void)
{
	int t, v, severe, n = 0;
	u32 excess, best, key;

	gov_pressure = gov_avg >= PRESSURE;
	excess = 0;                                              /* ticks a liberer */
	if (gov_slow >= STEAL)                                   /* charge soutenue : revenir a TARGET */
		excess = (gov_slow - TARGET) * (gov_period >> 8);
	if (gov_load >= PEAK && (gov_load - PEAK_TO) * (gov_period >> 8) > excess)
		excess = (gov_load - PEAK_TO) * (gov_period >> 8);   /* bloc trop long : revenir sous PEAK - GOV_MARGIN */
	if (!excess)
		return;
	severe = gov_load >= SEVERE;
	for (t = 0; t < NT; t++)
		if (gov_fading[t])                               /* deja en cours d'extinction */
			excess = excess > gov_cost[t] ? excess - gov_cost[t] : 0;
	while (excess && n++ < 2) {                              /* 2 voix par bloc au plus, puis on remesure */
		v = -1;
		best = 0xffffffff;
		for (t = 0; t < NT; t++) {
			if (gov_stolen[t] || gov_fading[t] || gov_quiet[t] >= NEED || gov_age[t] < (severe ? 4 : 16))
				continue;                        /* deja arretee, ou note trop recente */
			key = (u32)gov_peak[t];
			if (key < best) {
				best = key;
				v = t;
			}
		}
		if (v < 0)
			break;
		gov_flen[v] = gov_fading[v] = severe ? 2 : 8;
		excess = excess > gov_cost[v] + 1 ? excess - gov_cost[v] - 1 : 0;
	}
}

/* apres chaque bloc audio (sonde de 0x4005979e) */
void audio_end(void)
{
	u32 now = TIMER, t0 = gov_t0_audio, dur = now - t0, period = t0 - last_t0;

	last_t0 = t0;
	if (!period || period > 20 * 90112) {                   /* premier bloc, ou pause */
		return;
	}
	gov_load = dur * 256 / period;
	gov_avg += ((s32)gov_load - (s32)gov_avg) >> 3;
	gov_slow += ((s32)gov_load - (s32)gov_slow) >> GOV_SLOW;
	gov_period = period;
	govern();
}

