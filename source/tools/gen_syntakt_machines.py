from stock import OS
import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import toolchain as gx
import os_dsp
BASE = gx.BASE
DST_BRIDGE = 1124274176
STUBS = 1124282368
DATA = 1124284416
END = 1124292032
JUMPS8 = ((1074111754, OS('5a0e8:6:c11396a3098d0b3d'), 'desc_machine'), (1074111296, OS('59f40:6:0c1831464988ef1e'), 'builder_row'))
