import pathlib as _pl, sys as _sys
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent))
import argparse
import json
import math
import pathlib
import struct
import sys
import numpy as np
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
from unicorn import m68k_const as mk
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import build
import gen_track_filter as G
import mcengine as E
import os_file as T
TWEAK = G.OUT
BASE = E.BASE
CODE = [(G.CAVES[s], 280) for s in ('.tf_post', '.tf_track', '.tf_kern', '.tf_coef1', '.tf_coef2', '.tf_knob', '.tf_fmt', '.tf_save', '.tf_load')]
H3_FROM, H3_TO = (1074108490, 1074108504)
CTX = 1081475072
TGT = 2147489184
TGT_SET = 1074103258
MSG = CTX + 8192
KST, KSZ, CST, CSZ = (G.CAVES['.tf_kst'], 36, G.CAVES['.tf_cst'], 20)
NAMES = ['KICK', 'SNARE', 'METAL', 'PERC', 'TONE', 'CHORD']
SAVED = [mk.UC_M68K_REG_D2, mk.UC_M68K_REG_D3, mk.UC_M68K_REG_D4, mk.UC_M68K_REG_D5, mk.UC_M68K_REG_D6, mk.UC_M68K_REG_D7, mk.UC_M68K_REG_A4, mk.UC_M68K_REG_A5, mk.UC_M68K_REG_A6]
FAIL = []

def check(ok, msg):
    print(('  ok    ' if ok else '  ECHEC ') + msg, flush=True)
    if not ok:
        FAIL.append(msg)
    return ok

def db(err, peak):
    return 20 * math.log10(max(err, 1e-30) / max(peak, 1e-30))

class Audio:

    def __init__(self, img, payload=None, count=False):
        e = self.e = E.Engine(img, extra_code=CODE, payload=payload)
        self.contract = True
        self.instr = 0
        self.a2 = E.PARAMS
        if count:

            def hk(uc, a, s, u):
                self.instr += 1
            for va, n in CODE:
                e.uc.hook_add(UC_HOOK_CODE, hk, begin=va, end=va + n - 1)

    def setw(self, t, k, v):
        self.e.uc.mem_write(E.PARAMS + 14 + 66 * t + 2 * k, struct.pack('>h', v))

    def settgt(self, t, k, v):
        uc = self.e.uc
        uc.mem_write(MSG, bytes(20) + struct.pack('>hhI', k, v, 0))
        uc.mem_write(MSG + 8, struct.pack('>I', 1))
        self.e.call(TGT_SET, t, MSG, TGT)

    def filt(self, t, c=16384, r=0, a=16384, d=16384, typ=None):
        if SOFT:
            typ, c = (typ, c) if typ is not None else full_of(c)
            self.setw(t, 23, typ << 8)
        for k, v in zip((28, 29, 30, 31), (c, r, a, d)):
            self.setw(t, k, v)

    def block(self, trig=0):
        e, uc = (self.e, self.e.uc)
        e.block(trig)
        uc.mem_write(CTX + 16, struct.pack('>I', trig))
        uc.mem_write(CTX, struct.pack('>I', TGT))
        sp0 = E.STACK - 768
        uc.mem_write(sp0, struct.pack('>I', 3735928559))
        marks = {r: 4369 * (i + 1) for i, r in enumerate(SAVED)}
        for r, v in marks.items():
            uc.reg_write(r, v)
        uc.reg_write(mk.UC_M68K_REG_A2, self.a2)
        uc.reg_write(mk.UC_M68K_REG_A3, CTX)
        uc.reg_write(mk.UC_M68K_REG_A7, sp0)
        e.emac.macsr = 32
        e.emac.acc[:] = [0, 0, 0, 0]
        uc.emu_start(H3_FROM, H3_TO, count=2000000)
        ok = all((uc.reg_read(r) == v for r, v in marks.items()))
        ok &= uc.reg_read(mk.UC_M68K_REG_A2) == self.a2 and uc.reg_read(mk.UC_M68K_REG_A3) == CTX
        ok &= uc.reg_read(mk.UC_M68K_REG_A7) == sp0 - 4
        ok &= struct.unpack('>II', uc.mem_read(sp0 - 4, 8)) == (E.TRACK_BASE, self.a2)
        ok &= e.emac.macsr == 32 and (not any(e.emac.acc))
        self.contract &= ok
        return np.frombuffer(bytes(uc.mem_read(E.TRACK_BASE, 6 * 128)), dtype='>i4').reshape(6, 32).astype(np.int64)

    def cst(self, t):
        return struct.unpack('>IiiIi', self.e.uc.mem_read(CST + CSZ * t, CSZ))

    def kst(self, t):
        return struct.unpack('>9i', self.e.uc.mem_read(KST + KSZ * t, 36))

def voices(a, decay=90):
    for t in range(6):
        a.e.machine_defaults(t, t)
        a.e.set(t, note=48 + 3 * t, decay=decay)
        if SOFT:
            a.setw(t, 23, 0)
            a.settgt(t, 0, 0)
            a.setw(t, 32, 16384)

def run(img, payload, blocks, trigs, setup, per_block=None, count=False, decay=90):
    a = Audio(img, payload, count)
    voices(a, decay)
    setup(a)
    out, env, cost = ([], {t: [] for t in range(6)}, [])
    for b in range(blocks):
        if per_block:
            per_block(a, b)
        n0 = a.instr
        out.append(a.block(trigs.get(b, 0)))
        cost.append(a.instr - n0)
        for t in range(6):
            c = a.cst(t)
            env[t].append((c[3], c[1]))
    return (np.stack(out), env, a, cost)
TAB = {n: [v for v in vals] for n, vals in G.TABLES.items()}
REL = False
SOFT = False

def full_of(c):
    d = c - 16384
    if d == 0:
        return (0, 32512)
    return (1, min(2 * c, 32512)) if d < 0 else (2, min(2 * d, 32512))

def law_fc(idx, hp):
    if SOFT:
        return G.cutoff_hp_soft(idx) if hp else G.cutoff_lp_soft(idx)
    return G.cutoff_hz(idx)

def law_q(r, idx, hp):
    if SOFT:
        q0 = G.SOFT_Q_MIN
        return q0 * (G.SOFT_Q_MAX / q0) ** (r * G.reso_scale_at(law_fc(idx, hp)) / 32512)
    return G.q_of(r * G.reso_scale(idx))

def law_c(c, r):
    if SOFT:
        _, cf = c if isinstance(c, tuple) else full_of(c)
        fc = G.cutoff_full(cf)
        return (fc, G.SOFT_Q_MIN * (G.SOFT_Q_MAX / G.SOFT_Q_MIN) ** (r * G.reso_scale_at(fc) / 32512))
    idx = c if c < 16384 else c - 16384
    return (law_fc(idx, c > 16384), law_q(r, idx, c > 16384))

def interp(name, i, s):
    t = TAB[name]
    j, f = (i >> s, i << 31 - s & 2147483647)
    return t[j] + ((t[j + 1] - t[j]) * f >> 31)

class Model:

    def __init__(self):
        self.on, self.key, self.ic1, self.ic2, self.bypass = (False, None, 0.0, 0.0, False)

    def coef(self, c, r, d6):
        if SOFT:
            typ, cf = c if isinstance(c, tuple) else full_of(c)
            was = getattr(self, 'pol', False)
            self.pol = typ == 6
            if was != self.pol:
                self.on = False
            if self.pol:
                typ = 1
            self.two = typ >= 4
            self.mode = typ - 1 - (3 if self.two else 0)
            i = min(max(cf + d6, 0), 32767)
            g = 4 * interp('TABLE_G', i, 9) / 2 ** 31
            reff = max(r, 0) * interp('TABLE_N', i, 9) >> 31
            kq = interp('TABLE_K', reff, 9)
            if self.pol:
                t = G.POL_TABLES['TABLE_PK']
                j, f = (reff >> 9, reff << 22 & 2147483647)
                self.G, self.KL = (g / 4, (t[j] + ((t[j + 1] - t[j]) * f >> 31)) / 2 ** 31)
            if self.two:
                kq = min(kq, 821806410)
                kb = 2 * 1984016189 / 2 ** 31
                a1 = 1 / (1 + g * (g + kb))
                self.sb = (2 * a1 - 1, 2 * g * a1, 1 - 2 * g * g * a1, g * g * a1, kb)
            k = 2 * kq / 2 ** 31
            a1 = 1 / (1 + g * (g + k))
            a2 = g * a1
            a3 = g * a2
            self.b1, self.b2, self.c2, self.a3 = (2 * a1 - 1, 2 * a2, 1 - 2 * a3, a3)
            self.gx, self.hl, self.hb = ((0.0, 0.5, 0.0), (1.0, -0.5, -k / 2), (0.0, 0.0, k / 2))[self.mode]
            self.bypass = self.mode == 0 and i >= 32512 and (cf >= 32512) or (self.mode == 1 and i == 0 and (cf == 0))
            self.sat = reff * G.SAT_MUL / 2 ** 31
            return
        d = c - 16384
        self.mode, idx = (0, c) if d < 0 else (1, d)
        w = 1.0 if abs(d) >= 256 else abs(d) / 256
        i = min(max(idx + d6, 0), 16383)
        hp = SOFT and self.mode == 1
        g = 4 * interp('TABLE_H' if hp else 'TABLE_G', i, 8) / 2 ** 31
        reff = max(r, 0) * interp('TABLE_NH' if hp else 'TABLE_N', i, 8) >> 31
        k = 2 * interp('TABLE_K', reff, 9) / 2 ** 31
        a1 = 1 / (1 + g * (g + k))
        a2 = g * a1
        a3 = g * a2
        self.b1, self.b2, self.c2, self.a3 = (2 * a1 - 1, 2 * a2, 1 - 2 * a3, a3)
        self.gx, self.hl, self.hb = (1 - w, w / 2, 0.0) if self.mode == 0 else (1.0, -w / 2, -w * k / 2)

    def block(self, xi, c, r, d6):
        if c[0] == 0 if isinstance(c, tuple) else c == 16384:
            self.on = False
            return xi.astype(np.float64)
        if SOFT:
            d6 ^= (c[0] if isinstance(c, tuple) else full_of(c)[0]) << 24
        if (c, r, d6) != self.key:
            self.key = (c, r, d6)
            self.coef(c, r, d6)
        if SOFT and self.bypass:
            self.on = False
            return xi.astype(np.float64)
        if SOFT and self.pol:
            return self.pol_block(xi)
        x = xi.astype(np.float64) / 2 ** 31
        xs = x
        first = not self.on
        if not self.on:
            self.on = True
            self.ic1, self.ic2 = (0.0, x[0] if self.mode == 0 else 0.0)
        elif not xi.any() and max(abs(self.ic1), abs(self.ic2)) < 4096 / 2 ** 31:
            self.ic1 = self.ic2 = 0.0
            return xi.astype(np.float64)
        y = np.empty(32)
        ic1, ic2 = (self.ic1, self.ic2)
        for n in range(32):
            i1 = self.b1 * ic1 + self.b2 * (xs[n] - ic2)
            if SOFT:
                i1 -= self.sat * i1 ** 3 / 4
            i2 = self.c2 * ic2 + self.b2 * ic1 + 2 * self.a3 * xs[n]
            y[n] = self.gx * x[n] + self.hl * (ic2 + i2) + self.hb * (ic1 + i1)
            ic1, ic2 = (i1, i2)
        self.ic1, self.ic2 = (ic1, ic2)
        if SOFT and self.two:
            y = np.clip(y, -1, 1)
            b1, b2, c2, a3, kb = self.sb
            if first:
                self.jc1, self.jc2 = (0.0, y[0] if self.mode == 0 else 0.0)
            j1, j2 = (self.jc1, self.jc2)
            for n in range(32):
                i1 = b1 * j1 + b2 * (y[n] - j2)
                i2 = c2 * j2 + b2 * j1 + 2 * a3 * y[n]
                y[n] = 0.5 * (j2 + i2) if self.mode == 0 else y[n] - 0.5 * (j2 + i2) - kb / 2 * (j1 + i1)
                j1, j2 = (i1, i2)
            self.jc1, self.jc2 = (j1, j2)
        return y * 2 ** 31
