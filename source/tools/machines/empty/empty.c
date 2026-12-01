/*
 * EMPTY : machine ajoutée au Model:Cycles (OS 1.13) qui ne fait aucun son et ne coûte presque rien en CPU (demande de
 * m_reilly du 30/10/2026, notes/100). Un nouveau projet commence avec EMPTY sur les six pistes : tout le budget de CPU de
 * l'écran MACHINES (machine-click, CPU Lim) est libre tant qu'une piste n'a pas de machine.
 *
 * Contrat de voix (comme tools/machines/growl/growl.c) : update(pmod, v, p) puis render(out, v), une fois par bloc de
 * 32 trames ; out : 32 x int32 Q31. EMPTY ignore ses potards et ses trigs, ne garde aucun état et écrit des zéros
 * exacts ; elle n'appelle pas la chaîne d'amplitude de l'OS.
 *
 * MIT License. Copyright (c) 2026 Modded Cycles contributors. Permission is hereby granted, free of charge, to any
 * person obtaining a copy of this software, to deal in the software without restriction, subject to including
 * this notice; the software is provided "as is", without warranty of any kind.
 */
typedef int s32;

void empty_update(s32 pmod, char *v, const char *p)
{
	(void)pmod;
	(void)v;
	(void)p;
}

void empty_render(s32 *out, char *v)
{
	s32 i;

	(void)v;
	for (i = 0; i < 32; i += 4) {
		out[i] = 0;
		out[i + 1] = 0;
		out[i + 2] = 0;
		out[i + 3] = 0;
	}
}
