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
