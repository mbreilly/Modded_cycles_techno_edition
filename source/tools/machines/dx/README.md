# DX (6-operator FM, after the Yamaha DX7)

Machine 31 of the firmware without the Syntakt engines (`build-own.sh`, notes/82), requested by m_reilly on 25-26/10/2026.
Integer C written for Modded Cycles (MIT). The 32 algorithms are the DX7's, in the encoding of Mutable Instruments
Plaits (`plaits/dsp/fm/algorithms.cc`, Émilie Gillet, MIT: `tweaks/model-cycles_OS1.13/LICENSE-Plaits`), transcribed in
`gen_dx_tables.py`. The patch bank is ours: no Yamaha voice.

| Knob | Does |
|---|---|
| PITCH, FINE, note | tuning, C4 at PITCH 64 |
| COLOR Patch | 0..31, shown by name (below) |
| SHAPE Brightness | the modulators' levels, -18 .. +18 dB around the patch (64) |
| SWEEP Env Time | every envelope x 4 faster (0) .. x 4 slower (127), 64 = the patch |
| CONTOUR Algorithm | PAT = the patch's, A1..A32 = DX7 algorithm 1..32 |
| DECAY, PUNCH, GATE, VEL | the OS's amplitude chain, as TONE; the end of the note releases the envelopes |
| Feedback (MACHINES + PITCH, CC 20) | 0 = the patch's; up = + up to 7 steps (clamped at 7) |
| Op6 Ratio (MACHINES + DECAY, CC 21) | 0 = the patch's; up = operator 6 at 1/2 .. 32 x the note, continuously |
| Vel Sens (MACHINES + COLOR, CC 22) | 0 = the patch's; up = soft notes darker (modulators follow velocity) |
| Detune (MACHINES + SHAPE, CC 23) | 0 = none; up = the six operators spread up to +-24 cents |

Sound: 32-bit phases, a 1024-point sine, the modulation of the source bus scaled to 8 cycles at full level; per
operator a DX-style envelope (4 rates, 4 levels, 0.75 dB per level step) in the log domain once per block, the linear
level interpolated across the block; feedback = the average of its source's last two outputs. Rendering: operator by
operator over the block (as Plaits), except the operators of the cross-operator feedback loop of algorithms 4 and 6,
sample by sample. Output: carriers / their number, DC blocker (10 Hz), soft knee, then the OS's amplitude chain.

| # | Patch | Algorithm | Feedback |
|---|---|---|---|
| 0 | BEL | 5 | 2 |
| 1 | TUB | 5 | 0 |
| 2 | GNG | 1 | 3 |
| 3 | ANV | 7 | 4 |
| 4 | CLG | 4 | 5 |
| 5 | PIP | 3 | 1 |
| 6 | SHD | 29 | 6 |
| 7 | CHN | 25 | 7 |
| 8 | BAS | 5 | 4 |
| 9 | SUB | 1 | 0 |
| 10 | RBS | 1 | 2 |
| 11 | GRW | 2 | 6 |
| 12 | SAW | 32 | 7 |
| 13 | SQR | 5 | 0 |
| 14 | BRS | 22 | 5 |
| 15 | STB | 22 | 6 |
| 16 | HRN | 18 | 4 |
| 17 | ORG | 32 | 2 |
| 18 | PAD | 6 | 3 |
| 19 | DRN | 2 | 5 |
| 20 | HIT | 16 | 7 |
| 21 | KIK | 1 | 0 |
| 22 | SNR | 5 | 7 |
| 23 | HAT | 31 | 7 |
| 24 | CYM | 29 | 7 |
| 25 | TOM | 5 | 1 |
| 26 | ZAP | 1 | 6 |
| 27 | SIR | 19 | 3 |
| 28 | NOI | 31 | 7 |
| 29 | SCR | 7 | 6 |
| 30 | BLD | 1 | 7 |
| 31 | VOX | 21 | 2 |

    python3 gen_dx_tables.py                         # dx_tables.h, dx_names.h
    python3 ../mutable/test_mi.py dx                 # ColdFire == host bit for bit, cost, every extra live

Measured 26/10/2026: .text 3.3 KB, .rodata 12 KB (bank, sine), .bss 1 KB; `nm -u` empty. Instructions per block (one
voice, update + render, without the OS amplitude chain): 6,434 mean, 6,820 max (algorithms 4 and 6); six DX tracks in
the OS voice loop: 47-48k median, 51k max (six UBSAW: 41k).
