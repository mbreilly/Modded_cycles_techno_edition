from stock import OS
import pathlib
import struct
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import toolchain as gx
import cycles_os as g7
import gen_syntakt_machines as g8
import sprites
import usb_steady
import voice_loop
import gov_asm
import os_dsp
import machine_list
import desc_bounds
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = gx.BASE
LEGACY = {}
MOVEQ_EXTRA = 10
CY_SRAM_INIT = ((1075426704, 1075456592, 2147483648), (1075456592, 1075487040, 2147516416))
PAY_ALONE = 1124073472
PAY_TG = 1181745152
STUB_END = 1075235752
LAYOUT = dict(DST_SRAM=131072, ST_BSS_AT=196608, DST_BRIDGE=200704, DST_END=208896, STUBS=208896, DATA=210944, DESCN=212992, ROWSN=219136, CCROWSN=219648, RECS=220160, REC_ATK=220928, TABLES_AT=221184)
ROWS7 = dict(ROWSN=219232, CCROWSN=219680)
ROWS8 = dict(ROWSN=219488, CCROWSN=219936, RECS=220384)
BIG_AT = 720896
HUGE_DATA = 212992
XDESC = 0
XD = None
OWN_STUBS = 32768
XKNOBS = (2, 3, 4, 5)
XK0 = 24
PARAM_ID = 1074112146
PARAM_ID_OLD = OS('5a292:6:bf7917218f86958c')
CC_FOR, CC_FOR_OLD = (1074112718, OS('5a4ce:8:3b7c8adb59ca6066'))
NRPN_FOR, NRPN_FOR_OLD = (1074112814, OS('872a:6:d6c9f1f60272197a'))

def set_base(pay):
    global PAY
    PAY = pay
    global DATA_END
    for k, off in LAYOUT.items():
        globals()[k] = pay + off
    DATA_END = pay + LAYOUT['DESCN']
    gx.DST_CODE, gx.DST_SRAM, gx.DST_BRIDGE, gx.DST_END = (pay, DST_SRAM, DST_BRIDGE, DST_END)

def set_rows(n):
    global DESCN, BIG_END, DATA, DATA_END
    DESCN, BIG_END = (PAY + LAYOUT['DESCN'], None)
    DATA, DATA_END = (PAY + LAYOUT['DATA'], PAY + LAYOUT['DESCN'])
    if n > MOVEQ_EXTRA:
        DATA, DATA_END = (PAY + HUGE_DATA, PAY + LAYOUT['REC_ATK'])
    for k in ROWS8:
        globals()[k] = PAY + (ROWS8[k] if n > 7 else ROWS7.get(k, LAYOUT[k]) if n > 6 else LAYOUT[k])
    if n > 8 or (n > 7 and PAY == PAY_TG):
        global ROWSN, CCROWSN, RECS
        nm = TG_FIRST + n
        DESCN = PAY + BIG_AT
        ROWSN = DESCN + (g7.NDESC + 5 * n + XDESC) * g7.DSTRIDE + 31 & ~31
        CCROWSN = ROWSN + 32 * nm
        RECS = CCROWSN + 32 * nm
        BIG_END = RECS + 96 * n

def big_parts(n):
    return [{'dest': f'{RECS:#x}', 'hex': bytes(96 * n).hex()}] if BIG_END else []

def check_room(n, nm):
    ndesc = g7.NDESC + 5 * n + XDESC
    for what, end, limit in (('descripteurs', DESCN + ndesc * g7.DSTRIDE, ROWSN), ('rangées', ROWSN + 32 * nm, CCROWSN), ('rangées CC', CCROWSN + 32 * nm, RECS), ('enregistrements', RECS + 96 * n, BIG_END or (TABLES_AT if n > 7 else REC_ATK))):
        pass
set_base(PAY_ALONE)
CHORD_PTRS = 1074890132
CHORD_BANKS = ((2147490908, 2147513524), (2147535552, 2147543776))

def chord_moved(a, lay):
    at = lay['chord_at']
    for lo, hi in CHORD_BANKS:
        if lo <= a < hi:
            return at + a - lo
        at += hi - lo
    raise SystemExit(f"!! {a:#x} : pas une table d'ondes de CHORD")
MAP = g7.ENGINE_MAP
DISPATCH = (1074429438, 1074429476)
TG_FIRST = 7
AUDIO_CALL = 1074107266
IDLE_BLOCKS = 64
IDLE_THR = 1 << 13
GOV = dict(steal=86, target=82, peak=93, margin=4, severe=96, slow=8)
PROFILE = False

def subset_id(codes, generic=False):
    return not generic and LEGACY.get(tuple(codes)) or 'syntakt-' + '-'.join(codes)
MARKS_ROW = 7
MARKS = dict(x=80, dx=7, y=(11, 4), w=4, h=4)

def marks_asm(a, ins, lab, nm):
    a.append('\t.globl\tmarks')
    lab('marks')
    ins('lea 0x40070c4e, %a2')
    ins('lea 0x40070efc, %a3')
    ins('clr.l %d5')
    lab('1')
    ins('move.l %d5, %d4')
    ins(f"moveq #{MARKS['y'][0]}, %d1")
    ins(f'moveq #{MARKS_ROW}, %d0')
    ins('cmp.l %d0, %d4')
    ins('blt.s 2f')
    ins('sub.l %d0, %d4')
    ins(f"moveq #{MARKS['y'][1]}, %d1")
    lab('2')
    ins('move.l %d4, %d0')
    ins('lsl.l #3, %d0')
    ins('sub.l %d4, %d0')
    ins(f"add.l #{MARKS['x']}, %d0")
    ins('move.l %d1, %d4')
    ins(f"addq.l #{MARKS['h']}, %d4")
    ins('pea 0x1')
    ins('move.l %d4, -(%sp)')
    ins('move.l %d0, -(%sp)')
    ins('move.l %d1, -(%sp)')
    ins(f"subq.l #{MARKS['w']}, %d0")
    ins('move.l %d0, -(%sp)')
    ins('move.l %d2, -(%sp)')
    ins('cmp.l %d5, %d3')
    ins('bne.s 3f')
    ins('jsr (%a3)')
    ins('bra.s 4f')
    lab('3')
    ins('jsr (%a2)')
    lab('4')
    ins('lea 24(%sp), %sp')
    ins('addq.l #1, %d5')
    ins(f'moveq #{nm}, %d0')
    ins('cmp.l %d5, %d0')
    ins('bne.s 1b')
    ins('jmp 0x400a26f2')