TRIGS = {1: 63, 100: 63, 180: 21}
BLOCKS = 240

def centre_tests(base, img, payload):
    print("au centre (Filter Cutoff = OFF) : la piste n'est pas touchée")
    for vol in (16384, 27648):

        def setup(a):
            for t in range(6):
                a.setw(t, 19, vol)
                a.filt(t, c=16384, r=4096 * t, a=(32512, 0, 24576, 8192, 16384, 32512)[t], d=2048 * t)
        x, _, a0, _ = run(base, payload, BLOCKS, TRIGS, setup)
        y, _, a1, _ = run(img, payload, BLOCKS, TRIGS, setup)
        check(np.array_equal(x, y) and np.abs(x).max() > 100000000.0, f'Volume + Dist {vol >> 8:3d} : les 6 pistes identiques bit pour bit sur {BLOCKS} blocs (3 séries de notes, enveloppe et résonance réglées), crête {np.abs(x).max() / 2 ** 31:.2f} FS')
        check(a1.contract, "à chaque bloc : d2-d7/a2-a6 gardés, 0x80001858 et a2 laissés sur la pile comme l'appel d'origine, MACSR rendu à 0x20, accumulateurs à zéro")
        check(not a0.e.unmapped and (not a1.e.unmapped), 'aucun accès hors de la mémoire émulée')
SETTINGS = [(8192, 8192, 16384, 16384), (24576, 16384, 16384, 16384), (16256, 0, 16384, 16384), (20480, 12288, 8192, 12288), (6144, 28672, 32512, 20480), (16448, 24576, 16384, 16384)]

def sweep_cr(t, b):
    c = int(16384 + 15872 * math.sin(2 * math.pi * b / (60 + 13 * t) + t))
    c = 16384 if abs(c - 16384) < 128 and b % 7 == 0 else c
    return (min(max(c, 0), 32512), 4096 * t + 2048)

def sweep(a, b):
    for t in range(6):
        a.filt(t, *sweep_cr(t, b), a=16384 + 1536 * (t - 3), d=12288)

def model_tests(base, img, payload):
    print("filtre en marche : sortie comparée au modèle flottant (entrée : la sortie de l'OS sans le filtre)")
    for name, setup, per_block in (('réglages fixes', lambda a: [a.filt(t, *SETTINGS[t]) for t in range(6)], None), ('balayage à chaque bloc', lambda a: None, sweep)):
        x, _, _, _ = run(base, payload, BLOCKS, TRIGS, lambda a: None)
        y, env, a, _ = run(img, payload, BLOCKS, TRIGS, setup, per_block)
        check(a.contract and (not a.e.unmapped), f"{name} : contrat de l'appel tenu à chaque bloc, aucun accès hors mémoire")
        for t in range(6):
            m, z = (Model(), [])
            for b in range(x.shape[0]):
                c, r = sweep_cr(t, b) if per_block else SETTINGS[t][:2]
                z.append(m.block(x[b, t], c, r, env[t][b][1]))
            z = np.stack(z)
            got = y[:, t].astype(np.float64)
            clip = np.abs(z) >= 2 ** 31 - 1
            ok = ~clip.any(axis=1)
            err = np.abs(z - got)[ok].max() if ok.any() else 0
            peak = np.abs(z).max()
            check(db(err, peak) < -90 and peak > 10000000.0, f"{name}, {NAMES[t]:5s} : écart max au modèle {db(err, peak):6.1f} dB sous la crête ({peak / 2 ** 31:.2f} FS){(f', {int((~ok).sum())} blocs saturés exclus' if (~ok).any() else '')}")
        if not per_block:
            dry = [db(np.abs(y[:, t] - x[:, t]).max(), np.abs(x[:, t]).max()) for t in range(6)]
            check(min(dry[:2]) > -15, f"{name} : KICK (LP 332 Hz) et SNARE (HP 332 Hz) nettement changés ; écart à la piste d'origine par piste : {', '.join((f'{v:.0f}' for v in dry))} dB")
SETTINGS24 = [((4, 16384), 8192, 16384, 16384), ((5, 16384), 12288, 16384, 16384), ((4, 8192), 32512, 32512, 32512), ((5, 24576), 0, 8192, 12288), ((4, 20480), 24576, 24576, 8192), ((5, 4096), 28672, 20480, 20480)]

def model24_tests(base, img, payload):
    print("LP24 / HP24 : sortie comparée au modèle flottant (deux étages, Butterworth d'ordre 4 à Reso 0)")
    x, _, _, _ = run(base, payload, BLOCKS, TRIGS, lambda a: None)
    y, env, a, _ = run(img, payload, BLOCKS, TRIGS, lambda a: [a.filt(t, c=s_[0][1], r=s_[1], a=s_[2], d=s_[3], typ=s_[0][0]) for t, s_ in enumerate(SETTINGS24)])
    check(a.contract and (not a.e.unmapped), "contrat de l'appel tenu à chaque bloc, aucun accès hors mémoire")
    for t in range(6):
        m, z = (Model(), [])
        for b in range(x.shape[0]):
            z.append(m.block(x[b, t], SETTINGS24[t][0], SETTINGS24[t][1], env[t][b][1]))
        z = np.stack(z)
        got = y[:, t].astype(np.float64)
        ok = ~(np.abs(z) >= 2 ** 31 - 1).any(axis=1)
        err = np.abs(z - got)[ok].max() if ok.any() else 0
        peak = np.abs(z).max()
        check(db(err, peak) < -90 and peak > 10000000.0, f"{('LP24', 'HP24')[SETTINGS24[t][0][0] - 4]} {NAMES[t]:5s} : écart max au modèle {db(err, peak):6.1f} dB sous la crête ({peak / 2 ** 31:.2f} FS){(f', {int((~ok).sum())} blocs saturés exclus' if (~ok).any() else '')}")
    m = Model()
    m.coef((4, 16384), 0, 0)
    g = math.tan(math.pi * G.cutoff_full(16384) / G.FS)

    def mag(f, mm=m):
        z_ = complex(math.cos(2 * math.pi * f / G.FS), math.sin(2 * math.pi * f / G.FS))
        s_ = (z_ - 1) / (z_ + 1) / g
        h = 1.0
        for k_ in (2 * min(interp('TABLE_K', 0, 9), 821806410) / 2 ** 31, mm.sb[4]):
            h /= s_ * s_ + k_ * s_ + 1
        return abs(h)
    fc = G.cutoff_full(16384)
    sl = 20 * math.log10(mag(8 * fc) / mag(4 * fc))
    check(-26 < sl < -23 and abs(20 * math.log10(mag(fc))) < 3.2 and (abs(20 * math.log10(mag(fc / 8))) < 0.1), f'LP24 Reso 0 à {fc:.0f} Hz : {sl:.1f} dB par octave au-dessus (Ableton : -24), {20 * math.log10(mag(fc)):.1f} dB à fc, bande passante {20 * math.log10(mag(fc / 8)):+.2f} dB')

def envelope_tests(img, payload):
    print('enveloppe : relancée à chaque note, décroissance de la loi')
    decays = (0, 8192, 16384, 24576, 32512, 20480)

    def setup(a):
        for t in range(6):
            a.filt(t, c=8192, r=0, a=(32512, 0, 24576, 8192, 18432, 32512)[t], d=decays[t])
    trigs = {1: 63, 400: 1}
    _, env, a, _ = run(img, payload, 420, trigs, setup)
    for t in range(6):
        e = np.array([v[0] for v in env[t]], dtype=np.float64)
        d6 = np.array([v[1] for v in env[t]])
        amt = (32512, 0, 24576, 8192, 18432, 32512)[t] - 16384
        tau = G.decay_tau(decays[t]) * G.BLOCK_HZ
        ref = np.zeros(len(e))
        for b in range(1, len(e)):
            ref[b] = 2 ** 31 - 1 if trigs.get(b, 0) >> t & 1 else 0 if ref[b - 1] * interp('TABLE_D', decays[t], 9) / 2 ** 31 < 65536 else ref[b - 1] * interp('TABLE_D', decays[t], 9) / 2 ** 31
        live = ref > 2 ** 31 * 0.001
        rel = np.abs(e - ref)[live].max() / 2 ** 31
        n37 = int(np.argmax(e[2:] < 2 ** 31 / math.e)) + 1 if (e[2:] < 2 ** 31 / math.e).any() else None
        if SOFT:
            d6 = (d6 ^ full_of(8192)[0] << 24) / 2
        exact_d6 = np.abs(d6 - np.floor(amt * e / 2 ** 31)).max()
        retrig = (e[400] == 2 ** 31 - 1) == bool(trigs[400] >> t & 1)
        when = f'1/e en {n37} blocs, loi {tau:.1f}' if n37 else "plus long que l'essai"
        check(rel < 1e-06 and exact_d6 <= 1 and retrig and (e[1] == 2 ** 31 - 1) and (not e[0]) and (n37 is None or abs(n37 - tau) <= 1), f"{NAMES[t]:5s} Env Decay {decays[t] >> 8:3d} : tau {tau / G.BLOCK_HZ * 1000:7.1f} ms ({when}), écart à la loi {rel:.1e} ; décalage de fréquence = quantité x enveloppe (±{exact_d6:.0f}) ; relance au bloc 400 {('oui' if trigs[400] >> t & 1 else 'non (pas de note)')}")

