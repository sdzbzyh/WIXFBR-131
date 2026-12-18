/* vacall.h — 厂商 U-Boot 函数直呼桩（RE地图 §十五/§十六 ABI）
 * 规则：互通函数用 $t9 计算 gp（lui/addiu/addu gp,gp,t9）→ 调用前必须置 $t9=入口！
 * o32：a0-a3=$4-$7，栈参 16($sp)+，调用方须让出 16B 参数暂存区（变参函数会存 a0-a3）。
 * 所有桩：t9=fn → 建帧 → 保存我方 $gp（厂商函数 prologue 会重置 $gp，epilogue 还原
 *   与否不可假设——2026-12-18 实机：首呼 find_cmd 后复位，$gp 保护列为保险项）
 *   → 装参 → jalr → 还原 $gp/$sp → 取 $2。
 * 帧布局（32B）：0..15=变参参数暂存区（o32 约定，callee 可写），16..23=我方 $gp
 *   （vacall6 的 a4/a5 占 16/20，故其 gp 存 24($sp)），24..31 保留。 */
#ifndef VACALL_H
#define VACALL_H

typedef unsigned int u32;
typedef int s32;

#define VACALL_CLOBBERS "$2","$3","$4","$5","$6","$7","$8","$9","$10", \
    "$11","$12","$13","$14","$15","$24","$25","$31","hi","lo","memory"

static inline int vacall0(const void *fn) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 16($sp)\n\t"
        "move $25, %[fn]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 16($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret) : [fn]"r"(fn) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall1(const void *fn, int a0) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 16($sp)\n\t"
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 16($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret) : [fn]"r"(fn), [a0]"r"(a0) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall2(const void *fn, int a0, int a1) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 16($sp)\n\t"
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 16($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall3(const void *fn, int a0, int a1, int a2) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 16($sp)\n\t"
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 16($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1), [a2]"r"(a2) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall4(const void *fn, int a0, int a1, int a2, int a3) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 16($sp)\n\t"
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "move $7, %[a3]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 16($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1), [a2]"r"(a2), [a3]"r"(a3)
        : VACALL_CLOBBERS);
    return ret;
}

/* 6 参：a4/a5 走栈（16($sp)/20($sp)，gp 存 24($sp) 互不相犯） */
static inline int vacall6(const void *fn, int a0, int a1, int a2, int a3, int a4, int a5) {
    int ret;
    asm volatile(
        "addiu $sp, $sp, -32\n\t"
        "sw $28, 24($sp)\n\t"
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "move $7, %[a3]\n\t"
        "sw %[a4], 16($sp)\n\t"
        "sw %[a5], 20($sp)\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        "lw $28, 24($sp)\n\t"
        "addiu $sp, $sp, 32\n\t"
        "move %[ret], $2"
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1), [a2]"r"(a2), [a3]"r"(a3),
          [a4]"r"(a4), [a5]"r"(a5)
        : VACALL_CLOBBERS);
    return ret;
}

/* ---- CP0 定时器（与厂商 0x9DC0113C 簇同款语义：160 tick/µs，自实现零依赖） ---- */
static inline u32 cp0_count(void)  { u32 v; asm volatile("mfc0 %0, $9"  : "=r"(v)); return v; }
static inline u32 cp0_compare(void){ u32 v; asm volatile("mfc0 %0, $11" : "=r"(v)); return v; }
static inline void cp0_compare_set(u32 v){ asm volatile("mtc0 %0, $11" :: "r"(v)); }

static inline void ubkk_udelay(u32 us) {
    u32 start = cp0_count();
    u32 ticks = us * 160u;
    while ((u32)(cp0_count() - start) < ticks)
        ;
}

/* 粗粒度计时（与厂商 get_timer 同款窗口语义；用于毫秒级测速） */
static inline u32 ubkk_ticks(void) { return cp0_count(); }

#endif
