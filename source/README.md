# Source of the Techno Edition firmware

Everything that builds the tweaks in `../firmware/tweaks/`: the machines (C and assembly in `tools/machines/`), the
mods, and the Python generators that compile them and write each tweak. It covers the Techno Edition only.

No Elektron bytes are here. Where a generator needs bytes of the official OS (to check it, or to copy a routine), it
reads them from your own `model-cycles_OS1.13.syx` at build time (`tools/stock.py`).

## Rebuild the tweaks

You need Python 3.8+, the m68k cross toolchain (`gcc-m68k-linux-gnu` and `binutils-m68k-linux-gnu` on Debian/Ubuntu,
or `m68k-elf-gcc`), and a clone of https://github.com/pichenettes/eurorack at commit 08460a6 with its `stmlib`
submodule (MACRO is Braids, MIT).

    python3 source/rebuild.py --cycles model-cycles_OS1.13.syx --eurorack ../eurorack --check

The tweaks are written to `source/tweaks/model-cycles_OS1.13/` (they hold bytes read from your file: do not share
that folder). `--check` compares each one with the tweak the patcher uses. With GCC 13 from Debian/Ubuntu every tweak
comes out identical except Mod Settings and Sidechain, which were compiled with `m68k-elf-gcc` 16.2 (Homebrew): with
another GCC they build and work, but their bytes differ.

The Python here is generated from the project's own tools and keeps only what the Techno Edition build runs, so it
has no comments; the C and assembly keep theirs. Licences: see `../LICENSE` and the `LICENSE-*` files next to the code
that came from elsewhere (Braids, Plaits, Open303, model909).

## Test in emulation

Every mod is proven in emulation before it goes in the firmware: `tools/emu/` runs the Model:Cycles' own code, read
from your `model-cycles_OS1.13.syx`, in [Unicorn](https://www.unicorn-engine.org/) (an m68k CPU emulator), with and
without the mod, and checks what changes and what must not. You need Python 3.8+ and
`pip install -r source/requirements-dev.txt` (Unicorn and NumPy). Five
tests (`track_filter`, `cpu_monitor`, `lfo_polarity`, `lfo2`, `dx_bank`) also need the m68k `objdump`
(`binutils-m68k-linux-gnu` on Debian/Ubuntu, or the `m68k-elf` binutils) to decode the EMAC instructions, and
`dx_bank` a C compiler (`cc`); without them `test.py` skips those and says so.

    python3 source/test.py --cycles model-cycles_OS1.13.syx            # all tests, a few minutes
    python3 source/test.py --cycles model-cycles_OS1.13.syx level_pan   # one test
    python3 source/test.py --list

`test.py` checks your file's SHA-256 first. The tests use the tweaks in `source/tweaks/model-cycles_OS1.13/`: the
ones you rebuilt with `rebuild.py` (so after changing a mod, rebuild, then test), or, if you have not rebuilt (or
with `--shipped`), the patcher's own tweaks from `../firmware/tweaks/`, completed with the original bytes read from
your file. Each test prints what it checks (in French, like the project's notes) and ends with its verdict; `test.py`
shows the end of the output of any test that fails.

| Test | What it proves |
|---|---|
| `boot_anim` | Boot animation: the OS's own animation task draws every frame and the version, and hands over as stock |
| `trig_preview` | Trig preview (hold a trig + PAGE) also plays while the sequencer is paused by a MIDI Stop |
| `multiline_browser` | Multi-line browser: the OS's real file browser draws long names on several lines |
| `level_pan` | LEVEL and pan shown as numbers on the main screen, pixel for pixel, for 3 s |
| `track_filter` | Per-track filter: its response law, knob, screen, machine table, saving and p-locks |
| `cpu_monitor` | CPU monitor: the load measured from the OS's own audio task, its screen and its LED |
| `sidechain` | Sidechain: its menu, its record in the project and the OS's audio path left alone |
| `track_select` | Trk Trig: the track buttons select a track without playing it |
| `sc_project` | The sidechain settings are saved and loaded with the project |
| `lfo_polarity` | LFO polarity (BI/UNI): the OS's LFOs, exact EMAC maths, and the LFO Setup menu |
| `midi_dump` | GET for the plug-in: the Cycles sends its sound back over MIDI from the real project |
| `lfo2` | LFO 2 on every track, on top of the whole firmware |
| `arpx_nrpn` | The arpeggiator's NRPNs for the plug-in, through the real MIDI input |
| `usb_rx` | 6-channel USB audio: the receive path (computer to Cycles) under a modelled USB controller |
| `dx_bank` | DX7 banks (patch.py --dx-bank): each voice in the firmware plays as the bank says (needs a C compiler) |

`TE` in a test's arguments stands for every tweak of the Techno Edition, in the patcher's order: those tests run the
mod on top of the whole firmware, the others on the official OS with that mod alone.

With GCC 13 from Debian/Ubuntu, Mod Settings and Sidechain rebuild with different bytes (see above), and `sidechain`
and `track_select` then fail in the Config menu: test them with `--shipped`, or rebuild with `m68k-elf-gcc` 16.2.
