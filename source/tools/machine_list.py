from stock import OS
import pathlib
import struct
import subprocess
import tempfile
import machine_icons
import sprites
BASE = 1073742848
HOOK = 1074407074
HOOK_OLD = OS('a22a2:6:d40a9bb01f4d0cb0')
ROWS_PEA = 1074111160
MAIN, AUX = (1075370264, 1075243640)
NOTE = 'Écran MACHINES en liste au-delà de 7 machines (tools/machine_list.py, notes/59) : titre, 3 lignes, « > », flèches et compteur comme le navigateur des sons ; code dans les masques de sprites libérés 0x4018d918 et 0x4016ea78.'
FONT = 1089082572
PRINTF = 1074207236
FILL = 1074204138
ROUND = 1074204412
BOX = 1074204526
SPRITE = 1074208164
FONT_H = 1074209430
UP_END, UP, DOWN_END, DOWN = (1090396380, 1090399064, 1090394956, 1090398800)
END = 1074407174
ROWS, Y0, DY, X_CUR, X_NAME, X_ARROW, Y_UP, Y_DOWN = (4, 39, 12, 41, 48, 121, 43, 2)
X_COUNT = 126
SMALL = 1090402380
X_ICON, Y_ICON = (20, 24)

def asm(nm, own=None):
    own_ok = f"\tbcs.s 5f\n\tmove.l %a5, %d0                         | ou l'une des nôtres\n\tsubi.l #{own[0]:#x}, %d0\n\tcmpi.l #{28 * own[1]}, %d0\n\tbcc.s 1f\n5:" if own else '\tbcc.s 1f'
    last = nm - ROWS
    return f"""\n| Liste de l'écran MACHINES (tools/machine_list.py). À l'entrée (0x400a26a2) : d2 = écran, d3 = machine choisie,\n| d4 = sa petite image (descripteur dans *0x40fe384c, posé par l'OS ou drum_icons), 35(sp) = machine verrouillée sur\n| un trig. d4, d5, a2..a5 sont rendus par la fin (moveml de 0x400a2706), qui compte aussi les 6 arguments de l'appel\n| 0x400a26f2 de l'origine, sauté ici.\n\t.section .text.main,"ax"\n\t.globl\tmachine_list\nmachine_list:\n\tmovea.l %d4, %a5                        | petite image, gardée\n\tmoveq #0, %d5\n\tmove.b 35(%sp), %d5\n\tmovea.l 0x400a2614, %a3                 | table des noms\n\tclr.l -(%sp)                            | efface tout l'écran\n\tpea 0x40\n\tpea 0x80\n\tclr.l -(%sp)\n\tclr.l -(%sp)\n\tmove.l %d2, -(%sp)\n\tjsr {FILL:#x}\n\tlea 24(%sp), %sp\n\tmove.l %a5, %d0                         | l'image de la machine, si c'est bien l'une des 6 de l'OS\n\tsub.l {SMALL:#x}, %d0\n\tcmpi.l #{28 * 6}, %d0\n{own_ok}\n\tpea 0x1\n\tpea {Y_ICON}\n\tpea {X_ICON}\n\tmove.l %a5, -(%sp)\n\tmove.l %d2, -(%sp)\n\tjsr {SPRITE:#x}\n\tlea 20(%sp), %sp\n1:\tmoveq #2, %d0                           | titre et compteur, puis inversés\n\tmoveq #0x35, %d1\n\tlea ml_title, %a0\n\tjsr ml_print\n\tmovea.l %d3, %a1\n\taddq.l #1, %a1\n\tmovea.w #{nm}, %a4\n\tlea ml_count, %a0\n\tmoveq #{X_COUNT}, %d0\n\tmoveq #0x35, %d1\n\tmovea.w #4, %a5                         | à droite\n\tjsr ml_print_f\n\tmoveq #-1, %d0\n\tmove.l %d0, -(%sp)\n\tpea 0x33\n\tpea 0x7f\n\tpea 0x3f\n\tclr.l -(%sp)\n\tmove.l %d2, -(%sp)\n\tjsr {ROUND:#x}\n\tlea 24(%sp), %sp\n\tmove.l %d3, %d4                         | 1re ligne : la machine choisie sur la 2e, sauf aux bouts\n\tsubq.l #1, %d4\n\tbpl.s 1f\n\tmoveq #0, %d4\n1:\tmoveq #{last}, %d0\n\tcmp.l %d0, %d4\n\tble.s 2f\n\tmove.l %d0, %d4\n2:\tmovea.w #{Y0}, %a2                     | y de la ligne\n3:\tmove.l %a2, %d1\n\tlea ml_str, %a0\n\tmove.l %d4, %d0\n\tlsl.l #2, %d0\n\tmovea.l (%a3,%d0.l), %a1\n\tmoveq #{X_NAME}, %d0\n\tjsr ml_print\n\tcmp.l %d3, %d4\n\tbne.s 4f\n\tmoveq #{X_CUR}, %d0\n\tmove.l %a2, %d1\n\tlea ml_cursor, %a0\n\tjsr ml_print\n\ttst.b %d5\n\tbeq.s 4f\n\tpea {FONT:#x}                           | verrouillée : boîte inversée sur la ligne\n\tjsr {FONT_H:#x}\n\taddq.l #4, %sp\n\tmoveq #-1, %d1\n\tmove.l %d1, -(%sp)\n\taddq.l #1, %d0\n\tadd.l %a2, %d0\n\tmove.l %d0, -(%sp)\n\tpea {X_ARROW - 2}\n\tpea -2(%a2)\n\tpea {X_NAME - 2}\n\tmove.l %d2, -(%sp)\n\tjsr {BOX:#x}\n\tlea 24(%sp), %sp\n4:\taddq.l #1, %d4\n\tlea -{DY}(%a2), %a2\n\tcmpa.l #{Y0 - DY * ROWS}, %a2\n\tbne.s 3b\n\tjsr ml_arrows\n\tlea -24(%sp), %sp\n\tjmp {END:#x}\n\n\t.section .text.aux,"ax"\n| printf de l'OS en petite police : x = d0, y = d1, format = a0, arguments a1 et a4 ; ml_print_f : drapeaux a5\nml_print:\n\tsuba.l %a5, %a5\nml_print_f:\n\tmove.l %a4, -(%sp)\n\tmove.l %a1, -(%sp)\n\tmove.l %a0, -(%sp)\n\tmove.l %a5, -(%sp)\n\tmove.l %d1, -(%sp)\n\tmove.l %d0, -(%sp)\n\tpea {FONT:#x}\n\tmove.l %d2, -(%sp)\n\tjsr {PRINTF:#x}\n\tlea 32(%sp), %sp\n\trts\n| flèches : pleines tant que la molette peut encore aller de ce côté\nml_arrows:\n\tmove.l #{UP:#x}, %d0\n\ttst.l %d3\n\tbne.s 1f\n\tmove.l #{UP_END:#x}, %d0\n1:\tmoveq #{Y_UP}, %d1\n\tbsr.s ml_sprite\n\tmove.l #{DOWN:#x}, %d0\n\tmoveq #{nm - 1}, %d1\n\tcmp.l %d3, %d1\n\tbhi.s 2f\n\tmove.l #{DOWN_END:#x}, %d0\n2:\tmoveq #{Y_DOWN}, %d1\nml_sprite:\n\tclr.l -(%sp)\n\tmove.l %d1, -(%sp)\n\tpea {X_ARROW:#x}\n\tmove.l %d0, -(%sp)\n\tmove.l %d2, -(%sp)\n\tjsr {SPRITE:#x}\n\tlea 20(%sp), %sp\n\trts\nml_title:\t.asciz "MACHINES"\nml_count:\t.asciz "%02d/%02d"\nml_str:\t.asciz "%s"\nml_cursor:\t.asciz ">"\n"""

