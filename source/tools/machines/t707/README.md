# 707 machine (TR-707 style percussion)

Written for Modded Cycles, MIT (see LICENSE). Integer C, same voice contract as ../t606 (606). m_reilly's request of
19/11/2026: the TR-707 parts the 909, 808 and 606 machines lack (cowbell, tambourine, clap), plus rim shot and
cymbals. No 707 sample and no code from elsewhere: every part is synthesised from the published descriptions of the
TR-707. The parts run at 24 kHz and are rounded to 8 bits (cymbals 6 bits), then interpolated to 48 kHz: the grain of
the 707's samples. French note: notes/120.

One machine, SHAPE picks the part at each trig; each part has its own voice on every track (they ring together):

| SHAPE | Part | COLOR (Tone) | SWEEP (Snap) | CONTOUR (Spread) |
|---|---|---|---|---|
| 0 CB | cowbell: two squares 562 Hz and x1.5 (polyBLEP), band-pass 1.9 kHz | band-pass +-1 oct | snap level | interval x1.28..x1.76 |
| 1 TB | tambourine: three noise shakes, high-passed shaker + jingles (6.3 / 8.9 kHz, Q 5) | jingle pitch +-1/2 oct | shaker level | shake spacing 3..25 ms |
| 2 CP | hand clap: three 2.5 ms bursts and a 60 ms tail, band-passes 1.2 + 2.6 kHz | band-passes +-1 oct | tail level | burst spacing 4..18 ms |
| 3 RS | rim shot: sines 500 Hz / 1.7 kHz, noise click, soft clip | drive x1..x8 | click level | upper sine x0.7..x1.4 |
| 4 CR | crash: six squares of our own + noise, high-pass 4.4 kHz + band 2.8 kHz, 6 bits | high-pass +-1 oct | noise | square spread x0.5..x2 |
| 5 RD | ride: same metal, bell (3.9 kHz, Q 4) over a wash, 6 bits | high-pass +-1 oct | bell <-> wash | as CR |

PITCH (+-2 octaves), FINE, trig note tune; DECAY scales the decay (0 = /6, 127 = x6); PUNCH = accent (+3 dB).
Extras (MACHINES + PITCH / DECAY / COLOR / SHAPE; 0 = the sound above): Drive (../t8/xdrum.h), Long Decay (x up to
50), Crush (bits 8 -> 3, rate 24 -> 3 kHz), Accent Level. Public release (-DMC_RELEASE): extra 0 = Drift
(../t8/xrel.h), extra 2 unused.

    python3 gen_t707_tables.py                                   # t707_tables.h
    cc -O2 -DT707_HOST -o host_t707 host_ref_t707.c t707.c
    cc -O1 -DT707_HOST -fsanitize=signed-integer-overflow -fno-sanitize-recover=all -o host_t707_ubsan host_ref_t707.c t707.c
    python3 test_t707.py      # levels, DC, decays, overflow at the extremes, extras; WAVs in build/newmachines/t707/
    python3 cost_t707.py      # firmware flags, Unicorn: cost per block, ColdFire == host bit for bit

Measured 19/11/2026 (m68k-linux-gnu-gcc 13.3): .text 9,340 + .rodata 1,034 bytes, .bss 7,320. Instructions per block
(update + render), worst knobs: CB 4.3k, TB 5.0k, CP 4.4k, RS 4.6k, CR 5.5k, RD 5.4k; Drive +2k; six parts ringing on
one track 19.7k; silent ~200. Peaks at defaults -4 dBFS (accent -1).