def detours_asm(n, images, firsts, tg=None, lofi=None, ui=None, xdesc=None):
    last = 76 + 5 * n
    first = TG_FIRST if tg else 6
    top = first + n - 1
    a = ['.text']

    def lab(s):
        a.append(s + ':')

    def ins(s):
        a.append('\t' + s)
    lab('map_state')
    ins('moveq #76, %d1')
    ins('cmp.l %d1, %d0')
    ins('bcs.w 9f')
    if xdesc:
        x0 = xdesc['first']
        ins(f'cmp.l #{x0}, %d0')
        ins('bcs.s 4f')
        ins(f"cmp.l #{x0 + xdesc['total']}, %d0")
        ins('bcc.s 4f')
        ins('moveq #51, %d0')
        ins('rts')
        lab('4')
    ins(f'cmp.l #{last}, %d0')
    ins('bcs.s 1f')
    ins('moveq #0, %d0')
    ins('rts')
    lab('1')
    ins('moveq #76, %d1')
    ins('sub.l %d1, %d0')
    lab('2')
    ins('moveq #5, %d1')
    ins('cmp.l %d1, %d0')
    ins('bcs.s 3f')
    ins('sub.l %d1, %d0')
    ins('bra.s 2b')
    lab('3')
    ins('moveq #51, %d1')
    ins('add.l %d1, %d0')
    lab('9')
    ins('rts')
    for k, (name, off) in enumerate((('state_at', '0x40a71754'), ('state_connect', '0x40a71768'))):
        a.append(f'\t.globl\t{name}')
        lab(name)
        if ui:
            ins('move.l 4(%sp), %d0')
            for desc, fns in sorted(ui.items()):
                ins(f'cmp.l #{desc}, %d0')
                ins(f'bne.s 7{desc}f')
                ins(f'jmp {fns[k]:#x}')
                lab(f'7{desc}')
        ins('move.l 4(%sp), %d0')
        ins('bsr.w map_state')
        ins('moveq #100, %d1')
        ins('muls.l %d1, %d0')
        ins(f'add.l #{off}, %d0')
        if name == 'state_at':
            ins('rts')
        else:
            ins('pea 0x40a71500')
            ins('move.l 12(%sp), -(%sp)')
            ins('move.l %d0, -(%sp)')
            ins('jsr 0x400ddf60')
            ins('lea 12(%sp), %sp')
            ins('move.l #0x40a71500, %d0')
            ins('rts')
    a.append('\t.globl\tcc_bounds')
    lab('cc_bounds')
    ins('moveq #5, %d2')
    ins('cmp.l %d1, %d2')
    ins('bcs.s 1f')
    ins(f'moveq #{top}, %d2')
    ins('cmp.l %d0, %d2')
    ins('bcs.s 2f')
    ins('jmp 0x4005a8fa')
    lab('1')
    ins('jmp 0x4005a928')
    lab('2')
    ins('jmp 0x4005a91c')
    own_icons = {i: img[1] for i, img in enumerate(images) if isinstance(img, tuple)}
    images = [img[0] if isinstance(img, tuple) else img for img in images]
    lab('shown')
    for i in range(n):
        ins(f'moveq #{first + i}, %d1')
        ins('cmp.l %d1, %d0')
        ins(f'bne.s 8{i}f')
        ins(f'moveq #{images[i]}, %d0')
        ins('rts')
        lab(f'8{i}')
    ins('rts')
    if own_icons:
        lab('own_icon')
        for i, at in own_icons.items():
            ins(f'moveq #{first + i}, %d1')
            ins('cmp.l %d1, %d0')
            ins(f'bne.s 8{i}f')
            ins(f'move.l #{at:#x}, %d0')
            ins('rts')
            lab(f'8{i}')
        ins('moveq #0, %d0')
        ins('rts')
    a.append('\t.globl\tdrum_icons')
    lab('drum_icons')
    ins('move.l %d3, %d0')
    ins('bsr.w shown')
    ins('move.l %d0, %d4')
    ins('lsl.l #2, %d0')
    ins('lsl.l #5, %d4')
    ins('sub.l %d0, %d4')
    ins('pea 0x1')
    ins('pea 0x17')
    ins('pea 0x20')
    ins('lea 0x40071da4, %a2')
    ins('movea.l 0x40fe32cc, %a1')
    ins('adda.l %d4, %a1')
    ins('move.l %a1, -(%sp)')
    ins('move.l %d2, -(%sp)')
    ins('jsr (%a2)')
    ins('lea 48(%sp), %sp')
    ins('pea 0x1')
    ins('pea 0x22')
    ins('add.l 0x40fe384c, %d4')
    if own_icons:
        ins('move.l %d3, %d0')
        ins('bsr.w own_icon')
        ins('tst.l %d0')
        ins('beq.s 9f')
        ins('move.l %d0, %d4')
        lab('9')
    ins('pea 0x60')
    ins('move.l %d4, -(%sp)')
    ins('move.l %d2, -(%sp)')
    ins('jsr (%a2)')
    ins('lea 20(%sp), %sp')
    ins('jmp 0x400a2680')
    a.append('\t.globl\tsmall_icon')
    lab('small_icon')
    ins('lea 10(%a0), %a0')
    ins('move.l %a0, -(%sp)')
    ins('move.l 16(%fp), -(%sp)')
    ins('move.l %d2, %d0')
    ins('bpl.s 1f')
    ins('moveq #0, %d0')
    lab('1')
    ins('moveq #5, %d1')
    ins('cmp.l %d0, %d1')
    ins('bge.s 3f')
    ins('bsr.w shown')
    ins('moveq #5, %d1')
    ins('cmp.l %d0, %d1')
    ins('bge.s 3f')
    ins('moveq #5, %d0')
    lab('3')
    ins('jmp 0x400a4dde')
    a.append('#define REC_BASE 0x40a71540')
    a.append('#define REC_SNARE (REC_BASE + 2 * 76)')
    a.append('\t.globl\trecord_at')
    lab('record_at')
    ins('move.l 4(%sp), %d0')
    for i in range(n):
        ins(f'moveq #{7 + i}, %d1')
        ins('cmp.l %d1, %d0')
        ins(f'beq.w rec_{i}')
    ins('moveq #6, %d1')
    ins('cmp.l %d0, %d1')
    ins('bcc.s 1f')
    ins('moveq #1, %d0')
    lab('1')
    ins('moveq #76, %d1')
    ins('muls.l %d1, %d0')
    ins('add.l #REC_BASE, %d0')
    ins('rts')
    a.append('\t.globl\trecord_of')
    lab('record_of')
    ins('move.l 4(%sp), %d0')
    for i in range(n):
        ins(f'moveq #{6 + i}, %d1')
        ins('cmp.l %d1, %d0')
        ins(f'beq.w rec_{i}')
    ins('moveq #5, %d1')
    ins('cmp.l %d0, %d1')
    ins('bcs.s 2f')
    ins('lea 0x401091b4, %a0')
    ins('mvs.b (%a0,%d0.l), %d0')
    ins('moveq #6, %d1')
    ins('cmp.l %d0, %d1')
    ins('bcc.s 3f')
    lab('2')
    ins('moveq #1, %d0')
    lab('3')
    ins('moveq #76, %d1')
    ins('muls.l %d1, %d0')
    ins('add.l #REC_BASE, %d0')
    ins('rts')
    for i in range(n):
        ld = 'moveq' if firsts[i] - 51 <= 127 else 'move.l'
        lab(f'rec_{i}')
        ins(f'lea {RECS + 96 * i:#x}, %a0')
        ins(f'{ld} #{firsts[i] - 51}, %d0')
        ins('bra.w rec_build')
    lab('rec_build')
    ins('tst.b 76(%a0)')
    ins('bne.w 9f')
    ins('move.l %d2, -(%sp)')
    ins('move.l %a2, -(%sp)')
    ins('movea.l %a0, %a2')
    ins('move.l %d0, %d2')
    ins('pea REC_SNARE')
    ins('move.l %a2, -(%sp)')
    ins('jsr 0x400f8f02')
    ins('addq.l #8, %sp')
    ins('pea REC_SNARE + 4')
    ins('pea 4(%a2)')
    ins('jsr 0x400f8f02')
    ins('addq.l #8, %sp')
    ins('lea REC_SNARE + 8, %a0')
    ins('lea 8(%a2), %a1')
    ins('moveq #16, %d1')
    ins('move.l %d1, -(%sp)')
    lab('1')
    ins('move.l (%a0)+, %d0')
    ins('moveq #51, %d1')
    ins('cmp.l %d1, %d0')
    ins('blt.s 2f')
    ins('moveq #55, %d1')
    ins('cmp.l %d0, %d1')
    ins('blt.s 2f')
    ins('add.l %d2, %d0')
    lab('2')
    ins('move.l %d0, (%a1)+')
    ins('subq.l #1, (%sp)')
    ins('bpl.s 1b')
    ins('addq.l #4, %sp')
    ins('moveq #1, %d0')
    ins('move.b %d0, 76(%a2)')
    ins('movea.l %a2, %a0')
    ins('move.l (%sp)+, %a2')
    ins('move.l (%sp)+, %d2')
    lab('9')
    if xdesc:
        ins(f'cmpa.l #{RECS:#x}, %a0')
        ins('bcs.s 7f')
        ins(f'cmpa.l #{RECS + 96 * n:#x}, %a0')
        ins('bcc.s 7f')
        ins('move.l %a0, %d1')
        ins(f'sub.l #{RECS:#x}, %d1')
        ins('divu.w #0x60, %d1')
        ins('ext.l %d1')
        ins('lsl.l #4, %d1')
        ins('lea xtab, %a1')
        ins('adda.l %d1, %a1')
        for j in range(4):
            ins(f'move.l (%a1)+, {80 + 4 * j}(%a0)')
        lab('7')
    if lofi is not None:
        ins(f'cmpa.l #{RECS + 96 * lofi:#x}, %a0')
        ins('bne.s 8f')
        ins(f'moveq #{FTUN}, %d1')
        ins('move.l %d1, 72(%a0)')
        lab('8')
    ins('move.l %a0, %d0')
    ins('rts')
    if first + n > MARKS_ROW:
        marks_asm(a, ins, lab, first + n)
    a.append('\t.globl\tknob_vec')
    lab('knob_vec')
    ins('move.l 36(%sp), %d0')
    ins('movea.l 104(%a2), %a1')
    ins(f'moveq #{top}, %d1')
    ins('cmp.l %d0, %d1')
    ins('bcc.s 1f')
    ins('moveq #0, %d0')
    ins('rts')
    lab('1')
    ins(f'moveq #{first}, %d1')
    ins('cmp.l %d1, %d0')
    ins('blt.w 2f' if xdesc else 'blt.s 2f')
    ins(f'lea {DATA + 12 * (first + n):#x}, %a1')
    if xdesc:
        ins('move.l %d0, %d1')
        ins(f'sub.l #{first}, %d1')
        ins('lsl.l #4, %d1')
        for j, kn in enumerate(XKNOBS):
            ins(f'cmpi.l #{kn}, %d2')
            ins(f'bne.s 3{j}f')
            if j:
                ins(f'add.l #{4 * j}, %d1')
            ins('bra.s 4f')
            lab(f'3{j}')
        ins('bra.s 5f')
        lab('4')
        ins('move.l %a0, -(%sp)')
        ins('lea xtab, %a0')
        ins('tst.l (%a0,%d1.l)')
        ins('movea.l (%sp)+, %a0')
        ins('beq.s 5f')
        ins('lea -16(%sp), %sp')
        ins('movem.l %d0-%d1/%a0-%a1, (%sp)')
        ins('pea 0x5')
        ins('jsr 0x4007faf4')
        ins('addq.l #4, %sp')
        ins('tst.b %d0')
        ins('movem.l (%sp), %d0-%d1/%a0-%a1')
        ins('lea 16(%sp), %sp')
        ins('beq.s 5f')
        ins('andi.l #15, %d1')
        ins('lsr.l #2, %d1')
        ins('moveq #18, %d3')
        ins('add.l %d1, %d3')
        lab('5')
    if lofi is not None:
        ins(f'moveq #{first + lofi}, %d1')
        ins('cmp.l %d1, %d0')
        ins('bne.s 2f')
        ins('tst.b %d5')
        ins('beq.s 2f')
        ins('moveq #2, %d1')
        ins('cmp.l %d1, %d2')
        ins('bne.s 2f')
        ins('moveq #16, %d3')
        ins('move.l #lofi_step, %d1')
        ins(f'move.l %d1, {UI_REC + 100 * FTUN + 80:#x}')
        ins('move.l #lofi_fmt, %d1')
        ins(f'move.l %d1, {UI_REC + 100 * FTUN + 32:#x}')
        ins('move.l #lofi_draw, %d1')
        ins(f'move.l %d1, {UI_REC + 100 * FTUN + 48:#x}')
    lab('2')
    ins('rts')
    if lofi is not None:
        a.append(lofi_asm())
    a.append('\t.globl\tdesc_machine')
    lab('desc_machine')
    ins('move.l 4(%sp), %d0')
    for i in range(n):
        ins(f'cmp.l #{firsts[i]}, %d0')
        ins(f'bcs.s 7{i}f')
        ins(f'cmp.l #{firsts[i] + 3}, %d0')
        ins(f'bhi.s 7{i}f')
        ins(f'moveq #{first + i}, %d0')
        ins('rts')
        lab(f'7{i}')
    if xdesc:
        for rank, d0_, cnt in xdesc['ranges']:
            ins(f'cmp.l #{d0_}, %d0')
            ins(f'bcs.s 3{rank}f')
            ins(f'cmp.l #{d0_ + cnt - 1}, %d0')
            ins(f'bhi.s 3{rank}f')
            ins(f'moveq #{first + rank}, %d0')
            ins('rts')
            lab(f'3{rank}')
    ins(f"cmp.l #{last + (xdesc['total'] if xdesc else 0)}, %d0")
    ins('bcs.s 2f')
    ins('moveq #0, %d0')
    lab('2')
    ins('move.l %d0, %d1')
    ins('lsl.l #3, %d1')
    ins('lsl.l #6, %d0')
    ins('sub.l %d1, %d0')
    ins(f'lea {DESCN:#x}, %a0')
    ins('move.l (%a0,%d0.l), %d0')
    ins('rts')
    a.append('\t.globl\tbuilder_row')
    lab('builder_row')
    ins('moveq #6, %d0')
    ins('cmp.l %d5, %d0')
    ins('bcs.w 1f')
    for i in range(n):
        ins(f'cmp.l #{firsts[i]}, %d2')
        ins(f'bcs.s 6{i}f')
        ins(f'cmp.l #{firsts[i] + 3}, %d2')
        ins(f'bhi.s 6{i}f')
        ins(f'moveq #{first + i}, %d5')
        ins('bra.w 2f')
        lab(f'6{i}')
    if xdesc:
        for rank, d0_, cnt in xdesc['ranges']:
            ins(f'cmp.l #{d0_}, %d2')
            ins(f'bcs.s 5{rank}f')
            ins(f'cmp.l #{d0_ + cnt - 1}, %d2')
            ins(f'bhi.s 5{rank}f')
            ins(f'moveq #{first + rank}, %d5')
            ins('bra.w 2f')
            lab(f'5{rank}')
    lab('2')
    ins('jmp 0x4005a384')
    lab('1')
    ins('jmp 0x4005a346')
    if xdesc:
        a.append('\t.globl\tpid_hook')
        lab('pid_hook')
        ins('move.l 4(%sp), %d0')
        ins(f'sub.l #{XK0}, %d0')
        ins('moveq #3, %d1')
        ins('cmp.l %d0, %d1')
        ins('bcs.s 8f')
        ins('move.l 8(%sp), %d1')
        ins(f'sub.l #{first}, %d1')
        ins(f'cmpi.l #{n}, %d1')
        ins('bcc.s 7f')
        ins('lsl.l #4, %d1')
        ins('lsl.l #2, %d0')
        ins('add.l %d0, %d1')
        ins('lea xtab, %a0')
        ins('move.l (%a0,%d1.l), %d0')
        ins('rts')
        lab('7')
        ins('moveq #0, %d0')
        ins('rts')
        lab('8')
        ins('move.l %a2, -(%sp)')
        ins('moveq #32, %d0')
        ins('move.l %d2, -(%sp)')
        ins(f'jmp {PARAM_ID + 6:#x}')
        for name, va, lo, redo in (('cc_hook', CC_FOR, 20, ('move.l %d2, -(%sp)', 'moveq #127, %d2', 'move.l 8(%sp), %d1')), ('nrpn_hook', NRPN_FOR, 128 + 40, ('move.l %d2, -(%sp)', 'move.l 8(%sp), %d1'))):
            a.append(f'\t.globl\t{name}')
            lab(name)
            ins('move.l 12(%sp), %d0')
            ins(f'sub.l #{lo}, %d0')
            ins('moveq #3, %d1')
            ins('cmp.l %d0, %d1')
            ins('bcs.s 8f')
            ins('moveq #5, %d1')
            ins('cmp.l 4(%sp), %d1')
            ins('bcs.s 8f')
            ins('move.l 8(%sp), %d1')
            ins(f'sub.l #{first}, %d1')
            ins(f'cmpi.l #{n}, %d1')
            ins('bcc.s 8f')
            ins('lsl.l #4, %d1')
            ins('lsl.l #2, %d0')
            ins('add.l %d0, %d1')
            ins('lea xtab, %a0')
            ins('move.l (%a0,%d1.l), %d0')
            ins('beq.s 8f')
            ins('rts')
            lab('8')
            for i in redo:
                ins(i)
            ins(f"jmp {va + (8 if name == 'cc_hook' else 6):#x}")
        a.append('\t.balign\t4')
        lab('xtab')
        for rank in range(n):
            ins('.long\t' + ', '.join((str(x) for x in xdesc['rows'].get(rank, (0, 0, 0, 0)))))
    return '\n'.join(a) + '\n'
