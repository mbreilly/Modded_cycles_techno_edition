import pathlib
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import gen_acid as ga
import toolchain as gx
import payload as gs
import gov_asm
import os_dsp
import machine_list
DEV = gs.DEV
ACID_AT = 483328
ACID_BSS = 491520
DEFS = ('GOV_SKIP',)

def tweak_id(codes, tg=False, macro=True):
    return gs.tweak_id(codes, tg=tg) + ('-macro' if macro else '') + '-acid'
_ACID = {}

def acid_part(pay):
    if pay not in _ACID:
        at, bss = (pay + ACID_AT, pay + ACID_BSS)
        with tempfile.TemporaryDirectory() as d:
            blob, syms, end = ga.compile_machine(pathlib.Path(d), at, ga.tables_header(), bss, bss, DEFS)
        machine = dict(ga.MACHINE, label='ACID', update=syms['acid_update'], render=syms['acid_render'])
        _ACID[pay] = dict(machine=machine, at=at, blob=blob, end=end, syms=syms)
    return _ACID[pay]

def acid_line():
    return f"ACID d'après Open303 (Robin Schmidt, licence MIT : LICENSE-Open303), lié à +{ACID_AT:#x}, compilé avec GOV_SKIP."
