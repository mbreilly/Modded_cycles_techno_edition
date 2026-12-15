# Changelog

## v1.24

- **Latching mute.** Hold `TRK` and tap `FUNC`: mute mode stays on (the `FUNC` key stays lit), and `T1` … `T6` mute
  and unmute tracks without holding `FUNC`. A short tap on `FUNC` leaves it; holding `FUNC` to turn knobs faster, or
  `FUNC` with another button, does not. `FUNC` + track still works as on the stock OS. This is drumkilla's latching
  mute tweak (MIT), unchanged.
- **Sample-locked steps follow the track's knobs.** A step with a sample lock kept the track's settings from the moment
  you made the lock: turning LEVEL, PITCH, the filter or any other track knob afterwards changed only the other steps,
  so each locked step had to be p-locked by hand. Now a sample-locked step plays the track's sound as it is now, with
  the step's own p-locks on top: only the sample changes. Locks saved with v1.21 to v1.23 behave the new way too.
  Locking a preset (a sound lock on another machine) still plays that preset as it was saved.
- The boot screen shows "v1.24".

Tested in emulation (the OS's own key handler for mute mode, with every other mod of this release); drumkilla tested
the tweak on hardware with the stock OS, but this build is not flashed on hardware yet. Thanks to the user who asked
for it.

Sample locks: tested in emulation (the OS's own sequencer and voice code); not flashed on hardware yet. Thanks to the
user who reported it.

## v1.23

- **LFO 1 and LFO 2 p-lock separately.** Holding a trig and turning a knob on the LFO 2 page changed LFO 1's setting on
  that trig instead, and any LFO p-lock also froze the other LFO's settings there. Now each LFO locks only its own
  settings: a lock made on the LFO 2 page leaves LFO 1 free, and the other way round. Clearing a lock on one page keeps
  the other page's locks. Live recording works the same way. P-locks saved with an earlier version still play as
  before. Locking MULT on the LFO 2 page also locks LFO 2's WAVE and DEST on that trig (they share storage).
- The boot screen shows "v1.23".

Tested in emulation (the OS's own trig-hold and sequencer code); not flashed on hardware yet. Thanks to the user who
reported it (issue #38).

## v1.22

- **Fewer crashes while switching sounds during play.** The added machines run from a small fast memory, swapped in and
  out as tracks change machine. On a pattern, kit or project change during play, the firmware could swap out a
  machine that was still playing and put another one in its place, which could stop the Model:Cycles with an
  EXCEPTION screen. A machine that is playing now always stays in place, and the processor reloads its code after
  every swap. Sound and CPU load are unchanged. Nothing was saved or changed by the crash: your projects are fine.
- The boot screen shows "v1.22".

Tested in emulation (the OS's own voice loop, with the swap cut by the audio at the worst moment); not flashed on
hardware yet. Thanks to the user who sent photos of the screen.

## v1.21

- **Sample locks: a different sample on each step.** On a SAMPLER, GRANULAR or WAVETABLE track, holding a trig and
  opening a sample in the browser (`FUNC` + `MACHINES`) showed "Error loading preset". Now that step plays the sample
  you opened, while the other steps keep the track's sample; the step's p-locks apply to it. Locked samples share about
  23 MB of memory; when it is full the window says "Lock memory full" instead of locking. The plug-in shows
  "LOCKED STEP" and the locked waveform while such a step plays.
- The boot screen shows "v1.21".

Tested in emulation (the OS's own code); not flashed on hardware yet. Thanks to the user who asked for it.

## v1.20

- **Turing LFO waves move as fast as RND.** T3 … T16 took one step per LFO cycle, while RND picks a new value 16 times
  per cycle, so at usual SPD and MULT settings a Turing wave could hold one note for bars and sound like no LFO at
  all. Now they take 16 steps per cycle, the same rate as RND. With MODE on TRG and a slow SPD you still get one new
  note per trig. Sounds you saved with a Turing wave now move 16 times faster: lower SPD or MULT to get the old pace.
- The boot screen shows "v1.20".

Tested in emulation (the OS's own LFO code); not flashed on hardware yet. Thanks to the user who reported it.

## v1.19

- **No more crash when the PAGE menu switches Mod from PTN to TRK.** Since v1.16, switching Mod to TRK stopped the
  machine with an EXCEPTION screen (it had to be turned off and on again). The tracks now take the pattern's SCL and
  LEN as v1.16 meant, without the crash. Nothing was saved or changed by the crash: your projects are fine.
- The boot screen shows "v1.19".

Tested in emulation (the OS's own PAGE menu and track code); not flashed on hardware yet. Thanks to the user who
reported it with a photo of the screen.

## v1.18

- **LFO 2 DEPTH and SPEED move in small steps again.** On the LFO 2 page (press [LFO] twice), turning the DEPTH or
  SPEED knob slowly did nothing on the way up: the value only rose when you turned fast or pushed DATA while turning
  (turning down worked). Now each click of a slow turn moves the value by one, up and down, like on LFO 1. LFO 2 still
  has whole steps only (LFO 1 has finer in-between values); MIDI CC 111-115, p-locks and saved sounds are unchanged.
- The boot screen shows "v1.18".

Tested in emulation (the OS's own knob code); not flashed on hardware yet. Thanks to the user who reported it.

## v1.17

- **Hear a sample before you load it.** On a SAMPLER, GRANULAR or WAVETABLE track, open the browser (FUNC + MACHINES),
  move the cursor onto a sample file and press the track's pad: you hear that file through the track's sound, for that
  note only. The track's sample, sound and name do not change; close the browser and the track plays its own sample
  again. The first press on a file can take a moment while it is read; the next ones are instant. Load the file as
  usual to keep it. See "Hearing a sample before you load it" in the manual (Chapter 7).
- The boot screen shows "v1.17".

Tested in emulation (the OS's own browser, pad and voice code); not flashed on hardware yet. Thanks to the user who
suggested it.

## v1.16

- **Track mode keeps the pattern's scale and length.** In the PAGE menu, switching Mod from PTN to TRK used to leave
  every track at its own SCL (x1 if you had never set it), so the pattern suddenly played at another speed. Now, when
  you switch to TRK, all six tracks take the pattern's SCL and LEN, and the pattern keeps playing exactly as before; you
  can then change each track on its own. Switching back to PTN works as before. If you had already set different
  values per track the last time this pattern was in TRK, the switch replaces them with the pattern's.
- The boot screen shows "v1.16".

Tested in emulation (the OS's own PAGE menu code); not flashed on hardware yet. Thanks to the user who reported it.

## v1.15

- **Turing LFO waves now show on the screen.** Turning LFO WAVE past RND selected T3 … T16 and played them, but the
  screen kept showing the RND picture. Now T3, T4, T5, T6, T7, T8, T12 and T16 are written where the wave picture goes,
  on the LFO page and in the value window that opens while you turn the knob, on LFO 1 and LFO 2. The other shapes keep
  their pictures. Sounds saved with a Turing wave were always right and are unchanged.
- The boot screen shows "v1.15".

Tested in emulation (the OS's own screen code draws the names); not flashed on hardware yet. Thanks to the user who
reported it with such precise details.

## v1.14

- **The firmware source is published.** `source/` holds the source of the Techno Edition firmware: the added machines
  (C and assembly), the firmware mods, and the generators that compile them into the patch files in `firmware/`.
  `source/rebuild.py` rebuilds every patch file from your own `model-cycles_OS1.13.syx` and checks it against the ones
  the patcher uses (see `source/README.md`). It contains no Elektron bytes: where a generator needs bytes of the OS,
  it reads them from your file. Thanks to the user who asked for it.
- The firmware is rebuilt from that source, so a few things change inside it with no difference you can hear or see:
  Filter Type still goes OFF, LP, HP, BP, LP24, HP24, now as one mod (`track-filter-te`); LFO 2 becomes `lfo2-te`
  on top of it; and the drum machines (606, 707, 808, 909, 909BD,
  808BD) drop code that this edition never used. Their sound is unchanged, sample for sample.
- The boot screen shows "v1.14".

Tested in emulation (the drums sample for sample before and after, the filter against its model, the boot screen pixel
for pixel); not flashed on hardware yet.

## v1.13

- **The version on the machine.** The boot screen now writes the Techno Edition version ("v1.13") at the top right,
  next to the logo, after "modded cycles / techno edition". Nothing else on the machine changes.
- The web builder shows the version it builds next to its title and in its "Done" message; `patch.py` prints it, and
  `patch.py --version` gives it.
- Manual: twentieth edition (the boot screen, with a picture).

Tested in emulation (the OS's own boot task draws the new screen, pixel for pixel as expected); not flashed on hardware
yet. Thanks to the user who asked for it.

## v1.12

- **SAMPLER: SLR, the sliding loop in reverse.** Turn SWEEP all the way up, past SLD: the loop of SLD mode now plays
  backwards. SHAPE still sets the loop length and turning COLOR (Start) still slides the loop through the sample.
  Loop Start (hold `LAYER` + COLOR) shortens the backward loop from its top. The screen shows "SL.REV". The other
  modes and saved projects are unchanged. Costs the same CPU as REV.
- Plug-in: the sample window draws SLR like SLD, with the Loop Start mark where the backward loop restarts.
- **Plug-in: a new look, Overbridge style.** Flat dark grey with flat rings that show their value inside, square
  buttons, and a colour for each track: T1 amber, T2 purple, T3 pink, T4 blue, T5 green, T6 coral, FX teal, mixer
  yellow. Each track's colour shows on its rail button, page titles, rings, lit buttons and meters, and on its mixer strip.
- Plug-in: SETUP › Plug-in › Look switches between **Overbridge** (the default), **Sleek** (the same colours,
  thinner, no boxes) and **Hardware** (the earlier look). The choice is kept for all your projects.
- In Overbridge and Sleek the CC / NRPN number of a control is in its tooltip (hover over it).
- Manual: nineteenth edition (SLR, new plug-in screenshots, the Look menu).

SLR tested in emulation, the new plug-in look built and tested on Linux; neither played on hardware yet. Thanks to the user who asked for SLR.

## v1.11

- **LFO 2: a second LFO on every track.** Press `LFO` twice: a big "2" appears on the left and the LFO page now sets
  LFO 2, with its own speed, multiplier, wave (Turing waves included), destination and depth. Press `LFO` again to
  close the page. FADE, Sph, MODE and Pol are shared with LFO 1. Give each LFO its own destination (say LFO 1 slow on
  COLOR, LFO 2 fast on Filter Cutoff); on the same destination they add up. Saved with the sound, kit and pattern,
  takes p-locks. Sounds made before load with LFO 2 off. Cost: nothing until a track uses it, about 1.7 % of the CPU
  with all six tracks.
- MIDI: LFO 2 on CC 111–115 of the track's channel, both ways, and in GET.
- Plug-in: an LFO 2 page on every track, under LFO (the window is 40 px taller).
- Manual: eighteenth edition (LFO 2 in chapter 3, MIDI tables, plug-in).

Tested in emulation; not yet played on hardware.

## v1.10.1

- **PUNCH now works on SAMPLER, GRANULAR, WAVETABLE, UBSAW, GROWL, VACF, XMOD and DX.** These machines use the
  Cycles' own amp envelope, as the manual says, but they always set it up with punch off, so PUNCH did nothing (in
  every SAMPLER mode, not only SLD). With PUNCH on, the start of the note is now louder, as on TONE. With PUNCH off
  nothing changes. Projects saved with PUNCH on these machines will sound punchier.
- **GRANULAR's Position follows the knob while a note plays.** Before, Position was only read on the trig. Now
  the next grains come from the new position at once; with Scan on, Position offsets the moving position. If you
  don't touch the knob, the sound is the same as before.
- Not changed: switching PAGE › Mod from PTN to TRK shows each track's own scale (x1 unless you set it). The stock
  Model:Cycles OS does the same: the pattern scale and the track scales are separate settings.
- Manual: seventeenth edition.

Tested in emulation; not yet played on hardware. Thanks to the user who reported it.

## v1.10

- **Arpeggiator.** The retrig becomes an arpeggiator, on every track. `FUNC` + `RETRIG` gets five new rows: `Arp`
  (UP, DOWN, UPDN, RAND, PLAY = as played, OFF), `Oct` (1 to 4 octaves), `Chd` (a chord on each note: OCT, 5TH, MIN,
  MI7, MI9, M11, SU2, SU4, MAJ, MA7, DRK, CLU), `Gat` (note length, 1/8 to 8/8 of the step) and `Lat` (latch).
  Put a retrig on a trig and the sequencer arpeggiates that note and its chord at the retrig rate; or hold `RETRIG`
  and play notes live. Saved with the pattern. Cost: tiny (a few thousand instructions per arpeggio note, worst case).
  The live arpeggiator comes from the original Modded Cycles by 18nelli18; chords, sequencer, gate and latch are new.
- Plug-in: Arp, Arp Oct, Arp Chord, Arp Gate and Arp Latch on each track's TRIG page, both ways (NRPN 1:74–1:78);
  the window is a little taller to fit them.
- Manual: sixteenth edition (arpeggiator page).

Tested in emulation; not yet played on hardware.

## v1.9

- **ATMOS with GATE now stops when you mute its track.** The Cycles' mute only holds back the sequencer's trigs, and
  ATMOS's GATE drone plays without any trig, so it kept sounding on a muted track, even after a pattern change. Now
  muting the track (`FUNC` + track, or latched mute) ends the drone at once and its Space tail fades out in about a
  second; unmute and it starts again. Notes played by trigs (GATE off) are unchanged: they ring out as on the other
  machines.

Tested in emulation; not yet played on hardware. Thanks to the user who reported it.

## v1.8

- **New machine 28, 707**: TR-707 style percussion, the parts the 909, 808 and 606 kits do not have. SHAPE picks the
  cowbell (CB), tambourine (TB), hand clap (CP), rim shot (RS), crash (CR) or ride (RD) on each trig, and each part keeps
  ringing when another one plays on the same track. Every part is synthesised (no 707 sample), at the 707's lo-fi
  grain: 24 kHz and 8 bits, cymbals 6 bits. COLOR = Tone, SWEEP = Snap, CONTOUR = Spread, PUNCH = accent; extras
  Drift, Long Decay and Accent Level. It comes after UBSAW, so the machines of your projects keep their numbers.
  Tested in emulation; not yet played on hardware.
- Plug-in: knows the 707 (28 machines), with the part names on SHAPE.
- Manual: fifteenth edition (707 page, machine tables).

## v1.7

- **Turing Machine LFO**: the LFO's WAVE goes past RND to **T3 T4 T5 T6 T7 T8 T12 T16**, a random loop of 3 to 16
  steps that repeats, after Music Thing Modular's Turing Machine (as in the alternative Peaks firmware's LFO). Put it
  on PITCH for melodies made on the fly: the steps land on whole semitones. `FUNC` + `LFO` › Sph sets how much the
  loop changes (0 = locked, 127 = fully random). One step per LFO cycle, or one per trig with MODE on TRG and a slow
  speed. Saves with the sound, takes p-locks; a stock OS reads these waves as RND. The plug-in lists them as Turing 3 …
  Turing 16, and its Start Phase dial is now Phase/Mutate.
- Manual: fourteenth edition ("Turing Machine LFO" in chapter 3).

## v1.6.5

- **UBSAW, simpler**: one filter and one Attack per track, as on the other machines. UBSAW's own Pad Filter and
  Attack are gone: the track filter (LP / LP24) and the track's Attack (`VOL + DIST` on the knob layer) do the same.
  CONTOUR is now **Chord Level**; the high pass that follows the note moved to the knob layer as **Low Cut**
  (hold `MACHINES` + `PITCH`); Drift stays on `MACHINES` + `DECAY`.
- **UBSAW chords are now ATMOS's**: OFF, then OCT 5TH MIN MI7 MI9 M11 SU2 SU4 MAJ MA7 DRK CLU, shown by name. Four-note
  chords play three chord saws over the supersaw. Both machines read the same list, so chords added later reach both.
- UBSAW projects saved with v1.5 to v1.6.4 sound different: CONTOUR is read as Chord Level, the old Attack value as
  Low Cut, and the chord numbers follow the new list. ATMOS is unchanged.
- Manual: thirteenth edition (UBSAW page and knob tables).

Thanks to the user who suggested it.

## v1.6.4

- **SAMPLER, fine Start and End with a waveform zoom**: hold `FUNC` and turn `COLOR` (Start) or `SHAPE` (End) to move
  it in 1/64 of a step instead of whole steps. While `FUNC` stays held, the screen zooms in around that bar (about two
  steps, at least 50 ms) and shows its value (`ZOOM ST40.50`) and where it is in the sample in seconds. Let go of
  `FUNC` to see the whole sample. Works on p-locks too. The plug-in still shows and sends whole steps. Proven in
  emulation, not yet tried on hardware.
- Manual: twelfth edition ("Fine Start and End, and the zoom").

Thanks to the user who asked for it.

## v1.6.3

- **Trig preview**: with the sequencer stopped or paused, hold a trig and press `PAGE` to hear that step (its note,
  length, p-locks and sound lock); the page does not turn. drumkilla's mod (MIT). The manual already mentioned it,
  but no build had it.
- **SAMPLER, setting a locked Start or End**: holding a trig shows the trig menu (NOTE / VEL / LEN) over the left half
  of the waveform. Turning `COLOR` (Start) or `SHAPE` (End) now hides the menu, so the whole waveform shows with that
  trig's bars; press or turn `LEVEL/DATA` to bring the menu back. Proven in emulation, not yet tried on hardware.
- Manual: eleventh edition (trig preview in chapters 2 and 3, the trig menu in "Seeing a p-locked Start or End").

Thanks to the user who reported both.

## v1.6.2

- **Model:Samples** (experimental): the web builder and `patch.py --machine samples` pack the firmware for a Model:Samples from
  both official OS 1.13 files, to send through its startup menu over MIDI IN (or with Transfer while it still runs
  its own OS). Same packing as Modded-Cycles' (original flasher by RDS (AIM), integrated by DaftMaple), same bytes.
  Tested on a real Model:Samples through the startup menu over MIDI, and DaftMaple loaded this edition's Samples
  file on a Model:Samples (18/11/2026); Elektron Transfer is not verified yet. The
  packing checks Elektron's code by SHA-256 only, so no byte of the OS is stored in the repository.
- Manual: tenth edition ("On a Model:Samples" in chapter 1; Attack and the Model:Samples option in the overview).

## v1.6.1

- Fixed: **stereo samples** played at half speed, an octave too low, on SAMPLER, GRANULAR and WAVETABLE. A stereo
  file is now mixed to mono (left + right) as it loads, so it plays at its own speed and pitch, like a mono one.
  A slot holds up to about 35 seconds of stereo (71 seconds of mono). The plug-in's sample window shows stereo
  samples at their right length too.
- Manual: ninth edition (stereo samples in "Sending and loading a sample").

Tested in emulation; not yet played on hardware. Thanks to the user who reported it.

## v1.6

- **Attack on every track**: on the knob layer (double-tap `PUNCH`, or hold `MACHINES`), `VOL + DIST` now sets a
  fade-in that restarts on every note, after the filter and the insert effect. It works on all 27 machines, the
  six Elektron machines included. 0 = off (the default, the track is unchanged), 1 = 1.4 ms, 64 ≈ 53 ms, 127 = 2 s.
  Saves with the sound, takes p-locks, LFO and velocity; CC 29 / NRPN 1:22. The plug-in has it in TRACK FX.
- Fixed: a sound saved with the **RAT** insert effect came back with the effect OFF when reloaded.
- Manual: eighth edition (Attack in chapters 2 and 4, MIDI tables).

Tested on a Model:Cycles before release.

Thanks to the user who asked.

## v1.5.1

- **SAMPLER, GRANULAR, WAVETABLE**: the screen now says what to do instead of LOADING forever. Choosing the machine
  loads no sample: it shows **NO SAMPLE** and **FUNC+MACHINES: PICK**. A saved sample that is gone shows
  **NOT FOUND** (or **NOT A SAMPLE** / **READ ERROR**) with the same hint. LOADING only shows while a sample really
  loads.
- **SAMPLER**: hold a trig and turn COLOR (Start) or SHAPE (End) to see that trig's locked Start and End on the
  waveform, instead of a number. The bottom line starts with **LK** while you look at a trig's locks.
- Manual (seventh edition) and README: sample loading as clear steps, with what each screen message means.

Thanks to the users who asked.

## v1.5

- **New machine 27, UBSAW**: the JP-8000 style supersaw. Seven detuned saws on the curves measured on the original,
  up to two chord saws (SWEEP: octave, fifth, major, minor, sus, sevenths...), a high pass that follows the note,
  and four extras: Attack, Drift, Pad Filter and Chord Level. It comes after MIDI, so the machines of your projects
  keep their numbers.
- Manual: sixth edition (UBSAW page, machine tables).
- README and manual: how to switch firmware cleanly (load or start a project made on the new firmware before
  playing, answer NO to saving the old one, one set of projects per firmware), and what happens to projects saved on
  this firmware when you go back to the official OS or to another mod.

## v1.4.1

- **CPU Lim** now defaults to **80 %** (was 70 %). A project made before flashing keeps the six stock machines, which
  already count about 74 % with the rest of the OS, so at 70 % every heavier machine was greyed out even with nothing
  playing. New projects still start with EMPTY on all six tracks. If you had set CPU Lim to 80 % yourself, it now
  reads 70 %: press LEVEL/DATA to move it on.
- Manual: fifth edition.

Tested in emulation; not yet played on hardware. Thanks to the user who reported it.

## v1.4

- **SAMPLER**: Start, End and Loop Start now follow the knobs while a note plays, as on the Model:Samples (before,
  a turn was only heard at the next trig).
- **SAMPLER**: new Mode **SLD** (slide, SWEEP at the top): SHAPE sets the loop length, and the loop keeps that length
  and moves through the sample as you turn Start.
- Manual: fourth edition.

Thanks to the user who asked for both.

## v1.3

Bug fixes in the machines, the sound otherwise unchanged:

- **909**: the hand clap with DECAY above the middle got shorter instead of longer; same jump on the clap's CONTOUR,
  the toms' CONTOUR and the Tail extra. They now keep growing to the end of the knob.
- **METL2**: SHAPE (Bright) above about 98 turned the hit into full-scale noise. It now keeps getting brighter.
- **VACF**: the Detune extra now reaches +40 cents, as the manual says (it stopped at +20).
- **RUMBL**: with Rumble Level and Tail Pitch turned up, the tail could hum very quietly for ever and keep using CPU.
  It now dies away.

Patcher and web builder: the mod files no longer carry any bytes of Elektron's firmware. Each change used to hold the
few original bytes it replaces, to check your file before writing; it now holds their length and SHA-256 instead. The
firmware you get is byte for byte the same.

## v1.2

- **Your own DX sounds:** the web builder and the patcher (`--dx-bank`) can put a DX7 32-voice bank in place of the
  DX machine's 32 built-in sounds. The built-in sounds are also available as a DX7 bank,
  `docs/dx/modded-cycles-dx-bank.syx`, to edit in Dexed. Without a bank the firmware is unchanged.
- Manual: third edition, with your own DX sounds.

## v1.1

- **MIDI machine** (26, after EMPTY): makes no sound; the track plays another instrument over MIDI OUT and USB. Each
  trig sends its note on the track's channel; PITCH transposes it, DECAY sets the gate length, and COLOR / SHAPE /
  SWEEP / CONTOUR send four CCs (74 / 71 / 1 / 10 by default, any CC or OFF on the knob layer), on knob turns and on
  p-locked trigs.
- The plug-in knows the MIDI machine and its CC numbers, and ignores those CCs coming back from the Cycles.
- Manual: second edition, with the MIDI machine.

## v1.0

First public release.

- 25 machines: Elektron's six, 909BD, 808BD, RUMBL, 909 (with a new 909 snare), 606, 808, METL2, BIAS, ACID, GROWL,
  MACRO, VACF, XMOD, DX, ATMOS, SAMPLER, GRANULAR, WAVETABLE and EMPTY.
- Drum machines tuned against real 909, 808 and 606 recordings, with Accent and Drift extras.
- A filter (LP / HP / BP, LP24 / HP24) and an insert effect (drive, bitcrush, fold, ring, resonator, RAT) on every
  track.
- Sidechain, master DJ EQ, LFO polarity, 6-channel USB audio, CPU monitor and CPU budget, machine list with
  press-to-load, knob layer on PUNCH, track buttons that only select, multi-line browser with scrolling names, level
  and pan as numbers.
- Samples sent with Elektron Transfer for SAMPLER, GRANULAR and WAVETABLE.
- The Modded Cycles Techno Edition plug-in (VST3 / AU / standalone) for macOS, Windows and Linux.
- An owner's manual in PDF: `docs/Modded-Cycles-Techno-Edition-Manual.pdf`.

**Bugs and features.** If something doesn't work as described, please open an issue on GitHub with what you did and
what happened, and I'll do my best to fix it. I'm keeping this edition focused, though, so I won't be taking feature
requests. Everything is open source, so if you want something different, you're very welcome to fork it and make your
own version. I'd love to hear what you come up with!
