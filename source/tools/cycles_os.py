from stock import OS
import pathlib
import struct
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import toolchain as gx
import os_dsp
from build import unwrap, container, aplib
BASE = gx.BASE
MACHINE = 6
DESC, NDESC, DSTRIDE = (1074846944, 76, 56)
SNARE_DESC = 51
ALG_DESC = 41
ROWS, CCROWS = (1084724248, 1084730788)
NAMES = 1074886628
RENDER_TAB, UPDATE_TAB, ENGINE_MAP = (1074890256, 1074890280, 1074890304)
BOUNDS = (1073785150, 1073785182, 1073785220, 1073785426, 1073787400, 1073787434, 1073787876, 1073788022, 1073788186, 1073788506, 1073788652, 1073788808, 1073789254, 1073862114, 1073862894, 1073862926, 1073864742, 1073869606, 1073883772, 1073883902, 1073913464, 1073913496, 1073919024, 1074031964, 1074062110, 1074062266, 1074111336, 1074111720, 1074111754, 1074111788, 1074111830, 1074111874, 1074111948, 1074111998, 1074112040, 1074112092, 1074112362, 1074112426, 1074112464, 1074112504, 1074112538, 1074112572, 1074112606)
JUMPS = ((1074061120, OS('4db40:6:9bcec80e6e10e813'), 'state_at'), (1074061218, OS('4db40:6:9bcec80e6e10e813'), 'state_connect'), (1074112752, OS('5a4f0:6:07015767c6710093'), 'cc_bounds'), (1074406968, OS('a2238:6:64407bcc1962da4b'), 'drum_icons'), (1074417092, OS('a49c4:6:a3c18ceab9e3ce99'), 'small_icon'), (1074061148, OS('4db5c:6:90d4add99e5a3139'), 'record_at'), (1074061174, OS('ed74:6:ee3af96091c4b93c'), 'record_of'))
CALLS = ((1073866970, OS('1e4da:8:bd86ecbf671d0523'), 'knob_vec'),)
STUBS = 1124282368
DATA = 1124284416
END = 1124291680

def be32(x):
    return struct.pack('>I', x & 4294967295)

def cycles_main(path):
    stream, _ = unwrap(pathlib.Path(path).read_bytes())
    c = container.parse(stream)
    s3 = next((s for s in c['sections'] if s['id'] == 3))
    return aplib.depack(c['blob'][s3['off']:s3['off'] + s3['size']])[0]

def refs32(img, v):
    b, out, i = (be32(v), [], img.find(be32(v)))
    while i >= 0:
        if i % 2 == 0:
            out.append(BASE + i)
        i = img.find(b, i + 1)
    return out
