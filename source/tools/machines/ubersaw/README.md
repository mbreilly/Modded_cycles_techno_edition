# UBERSAW (UBSAW)

JP-8000 style supersaw for the Model:Cycles, written from scratch for Modded Cycles (MIT, header of `ubersaw.c`).
The idea comes from the NTS-1 "UberSaw" oscillator (Graham Keane, MIT), but none of its code: 7 band-limited
saws on Adam Szabo's detune and mix curves, plus up to 3 chord saws at exact equal-tempered intervals, on the chord
list shared with ATMOS (`../chords/chords.h`, notes/123). Integer only.

| Knob | Name | Does |
|---|---|---|
| PITCH, FINE | | tune, like the stock machines |
| COLOR | Detune (DET, 64) | Szabo's detune curve on the JP-8000 side-saw offsets (fine, then very wide at the top) |
| SHAPE | Mix (MIX, 80) | centre saw vs the 6 side saws (Szabo's centre/side curves) |
| SWEEP | Chord (CHRD, 0..12) | OFF, then ATMOS's OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU (2 or 3 chord saws) |
| CONTOUR | Chord Level (CHLV, 0) | 0 = chord saws at 0.75 x the centre saw (2/3 of that each when there are 3), up to x 3 |
| DECAY, PUNCH, GATE, VEL | | the OS's amplitude chain, as on TONE |

Each saw: 32-bit phase, 2-point polyBLEP (one reciprocal per saw per block, the previous-sample correction goes into
a sum buffer, so the output is 1 sample late). Random start phases at every note (LCG), slow random drift per saw
(~1.5 cents rms). Gains normalised so the integer sum cannot overflow; output x3 then a soft knee (linear to 0.75,
flat at full scale). No DC (zero-mean saws).

Measured 23/10/2026 (m68k-linux-gnu-gcc 13.3, firmware flags): `.text` 2,640 B, `.rodata` 892 B, `.data` 0,
`.bss` 696 B (raw image 3,532 B); `nm -u` empty. Instructions per block (update + render, one voice, OS amplitude
chain not counted, about +2.3k): defaults ~4.5k (max 4.7k),
9 saws + HPF at C8 ~6.3k, worst (9 saws, note clamped at the top) ~7.5k. ColdFire output == host, bit for bit.
Pre-VCA peaks: -2.0 dBFS at defaults, -0.9 with a chord; C7 aliasing -28.6 dB off-harmonic energy (naive saw -12.8 dB).

    python3 gen_ubersaw_tables.py        # ubersaw_tables.h
    python3 test_ubersaw.py              # host build, checks, WAVs in build/newmachines/ubersaw/
    python3 cost_ubersaw.py              # Unicorn: cost per block, ColdFire == host bit for bit (needs m68k-linux-gnu-*)

Knobs for `tools/gen_machines.py` (not wired in yet):

    dict(name="UBSAW", image=4, decay=64, update="ubersaw_update", render="ubersaw_render",
         knobs=(("Detune", "DET", 64), ("Mix", "MIX", 80), ("Chord", "CHRD", 0, 0, 12), ("Chord Level", "CHLV", 0)))

## Extra parameters (hold MACHINES + PITCH / DECAY)

Layout of 19/11/2026 (notes/123): one filter and one Attack per track, the track's (track filter, per-track Attack,
notes/117). UBSAW's own Attack and Pad Filter extras were removed, the high-pass moved from CONTOUR to extra 0 and
Chord Level from extra 3 to CONTOUR. With Chord OFF the sound is the one of before, bit for bit
(`test_ubersaw_extras.py`: 600 random sequences + one long multi-voice run against git `4f132ce`, layout mapped).

| Slot | Name | 0 | Up |
|---|---|---|---|
| PITCH | Low Cut (LCUT) | off | 1-pole high-pass whose cutoff follows the pitch, up to 2 x the fundamental (the JP-8000's HPF) |
| DECAY | Drift (DRFT) | stock ~1.5 cents rms | + a slower walk (~0.2 Hz), up to ~12 cents rms (~60 cents p-p) per saw |
| DELAY, REVERB | (free) | | |

Cost (Unicorn, `cost_ubersaw.py`, instructions per block, one voice, OS amplitude chain not counted): defaults 3,927
(unchanged); 2 chord saws 4.8k; 3 chord saws 5.0..6.1k; worst (10 saws, note clamped at the top, Low Cut and Drift at
127) 8,466, vs 8,510 for the old layout's worst. `.text` 3,358 B, `.bss` 1,056 B. Demos: `python3
test_ubersaw_extras.py` -> `build/newmachines/extras/ubsaw/`.

    "UBSAW": (("Low Cut", "LCUT", 0), ("Drift", "DRFT", 0), None, None),
