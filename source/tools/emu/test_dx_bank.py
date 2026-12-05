import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse, json, pathlib, random, re, shutil, struct, subprocess, sys, tempfile, wave
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MUT = ROOT / 'tools' / 'machines' / 'mutable'
DXD = ROOT / 'tools' / 'machines' / 'dx'
sys.path.insert(0, str(HERE))
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN
from unicorn import m68k_const as mk
import emac
BASE = 1073742848
VOICE0, VSTRIDE = (1110476840, 796)
PRM, OUT, STK, STOP = (1111490560, 1111490816, 1112014848, 1111949312)
OS_STUBS = (1074434642, 1074435120, 1074435706)

def release_tools(rel):
    sys.path.insert(0, str(rel / 'firmware' / 'tools'))
    import dx7bank
    from mtlib import aplib, container
    from mtlib.syx import unwrap
    return (dx7bank, aplib, container, unwrap)

def test_bank(seed=7):
    r = random.Random(seed)
    data = bytearray()
    for i in range(32):
        v = bytearray(128)
        for k in range(6):
            o = k * 17
            v[o:o + 4] = bytes((r.randrange(20, 100) for _ in range(4)))
            v[o + 4:o + 8] = bytes([99, r.randrange(50, 100), r.randrange(0, 100), 0])
            v[o + 8] = 39
            v[o + 12] = r.randrange(15) << 3
            v[o + 13] = r.randrange(8) << 2
            v[o + 14] = r.randrange(60, 100)
            fixed = int(r.random() < 0.15)
            v[o + 15] = r.randrange(4 if fixed else 8) << 1 | fixed
            v[o + 16] = r.randrange(100)
        v[110], v[111] = (i, 1 << 3 | r.randrange(8))
        v[117] = r.choice((12, 24, 24, 24, 36))
        v[118:128] = f'TEST {i:02d}'.ljust(10).encode()
        data += v
    return bytes([240, 67, 0, 9, 32, 0]) + bytes(data) + bytes([-sum(data) & 127, 247])

def payload_of(syx, tweak, tools):
    dx7bank, aplib, container, unwrap = tools
    st, _ = unwrap(syx.read_bytes())
    c = container.parse(st)
    s3 = next((s for s in c['sections'] if s['id'] == 3))
    img, _ = aplib.depack(c['blob'][s3['off']:s3['off'] + s3['size']])
    ap = tweak['append']
    rt, _ = aplib.depack(bytes(8) + img[int(ap['at'], 16) - BASE:])
    if len(rt) != ap['size']:
        raise SystemExit(f"!! charge utile de {len(rt)} o, {ap['size']} attendus")
    return (img, rt)

def host_exe(bank_bytes, d):
    (d / 'dx').mkdir()
    shutil.copy(DXD / 'dx.c', d / 'dx' / 'dx.c')
    (d / 'mutable').symlink_to(MUT)
    h = (DXD / 'dx_tables.h').read_text()
    a = h.index('static const struct dx_patch DX_BANK[32] = {')
    b = h.index('};', a) + 2
    w = struct.unpack('>2176i', bank_bytes)
    rows = []
    for p in range(32):
        x = w[p * 68:(p + 1) * 68]
        ops = ', '.join(('{ %d, %d, { %d, %d, %d, %d }, { %d, %d, %d, %d }, %d }' % x[2 + 11 * k:13 + 11 * k] for k in range(6)))
        rows.append(f'\t{{ {x[0]}, {x[1]}, {{ {ops} }} }},')
    (d / 'dx' / 'dx_tables.h').write_text(h[:a] + 'static const struct dx_patch DX_BANK[32] = {\n' + '\n'.join(rows) + '\n};' + h[b:])
    exe = d / 'host_dx'
    subprocess.run(['cc', '-O2', '-fwrapv', '-Wall', '-Wextra', '-Werror', '-DMI_HOST', '-DMACH=dx', f'-I{MUT}', '-o', str(exe), str(MUT / 'host_ref_mi.c'), str(d / 'dx' / 'dx.c')], check=True)
    return exe

