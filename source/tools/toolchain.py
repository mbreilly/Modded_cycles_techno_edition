from stock import OS
import os
import pathlib
import shutil
import subprocess
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import os_dsp
SRC = HERE / 'machines' / 'syntakt_bridge'
CROSS = os.environ.get('M68K_CROSS') or next((c for c in ('m68k-linux-gnu-', 'm68k-elf-') if shutil.which(c + 'gcc')), 'm68k-linux-gnu-')
CFLAGS = ['-mcpu=54418', '-Os', '-ffreestanding', '-fno-builtin', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Wextra', '-Werror']
BASE = 1073742848
IMAGE_LEN = 1744192
ST_SRAM_INIT = ((1074067168, 1074099824, 2147483648), (1074099824, 1074126608, 2147516416))
DST_CODE, DST_SRAM, DST_BRIDGE, DST_END = (1124073472, 1124204544, 1124274176, 1124282368)
CAVE = 1075235560
HOOK = 1073743026
HOOK_OLD = OS('b2:8:02baba67a7ec7d7b')
RENDER_TAB, UPDATE_TAB = (1074890256, 1074890280)

def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout
