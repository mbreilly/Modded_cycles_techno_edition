from stock import OS
import pathlib
import re
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import build
import toolchain as gx
import os_file as T
SRC = HERE / 'machines' / 'lfo_plus' / 'lfo_plus.S'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '60-lfo-plus.json'
BASE = gx.BASE
MASKS = (1075247304, 1075263560, 1075282088, 1075283176, 1075328440, 1075334648, 1075335944, 1075339080, 1075339832, 1075353112)
SCR = 1110700032
SCR_SIZE = 1180
HOOKS = ((1074108358, OS('593c6:6:bb81b2c164def9ae'), 'lfo_audio', 20153, 'fonction audio (0x4005979e) : jsr 0x40091ab2 (les 6 LFO) -> jsr lfo_audio'), (1074111722, OS('86da:6:88fc009530724ab7'), 'lfo_id2k', 20217, 'id -> k (0x4005a4e8, après la borne) : move.l 4(sp),d0 ; cmp.l d0,d1 -> jmp lfo_id2k'), (1074113058, OS('535d0:6:c335c0673c7c1bb0'), 'lfo_plk_load', 20217, 'rangée de p-locks -> k (0x4005aa1a) : move.l 12(sp),d0 ; cmp.l d1,d2 -> jmp lfo_plk_load'), (1074117062, OS('5b5c6:8:3a7db6a15ccf43c8'), 'lfo_plk_save', 20153, 'enregistrement des p-locks (0x4005b95c) : move.b 3(a5,d4.l),(a3) ; move.b d2,1(a3) -> jsr lfo_plk_save ; nop'), (1074114600, OS('5ac28:6:7f10dfec36b6e0a4'), 'lfo_pack', 20153, 'sauvegarde du son, format 2 (0x4005afa0) : move.w 94(a3),92(a2) -> jsr lfo_pack'), (1074114780, OS('5ac28:6:7f10dfec36b6e0a4'), 'lfo_pack', 20153, 'sauvegarde du son, format 1 (0x4005b054) : move.w 94(a3),92(a2) -> jsr lfo_pack'), (1074114332, OS('5a646:6:ae95428da879b552'), 'lfo_unpack', 20153, 'chargement du son (0x4005aecc) : lea 0x4010eea8,a0 -> jsr lfo_unpack'), (1074141410, OS('614e2:6:e1137ff26df3f1c8'), 'lfo_init', 20153, 'son aux défauts (0x40061866) : lsl.l #8,d3 ; move.w d3,38(a2) -> jsr lfo_init'), (1073896976, OS('1e53e:6:87559bdabb7d0827'), 'lfo_gate', 20217, 'p-lock depuis les rappels de la vue LFO : lea -16(sp),sp ; move.l a2,-(sp) -> jmp lfo_gate'), (1073857500, OS('1bfdc:6:180d636e4b390246'), 'lfo_ctor', 20153, 'création de la vue LFO : jsr 0x40025798 -> jsr lfo_ctor'), (1074632696, OS('3a28:6:931cbcba09a160a9'), 'lfo_dtor', 20217, 'destruction de la vue LFO (0x400d979a) : move.l a2,8(sp) ; movea.l (sp)+,a2 -> jmp lfo_dtor'), (1073791296, OS('bd40:8:e8ab0f374953bdb3'), 'lfo_dest', 20217, 'pas de la liste des destinations (DEST) : link.w fp,#-32 ; move.l 12(fp),d0 -> jmp lfo_dest ; nop'))

def sections(path):
    found = []
    for line in gx.run([gx.CROSS + 'objdump', '-h', str(path)]).splitlines():
        m = re.match('\\s*\\d+\\s+(\\.\\S+)\\s+([0-9a-f]+)\\s+([0-9a-f]+)\\s+\\S+\\s+\\S+\\s+2\\*\\*(\\d+)', line)
        if m and int(m.group(2), 16):
            found.append((m.group(1), int(m.group(2), 16), int(m.group(3), 16), 1 << int(m.group(4))))
    return found