class Rig:

    def __init__(self, rt, dest, upd, ren, stop, binf):
        self.uc = uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.mem_map(1073741824, 2097152)
        for a in OS_STUBS:
            uc.mem_write(a, b'Nu')
        uc.mem_map(1090387968, 65536)
        uc.mem_write(1090407568, struct.pack('>6h', *[100] * 6))
        uc.mem_map(1110441984, 2097152)
        uc.mem_map(dest, len(rt) + 65535 & ~65535)
        uc.mem_write(dest, rt)
        self.em = emac.EMAC(uc)
        self.em.install(emac.disasm(str(binf), dest, upd, stop))
        self.em.macsr = 160
        self.upd, self.ren = (upd, ren)

    def call(self, fn, *args):
        sp = STK - 4 * (len(args) + 1)
        self.uc.mem_write(sp, struct.pack('>I', STOP) + b''.join((struct.pack('>I', a & 4294967295) for a in args)))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(fn, STOP)

    def line(self, ln):
        f = list(map(int, ln.split()))
        t, t34, t38, t3c, pitch, color, shape, sweep, contour, fine, dec, note = f[:12]
        xs = (f[12:16] + [0, 0, 0, 0])[:4]
        v = VOICE0 + t * VSTRIDE
        p = bytearray(64)
        for off, val in ((20, pitch), (22, color), (24, shape), (26, sweep), (28, contour), (34, fine)):
            struct.pack_into('>h', p, off, val)
        p[36] = dec
        struct.pack_into('>4h', p, 48, *xs)
        self.uc.mem_write(PRM, bytes(p))
        self.uc.mem_write(v + 52, struct.pack('>iii', t34, t38, t3c))
        self.uc.mem_write(v + 560, struct.pack('>i', 1073741824))
        self.call(self.upd, note << 16, v, PRM)
        self.call(self.ren, OUT, v)
        return np.frombuffer(self.uc.mem_read(OUT, 128), dtype='>i4').astype(np.int64)

