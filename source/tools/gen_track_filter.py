from stock import OS
import argparse
import json
import math
import os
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
SRC = HERE / 'machines' / 'track_filter'
OUT = HERE.parent / 'tweaks' / 'model-cycles_OS1.13' / '48-track-filter.json'
OUT_SOFT = OUT.with_name('48-track-filter-soft.json')
OUT_TE = OUT.with_name('48-track-filter-te.json')
REL = False
BASE = gx.BASE
FS = 48000
BLOCK_HZ = FS / 32
CAVES = {'.tf_post': 1075096412, '.tf_track': 1075099740, '.tf_kern': 1075107660, '.tf_coef1': 1075135224, '.tf_coef2': 1075136692, '.tf_gtab': 1075165432, '.tf_ntab': 1075180812, '.tf_ktab': 1075184124, '.tf_dtab': 1075185764, '.tf_kst': 1075186540, '.tf_cst': 1075187308, '.tf_knob': 1075193276, '.tf_fmt': 1075199928, '.tf_save': 1075208556, '.tf_load': 1075210080}
POL_CAVES = {'.pol_kern': 1075215440, '.pol_loop': 1075222176, '.pol_tabs': 1075222952, '.pol_stab': 1075227176, '.pol_dtab': 1075339080, '.pol_ktab': 1075339832, '.pol_st': 1075353112, '.pol_ftab': 1075359624}
LITE_CAVES = {'.pol_nl': 1075360168, '.pol_rtab': 1075255880}
SOFT_CAVES = {'.tf_htab': 1075215440, '.ins_run': 1075260392, '.ins_drv': 1075263176, '.ins_crs': 1075281704, '.ins_fld': 1075283720, '.ins_rng': 1075285952, '.ins_res': 1075286704, '.ins_svf': 1075287088, '.ins_fmt': 1075287472, '.ins_st': 1075288856, '.ins_dst': 1075198560, '.tf_kernb': 1075366856, '.tf_kstb': 1075367992, '.tf_coef24': 1075369880, **{k: v for k, v in POL_CAVES.items() if k != '.pol_kern'}, **LITE_CAVES, '.spol1': 1075357192, '.spol': 1075362248}
SOFT_STORE = (1073825488, OS('142d0:8:aaa43798f2d094bb'), 'ins_store')
SOFT_POINTERS = ((1074778448, 1073786400, 'att_get', "vtable 0x400fd134 [28] : get d'un réglage de la piste (Attack et FX Type, k 0)"), (1074778512, 1073789562, 'att_set', "vtable 0x400fd134 [92] : set d'un réglage de la piste (Attack et FX Type, k 0)"))
HOOKS = ((1074108498, OS('59452:6:b80affb987093484'), 20153, 'tf_post', 'fonction audio 0x4005979e : jsr 0x40056f58 (Volume + Dist) -> jsr tf_post (Volume + Dist, puis le filtre)'), (1074022508, OS('4446c:6:3d6b6e09f2fa03d7'), 20153, 'tf_boot', 'démarrage : jsr 0x4005a274 (tables des paramètres) -> jsr tf_boot (nos descripteurs dans la table active)'), (1074114252, OS('a90:6:7bb72cf3adc69024'), 20217, 'tf_load', "chargement d'un son : lea -12(sp),sp ; movem... -> jmp tf_load"), (1074114464, OS('a90:6:7bb72cf3adc69024'), 20217, 'tf_save2', "sauvegarde d'un son (version 2) -> jmp tf_save2"), (1074114644, OS('a90:6:7bb72cf3adc69024'), 20217, 'tf_save1', "sauvegarde d'un son (version 1) -> jmp tf_save1"), (1074113076, OS('5a634:6:600476b79e694109'), 20217, 'tf_conv', 'index du fichier des p-locks -> k (0x4005aa1a), pistes 0..5 : moveq #23,d2 ; cmp.l ; bcc.s -> jmp tf_conv'))
POINTERS = ((1074791848, 1073866772, 'tf_knob', 'vtable de ParameterPageView, slot 124 : descripteur sous un potard'), (1074117016, 1074851404, 'tf_ptab', 'sauvegarde des p-locks du pattern (0x4005b95c) : lea table k -> index,a5'), (1074117322, 1074851404, 'tf_ptab', "mise à jour d'un p-lock (0x4005ba90) : lea table k -> index,a1"))
DESC, DSTRIDE = (1074846944, 56)
AMP = 1074960514
DESCRIPTORS = ((28, 16384, 4915199, 148, 72, 'tf_s_cut', 'tf_s_freq'), (29, 0, 4718591, 149, 73, 'tf_s_res', 'tf_s_reso'), (30, 16384, 4294967295, 4294967295, 74, 'tf_s_env', 'tf_s_fenv'), (31, 16384, 4294967295, 4294967295, 75, 'tf_s_dec', 'tf_s_fdec'))
CONFLICTS = ['model-tg', 'model-tg-st']
SYMBOLS = ('tf_post', 'tf_knob', 'tf_objs', 'tf_fmt_cut', 'tf_boot', 'tf_load', 'tf_save2', 'tf_save1', 'tf_conv', 'tf_ptab', 'tf_kst', 'tf_cst', 'tf_trig')
SOFT_SYMBOLS = ('ins_track', 'ins_store', 'ins_st', 'ins_fmt_type', 'att_track', 'att_st', 'att_get', 'att_set')

