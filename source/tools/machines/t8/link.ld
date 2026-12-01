SECTIONS { . = 0x43100000; .text : { *(.text.tr808_*) *(.text*) } .rodata : { *(.rodata*) } . = ALIGN(16); .data : { *(.data*) } .bss : { *(.bss*) *(COMMON) } /DISCARD/ : { *(.comment) } }
