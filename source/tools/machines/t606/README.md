# 606 machine (TR-606 style drums)

Written for Modded Cycles, MIT (see LICENSE). Integer C, same voice contract as tools/machines/t8 (808). Not yet wired
into the machine-selection tweak. Pitches, glides and decay times follow the analysis of TR-606 recordings by Matthew
Fecher (analogcode / Super 606, MIT); the metal section uses the six square oscillators of the 606 (245, 306, 365,
415, 437, 619 Hz). No code copied from elsewhere.

One machine, SHAPE picks the voice (stepped 0..10, taken at each trig; 7..10 added 28/10/2026):

| SHAPE | Voice | COLOR (Tone) | SWEEP | CONTOUR (Noise) |
|---|---|---|---|---|
| 0 BD | sine with a fast pitch drop, soft clip, noise click | click tone (LP 350 Hz..5.6 kHz) | pitch drop depth | click level |
| 1 SD | 201 Hz shell (bend, long + short env) + snappy wires (noise, band + high-pass 3 kHz) | wire tone (+-1 oct) | shell bend depth | snappy level |
| 2 LT | 124 Hz sine falling into its note + 367 Hz strike + stick noise | noise tone (+-1 oct) | glide depth | stick noise |
| 3 HT | 208 Hz sine + 285 Hz strike + stick noise | noise tone (+-1 oct) | glide depth | stick noise |
| 4 CH | 6 squares (polyBLEP) + noise -> BP 8 kHz -> VCA (30 ms) -> HP 6.8 kHz | band-pass centre (+-1 oct) | high-pass (+-1.7 oct) | noise in the metal |
| 5 OH | same, VCA 250 ms | same | same | same |
| 6 CY | same metal -> low band 3.4 kHz + high band 8.7 kHz, own VCAs | low <-> high balance | high band length | noise in the metal |
| 7 9CH | 909-style: our own 6 squares (300 Hz x 1, 1.342, 1.617, 1.893, 2.276, 2.791) + noise, held at 32 kHz and rounded to 6 bits (the 909's sample grit, no sample used) -> BP 10 kHz -> VCA (50 ms) -> HP 7.1 kHz | band-pass centre | high-pass | noise |
| 8 9OH | same, VCA 250 ms | same | same | same |
| 9 9RD | same 6-bit metal: bell (BP 4.3 kHz, Q 5, 100 ms) + wash (HP 7.1 kHz, 400 ms) | bell <-> wash | bell pitch (+-1 oct) | noise |
| 10 9CR | same 6-bit metal: low band (BP 4.9 kHz) + high band (HP 8.7 kHz), 580 ms, swell at the start | low <-> high | swell 1..50 ms | noise |

All voices: PITCH (64 = the 606, +-2 octaves), FINE (+-2 semitones) and the trig note tune the voice; DECAY scales
its decay (64 = the 606, 0 = /6, 127 = x6); PUNCH = accent (+3 dB). Levels set at the trig (CONTOUR, COLOR on CY)
apply from the next hit.

    python3 gen_t606_tables.py                                    # t606_tables.h
    cc -O2 -DT606_HOST -o host_t606 host_ref_t606.c t606.c
    cc -O2 -DT606_HOST -DT606_NOBLEP -o host_t606_noblep host_ref_t606.c t606.c          # aliasing comparison
    cc -O1 -DT606_HOST -fsanitize=signed-integer-overflow -fno-sanitize-recover=all -o host_t606_ubsan host_ref_t606.c t606.c
    python3 test_t606.py      # levels, DC, pitch, decays, aliasing, overflow at the extremes; WAVs in build/newmachines/t606/
    python3 cost_t606.py      # firmware flags (X_CFLAGS), Unicorn: cost per block, ColdFire == host bit for bit

Measured 23/10/2026 (m68k-linux-gnu-gcc 13.3, -O2, X_CFLAGS): .text 6,414 + .rodata 1,302 bytes (raw image 7,720),
.data 0, .bss 1,176. Instructions per block (update + render), sounding at defaults / worst knobs: BD 5.7k / 6.1k,
SD LT HT 5.3k / 5.6k, CH OH 6.2k / 7.3k, CY 6.0k / 7.0k; silent voice ~140. Peaks at defaults -3.2..-4.2 dBFS
(accent -0.3..-1.7), metal aliasing at C7 -48 dB (naive squares -14 dB).

Extra knobs (Modded Cycles, 23/10/2026; MACHINES + PITCH / DECAY / COLOR / SHAPE, words at p + 0x30..0x36, default 0;
all at 0 = bit-identical to the code before them; they act on the current voice):
0 Drive (multi-stage clip, tone-compensated, ../t8/xdrum.h), 1 Long Decay (DECAY x up to 15.6, at most x50: the kick
up to an 808-length boom, also snare, toms, hats, cymbal), 2 Sweep (kick pitch envelope, tom sweep, snare shell bend;
none on the metal voices), 3 Accent Level (0..64 unaccented hits up to the accent, 64..127 every hit up to +6 dB).

    cc -O2 -DT606_HOST -o host_t606 host_ref_t606.c t606.c && python3 test_t606_extras.py   # WAVs in build/newmachines/extras/606/

Measured 23/10/2026: .text 6,852 + .rodata 1,302 (+714), .bss 1,248. Per block, extras at 0: +~50 instructions;
Drive +1.3k, Accent Level 64..127 +0.45k, all four up at most 8.6k (CH/OH).
