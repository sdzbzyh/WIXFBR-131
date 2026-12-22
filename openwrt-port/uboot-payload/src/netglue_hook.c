/* netglue_hook.c — 收包钩（M2：运行时自寻 + 安全转发）
 *
 * ⚠ v4.16 起不再编译/安装：实测它改写的 5 个"候选槽"里有 udelay 与
 * NetReceive，且从不复原（返回控制台后仍指向载荷内存）。收包早已走
 * net_poll_direct；其复臂副作用移到 netglue.c vendor_cmd()。保留作 RE 记录。
 *
 * 厂商 U-Boot（1.3.4 系）NetReceive 为"死代码不可达"或经运行时指针派发（2026-12-18
 * RE：0x9DC01A20/0x9DC02F78 全静态呼法零引用；GOT/表区文件内容与槽值互证存疑）。
 * 因此钩子不硬编码槽址，改为运行时自寻：
 *   1) dev = *(eth_device**)0x9DC33FB0，recv = dev->recv@+0x28；
 *   2) 逐字扫 recv 码：lw $t9,imm($gp)=0x8F99xxxx + jalr $t9=0x0320F809 → 候选槽；
 *   3) 排除已知 libc 槽（va_table 已钉值）→ 其余槽全换转发适配器；
 *   4) 适配器先记参、帧形判定（proto@+12 ∈ {0x0800,0x0806} 且 len∈[14,1522]）
 *      → 命中即喂 net_rx_input（双向尝试 (pkt,len)/(len,pkt)），再转发原函数
 *      （厂商链保持可用；$t9=原入口后 jr，满足 gp-PIC 约定）。
 * 首次命中即自锁定（打印槽址），此后同槽只喂不再刷屏。 */
#include <common.h>
#include <net.h>

#include "va_table.h"
/* 2026-12-19 真映射定谳修正：GP_BASE=0x9DC34620（旧 0x9DC348CC 恒偏 +0x2AC）；
 * ETH_RECV_OFF=0x28（send/recv 旧记互换已按分发签名改正）；dev* 双级寻址。 */
#define GP_BASE        0x9DC34620u
#define ETH_RECV_OFF   0x28u
#define MAX_SLOTS      8
#define SCAN_BYTES     0x400

static struct {
    u32 slot;   /* GOT 槽址（写入处） */
    u32 orig;   /* 原函数入口 */
    u32 imm;    /* gp 偏移（诊断） */
} g_slots[MAX_SLOTS];
static int g_nslots = 0;
static int g_armed = 0;
static u32 g_winner_slot = 0;

static int is_known_libc(u32 v) {
    static const u32 known[] = {
        0x9DC0D470u, /* printf   */
        0x9DC1B0FCu, /* puts     */
        0x9DC0D3E4u, /* stdio putc dispatch */
        0x9DC1BCE8u, /* memset   */
        0x9DC1AD68u, /* strcmp   */
        0x9DC1AE10u, /* strlen   */
        0x9DC1B350u, /* debug 空桩 */
        0x9DC0C58Cu, /* setenv   */
        0x9DC01F84u, /* getenv   */
        0x9DC01224u, /* udelay   */
        0x9DC0135Cu, /* eth_hdr_size */
        0x9DC0CB90u, /* find_cmd（2026-12-19 真值） */
        0x9DC0D1B8u, /* vsprintf */
    };
    int i;
    for (i = 0; i < (int)(sizeof(known) / sizeof(known[0])); i++)
        if (known[i] == v) return 1;
    return 0;
}

static int frame_like(u32 a, u32 n) {
    if (n < 14u || n > 1522u) return 0;
    if (a < 0x9C000000u || a > 0x9EF00000u) return 0;
    {
        u32 proto = ((u32)*(u8 *)(a + 12) << 8) | *(u8 *)(a + 13);
        return proto == 0x0800u || proto == 0x0806u;
    }
}

/* 摘链缓投环（2026-12-19：首包处理在厂商 recv 链内做收+发=挂死根因；
 * 钩内只拷帧入环，主循环里再喂栈——所有 send 回到循环上下文）。 */
#define RXQ_N 8
#define RXQ_FRAME 1568
static u8  s_rxq_buf[RXQ_N][RXQ_FRAME];
static u16 s_rxq_len[RXQ_N];
static volatile u8 s_rxq_head = 0, s_rxq_tail = 0;

int rxq_pop(u8 **out, int *len) {
    u8 t = s_rxq_tail;
    if (t == s_rxq_head) return 0;
    *out = s_rxq_buf[t];
    *len = (int)s_rxq_len[t];
    s_rxq_tail = (u8)((t + 1) % RXQ_N);
    return 1;
}