def ringdown_tests(img, payload):
    print('résonance au maximum (Q 50) sur un signal plein échelle (après Volume + Dist 108), puis silence')
    on, off, w = (120, 400, 50)
    rng = np.random.default_rng(1)
    n = np.arange(on * 32)
    cases = (('LP 947 Hz', 10240, 32512), ('HP 2,7 kHz', 28672, 32512))
    if SOFT:
        cases = (('LP', 10240, 32512), ('HP', 25600, 32512))
    for name, c, r in cases:
        fc, ql = law_c(c, r)
        if SOFT:
            name = f"{('LP' if c < 16384 else 'HP')} {fc:.0f} Hz"
        sig = (np.sign(np.sin(2 * np.pi * 110 * n / G.FS) + 1e-09), np.sin(2 * np.pi * fc * n / G.FS), rng.uniform(-1, 1, n.size), (n % 480 == 0) * 1.0, np.sin(2 * np.pi * 20 * (500 ** (n / n.size) - 1) / math.log(500) * n.size / G.FS), np.ones(n.size))
        x = np.zeros((6, (on + off) * 32), dtype=np.int64)
        for t in range(6):
            x[t, :on * 32] = np.round(0.9 * 2 ** 31 * sig[t])
        a = Audio(img, payload)
        voices(a)
        for t in range(6):
            a.setw(t, 19, 27648)
            a.filt(t, c=c, r=r)
        nb = [0]

        def synth(trig=0, release_mask=0):
            a.e.uc.mem_write(E.TRACK_BASE, x[:, nb[0] * 32:(nb[0] + 1) * 32].astype('>i4').tobytes())
            nb[0] += 1
        a.e.block = synth
        y = np.stack([a.block(63 if b == 0 else 0) for b in range(on + off)])
        pk = np.abs(y[on:]).reshape(off // w, w, 6, 32).max(axis=(1, 3)) / 2 ** 31
        law = 20 * math.log10(math.e) * math.pi * fc / ql * 0.1
        rates = []
        for t in range(6):
            nz = [k for k in range(len(pk)) if 1e-07 < pk[k, t] < (0.1 if SOFT else 2)]
            if len(nz) >= 3:
                rates.append(20 * math.log10(pk[nz[0], t] / pk[nz[-1], t]) / ((nz[-1] - nz[0]) * w / G.BLOCK_HZ) * 0.1)
        mono = all((pk[k + 1, t] <= pk[k, t] * 1.05 for k in range(len(pk) - 1) for t in range(6)))
        check(a.contract and (not a.e.unmapped), f"{name} : contrat de l'appel tenu à chaque bloc, crête {np.abs(y).max() / 2 ** 31:.2f} FS (saturée, sans repli)")
        check(mono and (not pk[-1].any()) and all((abs(v / law - 1) < 0.03 for v in rates)), f"{name} : après le signal, les 6 pistes décroissent à {min(rates):.1f}..{max(rates):.1f} dB/100 ms (loi analogique {law:.1f}, à 3 % près : la transformée bilinéaire amortit un peu moins dans l'aigu) jusqu'à zéro exactement")
        if c < 16384:
            jumps = int((np.abs(np.diff(y.transpose(1, 0, 2).reshape(6, -1), axis=1)) > 1.5 * 2 ** 31).sum())
            check(jumps == 0, f"{name} : aucun saut de plus de 1,5 FS d'une trame à l'autre (un repli de signe en ferait)")

def law_tests(img, payload):
    print('fréquence et Q réalisés (tirés des coefficients calculés par le code) contre la loi')
    pts = [(c, r) for c in list(range(0, 16384, 1024)) + [16128] + list(range(16640, 32513, 1024)) + [32512] for r in (0, 8192, 16384, 24576, 32512)]
    if SOFT:
        pts = [((typ, cf), r) for typ in (1, 2, 3) for cf in list(range(0, 32512, 2048)) + [32512] for r in (0, 8192, 16384, 24576, 32512)]
    a = Audio(img, payload)
    voices(a)
    worst_c, worst_q, rows = (0, 0, [])
    for i in range(0, len(pts), 6):
        grp = pts[i:i + 6]
        for t, (c, r) in enumerate(grp):
            if isinstance(c, tuple):
                a.filt(t, c=c[1], r=r, typ=c[0])
            else:
                a.filt(t, c=c, r=r)
        a.block(0)
        for t, (c, r) in enumerate(grp):
            _, _, b1, b2, c2, a3, gx2, hl, hb = a.kst(t)
            a1 = (b1 / 2 ** 31 + 1) / 2
            g = b2 / 2 ** 31 / 2 / a1
            k = (1 / a1 - 1 - g * g) / g
            fc, q = (math.atan(g) * G.FS / math.pi, 1 / k)
            fl, ql = law_c(c, r)
            cents = 1200 * math.log2(fc / fl)
            qerr = q / ql - 1
            worst_c, worst_q = (max(worst_c, abs(cents)), max(worst_q, abs(qerr)))
            rows.append((c, r, fc, fl, q, ql))
    if SOFT:
        top = [x for x in rows if x[0][1] == 32512]
        rest = [x for x in rows if x[0][1] != 32512]
        worst_c = max((abs(1200 * math.log2(x[2] / x[3])) for x in rest))
        worst_q = max((abs(x[4] / x[5] - 1) for x in rest))
        tc = max((abs(1200 * math.log2(x[2] / x[3])) for x in top))
        tq = max((abs(x[4] / x[5] - 1) for x in top))
        check(tc < 50 and tq < 0.2, f'Cutoff 127 (le dernier pas) : {min((x[2] for x in top)):.0f} Hz au lieu de 20 kHz ({tc:.1f} cent), Q à {tq * 100:.1f} % près')
    check(worst_c < 5 and worst_q < 0.01, f"{len(pts)} réglages, {('20 Hz à 20 kHz en LP, HP et BP' if SOFT else '5 Hz à 20 kHz des deux côtés')}, Q {G.Q_MIN:g} à {G.Q_MAX:g} : fréquence à {worst_c:.2f} cent près, Q à {worst_q * 100:.2f} % près")
    for c, r, fc, fl, q, ql in rows:
        if SOFT:
            if r == 32512 and c[1] in (0, 16384, 32512) or (r == 0 and c[1] == 16384):
                print(f"        {'LHB'[c[0] - 1]}P Cutoff {c[1] >> 8:3d} Reso {r >> 8:3d} : {fc:8.1f} Hz (loi {fl:8.1f}), Q {q:6.2f} (loi {ql:6.2f})")
            continue
        if (c, r) in ((0, 0), (8192, 16384), (16128, 32512), (16640, 32512), (24576, 8192), (32512, 32512)):
            print(f"        {('L' if c < 16384 else 'H')}{abs(c - 16384) >> 8:<3d} Reso {r >> 8:3d} : {fc:8.1f} Hz (loi {fl:8.1f}), Q {q:6.2f} (loi {ql:6.2f})")

def cost_tests(img, payload, limit=0.05):
    print('coût : instructions exécutées dans le code du filtre, par bloc (6 pistes)')
    cases = (('6 pistes au centre', lambda a: [a.filt(t) for t in range(6)], None, {1: 63}), ('1 piste LP, 5 au centre', lambda a: [a.filt(t, c=8192 if t == 0 else 16384, r=12288) for t in range(6)], None, {1: 63}), ('6 pistes filtrées, réglages fixes', lambda a: [a.filt(t, *SETTINGS[t][:2]) for t in range(6)], None, {1: 63}), ('6 pistes filtrées, enveloppe en cours', lambda a: [a.filt(t, c=8192, r=12288, a=28672, d=32512) for t in range(6)], None, {1: 63}), ('6 pistes filtrées, réglages changés à chaque bloc', lambda a: None, sweep, {1: 63})) + ((('6 pistes LP24 / HP24, réglages fixes (notes/75 §9)', lambda a: [a.filt(t, c=s_[0][1], r=s_[1], a=s_[2], d=s_[3], typ=s_[0][0]) for t, s_ in enumerate(SETTINGS24)], None, {1: 63}),) if SOFT else ()) + ((('  + RES à 127 sur les 6 pistes (notes/83 §7)', lambda a: [(a.settgt(t, 0, 5 << 8), a.setw(t, 32, 32512)) for t in range(6)], sweep, {1: 63}),) if SOFT else ())
    out = {}
    for name, setup, pb, trigs in cases:
        _, _, _, cost = run(img, payload, 80, trigs, setup, pb, count=True)
        c = np.array(cost[3:])
        out[name] = (c.mean(), c.max())
        print(f"        {name:50s} moyenne {c.mean():6.0f}  max {c.max():5d}  = {c.max() * 1.54 / 166667 * 100:.2f} % d'un bloc (1,54 cycle par instruction, 250 MHz)")
    y, _, _, cost = run(img, payload, 400, {1: 63}, lambda a: [a.filt(t, *SETTINGS[t][:2]) for t in range(6)], count=True, decay=10)
    out['après les notes'] = np.mean(cost[360:])
    print(f"        {'6 pistes filtrées, notes finies (Decay 10, blocs 360..400)':50s} moyenne {np.mean(cost[360:]):6.0f}  (blocs nuls : {sum((not y[b].any() for b in range(360, 400)))} sur 40)")
    check(out['6 pistes filtrées, réglages changés à chaque bloc'][1] * 1.54 / 166667 < limit, f"au pire, moins de {limit * 100:.0f} % d'un bloc audio")
    return out
STOP, STACK, SCRATCH = (2415919360, 2415984640, 2432696320)

class UI:

    def __init__(self, img, payload=None):
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.mem_map(1073741824, 37748736)
        uc.mem_write(BASE, img[:E.IMAGE_LEN])
        if payload:
            dst, data = payload
            uc.mem_map(dst, len(data) + 1048575 & ~1048575)
            uc.mem_write(dst, data)
        uc.mem_map(2415919104, 67108864)
        uc.mem_write(STOP, b'NqNq')
        self.bad, self.hooks, self.calls, self.heap = ([], {}, [], 2466250752)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, lambda u, a, addr, s, v, d: self.bad.append(addr) or False)
        uc.hook_add(UC_HOOK_CODE, self._hook)

    def _hook(self, uc, addr, size, ud):
        if addr in self.hooks:
            sp = uc.reg_read(mk.UC_M68K_REG_A7)
            args = struct.unpack('>4I', uc.mem_read(sp + 4, 16))
            name, ret = self.hooks[addr]
            if name == 'new':
                ret, self.heap = (self.heap, self.heap + args[0] + 15 & ~15)
            self.calls.append((name, args))
            uc.reg_write(mk.UC_M68K_REG_D0, ret)
            uc.reg_write(mk.UC_M68K_REG_PC, struct.unpack('>I', uc.mem_read(sp, 4))[0])
            uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)

    def u32(self, a):
        return struct.unpack('>I', self.uc.mem_read(a, 4))[0]

    def call(self, fn, *args, count=20000000):
        self.uc.reg_write(mk.UC_M68K_REG_A0, SCRATCH)
        sp = STACK - 1024
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[a & 4294967295 for a in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.bad.clear()
        self.uc.emu_start(fn, STOP, count=count)
        self.sp_ok = self.uc.reg_read(mk.UC_M68K_REG_A7) == sp + 4
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def cstr(self, a):
        return bytes(self.uc.mem_read(a, 64)).split(b'\x00')[0].decode('latin-1')
KNOB_LOOKUP, KEY_TABLE, KEY_BITS = (1073866772, 1074835036, 1090082628)
REC = 1084692308

def machines_key(u, held):
    bit = struct.unpack('>i', u.uc.mem_read(KEY_TABLE + 4 * 5, 4))[0]
    v = u.uc.mem_read(KEY_BITS + (bit >> 3), 1)[0]
    v = v | 1 << (bit & 7) if held else v & ~(1 << (bit & 7))
    u.uc.mem_write(KEY_BITS + (bit >> 3), bytes([v]))

def knob_tests(img, syms):
    print('potards : MACHINES tenu + ' + ('SWEEP / CONTOUR / DELAY / REVERB / LFO SPEED' if SOFT else 'COLOR / SHAPE / SWEEP / CONTOUR'))
    u = UI(img)
    u.hooks[KNOB_LOOKUP] = ('lookup', 85)
    slot = u.u32(1074791848)
    check(slot == syms['tf_knob'], f'slot 124 de la vtable de ParameterPageView (0x401005a8) -> tf_knob ({slot:#x})')
    got, fwd = ({}, True)
    for held in (False, True):
        machines_key(u, held)
        for knob in range(16):
            u.calls.clear()
            d = u.call(slot, 2418016256, knob, 1, 4294967295)
            fwd &= u.calls == [('lookup', (2418016256, knob, 1, 4294967295))] and u.sp_ok and (not u.bad)
            got[held, knob] = d
    ours = {6: 1, 7: 2, 8: 3, 9: 4, 10: 5, 11: 8, 12: 6, 13: 7} if SOFT else {4: 3, 5: 4, 6: 1, 7: 2}
    want = {(h, k): ours[k] if h and k in ours else 85 for h in (False, True) for k in range(16)}
    check(got == want, 'MACHINES tenu : ' + ('SWEEP -> 1 Filter Cutoff, CONTOUR -> 2 Filter Reso, DELAY -> 3 Filter Env, REVERB -> 4 Env Decay, LFO SPEED -> 5 Filter Type, VOL+DIST -> 8 Attack, SWING -> 6 FX Type, CHANCE -> 7 FX Amount' if SOFT else 'COLOR -> 3 Filter Env, SHAPE -> 4 Env Decay, SWEEP -> 1 Filter Cutoff, CONTOUR -> 2 Filter Reso') + " ; les autres potards, et tous sans MACHINES : la recherche d'origine")
    check(fwd, "la recherche d'origine est appelée une fois, avec les mêmes arguments, à chaque fois ; pile rendue")
    u = UI(img)
    u.hooks[KNOB_LOOKUP] = ('lookup', 85)
    u.uc.mem_write(1074264820, bytes.fromhex('203990100000207cdeadbee0227cdeadbee072ff4e75'))
    regs = [getattr(mk, f'UC_M68K_REG_D{i}') for i in range(2, 8)] + [getattr(mk, f'UC_M68K_REG_A{i}') for i in range(2, 7)]
    kept, got2 = (True, {})
    for held in (False, True):
        u.uc.mem_write(2416967680, struct.pack('>I', 1 if held else 0))
        for knob in range(16):
            for i, r in enumerate(regs):
                u.uc.reg_write(r, 324468736 + i)
            got2[held, knob] = u.call(slot, 2418016256, knob, 1, 4294967295)
            kept &= all((u.uc.reg_read(r) == 324468736 + i for i, r in enumerate(regs))) and u.sp_ok and (not u.bad)
    check(kept and got2 == want, 'MACHINES lu par une fonction qui détruit d0-d1/a0-a1 : mêmes descripteurs, d2-d7 et a2-a6 rendus tels quels, pile rendue, pour les 16 potards')

def display_tests(img, syms):
    print("affichage des valeurs (objets d'interface du vrai constructeur, vrai sprintf)")
    u = UI(img)
    u.hooks[1074266848] = ('new', 0)
    u.hooks[1074589764] = ('atexit', 0)
    u.call(1074651716, count=50000000)
    ok = not u.bad
    u.hooks[KNOB_LOOKUP] = ('lookup', 0)
    u.call(syms['tf_knob'], 2418016256, 0, 0, 4294967295)
    want = (1074026184, 1074026184, 1074027478, 1074026184, syms['tf_fmt_type'], syms['ins_fmt_type'], 1074026184, 1074026184) if SOFT else (syms['tf_fmt_cut'], 1074026184, 1074027478, 1074026184)
    recs = [(u.u32(REC + 100 * i + 28), u.u32(REC + 100 * i + 32), u.u32(REC + 100 * i + 44)) for i in range(1, len(want) + 1)]
    check(ok and [r[1] for r in recs] == list(want) and all((r[0] and (not r[2]) for r in recs)), f"objets 1 à {len(want)} : nos formateurs installés, pas de dessin spécial (l'image « Error » n'est plus dessinée)")
    if SOFT:
        inv = u.u32(REC + 500 + 32)
        names = []
        for v in range(0, 1536, 256):
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(inv, REC + 500 + 20, v, SCRATCH + 256)
            names.append(u.cstr(SCRATCH + 256))
        check(names == ['OFF', 'LP', 'HP', 'BP', 'LP24', 'HP24'] + [], f"Filter Type : {' '.join(names)}")
        inv, fx = (u.u32(REC + 600 + 32), [])
        for v in list(range(0, 1536, 256)) + [1536, 1792, 32512]:
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(inv, REC + 600 + 20, v, SCRATCH + 256)
            fx.append(u.cstr(SCRATCH + 256))
        check(fx == ['OFF', 'DRV', 'CRS', 'FLD', 'RNG', 'RES', 'RAT', 'OFF', 'OFF'] and u.sp_ok and (not u.bad), f"FX Type (objet 6) : {' '.join(fx)} (au-delà de RAT : OFF), trois caractères")
        amt = []
        for n in (0, 64, 127):
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(u.u32(REC + 700 + 32), REC + 700 + 20, n << 8, SCRATCH + 256)
            amt.append(u.cstr(SCRATCH + 256))
        check(amt == ['0', '64', '127'], f"FX Amount (objet 7) : {' '.join(amt)}")
        atk = []
        for n in (0, 1, 64, 127):
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(u.u32(REC + 800 + 32), REC + 800 + 20, n << 8, SCRATCH + 256)
            atk.append(u.cstr(SCRATCH + 256))
        check(atk == ['0', '1', '64', '127'], f"Attack (objet 8) : {' '.join(atk)}")
        steps = []
        for n in range(128):
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(u.u32(REC + 100 + 32), REC + 100 + 20, n << 8, SCRATCH + 256)
            steps.append(u.cstr(SCRATCH + 256))
        check(steps == [str(n) for n in range(128)], 'Filter Cutoff : 0 .. 127 sur tout le potard')
        return
    vals = {1: (0, 8192, 16128, 16383, 16384, 16640, 24576, 32512), 2: (0, 16384, 32512), 3: (0, 16128, 16384, 16640, 32512), 4: (0, 16384, 32512)}
    shown = {}
    for i, vs in vals.items():
        inv = u.u32(REC + 100 * i + 32)
        for v in vs:
            u.uc.mem_write(SCRATCH + 256, bytes(32))
            u.call(inv, REC + 100 * i + 20, v, SCRATCH + 256)
            shown[i, v] = u.cstr(SCRATCH + 256)
    print('        ' + ' | '.join((f"{['', 'FREQ', 'RESO', 'FENV', 'FDEC'][i]} " + ' '.join((shown[i, v] for v in vs)) for i, vs in vals.items())))
    check([shown[1, v] for v in vals[1]] == ['L64', 'L32', 'L1', 'L0', 'OFF', 'H1', 'H32', 'H63'], 'Filter Cutoff : L64 .. L1, OFF au centre, H1 .. H63')
    check(all((len(shown[i, v]) <= 3 for i, vs in vals.items() for v in vs)), "trois caractères au plus, comme Pan (L64, CEN, R63) : l'écran n'en montre pas plus")
    inv, steps = (u.u32(REC + 100 + 32), [])
    for n in range(128):
        u.uc.mem_write(SCRATCH + 256, bytes(32))
        u.call(inv, REC + 100 + 20, n << 8, SCRATCH + 256)
        steps.append(u.cstr(SCRATCH + 256))
    check(steps == [f'L{64 - n}' for n in range(64)] + ['OFF'] + [f'H{n - 64}' for n in range(65, 128)], 'les 128 pas de Filter Cutoff : L64 .. L1, OFF, H1 .. H63, tous différents, 3 caractères au plus')
    check([shown[2, v] for v in vals[2]] == ['0', '64', '127'] and [shown[4, v] for v in vals[4]] == ['0', '64', '127'], 'Filter Reso et Env Decay : 0 .. 127')
    check(shown[3, 16384] in ('OFF', '0') and shown[3, 0] == '-64' and (shown[3, 32512] == '+63'), f'Filter Env : -64 .. {shown[3, 16384]} .. +63')

def desc_rows(u, base):
    return [struct.unpack('>14I', u.uc.mem_read(base + 56 * i, 56)) for i in range(1, 5)]

def maps(u, nm):
    pid = {(k, m): u.call(1074112146, k, m) for k in range(33) for m in range(nm)}
    cc = {(t, cc): u.call(1074112718, t, 0, cc) for t in range(7) for cc in range(128)}
    nr = {n: u.call(1074112814, 0, 0, n) for n in range(384)}
    return (pid, cc, nr)

def table_tests(base, img, syms, payload, nm):
    print('tables des paramètres construites au démarrage (0x4004486c -> tf_boot -> 0x4005a274)')
    a, b = (UI(base, payload), UI(img, payload))
    site = bytes(b.uc.mem_read(1074022508, 6))
    check(site == b'N\xb9' + struct.pack('>I', syms['tf_boot']), f'0x4004486c : jsr tf_boot ({site.hex()})')
    dop_b = b.u32(1074111198)
    a.call(1074111092)
    b.call(syms['tf_boot'])
    check(not a.bad and (not b.bad) and b.sp_ok, 'construites sans accès hors mémoire, pile rendue')
    if SOFT:
        return table_tests_soft(a, b, dop_b, nm)
    rows = desc_rows(b, dop_b)
    names = [(b.cstr(r[11]), b.cstr(r[13])) for r in rows]
    check([r[:11] for r in rows] == [(7, k, 0, 32512, d, 0, cc, nr, 0, 1536, key) for k, d, cc, nr, key, _, _ in G.DESCRIPTORS] and names == [('Filter Cutoff', 'FREQ'), ('Filter Reso', 'RESO'), ('Filter Env', 'FENV'), ('Env Decay', 'FDEC')], f"descripteurs 1 à 4 de la table active ({dop_b:#x}{(', déplacée par les moteurs du Syntakt' if dop_b != G.DESC else '')}) : {', '.join((n for n, _ in names))}, groupe 7 (toutes les machines), 0..127, LFO et vélocité")
    pa, ca, na = maps(a, nm)
    pb, cb, nb = maps(b, nm)
    ours = {(k, m): k - 27 for k in range(28, 32) for m in range(nm)}
    check(all((pb[km] == v for km, v in ours.items())) and all((pa[km] == 0 for km in ours)), f'k 28..31 -> descripteurs 1..4 sur les {nm} machines (sans le filtre : aucun)')
    check({km: v for km, v in pb.items() if km not in ours} == {km: v for km, v in pa.items() if km not in ours}, 'tous les autres k de toutes les machines : comme sans le filtre')
    diff_cc = {k: (ca[k], cb[k]) for k in ca if ca[k] != cb[k]}
    check(diff_cc == {(t, 74): (0, 1) for t in range(6)} | {(t, 71): (0, 2) for t in range(6)}, f"CC : 74 -> Filter Cutoff et 71 -> Filter Reso sur les pistes 1 à 6 (libres avant), rien d'autre de changé ({len(diff_cc)} écarts)")
    diff_nr = {k: (na[k], nb[k]) for k in na if na[k] != nb[k]}
    check(diff_nr == {148: (0, 1), 149: (0, 2)}, f"NRPN 1:20 -> Filter Cutoff, 1:21 -> Filter Reso, rien d'autre ({diff_nr})")
    same, ours = (True, set())
    for m in range(nm):
        for u in (a, b):
            u.uc.mem_write(SOUND, b'\xcc' * 100)
            u.call(1074141426, SOUND, m)
        sa, sb = (bytes(a.uc.mem_read(SOUND, 100)), bytes(b.uc.mem_read(SOUND, 100)))
        same &= sa[:76] == sb[:76] and sa[84:] == sb[84:]
        ours.add((kw(sb, 28), kw(sb, 29), kw(sb, 30), kw(sb, 31)))
    check(same and ours == {(16384, 0, 16384, 16384)}, f'son initialisé, {nm} machines : Filter Cutoff OFF, Reso 0, Env OFF, Decay 64 ; tout le reste comme sans le filtre')

def table_tests_soft(a, b, dop_b, nm):
    rows = [struct.unpack('>14I', b.uc.mem_read(dop_b + 56 * i, 56)) for i in range(1, 9)]
    names = [(b.cstr(r[11]), b.cstr(r[13])) for r in rows]
    check([r[:11] for r in rows] == [(7, k, mn, 1280 if k == 23 else mx, d, 0, cc, nr, 0, fl, key) for k, mn, mx, d, cc, nr, fl, key, _, _ in G.SOFT_DESCRIPTORS] and names == [('Filter Cutoff', 'FREQ'), ('Filter Reso', 'RESO'), ('Filter Env', 'FENV'), ('Env Decay', 'FDEC'), ('Filter Type', 'FTYP'), ('FX Type', 'FXTY'), ('FX Amount', 'FXAM'), ('Attack', 'ATCK')], f"descripteurs 1 à 8 de la table active ({dop_b:#x}) : {', '.join((n for n, _ in names))}, groupe 7 (toutes les machines) ; Filter Type : liste de 4 ; FX Type (k 0) : liste de 6 ; FX Amount (k 32), défaut 64 ; Attack (k 0, bits 0-6), défaut 0")
    pa, ca, na = maps(a, nm)
    pb, cb, nb = maps(b, nm)
    ours = {(k, m): k - 27 for k in range(28, 32) for m in range(nm)} | {(23, m): 5 for m in range(nm)} | {(32, m): 7 for m in range(nm)}
    check(all((pb[km] == v for km, v in ours.items())) and all((pa[km] == 0 for km in ours)) and all((pb[0, m] == pa[0, m] == 14 for m in range(nm))), f'k 28..31 -> descripteurs 1..4, k 23 -> 5, k 32 -> 7 (FX Amount), sur les {nm} machines (sans le filtre : aucun) ; k 0 garde « None » (14), FX Type (6) et Attack (8) passent par leurs potards, CC 27 / 29 et NRPN 1:48 / 1:22')
    check({km: v for km, v in pb.items() if km not in ours} == {km: v for km, v in pa.items() if km not in ours}, 'tous les autres k de toutes les machines : comme sans le filtre')
    diff_cc = {k: (ca[k], cb[k]) for k in ca if ca[k] != cb[k]}
    want = {(t, cc): (0, d) for t in range(6) for cc, d in ((74, 1), (71, 2), (24, 3), (25, 4), (26, 5), (27, 6), (28, 7), (29, 8))}
    check(diff_cc == want, f"CC 74, 71, 24, 25, 26, 27, 28, 29 -> Cutoff, Reso, Env, Decay, Type, FX Type, FX Amount, Attack sur les pistes 1 à 6 (libres avant), rien d'autre de changé ({len(diff_cc)} écarts)")
    diff_nr = {k: (na[k], nb[k]) for k in na if na[k] != nb[k]}
    check(diff_nr == {148: (0, 1), 149: (0, 2), 172: (0, 3), 173: (0, 4), 174: (0, 5), 176: (0, 6), 177: (0, 7), 150: (0, 8)}, f"NRPN 1:20, 1:21, 1:44, 1:45, 1:46, 1:48, 1:49, 1:22 -> les huit, rien d'autre ({diff_nr})")
    same, got = (True, set())
    for m in range(nm):
        for u in (a, b):
            u.uc.mem_write(SOUND, b'\xcc' * 100)
            u.call(1074141426, SOUND, m)
        sa, sb = (bytes(a.uc.mem_read(SOUND, 100)), bytes(b.uc.mem_read(SOUND, 100)))
        same &= sa[22:66] == sb[22:66] and sa[68:76] == sb[68:76] and (sa[86:] == sb[86:])
        got.add((kw(sb, 23), kw(sb, 28), kw(sb, 29), kw(sb, 30), kw(sb, 31), kw(sb, 0), kw(sb, 32)))
    check(same and got == {(0, 32512, 0, 16384, 16384, 0, 16384)}, f'son initialisé, {nm} machines : Type OFF, Cutoff 127, Reso 0, Env OFF, Decay 64, FX OFF, FX Amount 64 ; tout le reste comme sans le filtre {got}')
SOUND, RECORD = (2433744896, 2434793472)

def sound_bytes(rng, k28=4660, k29=22016, k30=10752, k31=28928, lfo=29, vel=30):
    s = bytearray(rng.integers(0, 256, 100, dtype=np.uint8).tobytes())
    for k in range(33):
        struct.pack_into('>H', s, 20 + 2 * k, int(rng.integers(0, 32513)))
    for k, v in zip((28, 29, 30, 31), (k28, k29, k30, k31)):
        struct.pack_into('>H', s, 20 + 2 * k, v)
    struct.pack_into('>H', s, 28, lfo << 8)
    struct.pack_into('>I', s, 88, vel)
    struct.pack_into('>H', s, 92, 12288)
    struct.pack_into('>I', s, 96, 64)
    return bytes(s)

def save_load(u, sound, fn=1074114464):
    u.uc.mem_write(SOUND, sound)
    u.uc.mem_write(RECORD, b'\xee' * 100)
    r1 = u.call(fn, RECORD, SOUND)
    rec = bytes(u.uc.mem_read(RECORD, 100))
    u.uc.mem_write(SOUND, b'\xcc' * 100)
    r2 = u.call(1074114252, SOUND, RECORD)
    return (r1, rec, r2, bytes(u.uc.mem_read(SOUND, 100)))

def kw(s, k):
    return struct.unpack_from('>H', s, 20 + 2 * k)[0]

def save_tests(base, img):
    print('son sauvegardé puis rechargé (kit, réserve de sons, copier-coller)')
    rng = np.random.default_rng(47)
    a, b = (UI(base), UI(img))
    for fn, ver in ((1074114464, 2), (1074114644, 1)):
        snd = sound_bytes(rng)
        if SOFT:
            snd = snd[:66] + struct.pack('>H', 1536) + snd[68:]
        ra, reca, _, _ = save_load(a, snd, fn)
        rb, recb, lb, back = save_load(b, snd, fn)
        diff = [i for i in range(100) if reca[i] != recb[i]]
        mine = {64, 65, 82, 83, 88, 89, 90, 91} | ({76, 77, 78, 79, 80, 81, 84, 85, 86, 87} if SOFT else set())
        check(ra == rb and set(diff) <= mine and b.sp_ok and (not b.bad), f"sauvegarde version {ver} : même enregistrement que sans le filtre, plus nos emplacements 18, 27, 30, 31{(', 24..26, 28 et 29 (Type)' if SOFT else '')} (octets {diff})")
        if ver == 1:
            continue
        check((kw(back, 28), kw(back, 29), kw(back, 30), kw(back, 31)) == (4660, 22016, 10752, 28928) and lb == 1, "rechargé : Filter Cutoff (valeur fine 0x1234 d'un NRPN), Reso, Env et Decay reviennent")
        if SOFT:
            check(kw(back, 23) == 1536, f'rechargé : Filter Type (6) revient ({kw(back, 23):#x})')
        check(struct.unpack_from('>H', back, 28)[0] == 29 << 8 and struct.unpack_from('>I', back, 88)[0] == 30, 'rechargé : LFO -> Filter Reso et vélocité -> Filter Env reviennent')
        _, _, _, back_a = save_load(a, snd, fn)
        xk = (23, 24, 25, 26, 27) if SOFT else ()
        same = [k for k in range(28) if k not in (0, 4) + xk and kw(back, k) == kw(back_a, k)]
        k0 = kw(snd, 0) & 1919 if SOFT else 0
        k0 = k0 if k0 <= 1663 else k0 & 127
        check(len(same) == 26 - len(xk) and back[92:100] == back_a[92:100] and (kw(back, 0) == k0), 'rechargé : tous les autres paramètres comme sans le filtre (k 0 : ' + ("FX Type, rangé par l'OS dans l'emplacement 0" if SOFT else 'inutilisé, à zéro') + ')')
        if SOFT:
            fx = []
            for typ, amt in ((768, 10752), (1280, 32512), (256, 0), (0, 16384), (1536, 4096), (895, 10752), (1537, 32512), (64, 16384)):
                s2 = bytearray(snd)
                struct.pack_into('>H', s2, 20, typ)
                struct.pack_into('>H', s2, 84, amt)
                _, rec2, _, back2 = save_load(b, bytes(s2), fn)
                fx.append((kw(back2, 0), kw(back2, 32), kw(back2, 23), kw(back2, 28)) == (typ, amt, 1536, 4660))
            check(all(fx), 'FX Type (k 0) et FX Amount (k 32) reviennent (FLD 42, RES 127, DRV 0, OFF 64, RAT 16), Attack (bits 0-6 de k 0 : 127, 1, 64) aussi ; Filter Type et Cutoff aussi (emplacement 29 partagé)')
        if SOFT:
            check([kw(back, k) for k in xk[1:]] == [kw(snd, k) for k in xk[1:]], f'version douce : k 24..27 (les paramètres de plus des machines) reviennent {[hex(kw(back, k)) for k in xk[1:]]}')
        snd2 = sound_bytes(rng, lfo=13, vel=17)
        _, _, _, back_a = save_load(a, snd2)
        _, _, _, back_b = save_load(b, snd2)
        check(back_a[28:30] == back_b[28:30] and back_a[88:92] == back_b[88:92], "destinations du LFO (Sweep) et de la vélocité (k 17) d'origine : comme sans le filtre")
    snd = sound_bytes(rng)
    _, reca, _, _ = save_load(a, snd)
    b.uc.mem_write(RECORD, reca)
    b.call(1074114252, SOUND, RECORD)
    old = bytes(b.uc.mem_read(SOUND, 100))
    if SOFT:
        check((kw(old, 23), kw(old, 28), kw(old, 29), kw(old, 30), kw(old, 31)) == (0, 32512, 0, 16384, 16384), "un son d'avant le filtre se charge Type OFF, Cutoff 127, Reso 0, Env 0 (OFF), Decay 64")
        for c, want in ((8192, (256, 16384)), (24576, (512, 16384)), (16384, (0, 32512)), (0, (256, 0)), (32512, (512, 32256))):
            rec = bytearray(reca)
            struct.pack_into('>H', rec, 88, c ^ 16384)
            struct.pack_into('>H', rec, 86, 0)
            b.uc.mem_write(RECORD, bytes(rec))
            b.call(1074114252, SOUND, RECORD)
            got = bytes(b.uc.mem_read(SOUND, 100))
            check((kw(got, 23), kw(got, 28)) == want, f'un son L/OFF/H, Filter Cutoff {c:#06x} -> Type {kw(got, 23) >> 8}, Cutoff {kw(got, 28):#06x}')
    else:
        check((kw(old, 28), kw(old, 29), kw(old, 30), kw(old, 31)) == (16384, 0, 16384, 16384), "un son d'avant le filtre se charge Filter Cutoff OFF, Reso 0, Env 0 (OFF), Decay 64")
    if SOFT:
        check([kw(old, k) for k in (24, 25, 26, 27)] == [0, 0, 0, 0], "version douce : un son d'avant se charge avec k 24..27 à 0 (paramètres de plus : le son d'avant)")
        _, rec1, _, s1 = save_load(a, sound_bytes(rng))
        a.uc.mem_write(SOUND, s1)
        a.uc.mem_write(RECORD, b'\xee' * 100)
        a.call(1074114464, RECORD, SOUND)
        b.uc.mem_write(RECORD, bytes(a.uc.mem_read(RECORD, 100)))
        b.call(1074114252, SOUND, RECORD)
        old2 = bytes(b.uc.mem_read(SOUND, 100))
        check((kw(old2, 0), kw(old2, 32), kw(s1, 0)) == (0, 16384, 0), f"un son d'avant les effets (sauvé, rechargé, resauvé par l'OS sans eux) se charge FX Type OFF, FX Amount 64 ({kw(old2, 0):#x}, {kw(old2, 32):#x})")
RAM, FILE = (2435842048, 2436890624)

def plock_tests(base, img):
    print('p-locks du pattern sauvegardés puis rechargés')

    def ram_init(u):
        u.uc.mem_write(RAM, (b'\xff\xff' * (34 * 64) + b'\x00' * 33) * 6)

    def lock(u, t, step, k, v):
        u.uc.mem_write(RAM + t * 4385 + step * 68 + 2 * k, struct.pack('>h', v))
        u.uc.mem_write(RAM + t * 4385 + 4352 + k, b'\x01')

    def dump(u):
        out = {}
        for t in range(6):
            blk = bytes(u.uc.mem_read(RAM + t * 4385, 4385))
            for k in range(33):
                if blk[4352 + k]:
                    out[t, k] = {s: struct.unpack_from('>h', blk, s * 68 + 2 * k)[0] for s in range(64) if struct.unpack_from('>h', blk, s * 68 + 2 * k)[0] != -1}
        return out

    def recs(u):
        return bytes(u.uc.mem_read(FILE, 80 * 130))
    locks = [(2, 5, 28, 4660), (2, 7, 29, 8192), (2, 9, 23, 2048), (2, 1, 1, 12288), (3, 4, 31, 1024), (3, 6, 30, 1280), (1, 3, 13, 17408), (0, 0, 24, 32512), (5, 63, 27, 256)]
    if SOFT:
        locks += [(2, 10, 32, 21760), (4, 12, 32, 256), (3, 11, 0, 768)]
    res = {}
    for name, img_ in (('sans', base), ('avec', img)):
        u = UI(img_)
        ram_init(u)
        for l in locks:
            lock(u, *l)
        before = dump(u)
        u.uc.mem_write(FILE, b'\x00' * 10400)
        u.call(1074116956, FILE, RAM, 0)
        full = recs(u)
        ram_init(u)
        u.call(1074116454, RAM, FILE)
        res[name] = (before, dump(u), full)
        ram_init(u)
        lock(u, 2, 1, 1, 12288)
        u.uc.mem_write(FILE, b'\x00' * 10400)
        u.call(1074116956, FILE, RAM, 0)
        lock(u, 2, 5, 28, 4660)
        u.call(1074117264, FILE, RAM, 0, 28, 2)
        ram_init(u)
        u.call(1074116454, RAM, FILE)
        res[name] += (dump(u), not u.bad)
    before, after, _, inc, nobad = res['avec']
    check(after == before and nobad, 'toutes les pistes de p-locks reviennent sur leur paramètre (k 1, 13, 23, 24, 27, 28..31)')
    sb, sa, _, _, _ = res['sans']
    lost = sorted((k for k in sb if sa.get(k) != sb[k]))
    check(bool(lost), f"(sans le filtre, ces p-locks se perdaient ou tombaient sur d'autres paramètres : pistes {lost})")
    check(inc == {(2, 1): {1: 12288}, (2, 28): {5: 4660}}, "mise à jour d'un seul p-lock (0x4005ba90, k 28) : il revient sur Filter Cutoff, LFO Speed reste seul")
    files = []
    for img_ in (base, img):
        u = UI(img_)
        ram_init(u)
        for t, s, k, v in locks:
            if k < 23:
                lock(u, t, s, k, v)
        u.uc.mem_write(FILE, b'\x00' * 10400)
        u.call(1074116956, FILE, RAM, 0)
        files.append(recs(u))
    check(files[0] == files[1], "p-locks des paramètres d'origine : fichier identique octet pour octet")
M32 = 4294967295

def s32(v):
    v &= M32
    return v - (1 << 32) if v & 2147483648 else v

def q(a, b):
    return max(-2147483648, min(2147483647, a * b >> 31))

def q2(a, b, c, d):
    return max(-2147483648, min(2147483647, (a * b >> 23 << 23) + (c * d >> 23 << 23) >> 31))

def ins_model(typ, a, xs, st):
    out = []
    if typ == 1:
        g = q(q(a, a), 15 << 27) + (1 << 27)
        comp = 2147483647 - q(a, 751619277)
        c, bh = (q(a, 16866297) + 5622099, q(a, 1 << 24))
        for x in xs:
            hp = s32((x >> 1) - st['lp'])
            st['lp'] = s32(st['lp'] + q(hp, c))
            v = max(-(3 << 25), min(3 << 25, s32(q(hp, g) + bh)))
            v29 = v << 3
            v1 = v29 << 1
            c3 = q(q(q(v1, v1), v1), 318145726) * 2
            y = v29 - c3
            o = s32(y - st['dx'])
            st['dx'] = y
            o = s32(o + q(st['dy'], 2144672598))
            st['dy'] = o
            o = max(-536870911, min(536870911, o))
            out.append(q(o << 2, comp))
    elif typ == 2:
        sh = min(15 + (a >> 27), 28)
        hold = (q(a, a) >> 27) + 1
        for x in xs:
            st['cnt'] -= 1
            if st['cnt'] < 0:
                st['held'] = x >> sh << sh
                st['cnt'] = hold - 1
            out.append(st['held'])
    elif typ == 3:
        g = q(a, 7 << 27) + (1 << 27)
        for x in xs:
            ph = s32(q(x, g) << 3 & M32)
            d0 = s32(ph + 1073741824 - 2147483648 & M32)
            if d0 < 0 and s32(-d0) < 0:
                tri = s32(2147483649)
            else:
                d0 = -d0 if d0 < 0 else d0
                d1 = 1073741824 - d0
                tri = 2147483647 if d1 * 2 > 2147483647 else d1 * 2
            at = -ph if ph < 0 else ph
            at = 2147483647 if at > 2147483647 else at
            sn = s32(q(ph, 2147483647 - at) << 2)
            y = s32(tri - q(tri, a))
            out.append(s32(y + q(sn, a)))
    elif typ == 4:
        for x in xs:
            st['ph'] = st['ph'] + 26843546 & M32
            t = s32(st['ph'])
            d3 = -t if t < 0 else t
            d3 = 2147483647 if d3 > 2147483647 else d3
            s_ = s32(q(t, 2147483647 - d3) * 3)
            out.append(q2(q(x, s_), a, x, 2147483647 - a))
    elif typ == 5:
        b = 2147483647 - a
        d4 = (q(q(b, b), b) >> 2) + 3221225
        c1, c2 = (q(2147483647 - (a >> 1), 1431655765), q(a, 1431655765))
        for x in xs:
            x6 = x >> 9
            bps = []
            for f, key in ((67462414, 'f1'), (727350581, 'f2')):
                lp, bp = st[key]
                lp = s32(lp + q(f, bp))
                qb = q(d4, bp)
                hp = s32(x6 - lp - qb - qb)
                bp = s32(bp + q(f, hp))
                st[key] = (lp, bp)
                bps.append(bp)
            w = max(-524287, min(524287, q(s32(bps[0] + (bps[1] >> 2)), c2))) << 12
            u = q(x, c1) + w
            if not -2147483648 <= u <= 2147483647:
                u = 2147483647 if w >= 0 else s32(2147483649)
            t = 1610612736 - (q(u, u) >> 2)
            out.append(max(-2147483648, min(2147483647, 2 * u * t >> 31)))
    elif typ == 6:
        a2 = q(a, a)
        gb = q(a2, 179516211) + 8388608
        g = q(a2, 2139095040) + 8388608
        c16 = min(1317011456 // (g >> 15), 65535)
        cop = c16 << 15
        ct = 1395864371 - q(a, 515396076)
        comp = 2147483647 - q(a, 858993459)
        for x in xs:
            h = x >> 1
            st['lp'] = s32(st['lp'] + q(s32(h - st['lp']), 263500000))
            lo = st['lp']
            hi = s32(h - lo)
            s_ = q2(hi, g, lo, gb)
            st['op'] = s32(st['op'] + q(s32(s_ - st['op']), cop))
            v = max(-(3 << 21), min(3 << 21, st['op'])) << 7
            v1 = v << 1
            c3 = q(q(q(v1, v1), v1), 318145726) * 2
            y = v - c3
            st['tone'] = s32(st['tone'] + q(s32(y - st['tone']), ct))
            y = st['tone']
            o = s32(y - st['dx'])
            st['dx'] = y
            o = s32(o + q(st['dy'], 2144672598))
            st['dy'] = o
            o = max(-536870911, min(536870911, o))
            out.append(q(o << 2, comp))
    return out

def receiver_tests(base, img):
    print("récepteur des changements d'un son (0x4001461c) : son écriture par emplacement (0x400146d0)")
    res = {}
    for name, im in (('sans', base), ('avec', img)):
        u = UI(im)
        got = {}
        for k in (0, 5, 22, 23, 28, 32):
            u.uc.mem_write(SCRATCH + 768, struct.pack('>II', 0, k))
            u.uc.mem_write(RECORD, b'\xee' * 100)
            u.uc.reg_write(mk.UC_M68K_REG_A4, SCRATCH + 768)
            u.uc.reg_write(mk.UC_M68K_REG_A3, RECORD)
            u.uc.reg_write(mk.UC_M68K_REG_D2, 0 if k >= 23 else k if k < 18 else k + 1)
            u.uc.reg_write(mk.UC_M68K_REG_D0, 4660 + k)
            u.uc.emu_start(1073825488, 1073825652, count=200)
            pc = u.uc.reg_read(mk.UC_M68K_REG_PC)
            rec = bytes(u.uc.mem_read(RECORD, 100))
            got[k] = (pc == 1073825652, rec != b'\xee' * 100)
        res[name] = got
    check(all((v == (True, True) for v in res['sans'].values())), "sans les effets : l'OS écrit chaque changement, k >= 23 dans l'emplacement 0 (celui de k 0)")
    check(all((res['avec'][k] == (True, k < 23) for k in res['avec'])), f"avec : k 0, 5, 22 écrits comme l'OS ; k 23, 28, 32 sautés (FX Type, en k 0, n'est plus recouvert) ; suite en 0x40014774 {res['avec']}")
SMOOTH, SMOOTHED = (1074103412, 2147487756)

def os_path_tests(img, payload):
    print("effets par piste par le chemin de l'OS : écrivain des cibles, lissage, voix, tf_post (filtre OFF)")
    kt, ka = (G.SOFT_DESCRIPTORS[5][0], G.SOFT_DESCRIPTORS[6][0])
    check((kt, ka) == (0, 32), f'descripteurs 6 et 7 du tweak : FX Type k {kt}, FX Amount k {ka}')

    def render(typ, amt):
        a = Audio(img, payload)
        voices(a)
        a.a2 = SMOOTHED
        for t in range(6):
            for k, v in ((23, 0), (kt, typ << 8), (ka, amt << 8)):
                a.settgt(t, k, v)
        out, amts = ([], [])
        for b in range(60):
            a.e.call(SMOOTH, TGT)
            amts.append([struct.unpack('>h', bytes(a.e.uc.mem_read(SMOOTHED + 14 + 66 * t + 2 * ka, 2)))[0] for t in range(6)])
            out.append(a.block(TRIGS.get(b, 0)))
        return (np.stack(out), amts, a)
    x, _, a0 = render(0, 127)
    names = {1: 'Drive', 2: 'Bitcrush', 3: 'Fold', 4: 'Ring', 5: 'Resonator', 6: 'RAT'}
    res = {}
    for typ, nm in names.items():
        y, amts, a1 = render(typ, 127)
        want = np.zeros_like(y)
        sts = [dict(cnt=0, held=0, ph=0, f1=(0, 0), f2=(0, 0), lp=0, dx=0, dy=0, op=0, tone=0) for _ in range(6)]
        for b in range(y.shape[0]):
            for t in range(6):
                want[b, t] = ins_model(typ, amts[b][t] << 16, [int(v) for v in x[b, t]], sts[t])
        res[nm] = (not np.array_equal(y, x), bool(np.array_equal(y, want)), a1.contract and (not a1.e.unmapped))
    check(x.any() and a0.contract, "FX Type OFF par l'écrivain de l'OS : les voix passent, registres et pile rendus")
    check(all((v == (True, True, True) for v in res.values())), f"FX Type 1..6, FX Amount 127, posés comme l'OS les pose : chaque effet change le son des 6 pistes, identique bit pour bit au modèle (Amount lu dans les mots lissés de l'OS) {res}")

def insert_tests(base, img, payload, quick=False):
    print('effets par piste : FX Type (k 0) et FX Amount (k 32), après le filtre de chaque piste')
    x, _, _, _ = run(base, payload, 60, TRIGS, lambda a: None)
    blk, _, a0, _ = run(img, payload, 60, TRIGS, lambda a: [a.setw(t, 32, 256 * (t * 20)) for t in range(6)])
    check(np.array_equal(x, blk) and a0.contract, "FX Type OFF, FX Amount quelconque : les 6 pistes identiques bit pour bit à l'OS sans le filtre")
    sink, _, _, _ = run(img, payload, 60, TRIGS, lambda a: None, per_block=lambda a, b: [a.setw(t, 0, 311 * b + 1280 * t & 32767) for t in range(6)])
    check(np.array_equal(x, sink), 'mots lissés de k 0 changés à chaque bloc (une modulation vers « None ») : sortie inchangée, FX Type vient des cibles')
    names = {1: 'Drive', 2: 'Bitcrush', 3: 'Fold', 4: 'Ring', 5: 'Resonator', 6: 'RAT'}
    for typ, nm in names.items():
        ok, peak, moved = (True, 0, True)
        for amt in (0, 64, 127):

            def setup(a, typ=typ, amt=amt):
                for t in range(6):
                    a.settgt(t, 0, typ << 8)
                    a.setw(t, 32, amt << 8)
            y, _, a1, _ = run(img, payload, 60, TRIGS, setup)
            ok &= a1.contract and (not a1.e.unmapped)
            want = np.zeros_like(y)
            sts = [dict(cnt=0, held=0, ph=0, f1=(0, 0), f2=(0, 0), lp=0, dx=0, dy=0, op=0, tone=0) for _ in range(6)]
            for b in range(y.shape[0]):
                for t in range(6):
                    want[b, t] = ins_model(typ, amt << 8 << 16, [int(v) for v in x[b, t]], sts[t])
            ok &= np.array_equal(y, want)
            peak = max(peak, int(np.abs(y).max()))
            if amt == 127:
                moved = not np.array_equal(y, x)
        check(ok and moved, f'{nm} : Amount 0, 64, 127 sur les 6 pistes, 60 blocs : sortie identique bit pour bit au modèle entier ; Amount 127 change le son ; crête {peak / 2 ** 31:.2f} FS ; registres, pile, MACSR, accumulateurs rendus')
    if quick:
        return
    print('coût des effets : instructions de plus par bloc et par piste (6 pistes, moyenne / max)')
    _, _, _, c0 = run(img, payload, 60, TRIGS, lambda a: None, count=True)
    c0 = np.array(c0[3:])
    for typ, nm in names.items():
        _, _, _, c = run(img, payload, 60, TRIGS, lambda a, typ=typ: [(a.settgt(t, 0, typ << 8), a.setw(t, 32, 32512)) for t in range(6)], count=True)
        c = np.array(c[3:])
        print(f'        {nm:10s} {(c.mean() - c0.mean()) / 6:7.0f}  {(c.max() - c0.mean()) / 6:7.0f}')

def att_model(a, xs, st, trig):
    if a == 0:
        st['r'] = 0
        return list(xs)
    if trig:
        st['r'] = 2147483647
    r = st['r']
    if r == 0:
        return list(xs)
    inc = G.SOFT_TABLES['TABLE_A'][a % 12] >> a // 12
    out = list(xs)
    for i in range(32):
        if r - inc < 0:
            r = 0
            break
        r -= inc
        out[i] = q(xs[i], 2147483647 - r)
    st['r'] = r
    return out
OBJ, INNER, IVT, SNDP = (2437939200, 2437939264, 2437939328, 2437939712)

def att_obj(u, k0, others=()):
    u.uc.mem_write(OBJ, struct.pack('>II', 1074778420, INNER))
    u.uc.mem_write(INNER, struct.pack('>I', IVT))
    u.uc.mem_write(IVT, bytes(128))
    u.uc.mem_write(IVT + 40, struct.pack('>I', IVT + 96))
    u.uc.mem_write(IVT + 16, struct.pack('>I', IVT + 100))
    u.hooks[IVT + 96] = ('sound', SNDP)
    u.hooks[IVT + 100] = ('notify', 0)
    u.uc.mem_write(SNDP, bytes(96))
    u.uc.mem_write(SNDP + 20, struct.pack('>H', k0))
    for k, v in others:
        u.uc.mem_write(SNDP + 20 + 2 * k, struct.pack('>H', v))

def att_k(u, k):
    return struct.unpack('>H', u.uc.mem_read(SNDP + 20 + 2 * k, 2))[0]

def attack_ui_tests(base, img, syms):
    print('Attack (notes/117) : get / set de la piste (vtable 0x400fd134 [28] et [92]), FX Type gardé à part')
    b = UI(img)
    check(b.u32(1074778448) == syms['att_get'] and b.u32(1074778512) == syms['att_set'], 'vtable 0x400fd134 : [28] -> att_get, [92] -> att_set')
    get, put = (syms['att_get'], syms['att_set'])
    res = []
    for k0, id_, want in ((1315, 8, 8960), (1315, 6, 1280), (1663, 8, 32512), (1663, 6, 1536), (0, 8, 0), (64, 6, 0)):
        att_obj(b, k0)
        res.append(b.call(get, OBJ, id_) == want and b.sp_ok and (not b.bad))
    check(all(res), f'get : Attack = (k0 & 0x7f) << 8, FX Type = k0 & 0xff00 {res}')
    res = []
    for k0, id_, v, want in ((1315, 8, 17664, 1349), (1349, 6, 512, 581), (581, 8, 0, 512), (512, 6, 1536, 1536), (1536, 8, 32512, 1663), (1663, 6, 0, 127), (127, 8, 16639, 64)):
        att_obj(b, k0)
        b.calls.clear()
        b.call(put, OBJ, id_, v, 0, 0)
        notes = [c for c in b.calls if c[0] == 'notify']
        msg = struct.unpack('>II', b.uc.mem_read(notes[0][1][1], 8)) if notes else None
        res.append((att_k(b, 0), msg) == (want, (1074778284, 0)) and b.sp_ok and (not b.bad))
    check(all(res), f"set : Attack n'écrit que les bits 0-6 de k0, FX Type que ses bits 8-15 ; écrit par l'OS sous k 0 (notification SoundConfigChanged k 0) {res}")
    same = True
    for id_, k, v in ((42, 10, 13056), (24, 18, 4608), (1, 28, 10752), (7, 32, 17408), (5, 23, 768)):
        att_obj(b, 837, [(k, 4369)])
        g1 = b.call(1073786400, OBJ, id_)
        b.call(1073789562, OBJ, id_, v, 0, 0)
        s1 = bytes(b.uc.mem_read(SNDP, 96))
        att_obj(b, 837, [(k, 4369)])
        g2 = b.call(get, OBJ, id_)
        b.call(put, OBJ, id_, v, 0, 0)
        same &= g1 == g2 == 4369 and s1 == bytes(b.uc.mem_read(SNDP, 96)) and (att_k(b, k) == v) and b.sp_ok
    check(same, "les autres descripteurs (PITCH, Amp Decay, Filter Cutoff, FX Amount, Filter Type) : get et set comme les fonctions de l'OS, au mot près")
    res = []
    for k0, id_, delta, want in ((768, 8, 5, 773), (773, 8, -9, 768), (894, 8, 4, 895), (784, 6, 1, 1040), (1552, 6, 3, 1552), (16, 6, -1, 16)):
        att_obj(b, k0)
        b.hooks.update({1074591846: ('app', 0), 1073789250: ('cc_out', 0)})
        b.call(1073788886, OBJ, id_, delta << 8, 0, 0, 0, 0, 0)
        res.append((att_k(b, 0), b.sp_ok, bool(b.bad)) == (want, True, False))
    check(all(res), f"potard (0x4000b7d6) : Attack +5, -9 (borné à 0), +4 (borné à 127) ; FX Type +1, +3 (borné à RAT), -1 (borné à OFF) : l'autre champ ne bouge pas {res}")
    b.call(1074111092)
    res = []
    for k0, cc, v, want in ((768, 29, 100, 868), (868, 27, 5, 1380), (1380, 29, 0, 1280), (1280, 27, 0, 0)):
        att_obj(b, k0)
        b.hooks.update({1073784398: ('machine', 0), 1074591846: ('app', 0), 1073804472: ('plock', 0), 1073789250: ('cc_out', 0)})
        b.calls.clear()
        b.call(1073788264, OBJ, cc, v, 0)
        locks = [tuple(c[1][2:4]) for c in b.calls if c[0] == 'plock']
        got = (att_k(b, 0), locks, b.sp_ok, bool(b.bad))
        res.append(got == (want, [(6, want)], True, False) or got)
    check(all((r is True for r in res)), f"CC 29 -> Attack, CC 27 -> FX Type, chacun sur ses bits de k0 ; l'enregistreur des p-locks (0x4000f4b8) reçoit k0 entier sous l'id 6 {res}")

def attack_tests(base, img, payload):
    print("Attack (notes/117) : fondu d'entrée après le filtre et l'effet, relancé à chaque note")
    x, _, _, _ = run(img, payload, 60, TRIGS, lambda a: None)
    check(all((G.att_time(a) > 0 for a in range(1, 128))) and abs(G.att_time(127) - 2.0) < 1e-09 and (0.04 < G.att_time(64) < 0.06), f'durées : 1 -> {G.att_time(1) * 1000:.2f} ms, 64 -> {G.att_time(64) * 1000:.0f} ms, 127 -> {G.att_time(127):.2f} s')
    res = {}
    for atk in (1, 12, 40, 64, 100, 127):

        def setup(a, atk=atk):
            for t in range(6):
                a.settgt(t, 0, atk if t != 5 else 0)
        y, _, a1, _ = run(img, payload, 60, TRIGS, setup)
        want = np.zeros_like(y)
        sts = [dict(r=0) for _ in range(6)]
        for b in range(y.shape[0]):
            for t in range(6):
                want[b, t] = att_model(atk if t != 5 else 0, [int(v) for v in x[b, t]], sts[t], bool(TRIGS.get(b, 0) >> t & 1))
        res[atk] = (bool(np.array_equal(y, want)), bool(np.array_equal(y[:, 5], x[:, 5])), not np.array_equal(y[:, :5], x[:, :5]), a1.contract and (not a1.e.unmapped))
    check(all((v == (True, True, True, True) for v in res.values())), f"Attack 1, 12, 40, 64, 100, 127 sur les pistes 1 à 5 : sortie identique bit pour bit au modèle (fondu relancé à chaque trig) ; piste 6 (Attack 0) identique à l'OS ; registres, pile, MACSR, accumulateurs rendus {res}")

    def setup(a):
        for t in range(6):
            a.settgt(t, 0, 256 | 64)
            a.setw(t, 32, 24576)
    y, _, a1, _ = run(img, payload, 60, TRIGS, setup)
    xd, _, _, _ = run(img, payload, 60, TRIGS, lambda a: [(a.settgt(t, 0, 256), a.setw(t, 32, 24576)) for t in range(6)])
    want = np.zeros_like(y)
    sts = [dict(r=0) for _ in range(6)]
    for b in range(y.shape[0]):
        for t in range(6):
            want[b, t] = att_model(64, [int(v) for v in xd[b, t]], sts[t], bool(TRIGS.get(b, 0) >> t & 1))
    check(np.array_equal(y, want) and a1.contract, 'Drive + Attack 64 : le Drive comme sans Attack (FX Type lu dans les bits 8-10), puis le fondu sur sa sortie, bit pour bit')

    def setup2(a):
        for t in range(6):
            a.settgt(t, 0, 40)
    y2, _, _, _ = run(img, payload, 60, TRIGS, setup2)
    y3, _, _, _ = run(img, payload, 60, TRIGS, setup2, per_block=lambda a, b: [a.setw(t, 0, 311 * b + 1280 * t & 32767) for t in range(6)])
    check(np.array_equal(y2, y3), 'mots lissés de k 0 changés à chaque bloc (une modulation vers « None ») : Attack inchangé, lu dans les cibles')

    def pb(a, b):
        for t in range(6):
            a.settgt(t, 0, 127 if b < 20 or b >= 40 else 0)
    y4, _, _, _ = run(img, payload, 120, TRIGS, lambda a: None, per_block=pb)
    x4, _, _, _ = run(img, payload, 120, TRIGS, lambda a: None)
    check(np.array_equal(y4[20:100], x4[20:100]) and (not np.array_equal(y4[1:20], x4[1:20])), 'Attack 127 ramené à 0 au bloc 20 : plein gain dès ce bloc ; remis à 127 au bloc 40 sans trig : rien ne change avant la note suivante (bloc 100)')
    print("coût de l'Attack : instructions de plus par bloc (6 pistes en fondu, puis fondu fini)")
    _, _, _, c0 = run(img, payload, 30, {1: 63}, lambda a: None, count=True)
    _, _, _, c1 = run(img, payload, 30, {1: 63}, lambda a: [a.settgt(t, 0, 127) for t in range(6)], count=True)
    _, _, _, c2 = run(img, payload, 30, {1: 63}, lambda a: [a.settgt(t, 0, 0) for t in range(6)], count=True)
    d_ramp = (np.array(c1[2:]) - np.array(c0[2:])).max()
    print(f"        6 pistes en fondu : +{d_ramp} instructions par bloc ({d_ramp * 1.54 / (250000000.0 / 1500) * 100:.2f} % d'un bloc)")
    check(d_ramp < 2000, f'6 pistes en fondu : moins de 2 000 instructions de plus par bloc ({d_ramp})')
    d_idle = (np.array(c2[2:]) - np.array(c0[2:])).max()
    check(d_idle == 0, f"Attack 0 : rien de plus qu'avant la mesure ({d_idle})")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True)
    ap.add_argument('--with', dest='others', default='', help='autres tweaks appliqués aussi (ex. 6ch-usbup,syntakt-sd-cp-toy-bits-swarm,arp,trig-hold)')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx (ou 1.41), pour les moteurs du Syntakt')
    ap.add_argument('--quick', action='store_true', help='sans la mesure du coût (lente)')
    ap.add_argument('--soft', action='store_true', help='la version aux courbes douces (48-track-filter-soft.json)')
    ap.add_argument('--only', default='', help='seulement ces groupes de tests (ex. law,ringdown)')
    ap.add_argument('--release', action='store_true', help='la version publique (48-track-filter-te.json, notes/128 ; implique --soft)')
    args = ap.parse_args()
    global SOFT, TWEAK, KSZ, REL
    REL = args.release
    if args.release:
        G.REL = True
        args.soft = True
    if args.soft:
        SOFT, TWEAK, KSZ = (True, G.OUT_SOFT, 40)
        TAB.update({n: list(v) for n, v in G.SOFT_TABLES.items()})
        CODE.extend(((G.SOFT_CAVES[n], 192) for n in G.SOFT_CAVES if n.startswith('.ins_') and n != '.ins_st'))
        CODE.extend(((G.SOFT_CAVES[n], 192) for n in ('.tf_kernb', '.tf_coef24', '.spol') + ()))
        TWEAK = G.OUT_TE
    stock = T.main_os_from_syx(args.cycles)
    dev = TWEAK.parent
    by_id = {json.loads(f.read_text(encoding='utf-8'))['id']: f for f in dev.glob('*.json') if f.name != 'device.json'}
    others = [json.loads(by_id[i].read_text(encoding='utf-8')) for i in args.others.split(',') if i]
    tw = json.loads(TWEAK.read_text(encoding='utf-8'))
    syms = {k: int(v, 16) for k, v in tw['symbols'].items()}
    p0, _ = build.apply_writes(stock, others)
    pl0, _ = build.build_payload(others, stock, args.syntakt)
    p1, _ = build.apply_writes(stock, others + [tw])
    pl1, _ = build.build_payload(others + [tw], stock, args.syntakt)
    base, img = (bytes(p0) + pl0, bytes(p1) + pl1)
    app_ = [t for t in others if t.get('append') and (not t['id'].startswith('model-tg'))]
    payload, nm = (None, 6)
    if app_:
        t = app_[0]
        st_img = None
        if t['append'].get('syntakt'):
            import os_dsp
            st_img = os_dsp.dsp_image(args.syntakt)
        dest = int(t['append']['dest'], 16)
        rt = bytearray(build.payload_runtime(t, stock, st_img))
        if t['append'].get('compress'):
            import test_macro_syntakt as tms
            ctx = dict(st_img=st_img, chord=tms.chord_tables(stock))
            at = tms.chord_at(t, ctx)
            rt[at - dest:at - dest + len(ctx['chord'])] = ctx['chord']
        payload = (dest, bytes(rt))
        nm = 6 + sum((3 if p == 'md' else 1 for p in t['id'].split('-')[1:])) if st_img else 7
    print(f"firmware : {', '.join((t['id'] for t in others + [tw]))}")
    groups = (('centre', lambda: centre_tests(base, img, payload)), ('model', lambda: model_tests(base, img, payload)), ('model24', lambda: SOFT and model24_tests(base, img, payload)), ('poli', lambda: False), ('envelope', lambda: envelope_tests(img, payload)), ('law', lambda: law_tests(img, payload)), ('ringdown', lambda: ringdown_tests(img, payload)), ('cost', lambda: None if args.quick else cost_tests(img, payload, 0.075 if SOFT else 0.05)), ('knob', lambda: knob_tests(img, syms)), ('display', lambda: display_tests(img, syms)), ('table', lambda: table_tests(base, img, syms, payload, nm)), ('save', lambda: save_tests(base, img)), ('plock', lambda: plock_tests(base, img)), ('inserts', lambda: SOFT and (receiver_tests(base, img), os_path_tests(img, payload), insert_tests(base, img, payload, args.quick))), ('attack_ui', lambda: SOFT and attack_ui_tests(base, img, syms)), ('attack', lambda: SOFT and attack_tests(base, img, payload)))
    only = set(args.only.split(',')) - {''}
    for name, run_ in groups:
        if not only or name in only:
            run_()
    print('\nTOUT OK' if not FAIL else f'\n{len(FAIL)} ÉCHEC(S)')
    return 1 if FAIL else 0
if __name__ == '__main__':
    sys.exit(main())
