# 808 machines (808BD, 808HH, 808CY)

From-scratch integer C, MIT. Same voice contract as tools/machines/md/bridge.c. Not yet wired into the
machine-selection tweak.

    python3 gen_tr808_tables.py tr808_tables.h
    gcc -O2 -DTR808_HOST -o host808 host_ref808.c tr808.c && python3 test808.py      # host checks + WAVs
    m68k-elf-gcc -mcpu=54418 -O2 ... -c tr808.c       # flags of gen_acid.py
    python3 cost808.py                                # Unicorn: cost per block, ColdFire == host bit for bit

Measured 20/10/2026 (m68k-linux-gnu-gcc 13.3, -O2): 5,900 bytes of code and tables, 4,395 bytes aPLib, 1,008 bytes
BSS. Instructions per block, sounding: 808BD ~1.4k (2.2k all knobs up), 808HH ~5.2k, 808CY ~6.8k (stock TONE ~5.3k).

Extra knobs (Modded Cycles, 23/10/2026; MACHINES + PITCH / DECAY / COLOR / SHAPE, words at p + 0x30..0x36, default 0;
all at 0 = bit-identical to the code before them; shared output stages in xdrum.h, also used by ../t606):

| Machine | 0 (PITCH) | 1 (DECAY) | 2 (DELAY) | 3 (REVERB) |
|---|---|---|---|---|
| 808BD | Grit: gain x1..x17 before the clip (R164 mod) | Tail: decay x1..x245, near-infinite | Click: a second click, up to half scale | Accent Level: accented hits up to +6 dB |
| 808HH | Metal Tune: cowbell pair retuned | Drive: hard push, as the 606 (xdrum.h; Crush until 28/10/2026) | Open/Closed Filter: BP + HP down 1.5 oct | Accent Level |
| 808CY | Metal Tune | Drive | Decay Curve: exponential -> linear (10 tau) | Accent Level |

    cc -O2 -DTR808_HOST -o host808 host_ref808.c tr808.c && python3 test808_extras.py    # effects + WAVs in build/newmachines/extras/
    python3 cost808.py        # now builds tr808.bin itself; costs with the extras up, ColdFire == host

Measured 23/10/2026: 7,372 bytes of code and tables (+1,472), BSS 1,176. Per block, extras at 0: 808BD 1.56k (+130),
808HH 5.22k (+50), 808CY 6.90k (+60); all four extras up: 808BD 3.5k, 808HH 6.0k, 808CY 7.9k.
Known (stock code too, kept for bit-identity): PITCH turned down fast while a long 808BD rings can overflow the resonator;
with Tail up the amplitude is held under 0.55.
