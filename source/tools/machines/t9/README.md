# T9 : voix analogiques de model909

Copie de `src/` de [DMDaudio/model909](https://github.com/DMDaudio/model909) (licence MIT, `LICENSE-model909`),
commit `12e3591` (14/10/2026) : `t9.c`, `t9.h`, `t9_analog.inc`, `t9_cal.h`, `t9_tables.h`, `t9_cycles.c`, modifiés
seulement pour les potards en plus (plus bas). Ajouts : `t9_samples.h`, sans échantillons (voir son en-tête),
`cost_t9.py`.

Utilisées par `tools/gen_machines.py` (`--t9`) : 909 BD, 909 Toms et 909 Rim/Clap en machines ajoutées (notes/60).

## Modded Cycles : potards en plus (23/10/2026)

Quatre potards en plus par machine (MACHINES maintenu + PITCH/DECAY/COLOR/SHAPE, mots 8.8 en p+0x30..0x36,
`t9_knobs.x`), tous à 0 = le code d'avant, échantillon pour échantillon :

- 909BD : Drive (écrêteur doux à genou de diode après la voix, x1..x10, au-dessus de la moitié un 2e étage x1..x4
  écrêté net), Tune Decay (temps du balayage de hauteur x1..x4), Click (+0..3 x l'ATTACK maximale du 909), Drive Tone
  (bascule autour de 700 Hz : graves x1..1.5, aigus x1..1/8).
- 909TM : Drive, Tune Range (piqué de hauteur plus profond, profondeur D = 0..2 sur les deux pentes), Crush
  (48 kHz..2 kHz, 17..5 bits), Drive Tone.
- 909RC : Drive, Clap Tail (queue de réverbe du clap x1..4 ; rim : VCA x1..4 et 1/Q des résonateurs /1..4), Crush,
  Drive Tone.

Modifs marquées « Modded Cycles » dans `t9.h`, `t9.c`, `t9_analog.inc`, `t9_cycles.c`, `host_ref.c`. Le SD et les
charleys/cymbales échantillonnés (inutilisés ici) ne sont compilés qu'avec `-DT9_ALL_KINDS` : la place libérée
porte les potards en plus. `tri_next` et la somme VDD + VF + VS des toms débordent en
arithmétique non signée (définie en C) : même résultat que gcc sur le ColdFire, et la référence pour l'ordinateur
(clang) le suit. `cost_t9.py` : coût par bloc dans Unicorn et ColdFire == ordinateur.