def cutoff_hz(i):
    return min(5.0 * 4400 ** (i / 16384), 20000.0)
Q_MIN, Q_MAX = (0.5, 50.0)

def q_of(r):
    return Q_MIN * (Q_MAX / Q_MIN) ** (r / 32512)

def reso_scale(i):
    fc = cutoff_hz(i)
    return (1 - (fc / 24000) ** 2.5) * min(max((fc - 10) / 20, 0.0), 1.0)
SOFT_Q_MIN = 0.7071
SOFT_Q_MAX = 50.0
SAT = float(os.environ.get('TF_SAT', 1 / 6))
SAT_MUL = round(2 ** 31 * SAT / 32512)
TOP = 32256

def cutoff_full(c):
    return min(20.0 * 1000 ** (c / TOP), 20000.0)

def reso_scale_at(fc):
    return (1 - (fc / 24000) ** 2.5) * min(max((fc - 10) / 20, 0.0), 1.0)

def decay_tau(d):
    return 0.005 * 2000 ** (d / 32512)
ATT_T0 = 2.0 / 2 ** (127 / 12)

def att_time(a):
    return ATT_T0 * 2 ** (a / 12)

def q31(x):
    return max(min(round(x * 2 ** 31), 2147483647), -2147483648)
TABLES = {'TABLE_G': [q31(math.tan(math.pi * cutoff_hz(256 * j) / FS) / 4) for j in range(65)], 'TABLE_N': [q31(reso_scale(256 * j)) for j in range(65)], 'TABLE_K': [q31(1 / (2 * q_of(512 * j))) for j in range(65)], 'TABLE_D': [q31(math.exp(-1 / (BLOCK_HZ * decay_tau(512 * j)))) for j in range(65)]}
SOFT_TABLES = dict(TABLES, **{'TABLE_G': [q31(math.tan(math.pi * cutoff_full(512 * j) / FS) / 4) for j in range(65)], 'TABLE_N': [q31(reso_scale_at(cutoff_full(512 * j))) for j in range(65)], 'TABLE_K': [q31(1 / (2 * SOFT_Q_MIN * (SOFT_Q_MAX / SOFT_Q_MIN) ** (512 * j / 32512))) for j in range(65)], 'TABLE_A': [round(2147483647 / (FS * att_time(r))) for r in range(12)]})
SOFT_DESCRIPTORS = ((28, 0, 32512, 32512, 4915199, 148, 1536, 72, 'tf_s_cut', 'tf_s_freq'), (29, 0, 32512, 0, 4718591, 149, 1536, 73, 'tf_s_res', 'tf_s_reso'), (30, 0, 32512, 16384, 1638399, 172, 1536, 74, 'tf_s_env', 'tf_s_fenv'), (31, 0, 32512, 16384, 1703935, 173, 1536, 75, 'tf_s_dec', 'tf_s_fdec'), (23, 0, 1536, 0, 1769471, 174, 0, 76, 'tf_s_typ', 'tf_s_ftyp'), (0, 0, 1536, 0, 1835007, 176, 0, 77, 'ins_s_typ', 'ins_s_ftyp'), (32, 0, 32512, 16384, 1900543, 177, 0, 78, 'ins_s_amt', 'ins_s_famt'), (0, 0, 32512, 0, 1966079, 150, 0, 79, 'tf_s_atk', 'tf_s_fatk'))
POL_SAT = 2.5 - 1.9 * 0.5
POL_BIAS = 0.12
POL_KNEE, POL_DIODE = (0.6, 0.35)
POL_KNL_MAX = 1.96

