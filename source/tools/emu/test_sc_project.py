import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import pathlib
import random
import struct
import sys
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_sc_project as G
import sprites
import os_file as T
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
REC = 1078893440
SAVE, LOAD = (1074117130, 1074116756)
MEM, FILE, STACK, STOP = (2415919104, 2416050176, 2416242688, 2416246768)
PS_MEM, PS_FILE = (30642, 14736)
FAIL = []

def check(ok, msg):
    print(('  ok    ' if ok else '  ÉCHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)
    return ok

def record(sc, usb=2, trk=2, damaged=False):
    rec = bytearray(b'MODS' + bytes([1, usb]) + bytes(sc) + bytes([trk]) + bytes(3))
    rec[15] = 90 + sum(rec[4:15]) & 255
    if damaged:
        rec[15] ^= 1
    return bytes(rec)
PAYLOADS = []
STOCK = [None]

class Rig:

    def __init__(self, img):
        self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        self.uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        self.uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        self.uc.mem_map(1073741824, 16777216)
        self.uc.mem_write(BASE, img)
        for a, data in PAYLOADS if img is not STOCK[0] else ():
            self.uc.mem_map(a & ~1048575, len(data) + (a & 1048575) + 3145727 & ~1048575)
            self.uc.mem_write(a, data)
        self.uc.mem_map(2147483648, 1048576)
        self.uc.mem_map(2415919104, 1048576)
        self.uc.mem_write(STOP, b'Nq')
        self.bad, self.odd = ([], [])
        self.uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda uc, acc, a, n, v, d: self.bad.append(a) or False)
        self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: self.odd.append(a) if a & 1 else None)

    def call(self, fn, *args):
        self.uc.mem_write(STACK, struct.pack('>' + 'I' * (len(args) + 1), STOP, *args))
        self.uc.reg_write(mk.UC_M68K_REG_A7, STACK)
        self.uc.emu_start(fn, STOP, count=5000000)
        if self.uc.reg_read(mk.UC_M68K_REG_PC) != STOP:
            raise RuntimeError(f'budget dépassé dans {fn:#x}')
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def read(self, a, n):
        return bytes(self.uc.mem_read(a, n))

def save(img, project, rec):
    r = Rig(img)
    r.uc.mem_write(MEM, project)
    r.uc.mem_write(FILE, bytes(65536))
    r.uc.mem_write(REC, rec)
    d0 = r.call(SAVE, FILE, MEM, 0)
    return (d0 & 255, r.read(FILE, 65536), r)

def load(img, file, rec, mem=None):
    r = Rig(img)
    r.uc.mem_write(MEM, mem or bytes(131072))
    r.uc.mem_write(FILE, file)
    r.uc.mem_write(REC, rec)
    d0 = r.call(LOAD, MEM, FILE)
    return (d0 & 255, r.read(MEM, 131072), r.read(REC, 16), r)