FTUN = 43
UI_REC = 1084692308

def lofi_khz(r):
    return round(48 * 2 ** (-86 * r / 1536))

def lofi_asm():
    khz = ', '.join((str(lofi_khz(r)) for r in range(1, 65)))
    return f'\n\t.globl\tlofi_step, lofi_fmt, lofi_draw\nlofi_step:\n\tmove.l\t8(%sp), %d0\n\taddi.l\t#0x80, %d0\n\tandi.l\t#0xffffff00, %d0\n\tmove.l\t12(%sp), %d1\n\tbpl.s\t1f\n\tneg.l\t%d1\n\taddi.l\t#0xff, %d1\n\tandi.l\t#0xffffff00, %d1\n\tsub.l\t%d1, %d0\n\tbra.s\t2f\n1:\taddi.l\t#0xff, %d1\n\tandi.l\t#0xffffff00, %d1\n\tadd.l\t%d1, %d0\n2:\tcmp.l\t16(%sp), %d0\n\tbge.s\t3f\n\tmove.l\t16(%sp), %d0\n3:\tcmp.l\t20(%sp), %d0\n\tble.s\t4f\n\tmove.l\t20(%sp), %d0\n4:\trts\nlofi_fmt:\n\tmove.l\t8(%sp), %d0\n\taddi.l\t#0x80, %d0\n\tasr.l\t#8, %d0\n\tbpl.s\t1f\n\tmoveq\t#0, %d0\n1:\tmoveq\t#127, %d1\n\tcmp.l\t%d1, %d0\n\tble.s\t2f\n\tmove.l\t%d1, %d0\n2:\tmoveq\t#64, %d1\n\tsub.l\t%d0, %d1\n\tbeq.s\t5f\n\tbmi.s\t3f\n\tlea\tlofi_khz, %a0\n\tmvz.b\t-1(%a0,%d1.l), %d0\n\tlea\tlofi_s_k, %a0\n\tbra.s\t4f\n3:\tmoveq\t#65, %d1\n\tsub.l\t%d1, %d0\n\tmoveq\t#10, %d1\n\tmuls.l\t%d1, %d0\n\tmoveq\t#62, %d1\n\tdivs.l\t%d1, %d0\n\tmoveq\t#12, %d1\n\tsub.l\t%d0, %d1\n\tmove.l\t%d1, %d0\n\tlea\tlofi_s_b, %a0\n4:\tmove.l\t%d0, -(%sp)\n\tmove.l\t%a0, -(%sp)\n\tmove.l\t20(%sp), -(%sp)\n\tjsr\t0x40000e6e\n\tlea\t12(%sp), %sp\n\trts\n5:\tpea\t0x40124b67\n\tmove.l\t16(%sp), -(%sp)\n\tjsr\t0x40000e6e\n\taddq.l\t#8, %sp\n\trts\nlofi_draw:\n\tlea\t-24(%sp), %sp\n\tmove.l\t%sp, %d0\n\tmove.l\t%d0, -(%sp)\n\tmove.l\t36(%sp), -(%sp)\n\tclr.l\t-(%sp)\n\tbsr.w\tlofi_fmt\n\tlea\t12(%sp), %sp\n\tpea\t0x401429ec\n\tpea\t20(%sp)\n\tjsr\t0x40072260\n\taddq.l\t#8, %sp\n\tmove.l\t%sp, %d0\n\tmove.l\t%d0, -(%sp)\n\tpea\t0x40124b58\n\tpea\t2\n\tmove.l\t56(%sp), -(%sp)\n\tmove.l\t56(%sp), -(%sp)\n\tpea\t36(%sp)\n\tmove.l\t60(%sp), -(%sp)\n\tjsr\t0x40071a04\n\tlea\t28(%sp), %sp\n\tpea\t16(%sp)\n\tjsr\t0x40072080\n\tlea\t28(%sp), %sp\n\trts\nlofi_s_k:\t.asciz\t"%dK"\nlofi_s_b:\t.asciz\t"%dB"\nlofi_khz:\t.byte\t{khz}\n\t.balign\t2\n'