def pol_sec(u):
    tb = math.tanh(POL_BIAS)
    z = u / POL_SAT
    return 1 - tb * tb if abs(z) < 1e-05 else (math.tanh(z + POL_BIAS) - tb) / z

def pol_diode(v):
    return min(POL_DIODE * math.log1p(math.exp(4 * (v / POL_KNEE - 1))) / 4, POL_KNL_MAX)

def pol_klin(r):
    r = min(max(r, 0.0), 1.0)
    return 2 * (1 - r) ** 1.3 - 0.06 * r ** 8
POL_TABLES = {'TABLE_PS': [q31(pol_sec((j - 32) / 2)) for j in range(65)], 'TABLE_PF': [q31(pol_sec((j - 32) / 8)) for j in range(65)], 'TABLE_PD': [q31(pol_diode(j / 16) / 4) for j in range(65)], 'TABLE_PK': [q31(pol_klin(512 * j / 32512) / 4) for j in range(65)]}
POL_SEC0 = q31(pol_sec(0))
POL_D0 = POL_TABLES['TABLE_PD'][0]
POL_TABLES['TABLE_PR'] = [q31(1 / (2 * (0.5 + j / 64))) for j in range(33)]

def tables_inc(tables=None):
    out = []
    for name, vals in (tables or TABLES).items():
        out.append(f'.macro {name}')
        for k in range(0, len(vals), 8):
            out.append('\t.long\t' + ', '.join((f'{v & 4294967295:#010x}' for v in vals[k:k + 8])))
        out.append('.endm')
    return '\n'.join(out) + '\n'

def caves_of(pol):
    return {k: v for k, v in {**CAVES, **SOFT_CAVES}.items() if k not in POL_CAVES and k not in LITE_CAVES and (k != '.spol1')}

def compile_filter(pol=False):
    caves = caves_of('soft')
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / 'tables.inc').write_text(tables_inc(SOFT_TABLES) + f'.equ\tSAT_MUL, {SAT_MUL}\n', encoding='ascii')
        (d / 'pol_tables.inc').write_text(f'.equ\tPOL_SEC0, {POL_SEC0:#010x}\n.equ\tPOL_D0, {POL_D0:#010x}\n' + tables_inc(POL_TABLES), encoding='ascii')
        objs = []
        for src in ('track_filter.S', 'tf_ui.S') + () + ('ins.S',):
            obj = d / (src[:-2] + '.o')
            gx.run([gx.CROSS + 'gcc', '-mcpu=54418', '-Wa,-I' + str(d), *['-DSOFT'], *(['-DLITE'] if 'soft' in ('lite', 'soft') else []), *['-DMC_RELEASE'], '-c', str(SRC / src), '-o', str(obj)])
            objs.append(str(obj))
        elf = d / 'tf.elf'
        gx.run([gx.CROSS + 'ld', '-T', str(SRC / 'track_filter.ld'), '--no-warn-rwx-segments', '-o', str(elf), *objs])
        syms = {}
        for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
            p = line.split()
            if len(p) == 3:
                syms[p[2]] = int(p[0], 16)
        odd = [p[2] for p in (l.split() for l in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines()) if len(p) == 3 and p[1] in 'Tt' and int(p[0], 16) & 1 and (not p[2].startswith(('tf_s_', 'ins_s_')))]
        heads = gx.run([gx.CROSS + 'objdump', '-h', str(elf)])
        secs = {}
        for line in heads.splitlines():
            p = line.split()
            if len(p) >= 4 and p[1].startswith('.'):
                secs[p[1]] = (int(p[3], 16), int(p[2], 16))
        out = {}
        for name in secs:
            pass
        for name in caves:
            b = d / (name.strip('.') + '.bin')
            gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', name, str(elf), str(b)])
            out[name] = (secs[name][0], b.read_bytes())
    return (out, syms)