def project(rnd):
    p = bytearray(rnd.randbytes(131072))
    ps = bytearray(64)
    ps[:16] = b'HARD TECHNO\x00\x00\x00\x00\x00'
    struct.pack_into('>HHHH', ps, 16, 0, 140 * 120, 16, 16)
    ps[24:29] = bytes([0, 0, 2, 0, 0])
    p[PS_MEM:PS_MEM + 64] = ps
    return bytes(p)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='')
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    STOCK[0] = stock
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    load_t = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    tw = json.loads(G.OUT.read_text(encoding='utf-8'))
    ms, sct = (load_t('mod-settings'), load_t('sidechain'))
    sc = {k: int(v, 16) for k, v in sct['symbols'].items()}
    others = [load_t(i) for i in args.others.split(',') if i and i not in ('mod-settings', 'sidechain', 'sidechain-project')]
    print('0. écritures')
    base_list = sorted(others + [ms, sct], key=lambda t: t['order'])
    base = bytes(build.apply_writes(stock, base_list)[0])
    bad = [w['off'] + BASE for w in tw['writes'] if base[w['off']:w['off'] + len(w['new']) // 2].hex() != w['old']]
    check(not bad, f"octets d'origine des {len(tw['writes'])} écritures, par-dessus {', '.join((t['id'] for t in base_list))}")
    masks = [w['off'] + BASE for w in tw['writes'] if w['off'] + BASE in sprites.MASKS]
    ok = all((stock[va - BASE:va - BASE + sprites.MASKS[va][0]] == stock[sprites.MASKS[va][3] - BASE:sprites.MASKS[va][3] - BASE + sprites.MASKS[va][0]] and stock.count(struct.pack('>I', va)) == 1 for va in masks))
    check(ok and len(masks) == len(tw['writes']) // 2 - 1, f'{len(masks)} masques, identiques au masque gardé, redirigés')
    img = bytes(build.apply_writes(stock, sorted(base_list + [tw], key=lambda t: t['order']))[0])
    PAYLOADS[:] = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, None)) for t in base_list if t.get('append')]
    eq = any(('eq_put' in t.get('symbols', {}) for t in base_list))
    rnd = random.Random(86)
    prj = project(rnd)
    sc_bytes = (3 + 1, 42 + 1, 16 + 1, 2 + 1, 3 + 1, 7 + 1)
    rec = record(sc_bytes)
    print('1. écriture du projet (vraie 0x4005ba0a)')
    d_ref, f_ref, _ = save(stock, prj, rec)
    d_new, f_new, r = save(img, prj, rec)
    at = FILE - FILE + PS_FILE + 40
    eq_b = b'EQ\x01@@@' + bytes([90 + 69 + 81 + 1 + 3 * 64 & 255]) if eq else b''
    diff = [i for i in range(len(f_ref)) if f_ref[i] != f_new[i] and (not at + 10 <= i < at + 10 + len(eq_b))]
    check(f_new[at + 10:at + 10 + len(eq_b)] == eq_b, f'EQ master (notes/101) : +50..+56 {f_new[at + 10:at + 17].hex()}' if eq else "sans l'EQ master")
    ours = f_new[at:at + 10]
    want = b'SC\x01' + bytes(sc_bytes) + bytes([90 + 1 + sum(sc_bytes) & 255])
    check(d_ref == d_new and all((at <= i < at + 10 for i in diff)) and (ours == want) and (not r.bad) and (not r.odd), f"fichier identique à l'OS sauf +14736+40..+49 = {ours.hex()} (« SC », version, les six octets, somme)")
    check(f_ref[PS_FILE:PS_FILE + 40] == prj[PS_MEM:PS_MEM + 40], "le bloc de réglages lui-même est bien copié par l'OS")
    _, f_dmg, _ = save(img, prj, record(sc_bytes, damaged=True))
    check(f_dmg[at:at + 10] == b'SC\x01' + bytes(6) + bytes([91]), 'enregistrement abîmé : des zéros (défauts)')
    print('2. lecture du projet (vraie 0x4005b894, fichier version 4)')
    f4 = bytearray(f_new)
    f4[0:4] = struct.pack('>I', 4)
    f4r = bytearray(f_ref)
    f4r[0:4] = struct.pack('>I', 4)
    other = record((0, 0, 0, 0, 0, 0), usb=1, trk=1)
    calls = []
    d_ref, m_ref, rec_ref, _ = load(stock, bytes(f4r), other)
    rig_new = Rig(img)
    rig_new.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: calls.append(a), begin=sc['sc_load'], end=sc['sc_load'])
    rig_new.uc.mem_write(MEM, bytes(131072))
    rig_new.uc.mem_write(FILE, bytes(f4))
    rig_new.uc.mem_write(REC, other)
    d_new = rig_new.call(LOAD, MEM, FILE) & 255
    m_new, rec_new = (rig_new.read(MEM, 131072), rig_new.read(REC, 16))
    check(d_ref == d_new == 1 and m_ref == m_new, "projet en mémoire identique à celui de l'OS d'origine")
    check(rec_new[6:12] == bytes(sc_bytes) and rec_new[5] == 1 and (rec_new[12] == 1) and (rec_new[:4] == b'MODS') and (rec_new[15] == 90 + sum(rec_new[4:15]) & 255), f'enregistrement : les six octets du projet, USB Audio et Trk Trig inchangés, somme refaite ({rec_new.hex()})')
    st = rig_new.read(sc['S'], 48)
    depth_q, = struct.unpack_from('>I', st, 4)
    src, duck, loaded = (st[44], st[45], st[46])
    check(len(calls) == 1 and src == 3 and (duck == 42) and (loaded == 1) and (depth_q == 16 * 1024 // 5) and (not rig_new.bad) and (not rig_new.odd), f'sc_load appelé une fois : source T{src}, pistes {duck:#04x}, profondeur {depth_q} (80 %), chargé')
    _, _, rec_old, _ = load(img, bytes(f4r), record(sc_bytes))
    check(rec_old[6:12] == bytes(6) and rec_old[5] == 2, "projet d'avant le mod : sidechain sur OFF (défauts), USB inchangé")
    f_bad = bytearray(f4)
    f_bad[at + 9] ^= 1
    _, _, rec_bad, _ = load(img, bytes(f_bad), record(sc_bytes))
    check(rec_bad[6:12] == bytes(6), 'octets du projet abîmés : sidechain sur OFF')
    _, _, rec_inv, _ = load(img, bytes(f4), bytes(16))
    check(rec_inv[:4] == b'MODS' and rec_inv[6:12] == bytes(sc_bytes) and (rec_inv[5] == 0), 'machine sans enregistrement : il est créé, avec les octets du projet')
    print('3. aller-retour')
    _, f_rt, _ = save(img, prj, record((3, 63 + 1, 21, 1, 1, 14)))
    f_rt = bytearray(f_rt)
    f_rt[0:4] = struct.pack('>I', 4)
    _, _, rec_rt, _ = load(img, bytes(f_rt), record((0, 0, 0, 0, 0, 0)))
    check(rec_rt[6:12] == bytes((3, 63 + 1, 21, 1, 1, 14)), 'enregistré avec T2 et 100 %, rechargé tel quel')
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
