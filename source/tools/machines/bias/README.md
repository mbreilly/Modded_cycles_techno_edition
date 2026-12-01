# BIAS

A percussion and drone voice for the Model:Cycles: six oscillators with their own decays, an unlimited wavefolder,
all on an internal clock locked to the pitch. Ported from [100demons/bias](https://github.com/100demons/bias) 2.0
(MIT, `LICENSE` of this folder, Copyright (c) 2026 100demons; a clean-room voice after the published description of
the Noise Engineering Basimilus Iteritas Alia, no Noise Engineering code). Modded Cycles changes: four extras and three
CPU savings (notes/111). Machine 34, after EMPTY. Tested on the Model:Cycles 05/11/2026.

| Knob | Name | Does |
|---|---|---|
| PITCH, FINE | | tune; fixed two octaves below the note, as upstream |
| DECAY | | 10 ms .. 4 s to -60 dB; 127 drones |
| COLOR | Harm (HARM, 40) | one tone, a second over the first quarter, then four upper partials |
| SHAPE | Morph (MRPH, 43) | sine, triangle, saw, square, two blended; snaps onto each shape |
| SWEEP | Spread (SPRD, 16) | partials 1-2-3-4-5-6 to 1-2-3-5-7-11 |
| CONTOUR | Fold (FOLD, 24) | folder threshold; above 96, pulses at the folded peaks |
| PUNCH | | Liquid at +24 semitones when the Liquid extra is 0 (upstream's switch, p-lockable) |
| GATE | | the envelopes hold at half level while the note is held |

Extras (double-tap PUNCH or hold MACHINES, then PITCH / DECAY / COLOR / SHAPE; p + 0x30..0x36, default 0):
Liquid (LIQ, pitch drop 0..+36 semitones), Liq Time (LQTM, 0 = 25 ms, else 5..150 ms), Strike (STRK, noise burst at
the onset), Drive (DRV, x1..x16 into the output limiter).

CPU savings against upstream: internal clock 12..24 kHz (upstream 18..36), Morph snaps to pure shapes (one table read
per oscillator there), 512-point tables (upstream 1024), oscillators under -60 dB skipped (upstream -66). About 30 %
lighter at the defaults, 38 % at the worst setting.

Measured 04/11/2026 (m68k-linux-gnu-gcc 13.3, firmware flags): `.text` 5,568 B, `.rodata` ~11.7 KB, `.bss` 2,760 B;
`nm -u` empty. Instructions per block, one voice: kick ~1.8k, defaults ~2.0k, worst ~3.1k (~4.0k with all extras).

    python3 gen_bias_tables.py [--check]                 # bias_tables.h from bias_config.h
    python3 test_bias.py [--upstream <100demons/bias>]   # host: same as upstream, UBSan, extras, A/B WAVs
    python3 cost_bias.py [--window 36]                   # Unicorn: cost per block, ColdFire == host bit for bit