def probe_asm(syms, prof=None):
    g = lambda n: f'{syms[n]:#x}'
    extra = ''
    out = f"\n\t.globl\taudio_probe\naudio_probe:\n\tmove.l\t(%sp)+, {g('gov_ret_audio')}\n\tmove.l\t0xfc07000c, %d1\n\tmove.l\t%d1, {g('gov_t0_audio')}\n{extra}\tjsr\t0x4005979e\n\tmove.l\t%d0, -(%sp)\n\tjsr\t{g('audio_end')}\n\tmove.l\t(%sp)+, %d0\n\tmove.l\t{g('gov_ret_audio')}, -(%sp)\n\trts\n"
    for name, (target, ret, t0, t1) in (prof or {}).items():
        out += f'\n\t.globl\t{name}\n{name}:\n\tmove.l\t(%sp)+, {g(ret)}\n\tmove.l\t0xfc07800c, %d1\n\tmove.l\t%d1, {g(t0)}\n\tjsr\t{target:#x}\n\tmove.l\t%d0, -(%sp)\n\tmove.l\t0xfc07800c, %d0\n\tmove.l\t%d0, {g(t1)}\n\tmove.l\t(%sp)+, %d0\n\tmove.l\t{g(ret)}, -(%sp)\n\trts\n'
    return out

