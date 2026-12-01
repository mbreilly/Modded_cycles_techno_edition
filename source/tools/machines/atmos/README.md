# ATMOS

A dark pad for the Model:Cycles, written from scratch for Modded Cycles (MIT, header of `atmos.c`) after m_reilly's five
"IT Atmosphere" pads (30/10/2026, notes/99). Integer only, one voice per track, own envelope, GATE drone.


| Knob | Name | Does |
|---|---|---|
| PITCH, FINE, trig note | | root of the chord (PITCH 64 + C4 = C3) |
| COLOR | Color (COLR, 72) | low-pass 110 Hz .. 6.6 kHz (SVF Q 1 + one pole: 18 dB/oct dark, opening to 12 dB/oct), a quarter key tracking |
| SHAPE | Chord (CHRD, MI7) | OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU, names on the screen |
| SWEEP | Drift (DRFT, 64) | slow random swings (10 .. 16 s) of the cutoff (to +-1.5 octave) and the level (to -3 dB); 0 = still |
| CONTOUR | Space (SPCE, 70) | mono plate (after Dattorro's figure, at 24 kHz): 0 = dry, up = longer (t60 ~1 .. 12 s) and wetter (to 60 %) |
| DECAY | (90) | release after the note end, 10 ms .. 30 s; 127 = holds forever |
| GATE | | on = drone with no trig while the sequencer plays (STOP releases it, PLAY starts it again) |

Extras (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, default 0): Swell (SWEL, attack 20 ms .. 10 s),
Air (AIR, breathy noise under the filter), Wobble (WOBL, tape-like pitch wobble 0.2 .. 4 Hz, to +-30 cents), Width
(WIDE, detune of each saw pair 6 .. 40 cents: the track is mono, so width is beating).

Signal: 4 notes x 2 polyBLEP saws (each drifting a few cents) + noise -> SVF + one pole (cutoff ramped per sample) ->
envelope x level drift -> plate (half rate, averaged in, linear out) -> output gain and soft knee.

Memory: plate lines outside the payload at `0x42900000 + track x 0x10000` (6 x 64 KiB, after SMP's inode buffer at
`0x42800000`), cleared over 8 blocks when the machine is picked.

Measured 30/10/2026 (m68k-linux-gnu-gcc 13, firmware flags): `.text` ~5.4 KB, `.rodata` 1,380 B, `.bss` 1,464 B; `nm -u`
empty. Instructions per block (update + render, one voice): ~5.4k dry, ~11.9k with Space, 13.6k worst. ColdFire output
== host, bit for bit.

    python3 gen_atmos_tables.py [--check]          # atmos_tables.h
    python3 test_atmos.py [--quick] [--refs DIR]   # host + Unicorn proof, UBSan, demos in build/newmachines/atmos/
