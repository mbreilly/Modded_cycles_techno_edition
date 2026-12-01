import pathlib
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import aplib_grow
import build
import gen_macro as gm
import toolchain as gx
import payload as gs
import gov_asm
import os_dsp
import machine_list
DEV = gs.DEV
BASE = gx.BASE
MACRO_AT = 270336
MACRO_BSS = 372736

def tweak_id(codes, tg=False):
    return gs.tweak_id(codes, tg=tg) + '-macro'
_MACRO = {}

def compile_macro(repo, pay):
    if (repo, pay) not in _MACRO:
        with tempfile.TemporaryDirectory() as d:
            _MACRO[repo, pay] = gm.compile_machine(pathlib.Path(d), repo, pay + MACRO_AT, pay + MACRO_BSS, pay + MACRO_BSS)
    return _MACRO[repo, pay]
