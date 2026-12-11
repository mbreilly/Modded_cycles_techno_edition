import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
from stock import OS
import argparse
import contextlib
import io
import json
import pathlib
import random
import struct
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_midi_dump as G
import seqrig as S
import sprites
import test_mod_settings as M
import os_file as T
DEV = HERE.parent.parent / 'tweaks' / 'model-cycles_OS1.13'
BASE = build.BASE
REC = 1078893440
FAIL = []
APP, RECV, KNOB_SEND = (1074591846, 1074277594, 1073789250)
CH = (0, 1, 2, 3, 4, 5)
FX_CH = 9
TYPES = {'son': {*range(10), 17}, 'trig': {18}, 'FX': {10, 11}}
G_GAP = 75
SPECIAL = {0, 1, 2, 6, 32, 33, 34, 38, 98, 99, 100, 101, 120, 121, 123}

def check(ok, msg):
    print(('  ok  ' if ok else '  ÉCHEC ') + msg)
    if not ok:
        FAIL.append(msg)

class Rig:

    def __init__(self, img, runtimes, cm):
        u = self.u = M.UI(img)
        for dest, data in runtimes:
            S.ensure_map(u.uc, dest & ~4095, len(data) + (dest & 4095) + 1048575 & ~1048575)
            u.uc.mem_write(dest, data)
        site = bytes(u.uc.mem_read(1074022508, 6))
        assert site[:2] == b'N\xb9', site.hex()
        u.call(struct.unpack('>I', site[2:])[0])
        self.cm = cm
        p = self.p = u.call(APP)
        self.m, self.k = (p + 48, p + 116)
        d = self.d = u.alloc(256)
        u.w32(self.m + 16, d)
        for t, ch in enumerate(CH):
            u.w32(d + 96 + 4 * t, ch)
        u.w32(d + 120, FX_CH)
        u.w32(d + 168, 0)
        for t in range(6):
            u.call(1073789134, self.track(t), self.k + 96 + 68 * t)
            u.w32(self.k + 96 + 68 * t + 16, u.alloc(128))
        u.call(1073789164, self.fx(), self.k + 552)
        u.w32(self.k + 16, u.alloc(262144))
        u.w32(1084721276, u.alloc(32768))
        self.sent = []
        u.hooks[1074276016] = lambda a: self.sent.append(bytes(u.uc.mem_read(a[1], a[0]))) or 0
        u.hooks[1074022840] = lambda a: 0
        u.hooks[1074225282] = lambda a: 0
        u.uc.reg_write(M.mk.UC_M68K_REG_SR, 8192)
        u.uc.reg_write(M.mk.UC_M68K_REG_CR_CACR, 2769084672)
        u.uc.mem_write(REC, rec_bytes({}))

    def track(self, t):
        return self.k + 504 + 8 * t

    def fx(self):
        return self.k + 620

    def trig(self, t):
        return self.u.call(1073803884, self.p, t)

    def vt(self, o, i):
        return self.u.u32(self.u.u32(o) + i)

    def targets(self):
        return [(f'T{t + 1} son', self.track(t), t) for t in range(6)] + [(f'T{t + 1} trig', self.trig(t), t) for t in range(6)] + [('FX', self.fx(), 6)]

    def cc(self, track, cc, value):
        self.u.call(RECV, track, cc, value, 0, 0)

    def nrpn(self, track, number, value):
        for cc, v in ((99, number >> 7), (98, number & 127), (6, value >> 7), (38, value & 127)):
            self.cc(track, cc, v)

    def tick(self, advance=0):
        self.sent.clear()
        if advance:
            blk = self.u.u32(self.cm['cm_blk'])
            self.u.w32(self.cm['cm_blk'], blk + advance)
        self.u.call(self.cm['cm_led'])
        return list(self.sent)

    def descs(self, name, o, slot):
        u = self.u
        mach = u.call(self.vt(o, 88), o)
        table = u.u32(1073788514)
        types = TYPES['FX' if name == 'FX' else name.split()[1]]
        found = {s32(u.call(1074112718, slot, mach, cc)) for cc in range(128)}
        return sorted((d for d in found if d > 0 and s32(u.u32(table + 56 * d)) in types))

    def state(self):
        u, out = (self.u, {})
        for name, o, slot in self.targets():
            vals = {}
            for d in self.descs(name, o, slot):
                v = u.call(self.vt(o, 28), o, d) & 65535
                vals[d] = v & 65280 if s32(u.call(1074112504, d)) >= 0 and s32(u.call(1074112538, d)) >= 0 else v
            out[name] = vals
            out[name + ' machine'] = u.call(self.vt(o, 88), o) & 255
        base = u.call(self.vt(self.k, 52), self.k)
        out['level'] = bytes(u.uc.mem_read(base + 16, 12)).hex()
        out['mute'] = u.u32(self.d + 20) & 63
        rec = bytes(u.uc.mem_read(REC, 16))
        out['rec'] = rec[6:12].hex() + rec[14:15].hex()
        return out