/* 适配器共同体（naked 语义：手写汇编，见下）。
 * 返回 1=帧状已入环（桩即刻返呼方，不再转厂商函数——2026-12-22：厂商链仅
 * NetLoop 需要，服务窗内转原=二帧风险源）；0=非帧状（桩尾跳原函数照旧）。 */
int hook_log_c(u32 idx, u32 a0, u32 a1, u32 a2, u32 a3) {
    u32 pkt = 0, len = 0;
    (void)a2; (void)a3;
    /* WP-up 软门复臂（2026-12-22 RE：厂商 wp 上线函数 0x9DC08270 清
     * 0xAF006050 位 15|8 死 MAC + 置 flag@0x9DC2DFB0 → beceem_recv/send
     * 全早退。每帧重臂 MAC 位+清门，一并兜 ISR 场景） */
    *(volatile u32 *)0xAF006050u |= 0x8100u;
    *(volatile u32 *)0x9DC2DFB0u = 0;
    if (frame_like(a0, a1)) { pkt = a0; len = a1; }
    else if (frame_like(a1, a0)) { pkt = a1; len = a0; }
    if (!pkt) return 0;
    if (!g_winner_slot) {
        g_winner_slot = g_slots[idx].slot;
        printf("[uBootKit] RX hook hit: slot=%#x (gp%+d) pkt=%#x len=%d\n",
               (int)g_slots[idx].slot, (int)(short)g_slots[idx].imm, (int)pkt, (int)len);
    }
    /* 只入环；net_rx_input 由主循环 drain 处理（不在厂商 recv 链内发包） */
    {
        u8 nh = (u8)((s_rxq_head + 1) % RXQ_N);
        if (nh != s_rxq_tail) {
            u16 n = (u16)(len > RXQ_FRAME ? RXQ_FRAME : len);
            memcpy(s_rxq_buf[s_rxq_head], (const void *)pkt, n);
            s_rxq_len[s_rxq_head] = n;
            s_rxq_head = nh;
        }
    }
    return 1;
}

/* 8 个入口桩：li $t0,idx → 共同体；共同体保存 a0-a3/ra/t0、呼 hook_log_c、
 * 恢复后 $t9=g_slots[idx].orig 且 jr $t9（gp-PIC 互通：$t9=入口）。 */
__asm__(
".text\n"
".set push\n.set noreorder\n"
".global hook_stub0\nhook_stub0: li $t0, 0; b hook_common; nop\n"
".global hook_stub1\nhook_stub1: li $t0, 1; b hook_common; nop\n"
".global hook_stub2\nhook_stub2: li $t0, 2; b hook_common; nop\n"
".global hook_stub3\nhook_stub3: li $t0, 3; b hook_common; nop\n"
".global hook_stub4\nhook_stub4: li $t0, 4; b hook_common; nop\n"
".global hook_stub5\nhook_stub5: li $t0, 5; b hook_common; nop\n"
".global hook_stub6\nhook_stub6: li $t0, 6; b hook_common; nop\n"
".global hook_stub7\nhook_stub7: li $t0, 7; b hook_common; nop\n"
".global hook_common\nhook_common:\n"
"  addiu $sp, $sp, -48\n"
"  sw $ra, 44($sp)\n"
"  sw $a0, 40($sp)\n"
"  sw $a1, 36($sp)\n"
"  sw $a2, 32($sp)\n"
"  sw $a3, 28($sp)\n"
"  sw $t0, 24($sp)\n"
"  move $a0, $t0\n"
"  lw $a1, 40($sp)\n"
"  lw $a2, 36($sp)\n"
"  lw $a3, 32($sp)\n"
"  lw $t1, 28($sp)\n"
"  sw $t1, 16($sp)\n"          /* 第5参=原 a3 */
"  jal hook_log_c\n  nop\n"
"  lw $t0, 24($sp)\n"
"  beq $v0, $zero, hook_tail\n  nop\n"
/* 帧状已入环：恢复即返呼方（厂商原函数不再入——2026-12-22 防线①） */
"  lw $a0, 40($sp)\n"
"  lw $a1, 36($sp)\n"
"  lw $a2, 32($sp)\n"
"  lw $a3, 28($sp)\n"
"  lw $ra, 44($sp)\n"
"  addiu $sp, $sp, 48\n"
"  addu $v0, $zero, $zero\n"
"  jr $ra\n  nop\n"
"hook_tail:\n"
"  lw $a0, 40($sp)\n"
"  lw $a1, 36($sp)\n"
"  lw $a2, 32($sp)\n"
"  lw $a3, 28($sp)\n"
"  lw $ra, 44($sp)\n"
"  addiu $sp, $sp, 48\n"
"  lui $t1, %hi(g_slots)\n"
"  addiu $t1, $t1, %lo(g_slots)\n"
"  sll $t2, $t0, 2\n"          /* sizeof(g_slots[0])=12 */
"  sll $t3, $t2, 1\n"
"  addu $t2, $t2, $t3\n"
"  addu $t1, $t1, $t2\n"
"  lw $t9, 4($t1)\n"           /* .orig */
"  jr $t9\n  nop\n"
".set pop\n"
);

