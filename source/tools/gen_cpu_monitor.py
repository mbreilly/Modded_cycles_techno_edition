from stock import OS
import argparse
import json
import pathlib
import struct
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import build
import toolchain as gx
import sprites
import os_file as T
SRC = HERE / 'machines' / 'cpu_monitor'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '61-cpu-monitor.json'
BASE = gx.BASE
CAVES = {'.cm_isr': 1075129656, '.cm_cfg': 1075155644, '.cm_row': 1075156028, '.cm_open': 1075180428, '.cm_open2': 1075208172, '.cm_key': 1075219076, '.cm_render': 1075219876, '.cm_bar': 1075231960, '.cm_data': 1075239608, '.cm_vt': 1075247848, '.cm_vl': 1075194332, '.cm_turn': 1075189888, '.cm_r2l': 1075189672, '.cm_r2t': 1075186324, '.cm_r2h': 1075182444}
HOOKS = ((1074108530, OS('59472:6:4ad90bd423a975c4'), 20153, 'cm_out', "fonction audio 0x4005979e : jsr 0x400567ba (étage de sortie) -> jsr cm_out (l'étage, puis la durée du bloc)"), (1073949422, OS('26aa0:6:10552f30e94896a1'), 20217, 'cm_cfg', 'fin du constructeur de Device Config (0x40032726) : moveml 24(sp),d2-d6/a2-fp -> jmp cm_cfg (une ligne de plus)'), (1074429334, OS('a7996:6:7b63b92cb3105816'), 20217, 'cm_vs', "boucle des voix 0x400a7d4a, début d'un tour : move.l d5,d0 ; asr.l d2,d0 ; moveq #1,d1 -> jmp cm_vs"), (1074429496, OS('a7a38:8:a380965b4fa89c28'), 20217, 'cm_ve', "boucle des voix, fin d'un tour : addq.l #1,d2 ; addi.l #128,d3 -> jmp cm_ve ; nop (la durée de la piste)"))
POINTERS = ((1074108012, 1074105438, 'cm_isr', 'installation du vecteur audio (0x4005966a : move.l #0x40058c5e,d0 puis en 0x400002fc) -> cm_isr'),) + tuple(((va, 1074624072, 'cm_led', "LedHandler, emplacement vide (rts) : horloge de l'interface -> cm_led") for va in (1074788792, 1074788984, 1074802800, 1074803124, 1074822680)))
VT_SRC = 1074886936
VT_SLOTS = {8: 1074742218, 12: 1074742406, 16: 1074407724, 24: 1074406602, 76: 1074407604, 96: 1074407718}
CONFLICTS = ['model-tg', 'model-tg-st']
SYMBOLS = ('cm_isr', 'cm_out', 'cm_cfg', 'cm_led', 'cm_ext', 'cm_row', 'cm_lab', 'cm_press', 'cm_nop', 'cm_open', 'cm_add_row', 'cm_render', 'cm_key', 'cm_enc', 'cm_enc_th', 'cm_dtor0', 'cm_dtor1', 'cm_pct', 'cm_bar', 'cm_vt', 'cm_obj', 'cm_t0', 'cm_prev', 'cm_busy', 'cm_per', 'cm_max', 'cm_blk', 'cm_last', 'cm_vs', 'cm_ve', 'cm_th', 'cm_dturn', 'cm_r2', 'cm_t10', 'cm_trk', 'cm_ts', 'cm_pg')

def compile_monitor():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        obj, elf = (d / 'cm.o', d / 'cm.elf')
        gx.run([gx.CROSS + 'gcc', '-mcpu=54418', '-c', str(SRC / 'cpu_monitor.S'), '-o', str(obj)])
        gx.run([gx.CROSS + 'ld', '-T', str(SRC / 'cpu_monitor.ld'), '--no-warn-rwx-segments', '-o', str(elf), str(obj)])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        secs = {}
        for line in gx.run([gx.CROSS + 'objdump', '-h', str(elf)]).splitlines():
            p = line.split()
            if len(p) >= 4 and p[1].startswith('.'):
                secs[p[1]] = (int(p[3], 16), int(p[2], 16))
        for name in secs:
            pass
        out = {}
        for name in CAVES:
            b = d / (name.strip('.') + '.bin')
            gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', name, str(elf), str(b)])
            out[name] = (secs[name][0], b.read_bytes())
    return (out, syms)

def build_tweak(stock):
    secs, syms = compile_monitor()
    for off, val in VT_SLOTS.items():
        if struct.unpack_from('>I', stock, VT_SRC + off - BASE)[0] != val:
            raise SystemExit(f"!! vtable de DrumSelect : +{off:#x} n'est pas {val:#x}")
    writes, used = ([], {})
    for name, mask in CAVES.items():
        addr, code = secs[name]
        size, shared = (sprites.MASKS[mask][0], sprites.MASKS[mask][3])
        if addr != mask or len(code) > size:
            raise SystemExit(f'!! {name} : {len(code)} o à {addr:#x}, place {size} o à {mask:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(mask))
        used[name] = len(code)
    for va, old_hex, op, sym, _ in HOOKS:
        old = bytes.fromhex(old_hex)
        if stock[va - BASE:va - BASE + len(old)] != old:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        new = struct.pack('>HI', op, syms[sym]) + b'Nq' * ((len(old) - 6) // 2)
        writes.append({'off': va - BASE, 'old': old_hex, 'new': new.hex()})
    for va, old_val, sym, _ in POINTERS:
        old = struct.pack('>I', old_val)
        writes.append({'off': va - BASE, 'old': old.hex(), 'new': struct.pack('>I', syms[sym]).hex()})
    writes.sort(key=lambda w: w['off'])
    total = sum(used.values())
    tweak = {'id': 'cpu-monitor', 'order': 61, 'name': 'Charge du processeur (Device Config › CPU)', 'description': ["Une ligne CPU à la fin de Device Config : un appui ouvre une page plein écran, CPU (la part du processeur que prend l'audio, en moyenne glissante) et PEAK (le pire bloc depuis l'ouverture), chacun avec sa barre.", "Return la ferme ; elle se met à jour deux fois par seconde. Mesure de la page System de Model-TG (TinyGregAudio, MIT) : de l'entrée de l'interruption audio à la fin de l'étage de sortie.", 'DATA à droite : la part de chaque piste (T1..T6, TRACKS, OTHER, TOTAL, en dixièmes de %), mesurée sur chaque tour de la boucle des voix ; DATA à gauche : CPU et PEAK.', f'Code et état dans dix masques de sprites 48x22 et cinq 27x27 libérés (tools/sprites.py) : {total} o. Généré par tools/gen_cpu_monitor.py, notes/61.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'conflicts': CONFLICTS, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    return (tweak, syms, used)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((OUT.parent / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak, _, used = build_tweak(stock)
    build.apply_writes(stock, [tweak])
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print('  ' + ', '.join((f'{k} {v} o' for k, v in used.items())))
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre binutils ?)')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures)")
if __name__ == '__main__':
    main()