def lines(blocks):
    seq = []
    for c in range(32):
        seq.append((48, blocks, blocks // 2, dict(color=c)))
    for c in (0, 13, 31):
        seq += [(36, blocks, blocks // 2, dict(color=c, shape=127, sweep=0, contour=4)), (72, blocks, blocks // 2, dict(color=c, shape=0, sweep=127, contour=6, x=(127, 90, 127, 127)))]
    ls = []
    for note, n, held, over in seq:
        k = dict(color=0, shape=64, sweep=64, contour=0, decay=100, pitch=64, fine=64, x=(0, 0, 0, 0))
        k.update(over)
        for b in range(n):
            ls.append(f"0 {int(b == 0)} {int(b == 1)} {int(b == held)} {k['pitch'] << 8} {k['color'] << 8} {k['shape'] << 8} {k['sweep'] << 8} {k['contour'] << 8} {k['fine'] << 8} {k['decay']} {note} " + ' '.join((str(x << 8) for x in k['x'])))
    return ls

def wav(path, x):
    y = np.clip(x / 2 ** 31, -1, 1)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(np.round(y * 32767).astype('<i2').tobytes())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--release', default=str(ROOT.parent / 'modded_cycles_techno_edition'))
    ap.add_argument('--bank', action='append', default=[], help='autre banque DX7 à prouver (en plus des deux)')
    ap.add_argument('--blocks', type=int, default=150, help='blocs par note (32 échantillons)')
    ap.add_argument('--wav', help='dossier où écrire le rendu du firmware de chaque banque')
    a = ap.parse_args()
    rel = pathlib.Path(a.release).resolve()
    tools = release_tools(rel)
    dx7bank = tools[0]
    patch = (rel / 'firmware' / 'patch.py').read_text()
    expect = re.search('^EXPECT_MAIN_OS = "([0-9a-f]{64})"', patch, re.M).group(1)
    tw = next((json.loads(p.read_text()) for p in sorted((rel / 'firmware' / 'tweaks' / 'model-cycles_OS1.13').glob('*.json')) if p.name != 'device.json' and 'dx_render' in json.loads(p.read_text()).get('symbols', {})))
    dest = int(tw['append']['dest'], 16)
    syms = sorted(((int(v, 16), k) for k, v in tw['symbols'].items()))
    upd, ren = (int(tw['symbols']['dx_update'], 16), int(tw['symbols']['dx_render'], 16))
    stop = min((v for v, _ in syms if v > ren))
    ok = True
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        banks = [("sans banque (sons d'origine)", None), ('exemple modded-cycles-dx-bank.syx', rel / 'docs' / 'dx' / 'modded-cycles-dx-bank.syx')]
        (d / 'test-bank.syx').write_bytes(test_bank())
        banks.append(('banque de test aléatoire', d / 'test-bank.syx'))
        banks += [(pathlib.Path(b).name, pathlib.Path(b)) for b in a.bank]
        stock_rt = None
        ls = lines(a.blocks)
        for i, (label, bank) in enumerate(banks):
            out = d / f'fw{i}.syx'
            cmd = [sys.executable, str(rel / 'firmware' / 'patch.py'), a.cycles, '-o', str(out)]
            if bank:
                cmd += ['--dx-bank', str(bank)]
            subprocess.run(cmd, check=True, capture_output=True)
            img, rt = payload_of(out, tw, tools)
            import hashlib
            if bank is None:
                stock_rt = rt
                good = hashlib.sha256(img).hexdigest() == expect
                print(f"== {label} : MAIN OS {('= EXPECT_MAIN_OS' if good else '!= EXPECT_MAIN_OS')}")
                ok &= good
                at, nat = dx7bank.locate(rt)
                conv = rt[at:at + 8704]
            else:
                at, nat = dx7bank.locate(stock_rt)
                conv, table, names, shorts, _ = dx7bank.convert(bank.read_bytes())
                diff = [k for k in range(len(rt)) if rt[k] != stock_rt[k]]
                inside = all((at <= k < at + 8704 or nat <= k < nat + 128 for k in diff))
                good = inside and rt[at:at + 8704] == conv and (rt[nat:nat + 128] == table)
                print(f"== {label} : {len(diff)} octets changés dans la charge utile, {('tous dans la banque et ses noms' if inside else 'HORS de la banque')} ; banque et noms {('= dx7bank.py' if good else '!= dx7bank.py')} ; noms : {' '.join(shorts)}")
                ok &= good
            binf = d / f'rt{i}.bin'
            binf.write_bytes(rt)
            rig = Rig(rt, dest, upd, ren, stop, binf)
            fw = np.concatenate([rig.line(x) for x in ls])
            hd = d / f'h{i}'
            hd.mkdir()
            ref = np.frombuffer(subprocess.run([str(host_exe(conv, hd))], input=('\n'.join(ls) + '\n').encode(), capture_output=True, check=True).stdout, dtype='<i4').astype(np.int64)
            same = len(fw) == len(ref) and np.array_equal(fw, ref)
            per = fw.reshape(-1, a.blocks * 32)[:32]
            silent = [c for c in range(32) if np.max(np.abs(per[c])) < 2 ** 20]
            print(f"   firmware (Unicorn) {('== référence, bit pour bit' if same else '!= référence')} sur {len(ls)} blocs ; crête {20 * np.log10(max(np.max(np.abs(fw)), 1) / 2 ** 31):.1f} dBFS ; sons muets : {(silent if silent else 'aucun')}")
            ok &= same
            if a.wav:
                pathlib.Path(a.wav).mkdir(parents=True, exist_ok=True)
                wav(pathlib.Path(a.wav) / f'dx-bank-{i}.wav', fw.astype(np.float64))
    print('OK' if ok else 'ÉCHEC')
    sys.exit(0 if ok else 1)
if __name__ == '__main__':
    main()
