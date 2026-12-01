/* Filtre par piste (notes/47), dans quinze masques de sprites 35x35 libérés (tools/sprites.py, gardé : 0x4014a660).
 * Chaque masque fait 280 o et n'est pas contigu au suivant (l'image du sprite est entre les deux) : une section par
 * masque, appels absolus de l'une à l'autre. L'état (.data) est écrit dans l'image avec ses valeurs de départ : ces
 * zones ne sont pas remises à zéro au démarrage. tools/gen_track_filter.py vérifie que chaque section tient. */
SECTIONS
{
  .tf_post  0x4014ab5c : { *(.text.post) *(.text.att_set) }
  .tf_track 0x4014b85c : { *(.text.track) *(.text.att) }
  .tf_kern  0x4014d74c : { *(.text.kern) }
  .tf_coef1 0x401542f8 : { *(.text.coef1) }
  .tf_coef2 0x401548b4 : { *(.text.coef2) }
  .tf_gtab  0x4015b8f8 : { *(.rodata.gtab) }
  .tf_ntab  0x4015f50c : { *(.rodata.ntab) }
  .tf_ktab  0x401601fc : { *(.rodata.ktab) }
  .tf_dtab  0x40160864 : { *(.rodata.dtab) }
  .tf_kst   0x40160b6c : { *(.data.kst) }
  .tf_cst   0x40160e6c : { *(.data.cst) . = ALIGN(4); *(.rodata.ptab) }
  .tf_knob  0x401625bc : { *(.text.knob) . = ALIGN(2); *(.text.att_ui) }
  .tf_fmt   0x40163fb8 : { *(.text.fmt) *(.text.ins_rat4) }
  .tf_save  0x4016616c : { *(.text.save) *(.rodata.att_s) }
  .tf_load  0x40166760 : { *(.text.load) }
  /* version douce (SOFT) : tables du côté HP, dans deux masques libres */
  .tf_htab  0x40167c50 : { *(.rodata.htab) *(.text.soft) }
  .tf_nhtab 0x401696a0 : { *(.rodata.nhtab) }
  /* effets par piste (SOFT, ins.S, notes/83) : huit masques 48x22 (192 o) ; RAT (notes/102) en quatre morceaux dans les
     restes de .ins_rng, .spol, .ins_svf et .tf_fmt */
  .ins_run  0x40172be8 : { *(.text.ins_run) }
  .ins_drv  0x401736c8 : { *(.text.ins_drv) }
  .ins_crs  0x40177f28 : { *(.text.ins_crs) }
  .ins_fld  0x40178708 : { *(.text.ins_fld) }
  .ins_rng  0x40178fc0 : { *(.text.ins_rng) *(.text.ins_rat) }
  .ins_res  0x401792b0 : { *(.text.ins_res) }
  .ins_svf  0x40179430 : { *(.text.ins_svf) *(.text.ins_rat3) }
  .ins_fmt  0x401795b0 : { *(.text.ins_fmt) . = ALIGN(4); *(.rodata.att) *(.text.att2) }
  .ins_st   0x40179b18 : { *(.data.ins_st) }
  .ins_dst  0x40163a60 : { *(.data.ins_dst) }
  /* LP24 / HP24 (SOFT) : le second étage, trois masques 48x22 (192 o) */
  .tf_kernb 0x4018cbc8 : { *(.text.kernb) }
  .tf_kstb  0x4018d038 : { *(.data.kstb) . = ALIGN(4); *(.data.att) }
  .tf_coef24 0x4018d798 : { *(.text.coef24) }
  /* aiguillage du type de filtre (SOFT) */
  .spol     0x4018b9c8 : { *(.text.spol) *(.text.ins_rat2) }
  /* Attack (SOFT, notes/117) : dans les restes de .tf_track, .ins_fmt, .tf_knob, .tf_save et .tf_kstb */
  .text 0x40190000 : { *(.text) *(.data) *(.bss) *(COMMON) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
