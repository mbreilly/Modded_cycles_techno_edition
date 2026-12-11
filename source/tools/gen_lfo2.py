from stock import OS
import argparse
import json
import pathlib
import re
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
SRC = HERE / 'machines' / 'lfo2' / 'lfo2.S'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '69-lfo2.json'
BASE = gx.BASE
MASKS = (1075247304, 1075263560, 1075282088, 1075283176, 1075328440, 1075334648, 1075335944, 1075325752, 1075326504, 1075367240)
SCR = 1110700032
SCR_SIZE = 794
TF_SOFT = OUT.parent / '48-track-filter-soft.json'
HOOKS = ((1074108358, OS('593c6:6:bb81b2c164def9ae'), 'lfo2_audio', 20153, 'fonction audio (0x4005979e) : jsr 0x40091ab2 (les 6 LFO) -> jsr lfo2_audio'), (1074114600, OS('5ac28:6:7f10dfec36b6e0a4'), 'lfo2_save', 20153, 'sauvegarde du son, format 2 (0x4005afa0) : move.w 94(a3),92(a2) -> jsr lfo2_save'), (1074114780, OS('5ac28:6:7f10dfec36b6e0a4'), 'lfo2_save', 20153, 'sauvegarde du son, format 1 (0x4005b054) : move.w 94(a3),92(a2) -> jsr lfo2_save'), (1074114380, OS('5ab4c:6:eff808bf7de3c644'), 'lfo2_load', 20153, 'chargement du son (0x4005aecc), après DEST : move.w 92(a3),d0 ; mvz.w d0,d1 -> jsr lfo2_load'), (1073857500, OS('1bfdc:6:180d636e4b390246'), 'lfo2_ctor', 20153, 'création de la vue LFO : jsr 0x40025798 -> jsr lfo2_ctor'), (1074632696, OS('3a28:6:931cbcba09a160a9'), 'lfo2_dtor', 20217, 'destruction de la vue LFO (0x400d979a) : move.l a2,8(sp) ; movea.l (sp)+,a2 -> jmp lfo2_dtor'), (1073833066, OS('18c4:8:f884edfcc4fdbe8c'), 'l2_lkw', 20217, "écriture d'un verrou (motif de piste, pas, k, valeur) : move.l a2,-(sp) ; move.l d2,-(sp) ; movea.l 12(sp),a2 -> jmp l2_lkw (LFO 1 et LFO 2 verrouillés à part, §8)"))
APPLY = (1074103376, OS('58050:24:b835a65e815a9d86'), 'l2_lkapply')
PTRS = ((1074778448, 'att_get', 'lfo2_get', 'vtable 0x400fd134 [28] : get des réglages de la piste (sur att_get)'), (1074778512, 'att_set', 'lfo2_set', 'vtable 0x400fd134 [92] : set des réglages de la piste (sur att_set)'), (1074796260, 1073892998, 'lfo2_key', 'vtable de la vue LFO 0x401016dc [2] : touche'), (1074796268, 1074013946, 'lfo2_draw', 'vtable de la vue LFO 0x401016dc [4] : dessin'), (1074778492, 1073789250, 'lfo2_cc', "vtable 0x400fd134 [72] : CC sortant d'un réglage changé (page LFO 2 : CC 111..115)"), (1074778456, 1073789744, 'lfo2_lget', "vtable 0x400fd134 [36] : verrou d'un pas, lecture (trig tenu)"), (1074778460, 1073789844, 'lfo2_lset', "vtable 0x400fd134 [40] : verrou d'un pas, écriture (trig tenu)"), (1074778464, 1073789952, 'lfo2_lclr', "vtable 0x400fd134 [44] : verrou d'un pas, effacement"))
BOOT = (1074022508, 'tf_boot', 'lfo2_boot')
DESC, DSTRIDE, D_LFO2 = (1074846944, 56, 9)
S_LFO = 1074947877
LFO2_DESCRIPTORS = ((2, 32512, 28672, 111, 250, 'l2_n_spd', 'l2_s_spd'), (5, 5888, 1024, 112, 251, 'l2_n_mul', 'l2_s_mul'), (5, 3584, 0, 113, 252, 'l2_n_wav', 'l2_s_wav'), (4, 8192, 0, 114, 253, 'l2_n_dst', 'l2_s_dst'), (7, 32512, 16384, 115, 254, 'l2_n_dep', 'l2_s_dep'))
SYMBOLS = ('lfo2_audio', 'lfo2_get', 'lfo2_set', 'lfo2_key', 'lfo2_draw', 'lfo2_ctor', 'lfo2_dtor', 'lfo2_save', 'lfo2_load', 'l2_run', 'l2_field', 'page', 'eat', 'ready', 'view', 'lfo2_cc', 'lfo2_boot', 'lfo2_lget', 'lfo2_lset', 'lfo2_lclr', 'l2_lkw', 'l2_lkapply', 'own', 'lkm')

def tf_syms():
    t = json.loads(TF_SOFT.read_text(encoding='utf-8'))
    return {k: int(v, 16) for k, v in t['symbols'].items()}