def dispatch_asm(syms, rnd_at, drone=()):
    g = lambda n: f'{syms[n]:#x}'
    pick = ''.join((f'\tcmpi.l\t#{e}, %d0\t\t/* la piste est sur une machine qui bourdonne */\n\tbne.s\t5f\n\ttst.w\t0x20(%a2)\t\t/* GATE */\n\tbeq.s\t5f\n\tmove.l\t%d0, %d4\t\t/* la voix la joue sans attendre un trig */\n5:\n' for e in drone))
    pick = f'\tmove.l\t%d4, -(%sp)\t\t/* d4 gardé, rendu à la fin */\n\tmoveq\t#0, %d0\n\tmove.b\t0x12(%a2), %d0\t\t/* machine de la piste */\n{pick}' if drone else ''
    hold = ''.join((f'\tcmpi.l\t#{e}, %d4\t\t/* machine qui bourdonne avec GATE */\n\tbne.s\t6f\n\ttst.w\t0x20(%a2)\n\tbeq.s\t6f\n\tmoveq\t#1, %d0\t\t\t/* GATE mis : compte comme un trig */\n6:\n' for e in drone))
    out = '8:\tmove.l\t(%sp)+, %d4\n' if drone else ''
    return f"\n\t.globl\tdispatch\ndispatch:\n\tcmp.l\t%d4, %d0\n\tbcs.w\t9f\t\t\t/* machine hors borne : rien, comme l'OS */\n{pick}\tmove.l\t%d1, -(%sp)\t\t/* modulation de note, pour update */\n\tmove.l\t%d4, -(%sp)\t\t/* voice_gate(piste, trig, moteur) */\n\tmove.l\t(%a5), %d0\n\tor.l\t(%a3), %d0\n{hold}\tmove.l\t%d0, -(%sp)\n\tmove.l\t%d2, -(%sp)\n\tjsr\t{g('voice_gate')}\n\tlea\t12(%sp), %sp\n\tmove.l\t(%sp)+, %d1\n\ttst.l\t%d0\n\tbeq.s\t3f\n\tmovea.l\t%d3, %a0\t\t/* pas calculée : sortie à zéro */\n\tmoveq\t#31, %d0\n2:\tclr.l\t(%a0)+\n\tsubq.l\t#1, %d0\n\tbpl.s\t2b\n\tbra.w\t{('8f' if drone else '9f')}\n3:\tmovea.l\t%d6, %a0\t\t/* update puis render, exactement comme l'OS */\n\tmovea.l\t(%a0,%d4.l*4), %a1\n\tmove.l\t%a2, -(%sp)\n\tmove.l\t%fp, -(%sp)\n\tmove.l\t%d1, -(%sp)\n\tjsr\t(%a1)\n\tmove.l\t%fp, -(%sp)\n\tmove.l\t%d3, -(%sp)\n\tlea\t{rnd_at:#x}, %a0\n\tmovea.l\t(%a0,%d4.l*4), %a1\n\tjsr\t(%a1)\n\tlea\t20(%sp), %sp\n\tmove.l\t%d3, -(%sp)\t\t/* voice_after(piste, sortie) */\n\tmove.l\t%d2, -(%sp)\n\tjsr\t{g('voice_after')}\n\taddq.l\t#8, %sp\n{out}9:\tjmp\t{DISPATCH[1]:#x}\n"

