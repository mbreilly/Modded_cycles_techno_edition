import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
sys.path.insert(0, str(HERE / 'machines' / 'md'))
import gen_macro as gm
import toolchain as gx
import machine_list
SRC = HERE / 'machines' / 'md'
OUT = gm.DEV / '26-md-machines.json'
BASE = gx.BASE
CFLAGS = ['-mcpu=54418', '-O2', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Wextra', '-Werror']
RENDER = 'md_render32'
