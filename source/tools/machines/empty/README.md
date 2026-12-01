# EMPTY and the CPU budget of the MACHINES screen

Written for Modded Cycles after m_reilly's request of 30/10/2026 (notes/100). MIT, headers of the files.

| File | Does |
|---|---|
| `empty.c` | **EMPTY**, the last machine of the list: no sound (exact zeros), knobs and trigs ignored, ~0 % CPU |
| `cg_hooks.S` | `cg_default`, written as a `jmp` at `0x4005a79c` (the default machine of a track in a new kit): a new project gets EMPTY on all six tracks; "CGX1" and the address of `cg_tab` just before it; the label of the CPU Lim row |
| `master_eq.c`, `eq_hooks.S` | the DJ 3-band EQ on the master output (notes/101): LOW / MID / HIGH on PITCH / DECAY / COLOR while the GATE layer of machine-click is on, its screen, project bytes +50..+56 and NRPN 1:63..1:65; bypassed (exact OS mix, no CPU) when flat; `eq_load` adds its charge to the budget while it runs |
| `cpu_grey.c` | the budget: one fixed charge per machine (`CHARGES` in `tools/gen_machines.py`), filter and insert FX per track, the "allowed" rule, the cursor that skips greyed machines, the dotted rows and load % on the MACHINES screen, the CPU Lim row of the Mods page |

All of them are linked into the payload of the firmware without the Syntakt (`build_own`, machine `EMPTY`).
machine-click (`tools/machines/machine_click/machine_click.c`) finds `cg_tab` through the jump at `0x4005a79c` and
calls it; in a firmware without EMPTY it behaves as before.

Rule: the load is the sum of the six tracks' charges plus their filters and insert FX. A machine is greyed when, put on
the selected track (on all six with TRK held), the load would go over CPU Lim, unless it is not heavier than the load
now (a project already over budget never gets stuck). CPU Lim OFF: nothing is greyed.

Proof: `tools/emu/test_cpu_grey.py` (and `tools/emu/test_machine_click.py` with the budget present).
