# RUMBL, VACF, METL2, XMOD (after Mutable Instruments)

Four machines written from scratch in integer C for Modded Cycles (MIT, like the rest of the project), after the ideas
of Mutable Instruments modules by Émilie Gillet (MIT): the "virtual analog VCF" engine of Plaits (VACF), the modal
resonators of Rings and Plaits (METL2), the cross-modulation algorithms of Warps (XMOD). No Mutable source file is
copied or compiled; RUMBL is our own. Machines 28 to 31 of the firmware without the Syntakt engines (`build-own.sh`,
notes/76). Requested by m_reilly on 25/10/2026 for hard, dark industrial techno.

Shared: `mi_common.h` (voice contract, EMAC product, pitch, sine, soft knee), `mi_tables.h` (`gen_mi_tables.py`).
Each machine has 8 parameters: COLOR, SHAPE, SWEEP, CONTOUR, and four extras under MACHINES held + PITCH / DECAY /
COLOR / SHAPE (p + 0x30..0x36, CC 20..23, NRPN 1:40..1:43, default 0). VEL is the OS's, as on stock machines.

## RUMBL (machine 28): rumble kick

Sine kick with a pitch drop and an optional hold, fed into a dark 4-line feedback delay network (Householder matrix,
a low-pass in each loop, 12 dB of headroom and a slow loop limiter: the lines never hard-clip), low-passed again,
DC-blocked, through its own soft knee, then kick + rumble into a soft clip.
Own envelopes (no OS amplitude chain: the rumble outlives the kick). Delay lines at `0x44080000 + track × 0x8000`
(192 KiB for 6 tracks, in the Model:Samples sample zone that the Cycles OS does not use), cleared 4 KiB
per block when the machine is first played.

| Knob | Does |
|---|---|
| PITCH, FINE, note | C4 at PITCH 64 = a G#1 kick (52 Hz) |
| DECAY | kick body t60, 60 ms .. 3 s |
| COLOR Tail | rumble t60, 0.15 .. 6 s |
| SHAPE Damp | rumble low-pass 41 Hz .. 1.2 kHz (an octave higher inside the loops) |
| SWEEP Drive | kick + rumble into the soft clipper, × 0.5 .. 4 (the only knob meant to distort) |
| CONTOUR Hold | the kick body stays at full level for 0 .. 500 ms before DECAY starts (31/10/2026, replaces Duck, notes/105) |
| Sweep (PITCH) | pitch drop: 0 = 2.5 octaves, up to 5 |
| Sweep Time (DECAY) | speed of the pitch drop: 0 = 20 ms (standard), up to ~135 ms (replaces Click, notes/105) |
| Rumble Level (DELAY) | 0 = standard, up to × 3 |
| Tail Pitch (REVERB) | 0 = long loops (31 .. 60 ms, rolling); up = down to a quarter (higher, metallic ring) |

## VACF (machine 29): VA voice with a resonant filter

Plaits' structure: variable-shape oscillator (saw → square → 95 % pulse) and a sub into two TPT state-variable
filters, the first resonant (Q = 0.5 + 30 r⁴), the second a gentle low-pass mixed in at low resonance (24 dB) and out
as it rises (12 dB, screaming); soft clips before and after the first. Added: filter envelope, hard sync, a detuned
second oscillator, drive. polyBLEP on every saw step (wraps and sync resets). OS amplitude chain (DECAY, PUNCH, GATE).

| Knob | Does |
|---|---|
| COLOR Cutoff | −2 .. +8 octaves from the note (follows the keyboard) |
| SHAPE Reso | none (24 dB) .. self-oscillation (12 dB) |
| SWEEP Env Mod | filter envelope 0 .. +5 octaves, decaying with DECAY |
| CONTOUR Wave | 0..63 saw → square, 64..127 square → narrow pulse |
| Sync (PITCH) | oscillator 1 hard-synced and swept 0 .. +36 semitones |
| Detune (DECAY) | a 2nd oscillator 0 .. +40 cents (reese) |
| Sub (DELAY) | triangle one octave down, up to 0.8 |
| Drive (REVERB) | input gain 0.85 (Plaits) .. 5.85 into the first clipper |

## METL2 (machine 30, "METAL2"): modal metal

A mallet / noise exciter into 8 damped "magic circle" resonators whose ratios morph across six materials (string,
pipe, sheet, plate, bell, bar); position, brightness and damping as in Rings. Own envelopes (the metal rings on).

| Knob | Does |
|---|---|
| DECAY Damping | lowest mode t60 50 ms .. 10 s |
| COLOR Structure | string → pipe (odd) → sheet → plate → bell → bar, continuous |
| SHAPE Brightness | exciter low-pass 520 Hz .. 13 kHz, level of the upper modes |
| SWEEP Position | struck at 2 % (all modes) .. 50 % (odd modes only) |
| CONTOUR Exciter | hard mallet .. 40 ms noise burst |
| Dent (PITCH) | each mode detuned by its own fixed amount, up to ±1 semitone |
| Scrape (DECAY) | noise keeps exciting the modes while the note is held |
| Hi Damp (DELAY) | upper modes die sooner (× 0.9 .. × 0.5 per mode) |
| Drive (REVERB) | × 1 .. 8 into the soft clipper |

## XMOD (machine 31): cross-modulation

Carrier at the note, modulator at a musical ratio, combined by six algorithms morphed by CONTOUR (Warps): crossfade,
fold, diode ring, ring, XOR, comparator; DC blocker, soft knee. Waves not band-limited (on purpose). OS amplitude
chain.

| Knob | Does |
|---|---|
| COLOR Timbre | the algorithm's amount (fade, fold gain, ring drive, XOR bits, comparator mix) |
| SHAPE Mod Ratio | 1/4, 1/2, 1, 3/2, 2, 5/2, 3, 4, 5, 6, 7 |
| SWEEP Mod Wave | sine → triangle → saw → square |
| CONTOUR Algorithm | crossfade → fold → diode ring → ring → XOR → comparator |
| Car Wave (PITCH) | carrier: sine → triangle → saw → square |
| Mod Env (DECAY) | timbre jumps up at each trig and decays (a quarter of DECAY) |
| Detune (DELAY) | modulator 0 .. +1 semitone |
| Crush (REVERB) | sample-and-hold 1 .. 32 and 17 .. 5 bits |

## Proof

    python3 gen_mi_tables.py     # mi_tables.h
    python3 test_mi.py [--quick] # host WAVs in build/newmachines/mutable/, ColdFire == host bit for bit, cost

Measured 25/10/2026 (m68k-linux-gnu-gcc 13.3, X_CFLAGS; instructions per block, update + render, one sounding
voice, mean / max over 11 cases each; the OS amplitude chain of VACF and XMOD not counted): RUMBL 7,615 / 12,093 (the
max is the first blocks, which clear the lines), VACF 6,470 / 8,747, METL2 6,941 / 9,886, XMOD 6,691 / 7,736.
ColdFire output identical to the host reference in every case; `nm -u` empty; RUMBL and METL2 render exact zeros once
silent.