extern void hook_stub0(void); extern void hook_stub1(void);
extern void hook_stub2(void); extern void hook_stub3(void);
extern void hook_stub4(void); extern void hook_stub5(void);
extern void hook_stub6(void); extern void hook_stub7(void);
static void (*const g_stubs[MAX_SLOTS])(void) = {
    hook_stub0, hook_stub1, hook_stub2, hook_stub3,
    hook_stub4, hook_stub5, hook_stub6, hook_stub7,
};

/* 静态捷径（RE 钉到 NetReceive gp 槽后填此值则免自寻） */
#define VA_NETRECEIVE_SLOT 0x00000000u

void net_hook_try_install(void) {
    u32 dev, recv, pc, end;
    if (VA_NETRECEIVE_SLOT) {
        *(volatile u32 *)VA_NETRECEIVE_SLOT = (u32)hook_stub0;
        printf("[uBootKit] rx hook: static slot %#x -> stub0\n", (int)VA_NETRECEIVE_SLOT);
        return;
    }
    {
        u32 sb = *(volatile u32 *)VA_ETH_SB_SLOT;
        dev = (sb >= 0x9DBF0000u && sb < 0x9DE00000u && (sb & 3u) == 0)
            ? *(volatile u32 *)(sb + ETH_CUR_OFF) : 0;
    }
    if (!dev || dev < 0x80000000u || dev >= 0xC0000000u || (dev & 3u)) {   /* dev*=堆对象（2026-12-19 实机勘误） */
        printf("[uBootKit] rx hook: no eth_device yet\n"); return;
    }
    recv = *(volatile u32 *)(dev + ETH_RECV_OFF);
    if (!recv || recv < 0x9DBF0000u || recv > 0x9DC2CC00u) {
        printf("[uBootKit] rx hook: recv=%#x out of range\n", (int)recv);
        return;
    }
    printf("[uBootKit] rx hook: scanning recv@%#x\n", (int)recv);
    end = recv + SCAN_BYTES;
    for (pc = recv; pc < end && g_nslots < MAX_SLOTS; pc += 4) {
        u32 w = *(volatile u32 *)pc;
        if ((w & 0xFFFF0000u) == 0x8F990000u) {   /* lw $t9, imm($gp) */
            u32 imm = w & 0xFFFFu;
            long simm = (imm >= 0x8000u) ? (long)imm - 0x10000L : (long)imm;  /* 有符号 16 位偏移 */
            u32 slot = (u32)((long)GP_BASE + simm);
            u32 k, w2;
            for (k = 4; k <= 32 && pc + k < end; k += 4) {
                w2 = *(volatile u32 *)(pc + k);
                if (w2 == 0x0320F809u || w2 == 0x03200009u) {  /* jalr $t9 */
                    u32 orig = *(volatile u32 *)slot;
                    if (orig && !is_known_libc(orig)) {
                        g_slots[g_nslots].slot = slot;
                        g_slots[g_nslots].orig = orig;
                        g_slots[g_nslots].imm = imm;
                        *(volatile u32 *)slot = (u32)g_stubs[g_nslots];
                        g_nslots++;
                    }
                    break;
                }
                /* 中途改写 $t9（lui/addiu/lw/ori rt==25）则放弃该对 */
                {
                    u32 w3 = *(volatile u32 *)(pc + k);
                    u32 op = (w3 >> 26) & 0x3F, rt = (w3 >> 16) & 0x1F;
                    if (rt == 25 && (op == 0x0F || op == 0x23 || op == 0x09 || op == 0x0D))
                        break;
                }
            }
        }
    }
    g_armed = 1;
    printf("[uBootKit] rx hook armed: %d slot(s) swizzled (forward+feed)\n", g_nslots);
}
