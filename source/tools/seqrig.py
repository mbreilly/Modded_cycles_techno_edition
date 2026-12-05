from stock import OS
import struct
import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn import m68k_const as mk
BASE, IMAGE_LEN = (1073742848, 1744192)
KIT = 1325400064
POOL = 1326448640
PAT = 1327497216
MSG = 1311768576
OFFP = 1311834112
ISTACK = 2415968256
VOICE0, VSTRIDE = (1110476840, 796)
STEP = 5400000
TEMPO = 1075090192
NOW = 2147489868
TARGETS, SMOOTH, PARAMS = (2147489184, 2147488232, 2147487756)
VEL, GAIN, GAIN_NEXT = (1090407644, 1090407568, 1090407632)
ISR_FIRST = bytes.fromhex(OS('50f82:6:2d5c036095404da5'))
LEN_LEFT = 2147489716
LEN_1_32, LEN_938, LEN_1_16, LEN_106, LEN_1_8, LEN_INF = (6, 13, 14, 15, 30, 127)

def ensure_map(uc, addr, size):
    regions = sorted(((b, e + 1) for b, e, _ in uc.mem_regions()))
    a, end = (addr, addr + size)
    for b, e in regions:
        if e <= a or b >= end:
            continue
        if b > a:
            uc.mem_map(a, b - a)
        a = max(a, e)
    if a < end:
        uc.mem_map(a, end - a)

