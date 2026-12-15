from stock import OS
import argparse
import json
import pathlib
import sys
import tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'emu'))
sys.path.insert(0, str(HERE / 'machines' / 'md'))
import acid_build as gac
import gen_macro as gm
import payload_macro as gms
import machines_common as gmd
import toolchain as gx
import cycles_os as g7
import payload as gs
import machine_icons
import machine_list
import sram_cache as sc
DEV = gs.DEV
MD_AT = 499712
MD_BSS = 565248
MD_BSS_T8 = 573440
LINK = 'SECTIONS\n{{\n  .text {code:#x} : {{ *(.text.md_render32) *(.text*) . = ALIGN(4); *(.rodata*) *(.data*) }}\n  .bss {bss:#x} (NOLOAD) : {{ *(.bss*) *(COMMON) }}\n  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) }}\n}}\n'
T9_SRC = HERE / 'machines' / 't9'
T9_CFLAGS = ['-mcpu=54418', '-O2', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Werror', '-Wno-unused-function', '-Wno-unused-const-variable', '-DMC_RELEASE']
T8_SRC = HERE / 'machines' / 't8'
T8_CFLAGS = ['-mcpu=54418', '-O2', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Wextra', '-Werror', '-malign-int', '-DMC_RELEASE']
HI_AT = 737280
OWN_HI_AT = 745472
X_CFLAGS = ['-mcpu=54418', '-O2', '-malign-int', '-U_FORTIFY_SOURCE', '-ffreestanding', '-fno-builtin', '-fno-tree-loop-distribute-patterns', '-nostdlib', '-fno-pic', '-fno-common', '-ffunction-sections', '-fdata-sections', '-fomit-frame-pointer', '-Wall', '-Wextra', '-Werror']
TURN_AT, TURN_OLD = (1073788970, OS('a22c:6:0dfb7dc97252fa7e'))
SMP_SRC = HERE / 'machines' / 'smp_transfer' / 'smp_transfer.S'
SMP_HOOKS = ((1074285454, OS('8478e:6:af06ea2fd2fd0115'), 'id_hook', 'jmp'), (1074285588, OS('84814:6:47de4ffe4c9cb848'), 'id_hook2', 'jmp'), (1074285538, OS('445e4:4:4300922ab6acfa8d'), 'id_namebuf', 'ptr'), (1074341020, OS('9209c:4:396dedb7fb1c47ef'), 'rpc_type', 'ptr'), (1074351258, OS('9489a:8:b23da00179c0a4e6'), 'rpc_ot', 'jmpnop'), (1073949414, OS('255cc:6:fa30f3b6b2a9ff87'), 'st_cfg', 'jmp'))
SMP_BROWSER = ((1074423198, OS('3ef2e:6:b95eac7c38696a5f'), 'smp_getentry', 'jsr'), (1074423602, OS('a6332:6:a4959d83cbfeb021'), 'smp_parse', 'jsr'), (1074423634, OS('a6352:6:d3266c89aba7b789'), 'smp_msg', 'pea'), (1074419710, OS('65be:6:de33468982d8e3fa'), 'smp_bmark', 'jsr'), (1074422822, OS('a49a4:6:d045d8407e0655dd'), 'smp_pvparse', 'jsr'), (1074272030, OS('8131e:6:7da63aa0d8c410a2'), 'smp_pvnote', 'jmp'), (1074106638, OS('58d0e:8:9538af9750988816'), 'smp_pvev', 'jsrbra'), (1074106548, OS('58cb4:8:4b912cdcb0b5b756'), 'smp_lkev', 'jsrbra12'), (1074423830, OS('622a:6:6786b5b5e316a3db'), 'smp_lkstore', 'jsr'), (1074423848, OS('a6352:6:d3266c89aba7b789'), 'smp_lkmsg', 'pea'))
SMP_SCREEN = ((1073854542, OS('6b9c:6:af9455476dec01f4'), 'sv_epi', 'jmp'), (1073870586, OS('1eb32:6:145cfe5410949ef4'), 'sv_win', 'jsr'), (1073868966, OS('1eb32:6:145cfe5410949ef4'), 'sv_win', 'jsr'), (1073912286, OS('26e0:6:5803a3c6e8372065'), 'nv_ent', 'jmp'))
SMP_SYMS = ['id_mode', 'id_row', 'id_lab', 'id_val', 'id_rot', 'id_press', 'qry_pend', 'st_add_row']
SMP_LIST = (1074867520, OS('112940:34:bcd4e159aad670ea'))

def render_of(m):
    return m.get('render', gmd.RENDER)

def tweak_id(macro, acid, tg, codes=(), t9=False, t8=False, xb=False):
    rest = ''.join((f'-{x}' for x, on in (('macro', macro), ('acid', acid)) if on)) + '-md' + ('-t9' if t9 else '') + ('-t8' if t8 else '') + ('-xb' if xb else '')
    if codes:
        return gs.tweak_id(list(codes), tg=tg) + rest
    return rest[1:] + ('-tg' if tg else '')

def own_ids():
    return {json.loads(p.read_text(encoding='utf-8'))['id'] for p in gm.DEV.glob('24-own-*.json')}
_MD = {}

def compile_md(md_syx, pay, t9=False, t8=False, md=True):
    key = (md_syx, pay, t9, t8, False)
    at, bss = (pay + MD_AT, pay + (MD_BSS_T8 if t8 else MD_BSS))
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        objs = []
        gen = None
        for src in (T9_SRC / 't9.c', T9_SRC / 't9_cycles.c') if t9 else ():
            o = tmp / (src.stem + '.o')
            gx.run([gx.CROSS + 'gcc', *T9_CFLAGS, f'-I{T9_SRC}', '-c', str(src), '-o', str(o)])
            objs.append(o)
        if t8:
            o = tmp / 'tr808.o'
            gx.run([gx.CROSS + 'gcc', *T8_CFLAGS, f'-I{T8_SRC}', '-c', str(T8_SRC / 'tr808.c'), '-o', str(o)])
            objs.append(o)
        ld, elf, out = (tmp / 'link.ld', tmp / 'md.elf', tmp / 'md.bin')
        ld.write_text(LINK.format(code=at, bss=bss))
        mm = (OWN_T9 if t9 else ()) + (OWN_T8 if t8 else ())
        keep = [x for m in mm for f in (m['update'], render_of(m)) for x in ('-u', f)] + [] + [x for f in PERC_KEEP for x in ('-u', f)]
        gx.run([gx.CROSS + 'ld', '-T', str(ld), '--gc-sections', '--no-warn-rwx-segments', '-e', render_of(mm[0]), *keep, '-o', str(elf), *map(str, objs)])
        secs = {}
        for line in gx.run([gx.CROSS + 'objdump', '-h', str(elf)]).splitlines():
            f = line.split()
            if len(f) > 4 and f[0].isdigit():
                secs[f[1]] = (int(f[3], 16), int(f[2], 16))
        if set(secs) - {'.text', '.bss'}:
            raise SystemExit(f'!! sections inattendues : {sorted(secs)}')
        undef = [l for l in gx.run([gx.CROSS + 'nm', '-u', str(elf)]).splitlines() if l.strip()]
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-R', '.bss', str(elf), str(out)])
        blob = out.read_bytes()
        syms = {p[2]: int(p[0], 16) for p in (l.split() for l in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines()) if len(p) == 3}
    if at + len(blob) > bss:
        raise SystemExit(f'!! code et tables des batteries : {len(blob)} o, au-delà de MD_BSS')
    b = secs['.bss']
    _MD[key] = (blob, syms, b[0] + b[1] + 3 & ~3)
    return _MD[key]
_HI = {}

def compile_hi(pay, macro_shape, shape_b, new=(), lists=None, hi_at=HI_AT, xb=True):
    key = (pay, macro_shape, shape_b, tuple((m['name'] for m in new)), tuple(sorted((lists or {}).items())), hi_at, False)
    at = pay + hi_at
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        objs = []
        xbs = ()
        for src, defs in (*xbs, (HERE / 'machines' / 'names' / 'macro_names.c', (f'MACRO_SHAPE_DESC={macro_shape}',)), *((NW_SRC / m['dir'] / f, m.get('defs', ())) for m in new for f in m['src']), *(((HERE / 'machines' / 'names' / 'list_names.c', tuple((f'{k}={v}' for k, v in lists.items()))),) if lists else ()), *(((SMP_SRC, ()),) if new else ()), *(((tmp / 'machine_icons.c', ()),) if new else ())):
            if src.name == 'machine_icons.c':
                src.write_text(machine_icons.c_source(), encoding='utf-8')
            o = tmp / (src.stem + '.o')
            gx.run([gx.CROSS + 'gcc', *X_CFLAGS, *(f'-D{x}' for x in defs), f'-I{src.parent}', '-c', str(src), '-o', str(o)])
            objs.append(o)
        ld, elf, out = (tmp / 'link.ld', tmp / 'hi.elf', tmp / 'hi.bin')
        ld.write_text('SECTIONS\n{{\n  .text {code:#x} : {{ *(.text*) . = ALIGN(4); *(.rodata*) *(.data*) }}\n  .bss ALIGN(16) (NOLOAD) : {{ *(.bss*) *(COMMON) }}\n  /DISCARD/ : {{ *(.comment) *(.note*) *(.eh_frame*) }}\n}}\n'.format(code=at))
        keep = [x for f in () + ('macro_state_at', 'macro_state_connect') + tuple((f for m in new for f in (m['update'], m['render']) + tuple(m.get('keep', ())))) + (('ln_state_at', 'ln_state_connect', 'ln_text', 'ln_text_c') if lists else ()) + (tuple((h[2] for h in SMP_HOOKS)) if new else ()) + (('mi_icons',) if new else ()) for x in ('-u', f)]
        gx.run([gx.CROSS + 'ld', '-T', str(ld), '--gc-sections', '--no-warn-rwx-segments', '-e', 'macro_state_at', *keep, '-o', str(elf), *map(str, objs)])
        secs = {}
        for line in gx.run([gx.CROSS + 'objdump', '-h', str(elf)]).splitlines():
            f = line.split()
            if len(f) > 4 and f[0].isdigit():
                secs[f[1]] = (int(f[3], 16), int(f[2], 16))
        if set(secs) - {'.text', '.bss'}:
            raise SystemExit(f'!! sections inattendues : {sorted(secs)}')
        undef = [l for l in gx.run([gx.CROSS + 'nm', '-u', str(elf)]).splitlines() if l.strip()]
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-R', '.bss', str(elf), str(out)])
        blob = out.read_bytes()
        syms = {p[2]: int(p[0], 16) for p in (l.split() for l in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines()) if len(p) == 3}
    b = secs.get('.bss', (at + len(blob), 0))
    if b[0] < at + len(blob):
        raise SystemExit('!! BSS du bloc haut')
    _HI[key] = (blob, syms, b[0] + b[1] + 15 & ~15)
    return _HI[key]
NW_SRC = HERE / 'machines'

def own_xb():
    return ()
NW = ({'name': 'UBSAW', 'id': 'ubsaw', 'dir': 'ubersaw', 'src': ('ubersaw.c',), 'image': 4, 'decay': 64, 'update': 'ubersaw_update', 'render': 'ubersaw_render', 'knobs': (('Detune', 'DET', 64), ('Mix', 'MIX', 80), ('Chord', 'CHRD', 0, 0, 12), ('Chord Level', 'CHLV', 0))}, {'name': '606', 'id': '606', 'dir': 't606', 'src': ('t606.c',), 'image': 0, 'decay': 64, 'update': 't606_update', 'render': 't606_render', 'knobs': (('Tone', 'TONE', 64), ('Voice', 'VOIC', 0, 0, 6), ('Sweep', 'SWP', 64), ('Noise', 'NOIS', 64)), 'defs': ('MC_RELEASE',)}, {'name': '909', 'id': '909', 'dir': 't606', 'src': (), 'image': 3, 'decay': 64, 'update': 't909_update', 'render': 't909_render', 'knobs': (('Tone/ Noise', 'TONE', 64), ('Voice', 'VOIC', 0, 0, 9), ('Sweep/ Spread', 'SWP', 64), ('Time/ Burst', 'TIME', 64))}, {'name': 'SMP', 'disp': 'SAMPLER', 'id': 'smp', 'dir': 'smp', 'src': ('smp.c', 'smp_browser.S', 'smp_view.c'), 'image': 1, 'decay': 64, 'update': 'smp_update', 'render': 'smp_render', 'keep': ('smp_tick', 'smp_nrpn', 'sv_epi', 'sv_win', 'nv_ent', 'sf_state_at', 'sf_state_connect', 'smp_getentry', 'smp_parse', 'smp_bmark', 'smp_pick', 'smp_msg', 'smp_sel_hash', 'smp_slot'), 'knobs': (('Start', 'STRT', 0), ('End', 'END', 127), ('Mode', 'MODE', 0, 0, 5), ('Lofi', 'LOFI', 0))}, {'name': 'GRAN', 'disp': 'GRANULAR', 'id': 'gran', 'dir': 'smp', 'src': ('gran.c',), 'image': 1, 'decay': 64, 'update': 'gran_update', 'render': 'gran_render', 'knobs': (('Position', 'POS', 0), ('Size', 'SIZE', 64), ('Density', 'DENS', 64), ('Spray', 'SPRY', 0))}, {'name': 'WAVE', 'disp': 'WAVETABLE', 'id': 'wave', 'dir': 'smp', 'src': ('wave.c',), 'image': 1, 'decay': 64, 'update': 'wave_update', 'render': 'wave_render', 'knobs': (('Position', 'POS', 0), ('Warp', 'WARP', 0), ('Env', 'ENV', 0), ('Env Speed', 'ESPD', 64))}, {'name': 'RUMBL', 'id': 'rumbl', 'dir': 'mutable', 'src': ('rumbl.c',), 'image': 0, 'decay': 64, 'update': 'rumbl_update', 'render': 'rumbl_render', 'knobs': (('Tail', 'TAIL', 64), ('Damp', 'DAMP', 40), ('Drive', 'DRV', 40), ('Hold', 'HOLD', 0))}, {'name': 'VACF', 'id': 'vacf', 'dir': 'mutable', 'src': ('vacf.c',), 'image': 4, 'decay': 50, 'update': 'vacf_update', 'render': 'vacf_render', 'knobs': (('Cutoff', 'CUT', 50), ('Reso', 'RES', 40), ('Env Mod', 'ENV', 60), ('Wave', 'WAVE', 0))}, {'name': 'METL2', 'id': 'metl2', 'dir': 'mutable', 'src': ('metal2.c',), 'image': 2, 'decay': 70, 'update': 'metal2_update', 'render': 'metal2_render', 'knobs': (('Struct', 'STRC', 70), ('Bright', 'BRGT', 80), ('Position', 'POS', 20), ('Exciter', 'EXCT', 10))}, {'name': 'XMOD', 'id': 'xmod', 'dir': 'mutable', 'src': ('xmod.c',), 'image': 4, 'decay': 50, 'update': 'xmod_update', 'render': 'xmod_render', 'knobs': (('Timbre', 'TIMB', 40), ('Mod Ratio', 'RATI', 40), ('Mod Wave', 'MWAV', 0), ('Algo', 'ALGO', 50))}, {'name': 'DX', 'id': 'dx', 'dir': 'dx', 'src': ('dx.c',), 'image': 4, 'decay': 100, 'update': 'dx_update', 'render': 'dx_render', 'knobs': (('Patch', 'PTCH', 0, 0, 31), ('Bright', 'BRGT', 64), ('Env Time', 'ETIM', 64), ('Algo', 'ALGO', 0, 0, 32))}, {'name': 'GROWL', 'id': 'growl', 'dir': 'growl', 'src': ('growl.c',), 'image': 4, 'decay': 80, 'update': 'growl_update', 'render': 'growl_render', 'knobs': (('Detune', 'DET', 40), ('Growl Rate', 'RATE', 72), ('Growl Depth', 'DPTH', 64), ('Tone', 'TONE', 60))}, {'name': 'ATMOS', 'id': 'atmos', 'dir': 'atmos', 'src': ('atmos.c',), 'image': 4, 'decay': 90, 'update': 'atmos_update', 'render': 'atmos_render', 'drone': True, 'knobs': (('Color', 'COLR', 72), ('Chord', 'CHRD', 3, 0, 11), ('Drift', 'DRFT', 64), ('Space', 'SPCE', 70))}, {'name': 'EMPTY', 'id': 'empty', 'dir': 'empty', 'src': ('empty.c', 'cpu_grey.c', 'cg_hooks.S', 'master_eq.c', 'eq_hooks.S', 'fx_early.S', 'sram_cache.c', 'fx_idle.c', 'fx_hooks.S', 'turing.c', 'tm_hooks.S', '../arp/arpx.c', '../arp/arpx_hooks.S', 'scl_hooks.S'), 'image': 4, 'decay': 64, 'update': 'empty_update', 'render': 'empty_render', 'keep': ('cg_default', 'cg_tab', 'eq_out', 'eq_psave', 'eq_pload', 'eq_enc', 'eq_draw', 'eq_nrpn', 'eq_tick', 'eq_load', 'eq_enc_th', 'fx_early', 'sc_tick', 'fx_dly', 'fx_rev', 'fx_wb', 'vd_a', 'vd_b', 'fx_load', 'fx_off', 'fx_skip', 'fx_setup', 'fx_cnt', 'vd_skip', 'tm_rnd', 'tm_quant', 'tm_fmt', 'tm_draw', 'tm_init', 'tm_step', 'tm_seed', 'tm_ready', 'arpx_filter_hook', 'arpx_rate_d3', 'arpx_rate_d2', 'arpx_menu_tail', 'arpx_post_on', 'arpx_hdr_hook', 'arp_tick', 'arp_nrpn', 'arp_copy', 'scl_mode'), 'knobs': (('Unused', '----', 0), ('Unused', '----', 0), ('Unused', '----', 0), ('Unused', '----', 0)), 'defs': ('MC_RELEASE',)}, {'name': 'BIAS', 'id': 'bias', 'dir': 'bias', 'src': ('bias.c',), 'image': 3, 'decay': 60, 'update': 'bias_update', 'render': 'bias_render', 'knobs': (('Harm', 'HARM', 40), ('Morph', 'MRPH', 43), ('Spread', 'SPRD', 16), ('Fold', 'FOLD', 24))}, {'name': '707', 'id': '707', 'dir': 't707', 'src': ('t707.c',), 'image': 3, 'decay': 64, 'update': 't707_update', 'render': 't707_render', 'knobs': (('Tone', 'TONE', 64), ('Voice', 'VOIC', 0, 0, 5), ('Snap', 'SNAP', 64), ('Spread', 'SPRD', 64)), 'defs': ('MC_RELEASE',)}, {'name': 'MIDI', 'id': 'midi', 'dir': 'midi', 'src': ('midi.c', 'mo_hooks.S'), 'image': 4, 'decay': 0, 'update': 'midi_update', 'render': 'midi_render', 'keep': ('mo_note', 'mo_tick', 'mo_hook'), 'knobs': (('CC A', 'CC A', 64), ('CC B', 'CC B', 64), ('CC C', 'CC C', 64), ('CC D', 'CC D', 64))})
OWN_T9 = ({'name': '909BD', 'image': 0, 'decay': 64, 'update': 't9_bd_update', 'render': 't9_bd_render', 'knobs': (('BD Attack', 'ATCK', 64), ('BD Shape', 'SHPE', 64), ('BD Sweep', 'SWP', 64), ('Sweep Time', 'STIM', 64))},)
OWN_T8 = ({'name': '808BD', 'image': 0, 'decay': 64, 'update': 'tr808_bd_update', 'render': 'tr808_render32', 'knobs': (('BD Tone', 'TONE', 64), ('BD Drop', 'DROP', 64), ('Drop Time', 'DTIM', 64), ('Accent', 'ACC', 0))}, {'name': '808', 'image': 2, 'decay': 32, 'update': 'tr808_mt_update', 'render': 'tr808_mt_render', 'knobs': (('Color/ Tone', 'TONE', 64), ('Voice HPF', 'HPF', 32), ('Res/Hi Decay', 'RES', 64), ('Noise/ Spread', 'NOIS', 0))})
PERC_KEEP = ('t9_perc_update', 't9_perc_render')
CHARGES = {'KICK': 75, 'SNARE': 75, 'METAL': 70, 'PERC': 65, 'TONE': 60, 'CHORD': 85, '909BD': 90, '808BD': 45, 'RUMBL': 90, '909': 205, '606': 95, '808': 160, 'METL2': 90, 'ACID': 90, 'GROWL': 70, 'MACRO': 150, 'VACF': 140, 'UBSAW': 75, 'XMOD': 70, 'DX': 105, 'ATMOS': 165, 'SMP': 45, 'GRAN': 80, 'WAVE': 60, 'EMPTY': 0, 'BIAS': 60, 'MIDI': 0, '707': 140}
BASE_LOAD = 310
USB_LOAD = 80
STOCK_NAMES = ('KICK', 'SNARE', 'METAL', 'PERC', 'TONE', 'CHORD')
CG_HOOKS = ((1074112412, OS('ed74:6:ee3af96091c4b93c'), 'cg_default', 'jmp'),)
EQ_HOOKS = ((1074096952, OS('56738:8:6c8d43fac44c7d57'), '4eb9{eq_out}6008'), (1074117228, OS('5b66c:18:fc45f53713bfff5b'), '4eb9{eq_psave}4e714e714e714e714e714e71'), (1074116828, OS('5b4dc:10:d699790d63f3e94f'), '4eb9{eq_pload}4e714e71'), (1074791740, OS('10013c:4:3f0ce4ee07df7091'), '{eq_draw}'), (1074791792, OS('100170:4:d87373f4858d92dd'), '{eq_enc}'), (1074791888, OS('1001d0:4:6208124616d85f6b'), '{eq_enc_th}'))
ARP_HOOKS = ((1073848772, OS('19dc4:6:e210f04db18e1fcd'), '4eb9{arpx_rate_d3}'), (1073861214, OS('19dc4:6:e210f04db18e1fcd'), '4eb9{arpx_rate_d2}'), (1073927296, OS('26aa0:6:10552f30e94896a1'), '4ef9{arpx_menu_tail}'), (1074104310, OS('582aa:6:9251c79281ef7303'), '4eb9{arp_copy}'), (1074105896, OS('58a28:10:223faff42265b397'), '4eb9{arpx_filter_hook}4e714e71'), (1074272520, OS('81508:6:ef9f4fc59d1cd8f0'), '4eb9{arpx_post_on}'), (1074115760, OS('5b0b0:6:ee28f31fe8e35208'), '4eb9{arpx_hdr_hook}'))
LN_HOOKS = ((1073862870, OS('1d4d6:6:4cd7762cbe70f171'), '4eb9{ln_text}'),)
FX_HOOKS = ((1074108446, OS('5941e:6:c81195dd9742f03a'), '4eb9{fx_early}'), (1074096086, OS('563d6:10:9ae37e56f30c7a1d'), 'a93c00000020a1c0a3c0'), (1074096540, OS('5659c:6:72ecd2e422119f8a'), '4eb9{fx_dly}'), (1074096684, OS('5662c:6:9bf530a055c2ee42'), '4eb9{fx_rev}'), (1074096694, OS('56636:12:6aefa79954163b31'), '4eb9{fx_wb}4e714e714e71'), (1074098274, OS('56c62:8:8757de8a528b5afa'), '4ef9{vd_a}4e71'), (1074098622, OS('56dbe:6:cd5a8e68e8cb5310'), '4ef9{vd_b}'), (1074338980, OS('918a4:6:51a2dc82595bc7b7'), '4ef9{tm_rnd}'), (1074339072, OS('91900:6:6a5743089ba92118'), '4eb9{tm_quant}'), (1074652822, OS('de296:6:9a4c07f7429f84d9'), '41f9{tm_fmt}'), (1074654592, OS('de980:6:8c8423c914e4144b'), '223c{tm_draw}'))
SCL_HOOKS = ((1073936434, OS('2f432:6:ba395f74417fb664'), '4ef9{scl_mode}'),)

def own_md():
    return () + OWN_T9 + OWN_T8
OWN_ORDER = ('909BD', '808BD', 'RUMBL', '909', '606', '808', 'METL2', 'BIAS', 'ACID', 'GROWL', 'MACRO', 'VACF', 'XMOD', 'DX', 'ATMOS', 'SMP', 'GRAN', 'WAVE', 'EMPTY', 'MIDI', 'UBSAW', '707')
OWN_ICONS = {'ACID': 'bass', 'GROWL': 'bass', 'ATMOS': 'drone', 'SMP': 'bars', 'GRAN': 'bars', 'WAVE': 'bars', 'EMPTY': 'empty', 'MIDI': 'midi'}
OWN_STOCK_IMAGE = {'606': 3}

def own_order():
    made = ['MACRO', 'ACID'] + [m['name'] for m in own_md()] + [m['name'] for m in own_xb() + tuple(NW)]
    return [n for n in OWN_ORDER if n in made] + [n for n in made if n not in OWN_ORDER]
OWN_BOOT2 = 4096
EXTRAS = {'MACRO': (('Attack', 'ATK', 0), ('Env Color', 'ENVC', 0), ('Lofi Bits', 'BITS', 0), ('Lofi Rate', 'RATE', 0)), 'ACID': (('Slide Time', 'SLID', 0), ('Filter FM', 'FFM', 0), ('Muffler', 'MUFF', 0), ('Accent', 'ACC', 0)), '909BD': (('Accent', 'ACC', 0), ('Tune Decay', 'TDEC', 0), ('Click', 'CLIK', 0), ('Tone', 'TONE', 0)), '909TM': (('Drive', 'DRV', 0), ('Tune Range', 'TRNG', 0), ('Crush', 'CRSH', 0), ('Drive Tone', 'TONE', 0)), '909RC': (('Drive', 'DRV', 0), ('Clap Tail', 'TAIL', 0), ('Crush', 'CRSH', 0), ('Drive Tone', 'TONE', 0)), '909': (('Accent', 'ACC', 0), ('Range/ Tail', 'TAIL', 0), ('Drift', 'DRFT', 0), ('Tone', 'TONE', 0)), '808BD': (('Drift', 'DRFT', 0), ('Tail', 'TAIL', 0), ('Click', 'CLIK', 0), None), '808HH': (('Metal Tune', 'TUNE', 0), ('Drive', 'DRV', 0), ('Open Closed Filter', 'FILT', 0), ('Accent Level', 'ACC', 0)), '808CY': (('Metal Tune', 'TUNE', 0), ('Drive', 'DRV', 0), ('Decay Curve', 'CURV', 0), ('Accent Level', 'ACC', 0)), '808': (('Metal Tune', 'TUNE', 0), ('Drift', 'DRFT', 0), ('Filter/ Curve', 'FCRV', 0), ('Accent Level', 'ACC', 0)), 'UBSAW': (('Low Cut', 'LCUT', 0), ('Drift', 'DRFT', 0), None, None), '606': (('Drift', 'DRFT', 0), ('Long Decay', 'LONG', 0), ('Sweep', 'SWP', 0), ('Accent Level', 'ACC', 0)), 'SMP': (('Fine', 'FINE', 0), ('Attack', 'ATK', 0), ('Loop Start', 'LPST', 0), ('Drive', 'DRV', 0)), 'GRAN': (('Spread', 'SPRD', 0), ('Window', 'WIN', 0), ('Scan', 'SCAN', 0), ('Reverse', 'REV', 0)), 'WAVE': (('Sub', 'SUB', 0), ('Detune', 'DET', 0), ('Crush', 'CRSH', 0), ('Drive', 'DRV', 0)), 'RUMBL': (('Sweep', 'SWP', 0), ('Sweep Time', 'STIM', 0), ('Rumble Level', 'RLVL', 0), ('Tail Pitch', 'TPIT', 0)), 'VACF': (('Sync', 'SYNC', 0), ('Detune', 'DET', 0), ('Sub', 'SUB', 0), ('Drive', 'DRV', 0)), 'METL2': (('Dent', 'DENT', 0), ('Scrape', 'SCRP', 0), ('Hi Damp', 'HDMP', 0), ('Drive', 'DRV', 0)), 'XMOD': (('Car Wave', 'CWAV', 0), ('Mod Env', 'MENV', 0), ('Detune', 'DET', 0), ('Crush', 'CRSH', 0)), 'GROWL': (('Sub Level', 'SUB', 0), ('Attack', 'ATK', 0), ('Noise', 'NOIS', 0), ('Drive', 'DRV', 0)), 'ATMOS': (('Swell', 'SWEL', 0), ('Air', 'AIR', 0), ('Wobble', 'WOBL', 0), ('Width', 'WIDE', 0)), 'DX': (('Feedback', 'FB', 0), ('Op6 Ratio', 'OP6R', 0), ('Vel Sens', 'VELS', 0), ('Detune', 'DET', 0)), 'BIAS': (('Liquid', 'LIQ', 0), ('Liq Time', 'LQTM', 0), ('Strike', 'STRK', 0), ('Drive', 'DRV', 0)), '707': (('Drift', 'DRFT', 0), ('Long Decay', 'LONG', 0), None, ('Accent Level', 'ACC', 0)), 'MIDI': (('CC A Number', 'CCA#', 0), ('CC B Number', 'CCB#', 0), ('CC C Number', 'CCC#', 0), ('CC D Number', 'CCD#', 0))}
MIDI_CC = (74, 71, 1, 10)
MO_HOOKS = ((1074307332, OS('89d04:6:a367bcffea43739b'), 'mo_hook', 'jsr'),)
REL = False

def compile_gov(pay):
    with tempfile.TemporaryDirectory() as d:
        tmp = pathlib.Path(d)
        obj, elf, out = (tmp / 'gov.o', tmp / 'gov.elf', tmp / 'gov.bin')
        defs = ['-DNO_ENGINES', f'-DIDLE_THR={gs.IDLE_THR}', f'-DIDLE_BLOCKS={gs.IDLE_BLOCKS}'] + [f'-DGOV_{k.upper()}={v}' for k, v in gs.GOV.items()]
        gx.run([gx.CROSS + 'gcc', *gx.CFLAGS, *defs, '-c', str(gx.SRC / 'bridge_engines.c'), '-o', str(obj)])
        (tmp / 'link.ld').write_text(f'SECTIONS\n{{{{\n  .bridge {gs.DST_BRIDGE:#x} : {{{{ *(.text*) . = ALIGN(4); *(.rodata*) }}}}\n  .bridge_data {gs.DST_BRIDGE + 4096:#x} (NOLOAD) : {{{{ *(.data*) *(.bss*) *(COMMON) }}}}\n  /DISCARD/ : {{{{ *(.comment) *(.note*) *(.eh_frame*) }}}}\n}}}}\n'.replace('{{', '{').replace('}}', '}'))
        gx.run([gx.CROSS + 'ld', '-T', str(tmp / 'link.ld'), '-o', str(elf), str(obj)])
        gx.run([gx.CROSS + 'objcopy', '-O', 'binary', '-j', '.bridge', str(elf), str(out)])
        blob = out.read_bytes()
        syms = {p_[-1]: int(p_[0], 16) for p_ in (l.split() for l in gx.run([gx.CROSS + 'nm', str(elf)]).splitlines()) if len(p_) == 3}
    if len(blob) > 4096 or max(syms.values()) >= pay + gms.gov_asm.X_CODE:
        raise SystemExit('!! régulateur trop grand')
    return (blob, syms)
LN_KNOBS = (('LN_XR', 'XMOD', 1), ('LN_VW', 'VACF', 3), ('LN_XW', 'XMOD', 2), ('LN_XA', 'XMOD', 3), ('LN_MS', 'METL2', 0), ('LN_AT', 'ATMOS', 1), ('LN_S0', 'DX', 1), ('LN_S1', 'DX', 2), ('LN_S2', '606', 4), ('LN_S3', '606', 0), ('LN_S4', '808', 0))
LN_EXTRAS = (('LN_XC', 'XMOD', 0), ('LN_M0', 'MIDI', 0), ('LN_M1', 'MIDI', 1), ('LN_M2', 'MIDI', 2), ('LN_M3', 'MIDI', 3))

def cg_defs(m, order):
    names = STOCK_NAMES + tuple(order)
    missing = [n for n in names if n not in CHARGES]
    ms = json.loads((gs.DEV / '12-mod-settings.json').read_text(encoding='utf-8'))
    return dict(m, defs=tuple(m.get('defs', ())) + (f'CG_N={len(names)}', f'CG_BASE={BASE_LOAD}', f'CG_USB={USB_LOAD}', 'CG_CHARGES=' + ','.join((str(CHARGES[n]) for n in names)), f"CG_EMPTY={len(STOCK_NAMES) + order.index('EMPTY')}", f"PAGE_H={ms['symbols']['page_h']}") + tuple((f'ML_{k}={getattr(machine_list, k)}' for k in ('ROWS', 'Y0', 'DY', 'X_NAME', 'X_ARROW'))))

def build_own(img, repo, md_syx=None, md_data=None, new=NW, hot=None):
    sram = any((m['id'] == 'empty' for m in new))
    if sram:
        (_MD.clear(), _HI.clear(), gac._ACID.clear(), gms._MACRO.clear())
        with sc.keep_elfs(gx) as elfs:
            return _build_own(img, repo, md_syx, md_data, new, elfs, hot)
    return _build_own(img, repo, md_syx, md_data, new, None, hot)

def _build_own(img, repo, md_syx, md_data, new, elfs, hot):
    pay = gs.PAY_ALONE
    gs.set_base(pay)
    blob, syms, end = compile_md(md_syx, pay, True, True, False)
    recipes = []
    md = [dict(m, label=m['name'], update=syms[m['update']], render=syms[render_of(m)]) for m in OWN_T9 + OWN_T8]
    kx = ()
    xbm = own_xb()
    order = own_order()
    rank = {nm: i for i, nm in enumerate(order)}
    macro_shape = 76 + 5 * rank['MACRO'] + 1
    shape_b = 0
    xnum, x = ({}, 76 + 5 * len(order))
    for nm in order:
        for j, d in enumerate(EXTRAS.get(nm, ())):
            if d:
                xnum[nm, j] = x
                x += 1
    lists = {k: v for k, v in (*(('MC_RELEASE', 1),), *((('MO_DEF', ','.join(map(str, MIDI_CC))),) if 'MIDI' in rank else ()), ('LN_606', 76 + 5 * rank['606'] + 1 if '606' in rank else 0), ('LN_909', 76 + 5 * rank['909'] + 1 if '909' in rank else 0), ('LN_707', 76 + 5 * rank['707'] + 1 if '707' in rank else 0), ('LN_UB', 76 + 5 * rank['UBSAW'] + 2 if 'UBSAW' in rank else 0), ('LN_SM', 76 + 5 * rank['SMP'] + 2 if 'SMP' in rank else 0), ('LN_DX', 76 + 5 * rank['DX'] if 'DX' in rank else 0), ('LN_DA', 76 + 5 * rank['DX'] + 3 if 'DX' in rank else 0), *((k, 76 + 5 * rank[nm] + j if nm in rank else 0) for k, nm, j in LN_KNOBS), *((k, xnum.get((nm, j), 0)) for k, nm, j in LN_EXTRAS))}
    sv_d = [76 + 5 * rank[nm] + j if nm in rank else -1 for nm, j in (('SMP', 0), ('SMP', 1), ('GRAN', 0), ('GRAN', 3), ('GRAN', 2))] + [xnum.get(('GRAN', 2), -1)] + [76 + 5 * rank['WAVE'] + j if 'WAVE' in rank else -1 for j in range(4)]
    new = tuple((dict(m, defs=tuple(m.get('defs', ())) + tuple((f'{k}_MACHINE={6 + rank[k]}' for k in ('SMP', 'GRAN', 'WAVE') if k in rank)) + (('MIDI_TICK',) if 'MIDI' in rank else ()) + tuple((f'SV_D{i}={d}' for i, d in enumerate(sv_d)))) if m['id'] == 'smp' else dict(m, defs=tuple(m.get('defs', ())) + tuple((f'{k.upper()}={syms[k]:#x}' for k in PERC_KEEP))) if m['id'] == '606' else cg_defs(m, order) if m['id'] == 'empty' else dict(m, defs=tuple(m.get('defs', ())) + (f"MIDI_MACH={6 + rank['MIDI']}", 'MO_DEF=' + ','.join(map(str, MIDI_CC)))) if m['id'] == 'midi' else m for m in new))
    hblob, hsyms, hend = compile_hi(pay, macro_shape, shape_b, kx + new, lists, OWN_HI_AT, bool(xbm))
    sc.SC_TAB, sc.SC_END = (sc.SC_TAB0, sc.SC_END0)
    mblob, msyms, mend = gms.compile_macro(repo, pay)
    acid_ = gac.acid_part(pay)
    machines = [dict(gm.MACHINE, label='MACRO', update=msyms['macro_update'], render=msyms['macro_render']), acid_['machine']] + [dict(m, label=m.get('disp', m['name']), update=hsyms[m['update']], render=hsyms[m['render']]) for m in kx] + md + [dict(m, label=m.get('disp', m['name']), update=hsyms[m['update']], render=hsyms[m['render']]) for m in xbm + tuple(new)]
    machines = [dict(m, image=OWN_STOCK_IMAGE.get(m['name'], m['image'])) for m in machines]
    machines = [dict(m, image=(m['image'], hsyms['mi_icons'] + machine_icons.DESC * machine_icons.index(OWN_ICONS[m['name']]))) if m['name'] in OWN_ICONS else m for m in machines]
    machines.sort(key=lambda m: rank[m['name']])
    sc_rep = None
    if elfs:
        sc_blob, sc_rep = sc.build(machines, elfs, gx.CROSS, hot)
        machines = [dict(m, ddr_update=m['update'], ddr_render=m['render'], update=sc.stub_of(i, 0), render=sc.stub_of(i, 1)) for i, m in enumerate(machines)]
    gblob, gsyms = compile_gov(pay)
    gov = {k: f'{v:#x}' for k, v in gsyms.items() if k.startswith('gov_') or k in ('audio_end', 'voice_gate', 'voice_after')}
    bridge = dict(bridge=gblob, hot=[], syms=gsyms, gov=gov, extra=[])
    parts = [{'dest': f'{pay + gm_at:#x}', 'hex': b_.hex()} for gm_at, b_ in ((gms.MACRO_AT, mblob),)] + [{'dest': f"{acid_['at']:#x}", 'hex': acid_['blob'].hex()}, {'dest': f'{pay + MD_AT:#x}', 'hex': blob.hex()}, {'dest': f'{pay + OWN_HI_AT:#x}', 'hex': hblob.hex()}] + ([{'dest': f'{sc.SC_TAB:#x}', 'hex': sc_blob.hex()}] if elfs else [])
    ui = {'MACRO': {1: (hsyms['macro_state_at'], hsyms['macro_state_connect'])}}
    for m in new:
        for slot, (a_, c_) in m.get('ui', {}).items():
            ui.setdefault(m['name'], {})[slot] = (hsyms[a_], hsyms[c_])
    ln = (hsyms['ln_state_at'], hsyms['ln_state_connect'])
    for nm, slot in (('606', 1), ('909', 1), ('707', 1), ('UBSAW', 2), ('SMP', 2), ('DX', 0), ('DX', 3), *((nm, j) for _, nm, j in LN_KNOBS), *((nm, 10 + j) for _, nm, j in LN_EXTRAS)):
        if nm in rank:
            ui.setdefault(nm, {})[slot] = ln
    if 'SMP' in rank:
        sf = (hsyms['sf_state_at'], hsyms['sf_state_connect'])
        ui.setdefault('SMP', {}).update({0: sf, 1: sf})
    xd = [(m['name'], EXTRAS[m['name']]) for m in machines if m.get('name') in EXTRAS]
    (c1, e1), (c2, e2) = sc.CHORD_BANKS
    own = dict(machines=machines, bridge=bridge, end=end, xdesc=xd, boot2=(pay + OWN_BOOT2, pay + gs.OWN_STUBS), parts=parts, boot2_defs=() + ((f'-DCHORD_KEEP_AT={sc.CHORD_AT:#x}', f'-DCHORD_SRC1={c1:#x}', f'-DCHORD_LONGS1={(e1 - c1) // 4}', f'-DCHORD_SRC2={c2:#x}', f'-DCHORD_LONGS2={(e2 - c2) // 4}') if elfs else ()), ui=ui, high_end=sc.SC_TAB + len(sc_blob) if elfs else hend, chord_at=sc.CHORD_AT if elfs else None)
    out, ndesc = gs.build_tweak(img, None, [], own=own)
    if xd:
        out['xdesc'] = gs.XDESC
    if img[TURN_AT - gs.BASE:TURN_AT - gs.BASE + 6].hex() != TURN_OLD:
        raise SystemExit(f'!! {TURN_AT:#x} : {TURN_OLD} attendu')
    smp = []
    if new:
        va, old = SMP_LIST
        if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
            raise SystemExit(f'!! {va:#x} : liste des commandes du Cycles attendue')
        for va, old, sym, form in SMP_HOOKS + (SMP_BROWSER + SMP_SCREEN if any((m['id'] == 'smp' for m in new)) else ()):
            if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
                raise SystemExit(f'!! {va:#x} : {old} attendu')
            new_ = {'jmp': '4ef9', 'ptr': '', 'jmpnop': '4ef9', 'jsr': '4eb9', 'pea': '4879', 'jsrbra': '4eb9', 'jsrbra12': '4eb9'}[form] + f'{hsyms[sym]:08x}' + {'jmpnop': '4e71', 'jsrbra': '600a', 'jsrbra12': '6012'}.get(form, '')
            smp.append({'off': va - gs.BASE, 'old': old, 'new': new_})
    if any((m['id'] == 'empty' for m in new)):
        for va, old, sym, form in CG_HOOKS:
            if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
                raise SystemExit(f'!! {va:#x} : {old} attendu')
            smp.append({'off': va - gs.BASE, 'old': old, 'new': '4ef9' + f'{hsyms[sym]:08x}'})
        for va, old, sym, form in MO_HOOKS if any((m['id'] == 'midi' for m in new)) else ():
            if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
                raise SystemExit(f'!! {va:#x} : {old} attendu')
            smp.append({'off': va - gs.BASE, 'old': old, 'new': '4eb9' + f'{hsyms[sym]:08x}'})
        for va, old, new_ in EQ_HOOKS + FX_HOOKS + ARP_HOOKS + SCL_HOOKS:
            if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
                raise SystemExit(f'!! {va:#x} : {old} attendu')
            new_ = new_.format(**{k: f'{v:08x}' for k, v in hsyms.items()})
            smp.append({'off': va - gs.BASE, 'old': old[:len(new_)], 'new': new_})
    for va, old, new_ in LN_HOOKS:
        if img[va - gs.BASE:va - gs.BASE + len(old) // 2].hex() != old:
            raise SystemExit(f'!! {va:#x} : {old} attendu')
        smp.append({'off': va - gs.BASE, 'old': old, 'new': new_.format(**{k: f'{v:08x}' for k, v in hsyms.items()})})
    turn = [] if xbm else []
    out['writes'] = sorted(out['writes'] + smp + turn, key=lambda x: x['off'])
    for a_, b_ in zip(out['writes'], out['writes'][1:]):
        if a_['off'] + len(a_['new']) // 2 > b_['off']:
            raise SystemExit(f"!! écritures qui se chevauchent en {gs.BASE + b_['off']:#x}")
    out['append']['parts'] += recipes
    out = gms.gov_asm.add_to(out)
    rt = gms.build.payload_runtime(out, img, None)
    packed = len(gms.aplib_grow.pack(rt))
    at = int(out['append']['at'], 16)
    out['append']['stored'] = packed
    first = 6
    names = [m['label'] for m in machines]
    which = ', '.join((f'{n} (machine {first + i + 1})' for i, n in enumerate(names)))
    tid = 'rel' + '-macro-acid' + ''.join(('-' + m['id'] for m in kx)) + '-t9-t8' + ('-xb' if xbm else '') + ''.join(('-' + m['id'] for m in new))
    out.update({'id': tid, 'order': 24, 'machine_order': [m['name'] for m in machines], 'name': 'Version publique : ' + ', '.join(names), 'description': ['Version publique Modded Cycles Techno Edition (demande de m_reilly, 05/11/2026, notes/112) : ' + which + '.', 'MACRO compilé comme 25-macro.json ; ' + gac.acid_line() + ' Batteries 909BD, 808BD, 909 (avec un SD), 606, 808 compilées avec -DMC_RELEASE : Accent et Drift à la place de Drive, Grit et Crush (xrel.h).', 'Les nouvelles machines'] + ['dans tools/machines/ (MIT). Régulateur de charge de bridge_engines.c seul (-DNO_ENGINES), puis en', 'assembleur (gov_asm). Charge utile compressée (aPLib). Généré par tools/gen_machines.py --own.', gms.gov_asm.NOTE] + (["EMPTY sur les 6 pistes d'un kit neuf (0x4005a79c -> cg_default) et budget de CPU de l'écran MACHINES (tools/machines/empty/cpu_grey.c, appelé par machine-click, ligne CPU Lim ; notes/100).", 'EQ master DJ 3 bandes sur le mix (tools/machines/empty/master_eq.c, notes/101) : étage de sortie 0x40056b38, page des paramètres (dessin, potards), projet (+50..+56 du bloc de réglages) ; couche de GATE de machine-click, NRPN 1:63..1:65 par smp_nrpn.'] if any((m['id'] == 'empty' for m in new)) else []), 'status': 'experimental', 'conflicts': sorted((set() | {'model-tg-st', 'lfo-plus', 'arp'} | own_ids()) - {tid})})
    own_mm = OWN_T9 + OWN_T8
    sy = {k: f'{msyms[n]:#x}' for k, n in (('macro_update', 'macro_update'), ('macro_render', 'macro_render'), ('braids_render', gm.BRAIDS_RENDER))}
    sy.update({k: f"{acid_['syms'][k]:#x}" for k in ('acid_update', 'acid_render', 'trk')})
    sy.update({k: f'{syms[k]:#x}' for k in [m['update'] for m in own_mm] + list(dict.fromkeys((render_of(m) for m in own_mm))) + list(PERC_KEEP)})
    sy.update({k: f'{v:#x}' for k, v in hsyms.items() if k.startswith(('macro_', 'ui_')) or any((k.startswith(m['update'].split('_')[0] + '_') for m in kx + new)) or k.startswith(('sv_', 'nv_', 'sf_', 'mi_', 'cg_', 'eq_', 'sc_', 'fx_', 'fxi_', 'vd_', 'mo_', 'ln_fmt_m0', 'ln_fmt_m1', 'ln_fmt_m2', 'ln_fmt_m3', 'tm_', 'arp', 'scl_'))})
    if new:
        sy.update({k: f'{hsyms[k]:#x}' for k in [h[2] for h in SMP_HOOKS] + SMP_SYMS})
    out['symbols'] = sy
    if sc_rep is not None:
        out['sram_cache'] = dict(table=f'{sc.SC_TAB:#x}', chord_at=f'{sc.CHORD_AT:#x}', machines=[dict(name=m['name'], update=f"{m['ddr_update']:#x}", render=f"{m['ddr_render']:#x}", stubs=[f"{m['update']:#x}", f"{m['render']:#x}"], **sc_rep[m['name']]) for m in machines])
    return (out, dict(n=len(names), size=len(rt), packed=packed, end=at + packed, md=len(blob), hi=len(hblob), ndesc=ndesc, sram=sc_rep))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cycles', required=True, help='model-cycles_OS1.13.syx officiel')
    ap.add_argument('--eurorack', required=True, help=f'clone de {gm.EURORACK_REPO} au commit {gm.EURORACK_COMMIT[:7]}')
    ap.add_argument('--syntakt', help='Syntakt_OS1.42.syx (ou 1.41) officiel : aussi les versions avec ses moteurs')
    ap.add_argument('--only', help='un seul tweak (son id)')
    ap.add_argument('--t9', action='store_true', help='seulement les combinaisons avec les voix de model909 (T9_COMBOS, avec ou sans les 808)')
    ap.add_argument('--check', action='store_true', help='vérifie que les JSON versionnés correspondent')
    ap.add_argument('--own', action='store_true', help='seulement le firmware sans moteur du Syntakt (build_own, NW)')
    ap.add_argument('--release', action='store_true', help='avec --own : la version publique (REL_ORDER, notes/112)')
    args = ap.parse_args()
    img = g7.cycles_main(args.cycles)
    if len(img) != gx.IMAGE_LEN:
        raise SystemExit("!! ce n'est pas le MAIN OS 1.13 officiel")
    repo = pathlib.Path(args.eurorack).resolve()
    gm.check_sources(repo)
    bad = 0
    tweak, info = build_own(img, repo, md_data=None, new=NW)
    tweak = machine_list.add_to(tweak, img)
    text = json.dumps(tweak, indent=1, ensure_ascii=False) + '\n'
    print(f"  {tweak['id']} : {info['n']} machines ajoutées, {len(tweak['writes'])} écritures, charge utile {info['size']} o, compressée en {info['packed']} o, image jusqu'à {info['end']:#x}, {gs.END_LIMIT - info['end']} o libres (bloc haut {info['hi']} o)")
    raise SystemExit(gm.emit(DEV / f"{tweak['order']}-{tweak['id']}.json", text, args.check))
if __name__ == '__main__':
    main()