def descriptor_rows(syms, pol=False):
    return b''.join((struct.pack('>14I', 7, k, lo, 1280 if k == 23 else hi, dflt, 0, cc, nrpn, 0, fl, key, syms[long_], AMP, syms[short]) for k, lo, hi, dflt, cc, nrpn, fl, key, long_, short in SOFT_DESCRIPTORS))

def build_tweak(stock, pol=False):
    secs, syms = compile_filter('soft')
    writes = []
    used = {}
    for name, mask in caves_of('soft').items():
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
        writes.append({'off': va - BASE, 'old': old_hex, 'new': struct.pack('>HI', op, syms[sym]).hex()})
    for va, old_val, sym, _ in POINTERS + SOFT_POINTERS:
        old = struct.pack('>I', old_val)
        writes.append({'off': va - BASE, 'old': old.hex(), 'new': struct.pack('>I', syms[sym]).hex()})
    nd = len(SOFT_DESCRIPTORS)
    lo = DESC + DSTRIDE
    old = stock[lo - BASE:lo - BASE + DSTRIDE * nd]
    for i in range(nd):
        if struct.unpack_from('>i', old, DSTRIDE * i)[0] != -1:
            raise SystemExit(f"!! le descripteur {i + 1} n'est pas un emplacement libre (groupe -1)")
    writes.append({'off': lo - BASE, 'old': old.hex(), 'new': descriptor_rows(syms, 'soft').hex()})
    va, old_hex, sym = SOFT_STORE
    if stock[va - BASE:va - BASE + 8] != bytes.fromhex(old_hex):
        raise SystemExit(f"!! octets d'origine inattendus en {va:#x}")
    writes.append({'off': va - BASE, 'old': old_hex, 'new': (struct.pack('>HI', 20217, syms[sym]) + b'Nq').hex()})
    writes.sort(key=lambda w: w['off'])
    total = sum(used.values())
    tweak = {'id': 'track-filter', 'order': 48, 'name': 'Filtre par piste : passe-bas, OFF, passe-haut', 'description': ['Un filtre 2 pôles par piste, après Volume + Dist et avant le panoramique, les envois et le mixage (comme sur le Model:Samples) :', 'MACHINES tenu + SWEEP = Filter Cutoff (L64..OFF..H63 : passe-bas à gauche, rien au centre, passe-haut à droite, 5 Hz à 20 kHz), + CONTOUR = Filter Reso (Q 0,5 à 50),', "+ COLOR = Filter Env (l'enveloppe, relancée à chaque note, monte ou descend la fréquence), + SHAPE = Env Decay (5 ms à 10 s).", 'Quatre paramètres de toutes les machines (descripteurs 1 à 4, k 28 à 31) : p-locks, LFO, vélocité, CC 74 et 71 ; sauvegardés avec le son (emplacements 30, 31, 18) et le pattern.', 'Corrige au passage les p-locks des paramètres k >= 23 dans le pattern (ils revenaient sur LFO Speed).', "Au centre, la piste n'est pas touchée (bit pour bit) ; environ 640 instructions par bloc et par piste filtrée (0,6 % d'un bloc).", f'Code, tables et état dans quinze masques de sprites 35x35 libérés (tools/sprites.py) : {total} o. Généré par tools/gen_track_filter.py, notes/47.'], 'device': 'Model:Cycles', 'os': '1.13', 'section': 3, 'conflicts': CONFLICTS, 'symbols': {n: f'{syms[n]:#x}' for n in SYMBOLS}, 'writes': writes}
    tweak['symbols'].update({n: f'{syms[n]:#x}' for n in ('tf_fmt_type', 'tf_load_type') + SOFT_SYMBOLS})
    tweak.update(id='track-filter-soft', name='Filtre par piste, pleine course : Filter Type et Filter Cutoff', conflicts=CONFLICTS + ['track-filter', 'lfo-plus'])
    tweak['description'] = ['+ SWEEP = Filter Cutoff sur tout le potard, 20 Hz à 20 kHz en échelle log (12,7 pas par octave) ; Q 0,707 à Filter Reso 0. Filter Env, Env Decay, Filter Type : CC 24, 25, 26, NRPN 1:44 à 1:46.', "Effets par piste (notes/83), après le filtre : MACHINES tenu + SWING = FX Type (OFF, Drive, Bitcrush, Fold, Ring, Resonator ; k 0, descripteur 6), + CHANCE = FX Amount (k 32, descripteur 7) ; CC 27 / 28, NRPN 1:48 / 1:49. FX Type sauvé par l'OS (emplacement 0 : le récepteur des changements, 0x400146d0, ne le recouvre plus), FX Amount dans l'emplacement 29 (bits 0-6) ; p-lock de FX Amount par l'index 18. Huit masques 48x22.", "Attack par piste (notes/117) : la couche des potards (PUNCH tenu, ou MACHINES) + VOLUME/DIST = Attack, un fondu d'entrée relancé à chaque note, après le filtre et l'effet (0 = rien, 1 = 1,4 ms, 64 = 53 ms, 127 = 2 s) ; CC 29, NRPN 1:22. Rangé dans les bits 0-6 de k 0 (FX Type garde les bits 8-10) : descripteur 8, lu et écrit par att_get / att_set (vtable 0x400fd134 [28] et [92]). Environ 280 instructions par bloc et par piste en fondu, rien une fois le fondu fini ; lfo-plus est incompatible (même potard)."]
    tweak.update(id='track-filter-te', name='Filtre par piste, pleine course (version publique) : Filter Type OFF, LP, HP, BP, LP24, HP24', conflicts=sorted(tweak['conflicts'] + ['track-filter-soft', 'filter-no-poli']))
    tweak['description'] = [d.replace(' Code de plus dans un masque libre.', '').replace('tools/gen_track_filter.py --soft.', 'tools/gen_track_filter.py --soft --release (notes/128).') for d in tweak['description']]
    tweak['description'][0] = tweak['description'][0].replace('(OFF, LP, HP, BP ;', '(OFF, LP, HP, BP, LP24, HP24 ;')
    return (tweak, syms, used)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--check', action='store_true', help='vérifie que le JSON versionné correspond')
    ap.add_argument('--soft', action='store_true', help='courbes douces (48-track-filter-soft.json)')
    ap.add_argument('--release', action='store_true', help='avec --soft : la version publique (48-track-filter-te.json, notes/128)')
    args = ap.parse_args()
    global REL
    REL = bool(args.release and args.soft)
    out = OUT_TE
    stock = T.main_os_from_syx(args.cycles)
    if build.sha(stock) != json.loads((OUT.parent / 'device.json').read_text(encoding='utf-8'))['section_sha256']:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    tweak, syms, used = build_tweak(stock, 'soft')
    build.apply_writes(stock, [tweak])
    text = json.dumps(tweak, indent=1) + '\n'
    print('  ' + ', '.join((f"{n.strip('.')} {u} o" for n, u in used.items())))
    if args.check:
        ok = out.exists() and out.read_text(encoding='utf-8') == text
        print(f"  {out.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre binutils ?)')}")
        raise SystemExit(0 if ok else 1)
    out.write_text(text, encoding='utf-8')
    print(f"  écrit : {out.relative_to(HERE.parent)} ({len(tweak['writes'])} écritures)")
if __name__ == '__main__':
    main()