CONFLICTS = ['lfo-plus', 'chord-keys']
REQUIRES = ['track-filter-soft']

def sections(path):
    found = []
    for line in gx.run([gx.CROSS + 'objdump', '-h', str(path)]).splitlines():
        m = re.match('\\s*\\d+\\s+(\\.\\S+)\\s+([0-9a-f]+)\\s+([0-9a-f]+)\\s+\\S+\\s+\\S+\\s+2\\*\\*(\\d+)', line)
        if m and int(m.group(2), 16):
            found.append((m.group(1), int(m.group(2), 16), int(m.group(3), 16), 1 << int(m.group(4))))
    return found

def pack(parts, bins, i=0):
    if i == len(parts):
        return True
    name, size, align = parts[i]
    seen = set()
    for b in bins:
        at = b['size'] + align - 1 & -align
        if at + size > b['room'] or (b['size'], b['room']) in seen:
            continue
        seen.add((b['size'], b['room']))
        old = b['size']
        b['parts'].append((name, align))
        b['size'] = at + size
        if pack(parts, bins, i + 1):
            return True
        b['parts'].pop()
        b['size'] = old
    return False

def compile_lfo():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        obj, elf, ld = (d / 'lfo.o', d / 'lfo.elf', d / 'lfo.ld')
        tf = tf_syms()
        gx.run([gx.CROSS + 'gcc', '-mcpu=54418', f'-Wa,--defsym,SCR={SCR:#x}', f"-Wa,--defsym,PREV_GET={tf['att_get']:#x}", f"-Wa,--defsym,PREV_SET={tf['att_set']:#x}", f"-Wa,--defsym,TF_BOOT={tf['tf_boot']:#x}", '-c', str(SRC), '-o', str(obj)])
        parts = [(n, s, max(a, 2)) for n, s, _, a in sections(obj) if n.startswith(('.text.', '.data.'))]
        if [n for n, *_ in sections(obj) if not n.startswith(('.text.', '.data.'))]:
            raise SystemExit('!! section inattendue dans lfo2.o')
        bins = [{'at': va, 'size': 0, 'room': sprites.MASKS[va][0], 'parts': []} for va in MASKS]
        if not pack(sorted(parts, key=lambda p: (-p[1], p[0])), bins):
            raise SystemExit('!! plus de place dans les masques')
        bins = [b for b in bins if b['parts']]
        script = ['SECTIONS {']
        for i, b in enumerate(bins):
            script.append(f"  .m{i} {b['at']:#x} : {{")
            script.extend((f'    . = ALIGN({a}); *({n})' for n, a in b['parts']))
            script.append('  }')
        script += ['  /DISCARD/ : { *(.text) *(.data) *(.bss) *(.comment) *(.note*) *(.eh_frame*) }', '}']
        ld.write_text('\n'.join(script) + '\n')
        gx.run([gx.CROSS + 'ld', '--no-warn-rwx-segments', '--orphan-handling=error', '-T', str(ld), '-o', str(elf), str(obj)])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        out = []
        rooms = {va: sprites.MASKS[va][0] for va in MASKS}
        for name, size, addr, _ in sections(elf):
            binf = d / (name.strip('.') + '.bin')
            gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', name, str(elf), str(binf)])
            out.append((addr, binf.read_bytes().ljust(size, b'\x00')))
    return (sorted(out), syms)

