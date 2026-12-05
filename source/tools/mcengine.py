import hashlib
import os
import struct
import tempfile
import numpy as np
from unicorn import Uc, UC_ARCH_M68K, UC_MODE_BIG_ENDIAN, UC_HOOK_MEM_UNMAPPED, UC_HOOK_CODE
from unicorn import m68k_const as mk
import emac
BASE = 1073742848
VOICE_LOOP = 1074429258
VOICE_RESET = 1074428600
TRACK_BASE = 2147489880
PMOD = 2147489840
PARAMS = 1081081856
STOP = 1081606144
STACK = 2415984640
VOICE0, VSTRIDE = (1110476840, 796)
CODE_RANGE = (BASE, 1074790400)
MACH = {'KICK': 0, 'SNARE': 1, 'METAL': 2, 'PERC': 3, 'TONE': 4, 'CHORD': 5}
SLOT = {'machine': 9, 'pitch': 10, 'color': 11, 'shape': 12, 'sweep': 13, 'contour': 14, 'punch': 15, 'gate': 16, 'finetune': 17, 'decay': 18, 'x0': 24, 'x1': 25, 'x2': 26, 'x3': 27}
DEFAULTS = {0: (10, 16, 16, 24, 28), 1: (0, 127, 8, 0, 40), 2: (46, 48, 0, 20, 20), 3: (38, 100, 64, 26, 26), 4: (40, 38, 52, 42, 42), 5: (3, 43, 24, 64, 64)}
IMAGE_LEN = 1744192
BSS, BSS_LEN = (1082130432, 25165824)
SEQ_A, SEQ_B = (1084721268, 1084721212)
PAYLOAD_DST = 1124073472
PAYLOAD_CODE = ((1124073472, 1124102808), (1124274176, 1124278272))
SRAM_BANKS = ((1124073472, 2147490908, 22616), (1124096088, 2147535552, 8224))
SRAM_CODE = SRAM_BANKS[0]
_EMAC_CACHE = {}

def _emac_instrs(main_os, ranges):
    key = (hashlib.sha256(main_os).hexdigest(), tuple(ranges))
    if key not in _EMAC_CACHE:
        fd, path = tempfile.mkstemp(suffix='.bin')
        try:
            os.write(fd, main_os)
            os.close(fd)
            instrs = {}
            for lo, hi in ranges:
                instrs.update(emac.disasm(path, BASE, lo, hi))
        finally:
            os.unlink(path)
        _EMAC_CACHE[key] = instrs
    return _EMAC_CACHE[key]

def _emac_payload(payload, dst=PAYLOAD_DST, extra=()):
    key = ('payload', dst, hashlib.sha256(payload).hexdigest(), tuple(extra))
    if key not in _EMAC_CACHE:
        fd, path = tempfile.mkstemp(suffix='.bin')
        try:
            os.write(fd, payload)
            os.close(fd)
            instrs = {}
            for lo, hi in PAYLOAD_CODE:
                lo, hi = (lo - PAYLOAD_DST + dst, hi - PAYLOAD_DST + dst)
                if lo - dst < len(payload):
                    instrs.update(emac.disasm(path, dst, lo, min(hi, dst + len(payload))))
            for lo, hi in extra:
                instrs.update(emac.disasm(path, dst, lo, min(hi, dst + len(payload))))
            stage, run, n = SRAM_CODE
            if stage - PAYLOAD_DST < len(payload):
                base = run - (stage - PAYLOAD_DST)
                instrs.update(emac.disasm(path, base, run, run + min(n, len(payload) - (stage - PAYLOAD_DST))))
        finally:
            os.unlink(path)
        _EMAC_CACHE[key] = instrs
    return _EMAC_CACHE[key]