class Rig:

    def __init__(self, engine, bpm=120, keep=()):
        e = self.e = engine
        uc = self.uc = e.uc
        a = BASE + IMAGE_LEN
        for lo, hi in sorted(keep) + [(BASE + len(e.img), BASE + len(e.img))]:
            if lo > a:
                uc.mem_write(a, bytes(lo - a))
            a = max(a, hi)
        ensure_map(uc, 1082130432, 25165824)
        ensure_map(uc, 1111490560, 12582912)
        ensure_map(uc, 1308622848, 20971520)
        ensure_map(uc, 4228120576, 65536)
        uc.reg_write(mk.UC_M68K_REG_SR, 9984)
        w = self.w32
        w(1090382072, POOL)
        e.call(1074339220, 66)
        w(2147489764, KIT)
        w(2147489768, KIT + 628)
        for t in range(6):
            s = self.sound(t)
            w(2147489184 + (153 + t) * 4, KIT)
            w(2147489184 + (147 + t) * 4, s)
            w(s + 88, 0)
            w(s + 92, 16384)
            w(s + 96, 127)
        self.tempo = bpm * 120
        self.blk = 2 * self.tempo
        w(TEMPO, self.tempo)
        self.now = 1000000
        w(NOW, self.now)
        uc.hook_add(UC_HOOK_CODE, self._ret0, begin=1073749946, end=1073749946)
        for fn in (1074098008, 1074097832, 1074096058):
            uc.hook_add(UC_HOOK_CODE, self._ret0, begin=fn, end=fn)
        uc.mem_write(PAT, bytes(30710))
        for t in range(6):
            b = PAT + 722 * t
            for off in (128, 192, 516, 580, 644):
                uc.mem_write(b + off, b'\xff' * 64)
            e.call(1074140184, b, 0)
        uc.mem_write(PAT + 4332, b'\xff' * (6 * 4385))
        uc.mem_write(PAT + 30667, bytes([0, 2]))
        self.blocks = []

    @staticmethod
    def sound(t):
        return KIT + 28 + 100 * t

    def _ret0(self, uc, addr, size, ud):
        sp = uc.reg_read(mk.UC_M68K_REG_A7)
        uc.reg_write(mk.UC_M68K_REG_D0, 0)
        uc.reg_write(mk.UC_M68K_REG_PC, struct.unpack('>I', uc.mem_read(sp, 4))[0])
        uc.reg_write(mk.UC_M68K_REG_A7, sp + 4)

    def w32(self, a, v):
        self.uc.mem_write(a, struct.pack('>I', v & 4294967295))

    def r32(self, a, signed=False):
        return struct.unpack('>i' if signed else '>I', self.uc.mem_read(a, 4))[0]

    def r16(self, a, signed=True):
        return struct.unpack('>h' if signed else '>H', self.uc.mem_read(a, 2))[0]

    def w8(self, a, v):
        self.uc.mem_write(a, bytes([v & 255]))

    def param(self, t, slot, value):
        j = (14 + 66 * t + 2 * slot) // 2
        v = struct.pack('>h', value)
        self.uc.mem_write(self.sound(t) + 20 + 2 * slot, v)
        self.uc.mem_write(TARGETS + 2 * j, v)
        self.uc.mem_write(SMOOTH + 4 * j, struct.pack('>i', value << 16))
        self.uc.mem_write(PARAMS + 2 * j, v)

    def set_step(self, t, step, vel=None, length=None, note=None, word=129):
        b = PAT + 722 * t
        self.uc.mem_write(b + 2 * step, struct.pack('>H', word))
        if vel is not None:
            self.w8(b + 128 + step, vel)
        if length is not None:
            self.w8(b + 192 + step, length)
        if note is not None:
            self.w8(b + 580 + step, note)

    def set_lock(self, t, step, slot, value):
        self.uc.mem_write(PAT + 4332 + 4385 * t + 68 * step + 2 * slot, struct.pack('>h', value))

    def schedule_step(self, t, step, at):
        self.w32(OFFP, 0)
        ev = self.e.call(1074088142, t, PAT, KIT, step, 0, OFFP)
        assert ev, 'pas de trig'
        self.e.call(1074339900, ev, at + self.r32(OFFP, True))
        return ev

    def live(self, onoff, t, note, vel=100):
        m = [0] * 14
        m[0], m[1], m[2], m[3] = (t, note, vel, onoff)
        m[5], m[8] = (4294967295, 64)
        if onoff == 1:
            m[4] = self.r16(PAT + 722 * t + 710, False) | 196609
            m[9], m[10] = (4294967295, 127)
        self.uc.mem_write(MSG, struct.pack('>14I', *[x & 4294967295 for x in m]))
        self.w32(NOW, self.now)
        self.e.call(1074104650, MSG)

    def block(self):
        uc = self.uc
        self.w32(NOW, self.now)
        fp0 = ISTACK - 4
        uc.reg_write(mk.UC_M68K_REG_A6, fp0)
        uc.reg_write(mk.UC_M68K_REG_A7, fp0 - 168)
        uc.reg_write(mk.UC_M68K_REG_D7, 0)
        start = 1074105504
        if bytes(uc.mem_read(start, 6)) != ISR_FIRST:
            self.e.emac.macsr = 32
            start += 6
        uc.emu_start(start, 1074107266, count=5000000)
        pc = uc.reg_read(mk.UC_M68K_REG_PC)
        assert pc == 1074107266 and (not self.e.unmapped), (hex(pc), self.e.unmapped[:4])
        fp = uc.reg_read(mk.UC_M68K_REG_A6)
        fr = [self.r32(fp - 44 + 4 * k) for k in range(11)]
        six = lambda f: [f(t) for t in range(6)]
        info = dict(trig=fr[4], rel=fr[5], vel=six(lambda t: self.r16(VEL + 2 * t) >> 8), left=six(lambda t: self.r32(LEN_LEFT + 4 * t, True)), pmod=six(lambda t: self.r32(2147489840 + 4 * t, True)), gain=six(lambda t: self.r16(GAIN + 2 * t)))
        self.e.call(1074108318, fp - 44)
        assert not self.e.unmapped, self.e.unmapped[:4]
        v32 = lambda t, o: self.r32(VOICE0 + VSTRIDE * t + o, True)
        info.update(machine=six(lambda t: v32(t, 0)), v34=six(lambda t: v32(t, 52)), v38=six(lambda t: v32(t, 56)), amp=six(lambda t: v32(t, 560)), stage=six(lambda t: v32(t, 572)), gain_next=six(lambda t: self.r16(GAIN + 2 * t)), out=np.frombuffer(bytes(uc.mem_read(2147489880, 6 * 128)), '>i4').reshape(6, 32).astype(np.int64))
        self.blocks.append(info)
        self.now += self.blk
        return info