def own_code(tmp, machines, rnd_at, lay, tg, own):
    lo, hi = own['boot2']
    sram = []
    blobs = {}
    for name, at, defs in (('.stub', gx.CAVE, ['-DAPLIB', f'-DAFTER={lo:#x}', f"-DPAYLOAD_SRC={(tg['at'] if tg else BASE + gx.IMAGE_LEN):#x}", *([f"-DCHAIN_TO={tg['boot_extra_hook']:#x}"] if tg else [])]), ('.boot2', lo, ['-DBOOT2', *sram, *own.get('boot2_defs', ())])):
        o, elf, b = (tmp / f'{name[1:]}.o', tmp / f'{name[1:]}.elf', tmp / f'{name[1:]}.bin')
        gx.run([gx.CROSS + 'gcc', '-mcpu=54418', '-c', str(gx.SRC / 'stub.S'), '-o', str(o), f'-DPAYLOAD_DST={gx.DST_CODE:#x}', *defs])
        gx.run([gx.CROSS + 'ld', '-Ttext', f'{at:#x}', '-o', str(elf), str(o)])
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', '.text', str(elf), str(b)])
        blobs[name] = b.read_bytes()
    if lo % 4 or lo + len(blobs['.boot2']) > hi:
        raise SystemExit(f"!! 2e étage du crochet : {len(blobs['.boot2'])} o, place {lo:#x}..{hi:#x}")
    br = own['bridge']
    blobs.update({'.bridge': br['bridge'], 'hot': br['hot']})
    stubs, ssyms = assemble_detours(tmp, machines, br['syms'], rnd_at, tg)
    return (blobs, br['syms'], stubs, ssyms)

def drone_entries(machines, tg):
    d = [6 + i for i, m in enumerate(machines) if m.get('drone')]
    return d

def lofi_index(machines):
    lofi = [i for i, m in enumerate(machines) if m.get('lofi')]
    if len(lofi) > 1:
        raise SystemExit('!! une seule machine lo-fi')
    return lofi[0] if lofi else None
BOUNDS_ASM = None

def detours_text(machines, syms, rnd_at, tg):
    ui = {76 + 5 * i + slot if slot < 10 else XD['rows'][i][slot - 10]: fns for i, m in enumerate(machines) for slot, fns in m.get('ui', {}).items()}
    xd = XD
    return detours_asm(len(machines), [m['image'] for m in machines], [76 + 5 * i for i in range(len(machines))], tg, lofi=lofi_index(machines), ui=ui, xdesc=xd) + probe_asm(syms) + (dispatch_tg_asm(syms, rnd_at, tg) if tg else dispatch_asm(syms, rnd_at, drone_entries(machines, tg))) + (BOUNDS_ASM if len(machines) > MOVEQ_EXTRA else '')

def assemble_detours(tmp, machines, syms, rnd_at, tg, text=None):
    src, o, e, b = (tmp / 'det.S', tmp / 'det.o', tmp / 'det.elf', tmp / 'det.bin')
    src.write_text(text or detours_text(machines, syms, rnd_at, tg))
    gx.run([gx.CROSS + 'gcc', '-mcpu=54418', '-c', str(src), '-o', str(o)])
    gx.run([gx.CROSS + 'ld', '-Ttext', f'{STUBS:#x}', '-o', str(e), str(o)])
    gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', '.text', str(e), str(b)])
    ssyms = {p[-1]: int(p[0], 16) for p in (l.split() for l in gx.run([gx.CROSS + 'nm', str(e)]).splitlines()) if len(p) == 3}
    stubs = b.read_bytes()
    if STUBS + len(stubs) > DATA:
        raise SystemExit('!! détours trop grands')
    return (stubs, ssyms)
END_LIMIT = 1075838976

def tweak_id(codes, generic=False, meter=False, tg=False):
    if tg:
        return 'syntakt-tg-' + '-'.join(codes)
    return 'syntakt-meter' if meter else subset_id(codes, generic)

