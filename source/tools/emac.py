import os, re, shutil, subprocess
from unicorn import UC_HOOK_CODE
from unicorn import m68k_const as mk
REG = {f'%d{i}': getattr(mk, f'UC_M68K_REG_D{i}') for i in range(8)}
REG.update({f'%a{i}': getattr(mk, f'UC_M68K_REG_A{i}') for i in range(8)})
REG['%fp'] = mk.UC_M68K_REG_A6
REG['%sp'] = mk.UC_M68K_REG_A7
CROSS = os.environ.get('M68K_CROSS') or next((c for c in ('m68k-linux-gnu-', 'm68k-elf-') if shutil.which(c + 'objdump')), 'm68k-linux-gnu-')