def assemble(nm, cross='m68k-linux-gnu-', own=None):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / 'l.S').write_text(asm(nm, own))
        run = lambda *a: subprocess.run(a, check=True, capture_output=True, text=True).stdout
        run(cross + 'gcc', '-mcpu=54418', '-c', str(d / 'l.S'), '-o', str(d / 'l.o'))
        (d / 'l.ld').write_text(f'SECTIONS {{ .main {MAIN:#x} : {{ *(.text.main) }} .aux {AUX:#x} : {{ *(.text.aux) }} /DISCARD/ : {{ *(*) }} }}')
        run(cross + 'ld', '-T', str(d / 'l.ld'), '-e', 'machine_list', '-o', str(d / 'l.elf'), str(d / 'l.o'))
        out = []
        for sec in ('.main', '.aux'):
            run(cross + 'objcopy', '-O', 'binary', '-j', sec, str(d / 'l.elf'), str(d / 's.bin'))
            out.append((d / 's.bin').read_bytes())
        syms = {p[-1]: int(p[0], 16) for p in (l.split() for l in run(cross + 'nm', str(d / 'l.elf')).splitlines()) if len(p) == 3}
    for (at, room), code in zip((sprites.zone(MAIN), sprites.zone(AUX)), out):
        if len(code) > room:
            raise SystemExit(f"!! liste de l'écran MACHINES : {len(code)} o dans le masque {at:#x} ({room} o)")
    return (out[0], out[1], syms)

def machines_of(tweak):
    w = next((w for w in tweak['writes'] if w['off'] == ROWS_PEA - BASE), None)
    return struct.unpack('>H', bytes.fromhex(w['new'])[2:4])[0] // 32

def add_to(tweak, stock):
    nm = machines_of(tweak)
    hook = next((w for w in tweak['writes'] if w['off'] == HOOK - BASE), None)
    if not hook or hook['old'] != HOOK_OLD or (not hook['new'].startswith('4ef9')):
        return tweak
    mi = tweak.get('symbols', {}).get('mi_icons')
    main, aux, syms = assemble(nm, own=(int(mi, 16), len(machine_icons.ORDER)) if mi else None)
    hook['new'] = '4ef9' + f"{syms['machine_list']:08x}"
    ours = {MAIN - BASE, AUX - BASE} | {sprites.redirect_write(m)['off'] for m in (MAIN, AUX)}
    tweak['writes'] = [w for w in tweak['writes'] if w['off'] not in ours]
    for at, code in ((MAIN, main), (AUX, aux)):
        tweak['writes'] += [{'off': at - BASE, 'old': stock[at - BASE:at - BASE + len(code)].hex(), 'new': code.hex()}, sprites.redirect_write(at)]
    tweak['writes'].sort(key=lambda w: w['off'])
    desc = tweak['description']
    if isinstance(desc, list) and NOTE not in desc:
        desc.append(NOTE)
    return tweak
