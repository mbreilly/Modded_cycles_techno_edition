/* Moniteur de charge (notes/61), dans dix masques de sprites 48x22 libérés (tools/sprites.py, gardé : 0x4014b364).
 * Chaque masque fait 192 o et n'est pas contigu au suivant : une section par masque, sauts et appels absolus de l'une
 * à l'autre. L'état (.data) est écrit dans l'image avec ses valeurs de départ. tools/gen_cpu_monitor.py vérifie que
 * chaque section tient. */
SECTIONS
{
  .cm_isr    0x40152d38 : { *(.text.isr) }
  .cm_cfg    0x401592bc : { *(.text.cfg) }
  .cm_row    0x4015943c : { *(.text.row) }
  .cm_open   0x4015f38c : { *(.text.open) }
  .cm_open2  0x40165fec : { *(.text.open2) }
  .cm_key    0x40168a84 : { *(.text.key) }
  .cm_render 0x40168da4 : { *(.text.render) }
  .cm_bar    0x4016bcd8 : { *(.text.bar) }
  .cm_data   0x4016dab8 : { *(.data.cm) }
  .cm_vt     0x4016fae8 : { *(.data.vt) }
  /* part de chaque piste (29/10/2026) : masques 27x27 libérés (108 o) */
  .cm_vl     0x401629dc : { *(.text.vl) }
  .cm_turn   0x40161880 : { *(.text.turn) }
  .cm_r2l    0x401617a8 : { *(.text.r2l) }
  .cm_r2t    0x40160a94 : { *(.text.r2t) }
  .cm_r2h    0x4015fb6c : { *(.text.r2h) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
