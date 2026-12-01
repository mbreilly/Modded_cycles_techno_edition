import pathlib
import subprocess
import sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
import toolchain as gx
import payload as gs
import machine_list
DEV = HERE.parent / 'tweaks' / 'model-cycles_OS1.13'
OUT = DEV / '25-macro.json'
SRC = HERE / 'machines' / 'macro'
BASE = gx.BASE
EURORACK_REPO = 'pichenettes/eurorack'
EURORACK_COMMIT = '08460a69a7e1f7a81c5a2abcc7189c9a6b7208d4'
STMLIB_COMMIT = 'e3bd7c9cc00e4364166f9905c0509b6ffd0535ec'
SOURCES = ('braids/macro_oscillator.cc', 'braids/analog_oscillator.cc', 'braids/digital_oscillator.cc', 'braids/resources.cc', 'stmlib/utils/random.cc')
CXXFLAGS = ['-mcpu=54418', '-O2', '-U_FORTIFY_SOURCE', '-fno-exceptions', '-fno-rtti', '-fno-threadsafe-statics', '-fno-use-cxa-atexit', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer']
CFLAGS_RT = ['-mcpu=54418', '-O2', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-Wall', '-Wextra', '-Werror']
MODELS = ('CSAW', 'MORPH', 'SAW_SQUARE', 'SINE_TRIANGLE', 'BUZZ', 'SQUARE_SUB', 'SAW_SUB', 'SQUARE_SYNC', 'SAW_SYNC', 'TRIPLE_SAW', 'TRIPLE_SQUARE', 'TRIPLE_TRIANGLE', 'TRIPLE_SINE', 'TRIPLE_RING_MOD', 'SAW_SWARM', 'SAW_COMB', 'TOY', 'DIGITAL_FILTER_LP', 'DIGITAL_FILTER_PK', 'DIGITAL_FILTER_BP', 'DIGITAL_FILTER_HP', 'VOSIM', 'VOWEL', 'VOWEL_FOF', 'HARMONICS', 'FM', 'FEEDBACK_FM', 'CHAOTIC_FEEDBACK_FM', 'PLUCKED', 'BOWED', 'BLOWN', 'FLUTED', 'STRUCK_BELL', 'STRUCK_DRUM', 'KICK', 'CYMBAL', 'SNARE', 'WAVETABLES', 'WAVE_MAP', 'WAVE_LINE', 'WAVE_PARAPHONIC', 'FILTERED_NOISE', 'TWIN_PEAKS_NOISE', 'CLOCKED_NOISE', 'GRANULAR_CLOUD', 'PARTICLE_NOISE', 'DIGITAL_MODULATION')
MACHINE = dict(name='MACRO', image=4, decay=50, lofi=True, knobs=(('Timbre', 'TIMB', 64), ('Model', 'MODL', 0, 0, len(MODELS) - 1), ('Color', 'COLR', 64), ('Env Timbre', 'ENVT', 0)))
BSS_OFF = 221184
LINK = 'SECTIONS\n{{\n  .text {code:#x} : {{ *(.text.macro_update) *(.text.macro_render) *(.text*) }}\n  .rodata : {{ *(.rodata*) }}\n  .data : {{ *(.data*) }}\n  .bss {bss:#x} (NOLOAD) : {{ *(.bss*) *(COMMON) }}\n  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) }}\n}}\n'
BRAIDS_RENDER = '_ZN6braids15MacroOscillator6RenderEPKhPsj'

def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()

def check_sources(repo):
    for path, want in ((repo, EURORACK_COMMIT), (repo / 'stmlib', STMLIB_COMMIT)):
        if git(path, 'rev-parse', 'HEAD') != want:
            raise SystemExit(f'!! {path} : commit {want[:7]} attendu (git checkout, submodule update --init stmlib)')
        if git(path, 'status', '--porcelain', '--untracked-files=no'):
            raise SystemExit(f'!! {path} : fichiers modifiés')

def compile_machine(tmp, repo, pay, bss_at=None, code_end=None):
    bss_at = pay + BSS_OFF if bss_at is None else bss_at
    code_end = gs.STUBS if code_end is None else code_end
    objs = []
    for s in SOURCES + (SRC / 'macro.cc',):
        src = s if isinstance(s, pathlib.Path) else repo / s
        o = tmp / (src.stem + '.o')
        gx.run([gx.CROSS + 'g++', *CXXFLAGS, f'-I{repo}', '-c', str(src), '-o', str(o)])
        objs.append(o)
    o = tmp / 'rt.o'
    gx.run([gx.CROSS + 'gcc', *CFLAGS_RT, '-c', str(SRC / 'rt.c'), '-o', str(o)])
    objs.append(o)
    ld, elf, out = (tmp / 'link.ld', tmp / 'macro.elf', tmp / 'macro.bin')
    ld.write_text(LINK.format(code=pay, bss=bss_at))
    gx.run([gx.CROSS + 'ld', '-T', str(ld), '--gc-sections', '--no-warn-rwx-segments', '-e', 'macro_update', '-u', 'macro_render', '-o', str(elf), *map(str, objs)])
    secs = {}
    for line in gx.run([gx.CROSS + 'objdump', '-h', str(elf)]).splitlines():
        f = line.split()
        if len(f) > 4 and f[0].isdigit():
            secs[f[1]] = (int(f[3], 16), int(f[2], 16))
    extra = set(secs) - {'.text', '.rodata', '.data', '.bss'}
    gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-R', '.bss', str(elf), str(out)])
    blob = out.read_bytes()
    syms = {}
    for line in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines():
        p_ = line.split()
        if len(p_) == 3:
            syms[p_[2]] = int(p_[0], 16)
    if pay + len(blob) > code_end:
        raise SystemExit(f'!! code et tables de Braids trop grands : {len(blob)} o')
    bss = secs.get('.bss', (bss_at, 0))
    return (blob, syms, bss[0] + bss[1] + 3 & ~3)

def emit(path, text, check):
    if check:
        ok = path.exists() and path.read_text(encoding='utf-8') == text
        print(f"    {path.name} {('est à jour' if ok else 'NE CORRESPOND PAS (autre GCC ?)')}")
        return not ok
    path.write_text(text, encoding='utf-8')
    print(f'    écrit : {path}')
    return 0