def s32(x):
    return x - (1 << 32) if x & 1 << 31 else x

def rec_bytes(vals):
    rec = bytearray(b'MODS' + bytes([1]) + bytes(11))
    for k, v in vals.items():
        rec[5 + k] = v
    rec[15] = 90 + sum(rec[4:15]) & 255
    return bytes(rec)

def messages(chunks):
    raw = b''.join(chunks)
    out, i = ([], 0)
    while i < len(raw):
        st, c, v = (raw[i], raw[i + 1], raw[i + 2])
        assert st & 240 == 176, raw[i:].hex()
        if c == 99 and raw[i + 4] == 98 and (raw[i + 7] == 6) and (raw[i + 10] == 38):
            out.append(('nrpn', st & 15, v << 7 | raw[i + 5], raw[i + 8] << 7 | raw[i + 11]))
            i += 12
        else:
            out.append(('cc', st & 15, c, v))
            i += 3
    return out

def randomize(r, rng, machines):
    for t in range(6):
        r.cc(t, 70, rng.randrange(machines))
        for cc in range(128):
            if cc not in SPECIAL and cc != 70:
                r.cc(t, cc, rng.randrange(128) if cc != 94 else rng.randrange(2) * 127)
    for cc in range(128):
        if cc not in SPECIAL and (not 102 <= cc <= 110):
            r.cc(6, cc, rng.randrange(128))
    for n, top in ((178, 6), (179, 63), (180, 100), (181, 6), (182, 5), (183, 13), (184, 63)):
        v = rng.randrange(top + 1)
        r.nrpn(6, n, (v - v % 5 if n == 180 else v) << 7)

def knob_oracle(r):
    u = r.u
    u.w32(r.d + 168, 1)
    u.hooks[1073835664] = lambda a: 1
    out = {}
    for name, o, slot in r.targets():
        u.w32(r.d + 4, min(slot, 5))
        for desc in r.descs(name, o, slot):
            r.sent.clear()
            u.call(r.vt(o, 72), o, desc)
            for kind, ch, cc, v in messages(r.sent):
                if ch == (FX_CH if name == 'FX' else CH[slot]):
                    out[ch, cc] = v
    u.w32(r.d + 168, 0)
    u.w32(r.d + 4, 0)
    del u.hooks[1073835664]
    return out