class Engine:

    def __init__(self, main_os, extra_code=(), payload=None, payload_code=()):
        self.img = bytes(main_os)
        uc = self.uc = Uc(UC_ARCH_M68K, UC_MODE_BIG_ENDIAN)
        uc.ctl_set_cpu_model(mk.UC_CPU_M68K_ANY)
        uc.mem_map(1073741824, 8388608)
        uc.mem_map(1107296256, 4194304)
        uc.mem_map(2147483648, 131072)
        uc.mem_map(2415919104, 131072)
        uc.mem_map(4228317184, 4096)
        uc.mem_map(BSS, BSS_LEN)
        uc.mem_write(BASE, self.img)
        uc.mem_write(STOP, b'NqNq')
        self.unmapped = []
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._unmapped)
        self.emac = emac.EMAC(uc)
        ranges = [CODE_RANGE] + [(va, va + n) for va, n in extra_code]
        self.n_emac = self.emac.install(_emac_instrs(self.img, ranges))
        dst, payload = payload or (PAYLOAD_DST, self.img[IMAGE_LEN:])
        if payload:
            uc.mem_map(dst, len(payload) + 1048575 & ~1048575)
            uc.mem_write(dst, payload)
            self.n_emac += self.emac.install(_emac_payload(payload, dst, payload_code))
        uc.mem_write(2147483648, self.img[1075426704 - BASE:1075456592 - BASE])
        uc.mem_write(2147516416, self.img[1075456592 - BASE:1075487040 - BASE])
        chord = struct.unpack_from('>I', self.img, 1074890132 - BASE)[0]
        if payload and (not 2147483648 <= chord < 2147549184):
            for stage, run, n in SRAM_BANKS:
                uc.mem_write(run, payload[stage - PAYLOAD_DST:stage - PAYLOAD_DST + n])
        for t in range(6):
            v = VOICE0 + t * VSTRIDE
            uc.mem_write(v + 792, struct.pack('>I', 2147532184 + t * 48))
            self.call(VOICE_RESET, v)
        self.trk = [dict(machine=0, pitch=64, note=60, color=0, shape=0, sweep=0, contour=0, punch=0, gate=0, finetune=64, decay=40) for _ in range(6)]
        self.instructions = None

    def _unmapped(self, uc, access, addr, size, value, ud):
        self.unmapped.append((uc.reg_read(mk.UC_M68K_REG_PC), addr))
        return False

    def call(self, fn, *args):
        sp = STACK - 512
        self.uc.mem_write(sp, struct.pack('>I' + 'I' * len(args), STOP, *[a & 4294967295 for a in args]))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(fn, STOP, count=5000000)
        return self.uc.reg_read(mk.UC_M68K_REG_D0)

    def play(self, state=1):
        self.uc.mem_write(SEQ_A, struct.pack('>I', state))
        self.uc.mem_write(SEQ_B, struct.pack('>I', 0))

    def set(self, t, **kw):
        for k, v in kw.items():
            if k == 'machine' and isinstance(v, str):
                v = MACH[v]
            self.trk[t][k] = v

    def machine_defaults(self, t, m):
        m = MACH.get(m, m)
        c, s, w, ct, d = DEFAULTS[m]
        self.set(t, machine=m, color=c, shape=s, sweep=w, contour=ct, decay=d)

    def solo(self, track):
        for t in range(6):
            if t != track:
                self.uc.mem_write(VOICE0 + t * VSTRIDE, struct.pack('>I', 6))

    def count_instructions(self):
        self.instructions = 0

        def hk(uc, a, s, u):
            self.instructions += 1
        self.uc.hook_add(UC_HOOK_CODE, hk)

    def _write_params(self):
        for t in range(6):
            self.uc.mem_write(PMOD + 4 * t, struct.pack('>i', int(round(self.trk[t]['note'] * 65536))))
            p = PARAMS + 14 + t * 66
            for k, slot in SLOT.items():
                if k not in self.trk[t]:
                    continue
                self.uc.mem_write(p + slot * 2, struct.pack('>h', int(round(self.trk[t][k] * 256))))

    def block(self, trig_mask=0, release_mask=0):
        self._write_params()
        sp = STACK - 256
        self.uc.mem_write(sp, struct.pack('>IIIII', STOP, TRACK_BASE, PARAMS, trig_mask, release_mask))
        self.uc.reg_write(mk.UC_M68K_REG_A7, sp)
        self.uc.emu_start(VOICE_LOOP, STOP, count=5000000)
        raw = self.uc.mem_read(TRACK_BASE, 6 * 128)
        return np.frombuffer(bytes(raw), dtype='>i4').reshape(6, 32).astype(np.int64)

    def render(self, blocks, trig_at=(0,), track=0, on_block=None):
        out = []
        for b in range(blocks):
            if on_block:
                on_block(self, b)
            out.append(self.block(1 << track if b in trig_at else 0)[track])
        return np.concatenate(out)

def wav(path, x, sr=48000):
    import wave
    y = np.asarray(x, dtype=np.float64)
    peak = np.max(np.abs(y)) or 1
    y = (y / peak * 0.9 * 32767).astype('<i2')
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(y.tobytes())
