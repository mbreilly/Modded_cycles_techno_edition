/*
 * Pas d'échantillons : seules les voix analogiques de model909 (BD, toms, rim/clap) sont des machines ajoutées ici.
 * Les charleys et cymbales de model909 jouent des WAV de l'utilisateur et demandent Model-TG : ils ne sont pas
 * compilés en machines. Ce fichier remplace celui que model909/tools/mksamples.py écrit, pour que t9.c compile tel
 * quel ; ses tables ne sont jamais lues (aucune machine T9_HH ou T9_CY).
 */
#ifndef T9_SAMPLES_H
#define T9_SAMPLES_H

#include <stdint.h>

#define T9_S_RATE      32000
#define T9_S_CH_LEN    1
#define T9_S_OH_LEN    1
#define T9_S_CRASH_LEN 1
#define T9_S_RIDE_LEN  1

static const uint8_t t9_s_ch[1], t9_s_oh[1], t9_s_crash[1], t9_s_ride[1];

#endif