def get(r):
    r.sent.clear()
    r.nrpn(6, 185, 0)
    early = list(r.sent)
    ticks = []
    first = r.tick()
    between = r.tick(G_GAP - 1)
    for _ in range(12):
        ticks.append(messages(r.tick(1)))
        r.tick(G_GAP - 1)
    return (early, messages(first), messages(between), ticks)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks du firmware (les machines ajoutées...)')
    ap.add_argument('--syntakt')
    ap.add_argument('--seed', type=int, default=29102026)
    args = ap.parse_args()
    stock = T.main_os_from_syx(args.cycles)
    files = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in DEV.glob('[0-9]*.json')}
    load = lambda i: json.loads(files[i].read_text(encoding='utf-8'))
    tw = json.loads(G.OUT.read_text(encoding='utf-8'))
    needs = [load(i) for i in G.NEEDS]
    others = [load(i) for i in args.others.split(',') if i and i not in G.NEEDS and (i != 'midi-dump')]
    print('0. écritures')
    under = bytes(build.apply_writes(stock, sorted(needs, key=lambda t: t['order']))[0])
    bad = [f"{w['off'] + BASE:#x}" for w in tw['writes'] if under[w['off']:w['off'] + len(w['new']) // 2].hex() != w['old']]
    check(not bad, f"octets d'origine des {len(tw['writes'])} écritures, par-dessus {', '.join(G.NEEDS)} {bad}")
    masks = [w['off'] + BASE for w in tw['writes'] if w['off'] + BASE in sprites.MASKS]
    bad = []
    for va in masks:
        size, const, _, kept = sprites.MASKS[va]
        if stock[va - BASE:va - BASE + size] != stock[kept - BASE:kept - BASE + size] or stock.count(struct.pack('>I', va)) != 1 or under[va - BASE:va - BASE + size] != stock[va - BASE:va - BASE + size]:
            bad.append(f'{va:#x}')
        if not any((w['off'] + BASE == const and w['new'] == f'{kept:08x}' for w in tw['writes'])):
            bad.append(f'{va:#x} non redirigé')
    check(not bad and 2 * len(masks) + 4 == len(tw['writes']), f'{len(masks)} masques identiques au masque gardé, désignés une fois, libres sous les mods demandés, redirigés {bad}')
    s = {k: int(v, 16) for k, v in tw['symbols'].items()}
    pol = int(load('lfo-polarity')['symbols']['pol_nrpn'], 16)
    sc_tick = int(load('sidechain')['symbols']['sc_tick'], 16)
    tail = int(load('machine-click')['symbols']['mc_cfg_tail'], 16)
    hooks = {w['off'] + BASE: (w['old'], w['new']) for w in tw['writes'] if w['off'] + BASE not in masks and (not any((w['off'] + BASE == sprites.MASKS[m][1] for m in masks)))}
    check(hooks == {1073787970: (f'4ef9{pol:08x}', f"4ef9{s['md_nrpn']:08x}"), tail - 4: (f'{sc_tick:08x}', f"{s['md_tick']:08x}"), G.NRPN_HOOK: (OS('825b6:6:ff27ab03270ead0f'), f"4ef9{s['md_rx']:08x}"), G.LOAD_HOOK: (OS('d00:8:4c0570fc6ef06825'), f"4ef9{s['md_load']:08x}4e71")} and under[tail - 8 - BASE:tail - 4 - BASE] == b'MODS', 'crochets : jmp pol_nrpn -> jmp md_nrpn (0x4000b442), « MODS » puis sc_tick -> md_tick avant mc_cfg_tail, jmp 0x4000ecb6 -> jmp md_rx (0x400829b6), tête de 0x4001488a -> jmp md_load')
    full = sorted(others + needs + [tw], key=lambda t: t['order'])
    with contextlib.redirect_stdout(io.StringIO()):
        build.check_conflicts(full)
        pl, _ = build.build_payload(full, stock, args.syntakt)
    print(f"firmware : {', '.join((t['id'] for t in full))}")
    img = bytes(build.apply_writes(stock, full)[0]) + pl
    without = bytes(build.apply_writes(stock, [t for t in full if t['id'] != 'midi-dump'])[0]) + pl
    st_img = None
    if any(('syntakt' in t.get('append', {}) for t in full)):
        import os_dsp
        st_img = os_dsp.dsp_image(args.syntakt)
    rt = [(int(t['append']['dest'], 16), build.payload_runtime(t, stock, st_img)) for t in full if t.get('append')]
    cm = {k: int(v, 16) for k, v in load('cpu-monitor')['symbols'].items()}
    own = next((t for t in others if t.get('machine_order')), None)
    machines = 6 + (len(own['machine_order']) if own else 0)
    print("1. projet au hasard (réception MIDI de l'OS)")
    rng = random.Random(args.seed)
    a = Rig(img, rt, cm)
    randomize(a, rng, machines)
    before = a.state()
    mach = [before[f'T{t + 1} son machine'] for t in range(6)]
    check(len(set(mach)) > 1 and before['mute'] and (before['rec'] != rec_bytes({})[6:12].hex() + '00'), f"machines {mach}, mute {before['mute']:06b}, sidechain et Pol {before['rec']}")
    rec0 = bytes(a.u.uc.mem_read(REC, 16))
    print('2. GET (NRPN 1:57)')
    early, first, between, ticks = get(a)
    sc119 = lambda g: [m for m in g if m[:3] == ('cc', FX_CH, 119)]
    extra = sc119(first) + [m for g in ticks for m in sc119(g)]
    first, ticks = ([m for m in first if m not in extra], [[m for m in g if m not in extra] for g in ticks])
    groups = [first] + ticks[:7]
    check(not early, 'rien dans la réception')
    chans = [{ch for _, ch, _, _ in g} for g in groups]
    check(all(groups) and (not any(ticks[7:])) and (chans[:6] == [{c} for c in CH]) and (chans[6:] == [{FX_CH}, {FX_CH}]) and (groups[7] == [('nrpn', FX_CH, 186, 0)]) and (not between), f'un groupe au premier tick, puis un par tick tous les {G_GAP} blocs, rien entre : {[len(g) for g in groups]} messages ; T1..T6 sur leur canal, les effets sur le canal FX, 1:58 = 0 à la fin, plus rien ensuite')
    after = a.state()
    check(after == before and bytes(a.u.uc.mem_read(REC, 16)) == rec0, 'projet et enregistrement inchangés')
    print('3. comme les potards')
    dumped = {}
    for g in groups[:7]:
        for kind, ch, cc, v in g:
            if kind == 'cc':
                dumped[ch, cc] = v
    oracle = knob_oracle(a)
    base = a.u.call(a.vt(a.k, 52), a.k)
    for t in range(6):
        oracle[CH[t], 95] = struct.unpack('>h', bytes(a.u.uc.mem_read(base + 16 + 2 * t, 2)))[0] >> 8 & 127
        oracle[CH[t], 94] = before['mute'] >> t & 1
    diff = sorted(((k, dumped.get(k), oracle.get(k)) for k in set(dumped) | set(oracle) if dumped.get(k) != oracle.get(k)))
    ncc = sum((1 for g in groups[:7] for m in g if m[0] == 'cc'))
    check(not diff and ncc == len(dumped), f"{len(dumped)} CC, chacun une fois, comme l'envoi de l'OS (0x4000b942) et Level / Mute ; différences {diff[:6]}")
    fx_nrpn = [(n, v) for kind, _, n, v in groups[6] if kind == 'nrpn']
    rec = bytes(a.u.uc.mem_read(REC, 16))
    want = [(178 + i, (rec[5 + k] - 1) * (5 if k == 3 else 1) << 7) for i, k in enumerate((1, 2, 3, 4, 5, 6, 9))]
    check(fx_nrpn == want, f'sidechain 1:50..1:55 et Pol 1:56 : {[(n - 128, v >> 7) for n, v in fx_nrpn]}')
    print('4. aller-retour')
    b = Rig(img, rt, cm)
    ch_track = {c: t for t, c in enumerate(CH)} | {FX_CH: 6}
    for g in groups:
        for kind, ch, x, v in g:
            if kind == 'cc':
                b.cc(ch_track[ch], x, v)
            else:
                b.nrpn(ch_track[ch], x, v)
    got = b.state()
    diff = [k for k in before if got[k] != before[k]]
    for k in diff[:3]:
        if isinstance(got[k], dict):
            print('   ', k, [(i, before[k].get(i), got[k].get(i)) for i in sorted(set(before[k]) | set(got[k])) if got[k].get(i) != before[k].get(i)][:8])
        else:
            print('   ', k, before[k], got[k])
    check(not diff, f'renvoyé à une autre machine, le même projet : {len(before)} relevés ({diff[:4]})')
    print('5. limites')
    c = Rig(img, rt, cm)
    randomize(c, random.Random(args.seed), machines)
    c.u.w32(c.d + 96 + 4 * 2, 16)
    _, f1, _, t1 = get(c)
    g1 = [g for g in [f1] + t1 if g]
    check(len(g1) == 7 and (not any((ch == 2 for g in g1 for _, ch, _, _ in g))), 'T3 sur OFF : rien pour elle, les autres groupes envoyés')
    c.u.w32(c.m + 16, 0)
    _, f2, _, t2 = get(c)
    c.u.w32(c.m + 16, c.d)
    t3 = [c.tick(G_GAP) for _ in range(10)]
    check(not f2 and (not any(t2)) and (not any(t3)), 'sans projet chargé : rien, et la demande oubliée')
    x, y = (Rig(without, rt, cm), Rig(img, rt, cm))
    diff = []
    obj = lambda r: r.fx()
    for n in list(range(0, 16384, 13)) + list(range(170, 200)):
        if n == 185:
            continue
        for v in (0, 64 << 7, 16383):
            ra = x.u.call(x.vt(obj(x), 76), obj(x), n, v, 0, 0) & 255
            rb = y.u.call(y.vt(obj(y), 76), obj(y), n, v, 0, 0) & 255
            if ra != rb or bytes(x.u.uc.mem_read(REC, 16)) != bytes(y.u.uc.mem_read(REC, 16)):
                diff.append((n, v))
    check(not diff, f'tout autre NRPN du canal FX : la réponse du même firmware sans le GET ({len(diff)} différent)')
    print("6. NRPN par l'entrée MIDI")
    x, y = (Rig(without, rt, cm), Rig(img, rt, cm))
    for r in (x, y):
        r.nrpn(6, 184, 45 << 7)
        r.nrpn(6, 182, 3 << 7)
    rx, ry = (bytes(x.u.uc.mem_read(REC, 16)), bytes(y.u.uc.mem_read(REC, 16)))
    check(rx == rec_bytes({}) and ry[5 + 9] == 45 + 1 and (ry[5 + 5] == 3 + 1), f"sans midi-dump l'OS jette les NRPN reçus (enregistrement inchangé) ; avec lui Pol et le sidechain sont pris ({rx[5:15].hex()} / {ry[5:15].hex()})")
    y.sent.clear()
    y.nrpn(0, 185, 0)
    y.nrpn(6, 185 + 128, 0)
    later = [m for _ in range(10) for m in messages(y.tick(G_GAP)) if m[:3] != ('cc', FX_CH, 119)]
    check(not y.sent and (not later), '1:57 sur un canal de piste, 3:57 : pas de GET')
    print("7. machine chargée depuis l'écran MACHINES")
    mach = lambda r, t: r.u.call(r.vt(r.track(t), 88), r.track(t)) & 255

    def load(r, t, step):
        got = []
        r.u.hooks[1073825662] = lambda a: got.append((a[1], a[2])) or 0
        r.u.call(1073825930, r.k + 96 + 68 * t, step, t, 0)
        del r.u.hooks[1073825662]
        assert got and got[0][1] == t, got
        r.cc(t, 70, got[0][0])
    e = Rig(img, rt, cm)
    randomize(e, random.Random(args.seed + 1), machines)
    e.tick()
    m0 = mach(e, 1)
    load(e, 1, 1 if m0 < machines - 1 else -1)
    m1 = mach(e, 1)
    early = e.tick(0) + e.tick(149)
    sent = messages(e.tick(1))
    sent = [m for m in sent if m[:3] != ('cc', FX_CH, 119)]
    rest = [e.tick(G_GAP) for _ in range(6)]
    _, f, _, t = get(e)
    group = [m for m in ([f] + t)[1] if m[:3] != ('cc', FX_CH, 119)]
    check(m1 != m0 and (not early) and sent and (sent[0] == ('cc', CH[1], 70, m1)) and (sent == group) and (not any(rest)), f"T2 {m0} -> {m1} : rien pendant 150 blocs, puis T2 seule, CC 70 = {m1} d'abord, comme son groupe du GET ({len(sent)} messages), puis plus rien")
    load(e, 0, 1)
    load(e, 4, -1)
    g1 = [m for m in messages(e.tick(150)) if m[:3] != ('cc', FX_CH, 119)]
    mid = e.tick(G_GAP - 1)
    g2 = [m for m in messages(e.tick(1)) if m[:3] != ('cc', FX_CH, 119)]
    after = [e.tick(G_GAP) for _ in range(4)]
    check({m[1] for m in g1} == {CH[4]} and {m[1] for m in g2} == {CH[0]} and (g1[0][2] == 70) and (g2[0][2] == 70) and (not mid) and (not any(after)), "deux pistes chargées : une, puis l'autre 75 blocs plus tard, puis plus rien")
    e.nrpn(6, 185, 0)
    load(e, 3, 1)
    e.tick()
    seen = [messages(e.tick(G_GAP)) for _ in range(12)]
    chans = [{m[1] for m in g if m[:3] != ('cc', FX_CH, 119)} for g in seen]
    tail = [c for c in chans if c][7:]
    check(chans[:7] == [{c} for c in CH[1:]] + [{FX_CH}, {FX_CH}] and tail == [{CH[3]}], f"pendant un GET : le GET d'abord, puis T4 seule ({chans})")
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
