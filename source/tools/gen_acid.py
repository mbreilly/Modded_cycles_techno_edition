import math
import pathlib
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import gen_macro as gm
import toolchain as gx
import payload as gs
import machine_list
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '26-acid.json'
SRC = HERE / 'machines' / 'acid'
TABLES = SRC / 'acid_tables.h'
CFLAGS = ['-mcpu=54418', '-O2', '-malign-int', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Wextra', '-Werror']
LINK = 'SECTIONS\n{{\n  .text {code:#x} : {{ *(.text.acid_update) *(.text.acid_render) *(.text*) }}\n  .rodata ALIGN(4) : {{ *(.rodata*) }}\n  .data ALIGN(4) : {{ *(.data*) }}\n  .bss {bss:#x} (NOLOAD) : {{ *(.bss*) *(COMMON) }}\n  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) }}\n}}\n'
BSS_OFF = gm.BSS_OFF
MACHINE = dict(name='ACID', image=4, decay=50, knobs=(('Cutoff', 'CUT', 40), ('Reso', 'RES', 90), ('Env Mod', 'ENV', 80), ('Drive', 'DRV', 0)))
FS = 48000.0
BLK = 32
NCUT = 119
F0 = 100.0
C0, C1 = (313.8152786059267, 2394.411986817546)
DECAY_MS = (200.0, 2000.0)
SLIDE_TAU = 0.0217
DUTY = 0.44
OHP_HZ = (150.0, 300.0)
OUT_LEVEL = 4.0
X_FS = 18
OUT_GAIN = OUT_LEVEL * 2 ** X_FS / 2 ** 20
DRIVE_GAIN = 30.0
DRIVE_LP = 6000.0
DRIVE_HEADROOM = 18.0
DRIVE_RISE = 1.5
OUT_TRIM_DB = 5.0

def q31(x):
    v = int(round(x * 2 ** 31))
    return max(-2 ** 31, min(2 ** 31 - 1, v))

def kfull(fx):
    return fx * (fx * (fx * (fx * (fx * (fx + 7198.6997) - 5837.7917) - 476.47308) + 614.95611) + 213.87126) + 16.998792

def b0f(fx):
    return (0.00045522346 + 6.1922189 * fx) / (1.0 + 12.358354 * fx + 4.4156345 * fx * fx)

def drive_gain(d):
    return 10 ** (DRIVE_GAIN * (1 - (1 - d) ** 1.25) / 20)

def drive_level(d):
    g, c = (drive_gain(d), 10 ** (DRIVE_HEADROOM / 20))
    return math.sqrt(1 + (g / c) ** 2) / g * 10 ** (DRIVE_RISE * d / 20)

def tables():
    lut = lambda f: [f(j / 16) for j in range(17)]
    fx = [F0 * 2 ** (i / 16) / FS / math.sqrt(2) for i in range(NCUT)]
    t = {'ACID_B0': [q31(b0f(x)) for x in fx], 'ACID_KF': [q31(kfull(x) / 128) for x in fx], 'ACID_INC': [int(round(2 ** 32 * 440 * 2 ** ((n - 69) / 12) / FS)) for n in range(129)], 'ACID_RES': lut(lambda x: q31((1 - math.exp(-3 * x)) / (1 - math.exp(-3)))), 'ACID_DEC': lut(lambda x: q31(math.exp(-BLK / (FS * DECAY_MS[0] / 1000 * (DECAY_MS[1] / DECAY_MS[0]) ** x)))), 'ACID_ENVLO': lut(lambda e: int(round((3.773996325111173 * e + 0.736965594166206) * 2 ** 20))), 'ACID_ENVHI': lut(lambda e: int(round((4.194548788411135 * e + 0.864344900642434) * 2 ** 20))), 'ACID_DRV_M': lut(lambda d: int(round(drive_gain(d) * 2 ** 28 / (1.5 * 2 ** X_FS)))), 'ACID_DRV_LP': lut(lambda d: q31(1 - d * math.exp(-2 * math.pi * DRIVE_LP / FS))), 'ACID_DRV_MK': lut(lambda d: q31(0.375 * drive_level(d) * 10 ** (OUT_TRIM_DB / 20))), 'ACID_OHP': lut(lambda r: q31(math.exp(-2 * math.pi * (OHP_HZ[0] + (OHP_HZ[1] - OHP_HZ[0]) * r) / FS)))}
    k = {'ACID_NCUT': NCUT, 'ACID_EOFF0': q31(0.294391201442418), 'ACID_EOFFSPAN': q31(0.048292930943553), 'ACID_LC0': int(round(16 * math.log2(C0 / F0) * 2 ** 16)), 'ACID_LCSPAN': int(round(16 * math.log2(C1 / C0) * 2 ** 16)), 'ACID_K17': q31(128 / (17 * 8)), 'ACID_AMP_ENV': q31(0.45 / 8 * OUT_GAIN), 'ACID_AMP_ONE': q31(1 / 8 * OUT_GAIN), 'ACID_SLIDE_A': q31(1 - math.exp(-BLK / (FS * SLIDE_TAU))), 'ACID_DUTY': int(round(DUTY * 2 ** 32)), 'ACID_SAT': 2 ** 29 // 3}
    for name, fc in (('HP1', 44.486), ('HPF', 150.0)):
        x = math.exp(-2 * math.pi * fc / FS)
        k[f'ACID_{name}_B'] = q31(0.5 * (1 + x))
        k[f'ACID_{name}_A'] = q31(x)
    return (t, k)

def tables_header():
    t, k = tables()
    out = ["/* Tables d'ACID, calculees par tools/gen_acid.py (modele d'Open303, 48 kHz) : ne pas modifier a la main. */", '#ifndef ACID_TABLES_H', '#define ACID_TABLES_H', '']
    for name, v in k.items():
        out.append(f'#define {name} {v:#x}u' if name == 'ACID_DUTY' else f'#define {name} ({v})')
    out.append('')
    for name, v in t.items():
        typ = 'u32' if name == 'ACID_INC' else 's32'
        out.append(f'static const {typ} {name}[{len(v)}] = {{')
        for i in range(0, len(v), 6):
            out.append('\t' + ', '.join((f'{x:#010x}' if typ == 'u32' else str(x) for x in v[i:i + 6])) + ',')
        out.append('};')
    return '\n'.join(out + ['', '#endif', ''])

def compile_machine(tmp, pay, tables_h, bss_at=None, code_end=None, defs=()):
    (tmp / 'acid_tables.h').write_text(tables_h)
    for f in ('acid.c', 'acid_dsp.h'):
        (tmp / f).write_bytes((SRC / f).read_bytes())
    bss_at = pay + BSS_OFF if bss_at is None else bss_at
    code_end = gs.STUBS if code_end is None else code_end
    o = tmp / 'acid.o'
    gx.run([gx.CROSS + 'gcc', *CFLAGS, *(f'-D{d}' for d in defs), f'-I{tmp}', '-c', str(tmp / 'acid.c'), '-o', str(o)])
    ld, elf, out = (tmp / 'link.ld', tmp / 'acid.elf', tmp / 'acid.bin')
    ld.write_text(LINK.format(code=pay, bss=bss_at))
    gx.run([gx.CROSS + 'ld', '-T', str(ld), '--gc-sections', '--no-warn-rwx-segments', '-e', 'acid_update', '-u', 'acid_render', '-o', str(elf), str(o)])
    secs = {}
    for line in gx.run([gx.CROSS + 'objdump', '-h', str(elf)]).splitlines():
        f = line.split()
        if len(f) > 4 and f[0].isdigit():
            secs[f[1]] = (int(f[3], 16), int(f[2], 16))
    if set(secs) - {'.text', '.rodata', '.data', '.bss'}:
        raise SystemExit(f'!! sections inattendues : {sorted(secs)}')
    if secs.get('.data', (0, 0))[1]:
        raise SystemExit('!! variables initialisées : le crochet de démarrage ne les recopierait pas à part')
    gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-R', '.bss', str(elf), str(out)])
    blob = out.read_bytes()
    syms = {p[2]: int(p[0], 16) for p in (l.split() for l in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines()) if len(p) == 3}
    if pay + len(blob) > code_end:
        raise SystemExit(f'!! code trop grand : {len(blob)} o')
    bss = secs.get('.bss', (bss_at, 0))
    return (blob, syms, bss[0] + bss[1] + 3 & ~3)