def build_tweak(img, st_img, codes, generic=False, meter=False, tg=None, own=None):
    first = TG_FIRST if tg else 6
    machines = [dict({}[c], code=c, index=first + i) for i, c in enumerate(codes)]
    if own:
        machines += [dict(m, index=first + len(machines) + i) for i, m in enumerate(own['machines'])]
        for m in machines:
            if m.get('name') in own.get('ui', {}):
                m['ui'] = own['ui'][m['name']]
    n = len(machines)
    global XDESC, XD
    XD, XDESC = (None, 0)
    xl = own.get('xdesc') if own else None
    if xl:
        x0 = g7.NDESC + 5 * n
        XD = dict(first=x0, rows={}, ranges=[], descs=[])
        for name, ds in xl:
            rank = next((i for i, m in enumerate(machines) if m.get('name') == name))
            row = [0, 0, 0, 0]
            start = x0 + len(XD['descs'])
            for j, d in enumerate(ds):
                if d:
                    row[j] = x0 + len(XD['descs'])
                    XD['descs'].append((d[0], d[1], XK0 + j, d[2]))
            XD['rows'][rank] = row
            XD['ranges'].append((rank, start, x0 + len(XD['descs']) - start))
        XD['total'] = XDESC = len(XD['descs'])
    set_rows(n)
    global STUBS
    STUBS = PAY + (OWN_STUBS if not codes else LAYOUT['STUBS'])
    cur = tg['img'] if tg else img
    u32 = lambda va: struct.unpack_from('>I', cur, va - BASE)[0]
    an, lay = ({'patches': []}, None)
    size = (own['end'] if own else lay['end']) - gx.DST_CODE
    if BIG_END:
        size = max(BIG_END, own.get('high_end', 0)) - gx.DST_CODE
    nm = first + n
    top = nm - 1
    names_at, upd_at, rnd_at, vec_at, map_at = (DATA, DATA + 4 * nm, DATA + 8 * nm, DATA + 12 * nm, DATA + 16 * nm)
    strings = [m.get('disp', m['name']) for m in machines] + [k[i] for m in machines for k in m['knobs'] for i in (0, 1)] + [d[i] for d in (XD['descs'] if XD else ()) for i in (0, 1)]
    at, addr = (map_at + (nm + 3 & ~3), {})
    for s_ in strings:
        if s_ not in addr:
            addr[s_] = at
            at += len(s_) + 1
    meter_at = at
    jumps = g7.JUMPS + g8.JUMPS8
    bound_sites = [va for va in g7.BOUNDS if va not in {j[0] for j in jumps}]
    global BOUNDS_ASM
    BOUNDS_ASM = '.text\n' + desc_bounds.asm(cur, bound_sites, g7.NDESC + 5 * n + XDESC) if n > MOVEQ_EXTRA else None

    def compile_(d, segs=None):
        if own:
            return own_code(pathlib.Path(d), machines, rnd_at, lay, tg, own)
        return compile_code(pathlib.Path(d), machines, size // 4, meter_at if meter else None, rnd_at, nm, gx.move, lay, tg, segs)
    with tempfile.TemporaryDirectory() as d:
        blobs, syms, stubs, ssyms = compile_(d)
    names = [u32(g7.NAMES + 4 * i) for i in range(6)] + [addr[m.get('disp', m['name'])] for m in machines]
    pad = ([u32(g7.UPDATE_TAB)] * (first - 6), [u32(g7.RENDER_TAB)] * (first - 6))
    upd = [u32(g7.UPDATE_TAB + 4 * i) for i in range(6)] + pad[0] + [m['update'] if 'code' not in m else syms[f"bridge_update_{m['engine']}"] for m in machines]
    rnd = [u32(g7.RENDER_TAB + 4 * i) for i in range(6)] + pad[1] + [m['render'] if 'code' not in m else syms[f"bridge_render_{m['engine']}"] for m in machines]
    data = bytearray()
    for t in (names, upd, rnd, range(1, nm + 1)):
        data += b''.join((g7.be32(x) for x in t))
    data += cur[MAP - BASE:MAP - BASE + 6] + bytes(range(6, nm)) + bytes((nm + 3 & ~3) - nm)
    for s_ in addr:
        data += s_.encode('ascii') + b'\x00'
    if DATA + len(data) > DATA_END:
        raise SystemExit('!! données')
    new = bytearray()
    for m in machines:
        for k, (long_, short, default, *rng) in enumerate(m['knobs']):
            e = bytearray(img[g7.DESC + (g7.SNARE_DESC + k) * g7.DSTRIDE - BASE:][:g7.DSTRIDE])
            e[0:4] = g7.be32(6)
            if rng:
                e[8:12], e[12:16] = (g7.be32(rng[0] << 8), g7.be32(rng[1] << 8))
            e[16:20] = g7.be32(default << 8)
            e[44:48] = g7.be32(addr[long_])
            e[52:56] = g7.be32(addr[short])
            new += e
        e = bytearray(img[g7.DESC + (g7.SNARE_DESC + 4) * g7.DSTRIDE - BASE:][:g7.DSTRIDE])
        e[16:20] = g7.be32(m['decay'] << 8)
        new += e
    if XD:
        for long_, short, k, default in XD['descs']:
            e = bytearray(img[g7.DESC + g7.SNARE_DESC * g7.DSTRIDE - BASE:][:g7.DSTRIDE])
            e[0:4], e[4:8] = (g7.be32(6), g7.be32(k))
            e[16:20] = g7.be32(default << 8)
            e[24:28] = g7.be32(20 + k - XK0 << 16 | 65535)
            e[28:32] = g7.be32(128 + 40 + k - XK0)
            e[44:48], e[52:56] = (g7.be32(addr[long_]), g7.be32(addr[short]))
            new += e
    ndesc = g7.NDESC + 5 * n + XDESC
    check_room(n, nm)
    writes = []

    def w(va, old, new_):
        if cur[va - BASE:va - BASE + len(old)] != old:
            raise SystemExit(f'!! {va:#x} : {old.hex()} attendu, {cur[va - BASE:va - BASE + len(old)].hex()} trouvé')
        writes.append({'off': va - BASE, 'old': old.hex(), 'new': new_.hex()})

    def moveq(va, old, new_, reg_byte):
        w(va, bytes([reg_byte, old]), bytes([reg_byte, new_]))

    def jmp(va):
        return bytes.fromhex('4ef9') + g7.be32(va)
    stub = blobs['.stub']
    w(gx.CAVE, b'\xff' * len(stub), stub)
    red = sprites.redirect_write(gx.CAVE)
    w(BASE + red['off'], bytes.fromhex(red['old']), bytes.fromhex(red['new']))
    w(gx.HOOK, bytes.fromhex(gx.HOOK_OLD), bytes.fromhex('4ef9') + g7.be32(gx.CAVE) + bytes.fromhex('4e71'))
    names_src = tg['sampler_name_table'] if tg else g7.NAMES
    moved = {g7.DESC: DESCN, g7.DESC + 8: DESCN + 8, g7.DESC + 32: DESCN + 32, g7.ROWS: ROWSN, g7.CCROWS: CCROWSN, names_src: names_at, g7.UPDATE_TAB: upd_at, g7.RENDER_TAB: rnd_at, MAP: map_at}
    want = {g7.DESC: 34, g7.DESC + 8: 1, g7.DESC + 32: 2, g7.ROWS: 4 if tg else 5, g7.CCROWS: 2, MAP: 1, g7.RENDER_TAB: 0 if tg else 1}
    for old, new_ in moved.items():
        rs = g7.refs32(cur, old)
        if len(rs) != want.get(old, 1):
            raise SystemExit(f'!! références à {old:#x} : {len(rs)}')
        for va in rs:
            if DISPATCH[0] <= va < DISPATCH[1]:
                continue
            w(va, g7.be32(old), g7.be32(new_))
    w(DISPATCH[0], cur[DISPATCH[0] - BASE:DISPATCH[0] - BASE + 6], jmp(ssyms['dispatch']))
    for va in bound_sites:
        b0, b1 = (cur[va - BASE], cur[va - BASE + 1])
        w(va, cur[va - BASE:va - BASE + 6], jmp(ssyms[f'bound_{va:x}']))
    for va, reg in ((1074429370, 114), (1074429428, 112), (1074112166, 114), (1073825700, 112), (1073825962, 114), (1073825970, 112), (1074406880, 112)):
        moveq(va, cur[va - BASE + 1], top, reg)
    moveq(1074111858, 5, 6, 114)
    w(1074111160, bytes.fromhex(OS('13270:4:651cad1d5c459faf')), bytes.fromhex('4878') + (32 * nm).to_bytes(2, 'big'))
    w(1074407074, bytes.fromhex(OS('a22a2:6:d40a9bb01f4d0cb0')), jmp(ssyms['marks']))
    if not tg:
        for va in (1073854108, 1074413734, 1074417584):
            moveq(va, 5, 1, 112)
    chained = {1074061148: 'descr_hook', 1074061174: 'descr_b_hook'}
    for va, old, sym in jumps:
        old = bytes.fromhex(old)
        w(va, old, jmp(ssyms[sym]))
    for va, old, sym in g7.CALLS:
        w(va, bytes.fromhex(old), bytes.fromhex('4eb9') + g7.be32(ssyms[sym]) + bytes.fromhex('4e71'))
    if XD:
        w(PARAM_ID, bytes.fromhex(PARAM_ID_OLD), jmp(ssyms['pid_hook']))
        w(CC_FOR, bytes.fromhex(CC_FOR_OLD), jmp(ssyms['cc_hook']) + bytes.fromhex('4e71'))
        w(NRPN_FOR, bytes.fromhex(NRPN_FOR_OLD), jmp(ssyms['nrpn_hook']))
    w(AUDIO_CALL, bytes.fromhex(OS('58f82:6:bc2910c59a0d8e69')), bytes.fromhex('4eb9') + g7.be32(ssyms['audio_probe']))
    if own and own.get('chord_at'):
        ptrs = [u32(CHORD_PTRS + 4 * i) for i in range(31)]
        w(CHORD_PTRS, b''.join((g7.be32(x) for x in ptrs)), b''.join((g7.be32(chord_moved(x, dict(chord_at=own['chord_at']))) for x in ptrs)))
    parts = [{'dest': f'{dst:#x}', 'syntakt': [f'{lo:#x}', f'{hi:#x}']} for lo, hi, dst in (lay['copies'] if codes else ())]
    for lo, hi, dst in gx.ST_SRAM_INIT if codes else ():
        parts.append({'dest': f'{gx.move(dst):#x}', 'syntakt': [f'{lo:#x}', f'{hi:#x}']})
    parts += [{'dest': f'{a:#x}', 'hex': '4e71'} for a in (lay['pads'] if codes else ())]
    for lo, hi in CHORD_BANKS if not own else ():
        src = next((s_ + lo - d_ for s_, e_, d_ in CY_SRAM_INIT if d_ <= lo and hi <= d_ + e_ - s_))
        parts.append({'dest': f'{chord_moved(lo, lay):#x}', 'cycles': [f'{src:#x}', f'{src + hi - lo:#x}']})
    parts += [{'dest': f'{stage:#x}', 'hex': code.hex()} for stage, code, _ in blobs['hot']]
    parts += [{'dest': f'{DST_BRIDGE:#x}', 'hex': blobs['.bridge'].hex()}, {'dest': f'{STUBS:#x}', 'hex': stubs.hex()}, {'dest': f'{DATA:#x}', 'hex': bytes(data).hex()}, {'dest': f'{DESCN:#x}', 'cycles': [f'{g7.DESC:#x}', f'{g7.DESC + g7.NDESC * g7.DSTRIDE:#x}']}, {'dest': f'{DESCN + g7.NDESC * g7.DSTRIDE:#x}', 'hex': bytes(new).hex()}] + big_parts(n) + (own['parts'] + [{'dest': f"{own['boot2'][0]:#x}", 'hex': blobs['.boot2'].hex()}] if own else [])
    reloc = [[f'{at_:#x}', old.hex(), new_.hex()] for at_, old, new_ in an['patches']]
    lo_, hi_ = (g7.DESC - BASE, g7.DESC - BASE + g7.NDESC * g7.DSTRIDE)
    final, orig = (bytearray(cur[lo_:hi_]), img[lo_:hi_])
    alg = g7.ALG_DESC * g7.DSTRIDE + 12
    if struct.unpack_from('>I', final, alg)[0] != first - 1 << 8:
        raise SystemExit('!! max du paramètre Algorithm')
    struct.pack_into('>I', final, alg, top << 8)
    reloc += [[f'{DESCN + k:#x}', orig[k:k + 4].hex(), final[k:k + 4].hex()] for k in range(0, len(final), 4) if final[k:k + 4] != orig[k:k + 4]]
    append = {'at': f"{(tg['at'] if tg else BASE + gx.IMAGE_LEN):#x}", 'dest': f'{gx.DST_CODE:#x}', 'size': size, 'syntakt': {'os': dict(os_dsp.OFFICIAL), 'section': 7, 'section_sha256': os_dsp.DSP_SHA256}, 'parts': parts, 'reloc': reloc}
    if not codes:
        del append['syntakt']
    append['compress'] = 'aplib'
    if len(stub) > sprites.zone(gx.CAVE)[1] or gx.CAVE + len(stub) > STUB_END:
        raise SystemExit(f'!! crochet de démarrage trop grand pour sa place ({len(stub)} o)')
    writes.sort(key=lambda x: x['off'])
    for a_, b_ in zip(writes, writes[1:]):
        if a_['off'] + len(a_['new']) // 2 > b_['off']:
            raise SystemExit(f"!! écritures qui se chevauchent en {BASE + b_['off']:#x}")
    tid = tweak_id(codes, generic, meter, bool(tg))
    which = ', '.join((f"{m['name']} = {m['label']} (machine {m['index'] + 1})" for m in machines))
    out = {'id': tid, 'order': ((92 if PROFILE else 91) if meter else 31) if tg else 90 if meter else 24, 'name': (("DIAGNOSTIC, profil de l'interruption audio. " if PROFILE and tg else 'DIAGNOSTIC, compteur de charge. ') if meter else '') + ('Model-TG + ' if tg else '') + 'Vrais moteurs du Syntakt en machines ajoutées : ' + ', '.join((f"{m['name']} ({m['label']})" for m in machines)), 'description': (["FIRMWARE DE PROFILAGE (notes/31 §7) : l'écran MACHINES affiche « pic/moyenne », en % de la durée d'un", 'bloc, mis à jour toutes les 0,5 s : machine 1 tout (comme la page System de Model-TG), 2 début de', "l'interruption, 3 fonction audio avant les voix, 4 boucle des voix, 5 entre les voix et la sortie,", "6 sortie (mix, effets d'envoi et master), 7 notre compteur habituel. À n'utiliser que pour mesurer."] if meter and PROFILE and tg else ["FIRMWARE DE DIAGNOSTIC (notes/23, notes/27) : l'écran MACHINES affiche, pour chaque machine,", '« moyenne/voix » (charge moyenne, coût de la voix qui joue cette machine) ou « pic/moyenne » de la', "charge audio, en % de la durée d'un bloc de 32 échantillons, mis à jour toutes les 0,5 s.", "À n'utiliser que pour mesurer."] if meter else []) + (["Version combinée avec Model-TG (notes/31) : s'ajoute après model-tg-st, le Sampler reste la 7e machine,", 'les moteurs du Syntakt suivent : ' + which + '.'] if tg else ['Moteurs du Syntakt (OS 1.42 ou 1.41) extraits AU BUILD de TON Syntakt_OS1.42.syx, en machines ajoutées après', "les 6 d'origine (notes/20) : " + which + '.']) + ['Potards propres, noms et défauts du Syntakt. Généré par tools/payload.py' + (' --tg.' if tg else '.'), 'Demande build.py --syntakt Syntakt_OS1.42.syx. Aucun octet Elektron dans ce fichier.'], 'gov': {k: f'{syms[k]:#x}' for k in sorted(syms) if k.startswith(('gov_', 'prof_')) or k in ('audio_end', 'voice_gate', 'voice_after')}, 'device': 'Model:Cycles', 'os': '1.13', 'section': 3}
    out.update({'conflicts': sorted(set() - {tid}), 'writes': writes, 'append': append})
    if not tg:
        out = usb_steady.add_to(out)
        out = voice_loop.add_to(out)
    out['gov'] = own['bridge']['gov']
    out['description'].append(gov_asm.NOTE)
    return (out, ndesc)
