/*
 * Noms des modèles de MACRO sur SHAPE (notes/65) : la fenêtre de valeur montre trois caractères (CSW, MRF .. QPS)
 * au lieu de 0..46. Le descripteur SHAPE de MACRO
 * reçoit son propre objet d'interface, une copie de celui du SHAPE de SNARE (52, que partagent les descripteurs des
 * machines ajoutées, gen_syntakt_engines.detours_asm) avec notre fonction de texte. state_at et state_connect (nos
 * détours) y envoient ce seul descripteur (MACRO_SHAPE_DESC, passé par gen_machines.py).
 *
 * Appelé par le code de l'interface de l'OS (pas par l'interruption audio). Fonctions de l'OS qui rendent un
 * pointeur : déclarées en u32, rendu dans d0 (notes/42 §6).
 */
typedef unsigned int u32;
typedef int s32;

#define STR_(x) #x
#define STR(x) STR_(x)
#define UI_SHAPE    (0x40a71754 + 100 * 52)          /* objet d'interface du SHAPE de SNARE (100 o) */
#define OS_SPRINTF  ((int (*)(char *, const char *, ...))0x40000e6e)
#define N_MODELS    47

/* trois caractères au plus (la grande police de la fenêtre de valeur : capitales et chiffres), dans l'ordre de
 * gen_macro.MODELS */
static const char model_name[N_MODELS][4] = {
	"CSW", "MRF", "SSQ", "SNT", "BUZ", "QSB", "SSB", "QSY", "SSY",
	"3SW", "3SQ", "3TR", "3SN", "3RM", "SWM", "CMB", "TOY",
	"FLP", "FPK", "FBP", "FHP", "VSM", "VOW", "FOF", "HRM",
	"FM", "FBM", "CFM", "PLK", "BOW", "BLW", "FLT", "BEL", "DRM",
	"KCK", "CYM", "SNR", "WTB", "WMP", "WLN", "WPP",
	"NOI", "TPK", "CLK", "CLD", "PRT", "QPS",
};

static u32 macro_ui_shape[25];
static unsigned char macro_ui_ready;

/* la valeur de SHAPE en texte : le nom du modèle que joue MACRO (la partie entière, bornée comme le potard) */
int macro_model_fmt(void *fn, s32 v, char *buf)
{
	s32 k = v < 0 ? 0 : v >> 8;

	(void)fn;
	return OS_SPRINTF(buf, "%s", model_name[k >= N_MODELS ? N_MODELS - 1 : k]);
}

/* l'objet d'interface du SHAPE de MACRO : construit au premier appel, après ceux de l'OS (0x400de244, au démarrage) */
u32 macro_state_at(s32 desc)
{
	(void)desc;
	if (!macro_ui_ready) {
		const u32 *shape = (const u32 *)UI_SHAPE;
		int i;

		for (i = 0; i < 25; i++)
			macro_ui_shape[i] = shape[i];
		macro_ui_shape[8] = (u32)macro_model_fmt;          /* +0x20 : la fonction de texte */
		macro_ui_ready = 1;
	}
	return (u32)macro_ui_shape;
}

__asm__(
"	.text\n"
/* state_connect pour ce descripteur : le texte de la valeur dans le tampon 0x40a71500, par la fonction de texte de
 * notre objet (+0x14), appelée par 0x400ddf60 (fn, valeur, tampon) */
"	.globl	macro_state_connect\n"
"macro_state_connect:\n"
"	move.l	4(%sp), -(%sp)\n"
"	jsr	macro_state_at\n"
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
