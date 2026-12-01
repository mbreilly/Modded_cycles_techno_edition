# GROWL

A dark, growling bass for the Model:Cycles, written from scratch for Modded Cycles (MIT, header of `growl.c`) after
m_reilly's hard techno bass references (30/10/2026, notes/98). Integer only, one voice per track.

| Knob | Name | Does |
|---|---|---|
| PITCH, FINE | | tune, like the stock machines |
| COLOR | Detune (DET, 40) | spread of two side saws around the centre one, 2.5 .. 60 cents (quadratic), all drifting slowly |
| SHAPE | Growl Rate (RATE, 72) | 4 .. 32 Hz, restarts at each note |
| SWEEP | Growl Depth (DPTH, 64) | the growl on the filter (+-2 oct) and the level (to -12 dB); top quarter: pitch too (+-1.5 st) |
| CONTOUR | Tone (TONE, 60) | 2-pole low-pass (SVF, Q 1.2), ~30 Hz .. ~6 kHz, half key tracking |
| DECAY, PUNCH, GATE, VEL | | the OS's amplitude chain, as on TONE and UBSAW |

Extra parameters (hold MACHINES + PITCH / DECAY / COLOR / SHAPE, p + 0x30..0x36, default 0):
Sub Level (SUB, sine an octave down), Attack (ATK, 1.3 ms .. 3 s), Noise (NOIS, white noise into the drive and
filter), Drive (DRV, x1.5 .. x16 into a soft knee, before the filter).

Signal: 3 polyBLEP saws (as UBSAW, one sample late) + sub + noise -> drive -> low-pass (cutoff ramped per sample) ->
DC blocker -> growl level -> output knee -> OS amplitude chain.

Measured 30/10/2026 (m68k-linux-gnu-gcc 13.3, firmware flags): `.text` 3,886 B, `.rodata` 308 B, `.bss` 696 B;
`nm -u` empty. Instructions per block (update + render, one voice, OS amplitude chain not counted, about +2.3k):
defaults ~4.0k, sub + drive ~5.1k, worst ~6.4k. ColdFire output == host, bit for bit.

    python3 gen_growl_tables.py [--check]   # growl_tables.h
    python3 test_growl.py                   # host build, demos in build/newmachines/growl/, UBSan sweep of the extremes
    python3 cost_growl.py                   # Unicorn: cost per block, ColdFire == host bit for bit (needs m68k-linux-gnu-*)
