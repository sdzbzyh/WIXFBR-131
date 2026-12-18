/* vacall.h — 厂商 U-Boot 函数直呼桩（RE地图 §十五/§十六 ABI + 2026-12-18 实机定谳）
 *
 * 实机铁律（2026-12-18 两次首启）：
 *  1) 呼厂商函数必须复刻 P0 黄金态：$gp = go 进入载荷时的厂商 gp（入口处捕获
 *     g_ubkk_vendor_gp），$t9 = 入口地址。P0 首呼（gp 未被编译器挪用）印出并
 *     正常返回；P1 起编译器把 $gp 挪作暂存器 → 厂商流程 gp 相对取数取到垃圾
 *     → jalr 跳飞 → 暖复位。故所有桩在 jalr 前恢复 $gp = 厂商 gp。
 *  2) 厂商中段入口的尾流程会读 0x10($sp)/0x18($sp) 一带的 .cprestore 槽
 *     （o32 约定），桩帧在这些槽位再放一份厂商 gp。
 *  3) 厂商中段流程把 s0-s7/fp 当自己的寄存器用（无序言即无保存义务），
 *     桩必须全量保存/还原我方 s0-s7/fp/ra。
 *  4) o32 变参约定：0..12($sp) = a0-a3 暂存区（callee 可写），16($sp)=第5参，
 *     20($sp)=第6参。vacall6 的 a4/a5 按此放置（会覆盖 0x10($sp) 的 gp 副本，
 *     无碍——真正起作用的是寄存器 $28）。
 *
 * 帧布局（0x80）：0x00-0x0c 变参暂存｜0x10 a4/厂商gp副本｜0x14 a5/我方gp
 *   ｜0x18 厂商gp副本｜0x1c 我方ra｜0x20-0x3c s0-s7｜0x48 我方fp｜其余厂商可写。
 */
#ifndef VACALL_H
#define VACALL_H

typedef unsigned int u32;
typedef int s32;

/* 入口捕获的厂商 gp（= go 进入载荷时刻 $28；P0 黄金态核心） */
extern u32 g_ubkk_vendor_gp;

#define VACALL_CLOBBERS "$1","$2","$3","$4","$5","$6","$7","$8","$9","$10", \
    "$11","$12","$13","$14","$15","$24","$25","$28","$31","hi","lo","memory"

/* 公共骨架：建帧→存 ra/fp/s0-s7/我方gp→置 gp=厂商gp（寄存器+两处槽位）→呼→还原 */
#define VACALL_PROLOGUE \
    "addiu $sp, $sp, -0x80\n\t" \
    "sw $31, 0x1c($sp)\n\t" \
    "sw $30, 0x48($sp)\n\t" \
    "sw $16, 0x20($sp)\n\t" \
    "sw $17, 0x24($sp)\n\t" \
    "sw $18, 0x28($sp)\n\t" \
    "sw $19, 0x2c($sp)\n\t" \
    "sw $20, 0x30($sp)\n\t" \
    "sw $21, 0x34($sp)\n\t" \
    "sw $22, 0x38($sp)\n\t" \
    "sw $23, 0x3c($sp)\n\t" \
    "sw $28, 0x14($sp)\n\t" \
    "lui $1, %%hi(g_ubkk_vendor_gp)\n\t" \
    "lw $28, %%lo(g_ubkk_vendor_gp)($1)\n\t" \
    "sw $28, 0x10($sp)\n\t" \
    "sw $28, 0x18($sp)\n\t"

#define VACALL_EPILOGUE \
    "lw $28, 0x14($sp)\n\t" \
    "lw $31, 0x1c($sp)\n\t" \
    "lw $30, 0x48($sp)\n\t" \
    "lw $16, 0x20($sp)\n\t" \
    "lw $17, 0x24($sp)\n\t" \
    "lw $18, 0x28($sp)\n\t" \
    "lw $19, 0x2c($sp)\n\t" \
    "lw $20, 0x30($sp)\n\t" \
    "lw $21, 0x34($sp)\n\t" \
    "lw $22, 0x38($sp)\n\t" \
    "lw $23, 0x3c($sp)\n\t" \
    "addiu $sp, $sp, 0x80\n\t" \
    "move %[ret], $2"

static inline int vacall0(const void *fn) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
        : [ret]"=r"(ret) : [fn]"r"(fn) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall1(const void *fn, int a0) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
        : [ret]"=r"(ret) : [fn]"r"(fn), [a0]"r"(a0) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall2(const void *fn, int a0, int a1) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall3(const void *fn, int a0, int a1, int a2) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1), [a2]"r"(a2) : VACALL_CLOBBERS);
    return ret;
}

static inline int vacall4(const void *fn, int a0, int a1, int a2, int a3) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "move $7, %[a3]\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
        : [ret]"=r"(ret)
        : [fn]"r"(fn), [a0]"r"(a0), [a1]"r"(a1), [a2]"r"(a2), [a3]"r"(a3)
        : VACALL_CLOBBERS);
    return ret;
}

/* 6 参：a4/a5 走栈 16($sp)/20($sp)（o32 第5/6参位；会覆盖 0x10($sp) 的 gp 副本，
 * 无碍——gp 生效值在寄存器 $28，厂商尾流程的槽位读取在黄金态下并不在关键路径上） */
static inline int vacall6(const void *fn, int a0, int a1, int a2, int a3, int a4, int a5) {
    int ret;
    asm volatile(
        VACALL_PROLOGUE
        "move $25, %[fn]\n\t"
        "move $4, %[a0]\n\t"
        "move $5, %[a1]\n\t"
        "move $6, %[a2]\n\t"
        "move $7, %[a3]\n\t"
        "sw %[a4], 0x10($sp)\n\t"
        "sw %[a5], 0x14($sp)\n\t"
        "jalr $25\n\t"
        "nop\n\t"
        VACALL_EPILOGUE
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
