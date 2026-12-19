/* linker.ld — ubkk.bin 固定加载于 0x9E000000（DDR 空闲区）
 * 上限 0x9E700000（wp-kernel 加载点），见 RE地图/移植方案 */
OUTPUT_FORMAT("elf32-tradbigmips")
OUTPUT_ARCH(mips)
ENTRY(ubkk_main)
MEMORY { RAM : ORIGIN = 0x9E000000, LENGTH = 7M }
SECTIONS {
  .text : { KEEP(*(.text.ubkk_main)) *(.text*) *(.rodata*) } > RAM
  ASSERT(DEFINED(ubkk_main), "ubkk_main must exist")
  .MIPS.abiflags : { *(.MIPS.abiflags) } > RAM
  .reginfo : { *(.reginfo) } > RAM
  .init_array : { *(.init_array*) } > RAM
  .fini_array : { *(.fini_array*) } > RAM
  .preinit_array : { *(.preinit_array*) } > RAM
  .data : { *(.data*) *(.sdata*) } > RAM
  .got : { *(.got.plt*) *(.got) } > RAM
  .rel.dyn : { *(.rel.dyn*) *(.rel.*) } > RAM
  .eh_frame : { *(.eh_frame*) } > RAM
  .bss  : { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON); __bss_end = .; } > RAM
  /DISCARD/ : { *(.comment) *(.gnu*) *(.pdr) *(.MIPS.options) }
}