def build_tweak(stock):
    placed, syms = compile_lfo()
    writes = []
    for addr, code in placed:
        size, const, _, kept = sprites.MASKS[addr]
        if [m.start() for m in re.finditer(re.escape(struct.pack('>I', addr)), stock)] != [const - BASE]:
            raise SystemExit(f'!! références imprévues vers le masque {addr:#x}')
        writes.append({'off': addr - BASE, 'old': stock[addr - BASE:addr - BASE + len(code)].hex(), 'new': code.hex()})
        writes.append(sprites.redirect_write(addr))
    for va, old_hex, sym, op, _ in HOOKS:
        old = bytes.fromhex(old_hex)
        if stock[va - BASE:va - BASE + len(old)] != old:
            raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
        new = struct.pack('>HI', op, syms[sym])
        new += b'Nq' * ((len(old) - len(new)) // 2)
        writes.append({'off': va - BASE, 'old': old_hex, 'new': new.hex()})
    va, old_hex, sym = APPLY
    if stock[va - BASE:va - BASE + len(old_hex) // 2].hex() != old_hex:
        raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
    new = struct.pack('>HIH', 20153, syms[sym], 24592) + b'Nq' * 8
    writes.append({'off': va - BASE, 'old': old_hex, 'new': new.hex()})
    tf = tf_syms()
    for va, old_val, sym, _ in PTRS:
        old = struct.pack('>I', tf[old_val] if isinstance(old_val, str) else old_val)
        if not isinstance(old_val, str) and stock[va - BASE:va - BASE + 4] != old:
            raise SystemExit(f"!! pointeur d'origine inattendu en {va:#x}")
        writes.append({'off': va - BASE, 'old': old.hex(), 'new': struct.pack('>I', syms[sym]).hex()})
    va, tsym, sym = BOOT
    writes.append({'off': va - BASE, 'old': struct.pack('>HI', 20153, tf[tsym]).hex(), 'new': struct.pack('>HI', 20153, syms[sym]).hex()})
    lo = DESC + D_LFO2 * DSTRIDE
    old = stock[lo - BASE:lo - BASE + DSTRIDE * len(LFO2_DESCRIPTORS)]
    for i in range(len(LFO2_DESCRIPTORS)):
        if struct.unpack_from('>i', old, DSTRIDE * i)[0] != -1:
            raise SystemExit(f"!! le descripteur {D_LFO2 + i} n'est pas un emplacement libre (groupe -1)")
    rows = b''.join((struct.pack('>14I', 7, k, 0, hi, dflt, 0, cc << 16 | 65535, 4294967295, 0, 0, key, syms[long_], S_LFO, syms[short]) for k, hi, dflt, cc, key, long_, short in LFO2_DESCRIPTORS))
    writes.append({'off': lo - BASE, 'old': old.hex(), 'new': rows.hex()})
    writes.sort(key=lambda w: w['off'])
    used = sum((len(c) for _, c in placed))
    masks = ', '.join((f'{a:#x}' for a, _ in placed))
    tweak = {'id': 'lfo2', 'order': 69, 'name': 'LFO 2 : un deuxième LFO par piste (deuxième appui sur [LFO])', 'description': ['Page LFO : un deuxième appui sur [LFO] passe à LFO 2 (grand « 2 » dans le cadre de gauche), le troisième ferme la page. LFO SPEED / LFO DEPTH et les lignes WAVE, MULT, DEST de la page règlent alors LFO 2.', "LFO 2 a ses SPD, MULT, WAVE, DEST, DEP ; FADE, SPH, MODE et le retrig sont ceux de LFO 1. Même calcul que LFO 1 (la fonction des LFO de l'OS, avec son état à part), formes de Turing comprises.", "Rangé dans les octets bas des mots MULT, WAVE, DEST et MODE de LFO 1 (l'OS n'en lit que l'octet haut) : sauvé avec le son et le pattern, p-lockable ; l'octet bas de DEST va dans l'octet +37 de l'enregistrement du son. Un son d'avant a LFO 2 éteint.", "P-locks (trig tenu, enregistrement en direct) : chaque LFO verrouille sa moitié du mot partagé ; l'autre moitié porte la marque « pas de verrou » (octet haut 0x80, octet bas 0x80, 0xff pour WAVE) et garde la valeur du son à la lecture (crochets vt[36]/[40]/[44], 0x4001646a, 0x40058450).", "Sur la même destination que LFO 1, les deux s'ajoutent. LFO 2 n'est pas calculé quand aucune piste ne lui donne de destination.", f'Code et données : {used} o dans {len(placed)} masques de sprites 34x34 et 47x47 ({masks}) ; mémoire de travail {SCR:#x}..{SCR + SCR_SIZE:#x} (au-dessus du BSS). Généré par tools/gen_lfo2.py, notes/120.', 'MIDI : CC 111 SPD2, 112 MULT2, 113 WAVE2, 114 DEST2 (le k visé, 0 = aucune), 115 DEP2 sur le canal de la piste (descripteurs 9..13), reçus, envoyés quand on les change sur la page LFO 2, renvoyés par GET.', 'Par-dessus track-filter-soft (get/set enveloppés) ; pas avec lfo-plus ni chord-keys (mêmes masques).'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'requires': REQUIRES, 'conflicts': CONFLICTS, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    return (tweak, syms)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    ap.add_argument('--release', action='store_true', help='la version publique : par-dessus track-filter-te (69-lfo2-te.json, notes/128)')
    args = ap.parse_args()
    global OUT, TF_SOFT, REQUIRES
    if args.release:
        OUT, TF_SOFT, REQUIRES = (OUT.with_name('69-lfo2-te.json'), OUT.with_name('48-track-filter-te.json'), ['track-filter-te'])
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((OUT.parent / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak, _ = build_tweak(stock)
    if args.release:
        tweak.update(id='lfo2-te', conflicts=sorted(tweak['conflicts'] + ['lfo2']))
        tweak['description'] = [d.replace('track-filter-soft', 'track-filter-te') for d in tweak['description']]
    tfw = json.loads(TF_SOFT.read_text(encoding='utf-8'))
    build.apply_writes(stock, [tfw, tweak])
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print('  ' + tweak['description'][-1])
    if args.check:
        ok = OUT.exists() and OUT.read_text(encoding='utf-8') == text
        print(f"  {OUT.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre binutils ?)')}")
        raise SystemExit(0 if ok else 1)
    OUT.write_text(text, encoding='utf-8')
    print(f"  écrit : {OUT.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures)")
if __name__ == '__main__':
    main()
