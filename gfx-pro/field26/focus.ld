PHDRS { app PT_LOAD FLAGS(5); state PT_LOAD FLAGS(6); }
SECTIONS {
 .text 0xff0000 : { *(.text*) *(.rodata*) } :app
 ASSERT(. <= 0xffc000, "AF5 code capacity")
 .data 0xffc000 : { *(.data*) } :state
 .bss (NOLOAD) : { *(.bss*) *(COMMON) } :state
 ASSERT(. <= 0x1000000, "AF5 state capacity")
 /DISCARD/ : { *(.ARM.exidx*) *(.comment*) *(.note*) }
}
