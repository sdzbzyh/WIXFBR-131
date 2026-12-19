> **⚠️ 全表勘误（2026-12-19 终审定谳）**：本表所有 VA 恒偏 **+0x2AC**（gp 推导类
> 系统性误差）。**真映射 = U7.bin 偏移 + 0x9CFFA958；厂商单 gp = 0x9DC34620**。
> 三锚定谳（实机字锚 0xC124E0/printf 真身 0xC12B18/find_cmd 真身 0xC0CE38），详见
> `openwrt-port/docs/port-status.md` 2026-12-19 节。关键函数真值速查：
> **find_cmd=0x9DC0CB90｜printf=0x9DC0D470｜cmdtbl 槽 0x9DC2CCBC/0x9DC2C938｜
> eth SB 槽 0x9DC2C63C（dev*=SB−0x2D18，send@0x24/recv@0x28/halt@0x2c）**。
> 表中旧值一律按"VA−0x2AC"换算使用；v4 载荷 va_table.h 为唯一权威。

# U-Boot 二进制逆向地图（uBootKit 平台层地址来源）

> 2026-12-17 突破。本文是 uboot.bin 的符号解析工作台与已证实结论。方法可持续机械化提取剩余符号。
> 工具脚本见本目录 `analyze_uboot.py`（扩展）与 `xrefs.json`（全量字符串/调用 xref）。

## 一、地址映射（已证实）

- **线性映射（唯一）**：`VA = 文件偏移 + 0x9DBFAC04`
  - 等价表述：U-Boot 主体链接于 `0x9DC00000`，位于文件偏移 `0x53FC`；文件 `0–0x53FC` 为前导引导桩（写 0xaf000860/0x880 等硬件寄存器）。
  - 证据：命令表 "printenv" 名字指针字 `0x9dc280f0`（文件 0x326b8）↔ 字符串 `printenv\0`（文件 0x2d4ec）。
  - 换算：`文件偏移 = VA − 0x9DBFAC04`。
- **运行基址 == 链接基址**：重定位器仅修补 .rel.dyn 数据指针（+0x53FC 项），代码原位运行；指令中出现的 VA、命令表 cmd 指针、字符串指针均为链接期 VA，可直接互查。

## 二、PIC/GOT 机制（为什么字符串 xref 全军覆没）

全二进制为 **svr4 MIPS PIC（abicalls）**：
- 函数序言：`lui $gp, N; addiu $gp, $gp, disp; addu $gp, $gp, $t9`（`_gp_disp = gp − 入口`，每函数不同）。
- **$gp = 0x9DC348CC**（常量；由 408 个 gp 相对槽位 100% 命中率钉死）。
- 调用：`lw $t9, off($gp); jalr $t9` —— 目标 = GOT 槽位字（链接 VA，直接可用）。
- 数据/字符串：`lw $r, off($gp); addiu dst, $r, imm` —— 地址 = 槽位字 + imm。
- GOT/重定位区：文件 `0x30e2c–0x323a4`（三段连续 VA 指针区：0x30e2c/0x314a8 为 .rel.dyn 对，0x31ce0–0x323a4 为 GOT）。
- **旧方法教训**：直接搜 `lui/addiu` 物化或裸指针字找字符串 xref 无效（gp 相对）；必须按上述模式解引用。

## 三、已钉死符号（va_table.h 首批，证据级 A）

| 符号 | VA | 证据 |
|---|---|---|
| printf | `0x9DC0D470` | 9 个格式串调用场景最高频；GOT 槽位被引用 341 次（全 bin 第一）互证 |
| vsprintf | `0x9DC0D1B8` | printf 内部唯一格式化调用 |
| stdio 分发（putc 入口） | `0x9DC0D3E4` | `stdio_devices[a0<3]→dev->putc@+0x28` 分发表；printf 尾调 ×2 |
| gp | `0x9DC348CC` | 408 槽位全命中；双 prologue 代数互证 |

## 四、关键机制与在途线索（B 级，续做起点）

- **stdio 设备表**：槽位 `-0x7dec` = `stdio_devices`（运行时填充；in/out/err → serial）。putc 链 = `stdio_devices[1]->putc`。
- **命令表 cmd_tbl_t**（24 字节，锚 0x326b8 "printenv" 行）：cmd 字段指针可信（do_* 函数 VA）。name/usage/help 指针部分指向融合字符串/usage 文本（该构建 find_cmd 疑似定制），**不再依赖 name 字段**。
- **已知 do_\* 函数**（cmd 行指针，A 级）：printenv `0x9DC0C870`（经 thunk→真身 0x9DC0C8A0 区）、tftpboot `0x9DC0C5F4`、loadb 族 `0x9DC0B3E0/0x9DC0B398/0x9DC0B350`、md/mw/mm 族 `0x9DC0AFDC..0x9DC0A6C0` 区、bootm `0x9DC09250`、setenv-ish `0x9DC0CFE0`、run `0x9DC0CD70`。
- **eth 驱动**：SROM MAC 串（"…SROM is %02X:%02X…" @0x9DC25F48）xref 于 `0x9DC18D7C/0x9DC18FC0`（eth init 代码 ~0x9DC18C00–0x9DC19400）。vtable 分发 `lw $t9, 4($v1); jalr`，`$v1 = *0x9DC33FB0`（bss 全局"当前 eth_device*"，运行时填充）。eth_device 结构字面量（含 init/recv/send/halt 函数指针）待从驱动注册点（eth_register 调用现场）提取。
- **alloc**："failed to allocate 0x%lx bytes below 0x%lx" xref @`0x9DC1DCE8`（bootm/alloc 区）。
- **memcpy/memset 候选**：`0x9DC0C58C`（lb/sb 拷贝环，×23）、`0x9DC0D820`（环，×17）——待形态确认后入表。
- **thunk 热点** `0x9DC0BDEC` ×97（尾跳 `slot(-0x7fdc)−0x48f4` 共享片段）——身份待定。

## 五、续做工作台（机械化流程）

```bash
# 1) 解 GOT 槽位
python3 - <<'EOF'
import struct
data = open('openwrt-port/uboot-port/uboot.bin','rb').read()
A, GP = 0x9DBFAC04, 0x9DC348CC
f = (GP + (-0x7adc)) - A          # 槽位偏移示例
print(hex(struct.unpack('>I', data[f:f+4])[0]))
EOF
# 2) 字符串物化：lw $r, off($gp) + addiu dst,$r,imm → 槽位字+imm 处为串
# 3) 调用：lw $t9, off($gp); jalr → 槽位字为函数 VA
# 4) 全量 xref 见 xrefs.json（22 串 / 163 调用目标）
```

### 待提取清单（shim 必需，按优先级）
1. getc/tstc/putc（串口收发——stdio 分发表 + serial dev 的 putc/getc 函数指针；或 NetLoop 输入路径）
2. memcpy/memset/strlen/strcmp/strncmp/strcpy/simple_strtoul（形态识别）
3. udelay/get_timer（sleep 命令 do 函数 → 内部）
4. malloc/free（alloc 串邻近函数）
5. getenv/setenv/saveenv（printenv 真身调用图）
6. flash 读/写/擦（"Control Section : Sector Size" 串所在驱动；sf 命令 do 函数调用图）
7. eth：eth_register 现场 → eth_device 字面量 → init/recv/send/halt 四指针；NetLoop（tftp 流程调用图）
8. NetReceive/NetSendPacket（tcp 移植收发钩子）

## 六、安全边界（不变）

payload 只读接线调用；`fw_setenv/saveenv/flash write` 类出口在 va_table.h 按 uci 开关门控；用户硬件烧写，助手不写设备。

---

# v2 增补（2026-12-17 第二轮 RE）

## 七、调用图数据库（已固化）

- `calls.json`：**符号微型追踪器**产物——全码 1957 次间接调用（290 目标）+ 每次调用的 a0-a3 立即数值。
- `funcs.json`：300 个栈序言（`addiu $sp,-N; sw $ra`）函数起点（注意：**叶函数/静态函数无序言，此表不全**）。
- `xrefs.json`：字符串 xref（22 串）。
- 追踪器为**流不敏感**：分支阴影里的 jalr 会产生幻影调用与错误参数关联（如 `bnez` 跳过 jalr 仍被记录）——**参数-语义对应须人工复核**，目标频次统计仍可信。

## 八、已钉死符号（第二轮）

| 符号 | VA | 证据 |
|---|---|---|
| printf | 0x9DC0D470 | 322 调用现场带格式串（A 级，维持） |
| vsprintf | 0x9DC0D1B8 | printf 内层（维持） |
| stdio 分发 | 0x9DC0D3E4 | stdio_devices[a0<3]→putc@+0x28（维持） |
| **memset** | 0x9DC1BCE8 | 填充环形态 + `memset(buf,0,len)` 调用形态（timer 簇 0x9dc01008 内 (buf,0,0x24) 实证） |
| **getenv** | 0x9DC01F84 | 'ipaddr'/'netretry'/'bootfile' 等单串参数多现场（net 代码经典形态） |
| **debug 空桩** | 0x9DC1B350 | `jr $ra` 单指令函数，×68 被带串调用（debug() 编译产物） |
| do_printenv 真身 | 0x9DC0C8A0 | gp-disp 序言 + argc 判定语义 |
| gp | 0x9DC348CC | 全码单一 gp 实锤（多函数代数互证） |

## 九、候选符号（B 级，调用形态匹配，续做时按"调用现场模仿"复核）

| 符号 | VA | 线索 |
|---|---|---|
| puts | 0x9DC1B0FC | ×118，单串参数（多为 '\n' 结尾） |
| setenv | 0x9DC0C58C | ×72，拷贝环 + '=' 写入（"name=value" 条目构建） |
| timer 簇 | 0x9DC01008 / 0x9DC08298 / 0x9DC07E28 | mfc0 CP0 Count/Compare 使用者（get_timer/udelay/get_ticks 在此簇内逐个区分） |
| udelay/get_timer | 同上簇 | 0x9dc01008 含 Compare 写 → 疑 timer_init/settimer |
| realloc/alloc 区 | 0x9DC0DC68 等 | "in realloc" 串现场；bootm 分配错误串 @0x9dc2a944 xref 于 0x9DC1DCE8 |
| memcpy 族 | 待定 | 0x9dc0c58c 系 setenv 内环；另查无调用叶函数环 |
| eth 驱动簇 | 0x9DC00B9C/0x9DC06F28/0x9DC06FBC/0x9DC07A48/0x9DC08918 | SROM MAC 串 xref；eth_device vtable 分发 `lw $t9,4($v1)` @0x9DC18D50/0x9DC191CC，`$v1 = *0x9DC33FB0`（bss 全局，运行时填充） |

## 十、关键机制认知（第二轮）

1. **调用目标以 GOT 为准，勿追"函数序言"**：多数 GOT 目标落在无序言位置（静态函数 IPA 寄存器约定/尾段共享代码）。**payload 直调 = 复刻调用现场的寄存器形态（必要时用内联汇编 stub）**。
2. **命令表双栅格**：表观栅格 0x326b8+24k 与 GOT 行指针栅格 0x32514+24k（GOT 字 0x9dc2d118/0x9dc2d144/0x9dc2d2d0…指向行首/字段）并存；rel.dyn 区（0x30e2c–0x318cc）列出表字段的重定位偏移。cmd_tbl_t 字段布局未解——**不再依赖命令表**，一律走调用图。
3. **U-Boot 自更新配方串已实证**：`FlashBootLoader_UBOOT.bin;sf probe 0 0 0;sf ...` @VA 0x9DC29828（fn 0x9dc12e38 打印），与既有配方文档互证。
4. 43 行"表观命令表"（0x323a0–0x327c0）内的 cmd 指针可信度存疑（部分指向函数尾段/延迟槽），但 **help/usage 串内容可靠**（已用于识别 loadb/tftpboot/bootp/ping/bootm/go/md/mw/cmp/mtest/crc32/run/printenv/setenv/ini 等命令存在性）。

## 十一、下一轮任务（顺序）

1. timer 簇三分（get_timer/udelay/get_ticks）：按调用形态（单参毫秒数→udelay；无参→get_ticks/get_timer）。
2. malloc/free/calloc/realloc：从 0x9DC1DCE8 所属函数（bootm 区）调用链反推；对齐 vendor API。
3. memcpy/memmove/strcpy/strlen/strcmp/strncmp/simple_strtoul：无调用叶函数环形态扫描。
4. eth：SROM 簇内找 eth_register 现场 → eth_device 结构字面量（数据区 4 连码指针）→ init/recv/send/halt；0x9DC33FB0 全局的运行时结构偏移表。
5. net_*：NetLoop（tftpboot 流程 0x9dc17e6c 区？）→ net_send_packet/udp_handler 注册。
6. flush_cache/run_command/do_reset/ctrlc：杂项提取。
7. 功能层移植 + CI 嵌入（架构见 uboot-payload/README.md）。

## 十二、第三轮增量（同日）

1. **锚定偏移调用模式**（第一轮追踪器盲区）：`lw $t9, off($gp); addiu $t9, $t9, imm; jalr $t9` → 目标 = 槽值+imm。全码 17 目标，**memset=0x9DC1BCE8 ×6 实证**（填充环+(buf,0,len) 形态双证，转 A 级）。
2. **mfc0 假阳性撤销**：capstone 全码扫描无任何 mfc0——**timer 走硬件寄存器**（非 CP0）。u-boot 1.3.4 此构建的 udelay/get_timer 读 0xAFF00000 定时器块（序列：`[0]=0x3e00008, [4]=0, [8]=0` 初始化可见于 0x9dc01174）。
3. **硬件寄存器基址图谱**：
   - 0xAFF00000（定时器/UART 块）：fn 0x9dc08974 / 0x9dc188b4 / 0x9dc18b84 / 0x9dc1961c / 0x9dc19fa8
   - 0xAF000000（系统控制）：fn 0x9dc06f28 / 0x9dc08528 / 0x9dc11598 / 0x9dc15f48 / 0x9dc18c08 / 0x9dc19378 / 0x9dc1961c / 0x9dc19fa8 / 0x9dc1f0b8+
4. **realloc 候选 0x9DC0DC68**（"in realloc" 串↔调用关联），真身 0x9dc0dc18（含 vsprintf 调用，待复核）；其调用目标 0x9dc0fc6c（×16 热点）= malloc/free 候选。
5. **alloc 错误串函数 0x9dc1d22c = 厂商 SW 镜像加载器**（调用 puts/memset/crc(0x9dc1cdac)/0x9dc1c33c）——非分配器本体。
6. payload 的 udelay/get_timer 可**直读 0xAFF00000 定时器寄存器**实现（免调用直通），除数常数待从 timer 簇代码提取。

## 十三、eth 结构线索（第四轮微增）

- .data 区唯一 ≥3 连码指针段：VA 0x9DC2B9EC（8 连）——疑 GCC switch 跳转表，**非** eth_device 字面量。
- 推断：eth_device 为运行时填充（驱动 init 里 strcpy name + 赋 4 个 fn 指针）→ **不追结构字面量，改追"赋值现场"**：
  eth 驱动簇 = SROM 串 xref 函数 **0x9DC00B9C / 0x9DC06F28 / 0x9DC06FBC / 0x9DC07A48 / 0x9DC08918**（0x9dc00b00–0x9dc08a00 区），
  其中必有一个为 register/init 函数（对 struct 做 4 连 sw 存码址 + 调 eth_register/eth_initialize）。
- 备选直通路径：payload 自建最小 TCP/IP（uIP 风格），以太网收发经驱动簇的 init/recv/send（按调用现场形态直调）；
  libc 族（memcpy/strlen/strcmp/snprintf/rand/lldiv）与 malloc/free 全部走 mini_libc 自带（免 RE）。
- 下轮首任务：解 0x9dc00b00–0x9dc08a00 簇 → 钉 init/recv/send 三函数 + 0xAFF00000 定时器除数 → then run_command/flash。

## 十四、方法论警示 + 芯片 ID（第五轮）

1. **skipdata 全流反汇编会产生指令错位**（数据混码区后重同步错误）→ 之前"码址 sw 存储"扫描的 0x9dc1f4xx/0x9dc137xx/0x9dc0f9xx 簇结论**不可信，已撤销**（0x9dc1f4b8 实为 `ori $a0,$a1,0x30`，非 sw）。**规则：只用窄窗口反汇编（从已证实锚点手工 dump），全流扫描结果必须抽样复核后才可采信。**
2. **芯片 ID 实证**：`*(u32*)0xAF000000 & ~0xF == 0xBECE3520`（Beceem BCM3520），`*(u32*)0xAF000030 |= 0x200`（时钟/复位使能）。fn 0x9dc1f434 区 = 硬件初始化/芯片探测。
3. memset ×6（锚定调用）与 printf/getenv 等窄窗口结论**不受影响**（均有独立双证）。
4. eth 四函数仍按 §十三方案：SROM 簇 0x9dc00b00–0x9dc08a00 窄窗口逐步解。

---

# §十五 net/eth.c 层全解剖（2026-12-18 第六轮）

## 1. eth_device 结构图（实证）

```
eth_device {
    char name[16];   @0x00
    ...              @0x10/0x14/0x18 (iobase/state2/priv 区)
    int  state;      @0x1c   (0=未初始化, 1=halted, 2=ACTIVE)
    init(dev,bd)     @0x20   ← lw $t9,0x20($a0) 双参分发实证
    recv(dev)        @0x24   ← 尾调用单参实证
    send(dev,pkt,len)@0x28   ← 三参尾调用实证
    halt(dev)        @0x2c   ← 单参调用实证
    next             @0x30   ← 链表遍历 lw/sw 0x30 实证
}
全局: eth_devices 链头 = 0x9DC2D2E4;  eth_current = 0x9DC2D2E8;  0x9DC2D2E0 = 备份槽
```

## 2. net/eth.c 包装层地址（A 级，函数体逐条实证）

| 函数 | VA | 行为摘要 |
|---|---|---|
| eth_halt | 0x9DC04700 | dev=eth_current; dev->halt(dev); state=1 |
| eth_send | 0x9DC04758 | 尾调 dev->send(dev,pkt,len)，无 dev 返 -1 |
| eth_rx | 0x9DC0478C | 尾调 dev->recv(dev)，无 dev 返 -1 |
| eth_getdev 区 | 0x9DC047B8 | 返回 eth_current（否则静态兜底） |
| eth_get_dev_by_name | 0x9DC047E4 | 遍历链表 strcmp(name)（strcmp=0x9DC1AD68） |
| ethprime 选择器 | 0x9DC04868 | getenv 后按名匹配选 dev |
| eth_write_hwaddr 区 | 0x9DC04924 | getenv+strcmp 匹配写址 |
| **eth_register** | 0x9DC04A20 | 空链→head=current=dev；否则尾插；state=0；next 串链 |
| **eth_init** | 0x9DC04AEC | 遍历链表逐个试 dev->init(dev,bd)@0x20；成功 state=2；失败试下一个 |

## 3. 方法论修正
- 本二进制 **无任何 jal/bal 直达**（9 个 jal 全为数据假阳性）——纯 PIC jalr。
- eth.c 包装层的调用方在流扫描中不可见（分支阴影/未跟踪尾调用遮蔽）——**不影响载荷**：
  载荷直接调用包装层（自身设 $t9=入口再 jalr，遵守 gp-disp 序言的 t9 约定），
  且 board_init_r 已完成 eth_register（启动日志 "Net: Beceem ethernet" 证实），
  payload 运行时 eth_current/链表均已就绪。
- strcmp=0x9DC1AD68（69 现场）；getenv 双候选 0x9DC01F84/0x9DC0BDEC（后者×112 疑 thunk）。

## 4. 载荷网络策略（定稿）
- 直调：eth_init(0x9DC04AEC)/eth_rx(0x9DC0478C)/eth_send(0x9DC04758)/eth_halt(0x9DC04700)；
- 自实现（免 RE）：net_read_ip/net_read_u32/net_set_ether/ip/udp/tcp 头构造、string_to_ip、malloc（自带堆）；
- timer：直读 0xAFF00000 定时器块（除数待从 timer 簇提取）；
- 待解：NetReceive 包递交路径（驱动 recv 内部回调）→ 下轮从 DHCP/TFTP 流程顺藤。

## 十六、命令表/命令分发/定时器/厂商更新管线（2026-02-18 会话三，全解）

### 1. 命令表（cmd_tbl）最终结构 —— 推翻旧解
- **行 = 24B，行网格 = file ≡ 0 (mod 24)（0x32388 网格），字段：`{name@0, maxargs@4, cmd_rep@8, cmd@12, help@16, usage@20}`**（vanilla+usage）。
- 表区 file 0x32330–0x327C8（VA 0x9dc2cf34–0x9dc2d3cc），~43 行。cmd 字段=处理器地址（入口/中部）。
- **name 指针常指入打包串块中部**（如 'tage2'=进 '…run stage2'；'= /init_wp'=进 bootargs 串）——以首词前缀匹配照样能查到（find_cmd 用 strncmp）。
- 已钉行：printenv **0x9DC0C870**、setenv **0x9DC0CFE0**、saveenv **0x9DC0CC78**、run/extract **0x9DC0CD70**（run 与 extract 双名共享）、bootm **0x9DC09250**、tftpboot **0x9DC0C5F4**、bootp **0x9DC0C524**、ping **0x9DC0BD98**、md 0x9DC0A6C0、mm 0x9DC0A858、mw 0x9DC0B540、loadb 0x9DC0B3E0 等；尾部三行 0x9DC11504/0x9DC11458/0x9DC11554（SROM/MAC 族）、**stage2/tftp_fs0 类 0x9DC12A70**、**self-update 类 0x9DC160F8**（'FATAL ERROR aborting…' 串在其行）。
- 旧表解（24B {cmd@0, name@4,…} 于 0x323A0 网格）**作废**；旧 'sqload=0x9DC1326C/self-update=0x9DC12E38' 无数据词佐证，标 **[未验证]**，弃用。

### 2. find_cmd（find_cmd_tbl）= **0x9DC0CE3C** ★★★
- 体：`strchr(name,'.')`（0x2e）→ 无点则 `strlen(name)`；表基 `*0x9DC2CCF8` → 表尾 `*0x9DC2D118`（24B 步进）；`strncmp(name, row->name, len)==0` 再 `strlen(row->name)==len` 直配，唯一前缀也返回（xori/movz 计数技巧）；**返回行指针（cmd_tbl*）**。
- **载荷命令执行通路（无需 run_command）**：`row=find_cmd("sf"); handler=*(row+12); handler(row, flag, argc, argv);` ✓✓✓
- run_command 仍未钉（'Unknown command' 串 0x9DC260F8/0x9DC28444 无任何代码物化=指针表/合并串，三轮搜索无果，**放弃钉死**——上述直呼通路已覆盖其全部价值）。

### 3. 定时器族 = **CP0 簇 0x9DC0113C–0x9DC01254**（mfc0 Count($9)/mtc0 Compare($11)，纠正 §十二"无 mfc0"为 desync 误判）
| 函数 | VA | 语义 |
|---|---|---|
| reset_timer | 0x9DC0113C | 窗计数清 0；Compare=Count+0x27100(160000 tick/窗) |
| reset_timer_twin | 0x9DC0116C | 同上（另一入口） |
| **get_timer(base)** | **0x9DC01198** | Count−Compare 展开多窗+全局窗计数（**0x9DC2D130**，锚2 −0x2ED0）；返回 计数−base |
| set_timer(v) | 0x9DC011F8 | 窗计数=v；重臂 Compare |
| **udelay(µs)** | **0x9DC01224** | 忙等 Count+µs×**160**（160 tick/µs，代码自洽，勿换算物理频率） |
- 载荷可直呼（$t9 置入口）或自实现同款 CP0 逻辑（**推荐后者=零依赖**）。

### 4. 厂商更新管线（串块 0x9dc294e4–0x9dc29b20 全解）—— uBootKit 的合法通道
- **mtdparts**（ENV 串）：`BeceemFlash.0:12288k@0(fs0),256k@12582912(uboot),1280k@12845056(jffs2),1536k@14155776(reserved0),64k@15728640(dsd),64k@15794176(dsd1),256k@16252928(env),64k@16711680(cs);BeceemFlash.1:12288k@0(fs1),4096k@12582912(reserved1)`（与 §七 完全一致）。
- **tftp_uboot（bootloader 更新配方，厂商钦定）**：`tftp 0xBE600000 FlashBootLoader_UBOOT.bin;sf probe 0 0 0;sf erase 0x00C00000 0x00040000;sf write 0xBE600000 0x00C00000 0x00040000;` —— **0xBE600000 = 0x9E600000 的 uncached 别名（在载荷 7MiB 窗内）**。
- tftp_dsd_env_cs：`tftp 0xBE600000 dsd_env_cs.bin;sf probe 0 0 0;sf erase 0x00F00000 0x00100000;sf write 0xBE600000 0x00F00000 0x00100000;`（dsd+env+cs 1MB 合刷——含 env，**恢复配方须整块**）。
- 网络出厂默认：ipaddr=**192.168.15.2**、serverip=**192.168.15.254**、gateway=192.168.15.1、netmask=255.255.255.0。
- **sqload 三参**：`sqload [flash_address] [file_path] [memory_address]`（读 squash-lzma 文件到内存）；旧"两参"记载作废。
- stage 机：bootcmd=`led_all on;bootmngr;run stage1;led_all off;run stage2`；'sqload fail: reset…' / 'stage 2;reset' 为 fallback；rescue_cmd 存在。
- sf 命令族：probe/read/write/erase + 'Please run `sf probe`' 守卫（用前必须先 probe）。
- FLASHID env 存在（芯片探测 0x9dc22a9c 填充）。

### 5. 载荷网络/更新策略 v2（定稿）
1. **命令直呼**：find_cmd+行+12 → sf/sqload/tftp_uboot 全部可达（flash 备份/还原/更新=拼 argv 调 sf 命令；或后续钉 spi_flash_*）。
2. **TFTP 盲救配方**（串口版）：`tftp 0x9E000000 ubkk.bin; go`（vendor tftp 命令+go 命令 = 0 依赖入载荷）。
3. 网络栈自实现（IP/UDP/TCP 头+ARP+自 DHCP）；链路层经 §十五 eth_*；计时用 CP0 自实现；日志 printf/puts。
4. bootloader 备份= sf read 全 256K@0x00C00000→tftp 送回；还原= tftp 收→sf erase+write（**必须经 token 门+只写 uboot 分区**）。

# §十七 gp 分发调用图 + 前案勘误（2026-12-18 第七轮）

## 全图扫描定案
- **gp 呼调图**：lw $t9,imm($gp)+jalr $t9 全码扫 = **1778 呼点 / 243 callee**。校准：printf(0x9DC0D470)×316、puts(0x9DC1B0FC)×112、setenv(0x9DC0C58C)×69、strcmp(0x9DC1AD68)×68、debug 桩(0x9DC1B350)×63。产物：/tmp/gpcalls.json（易失，可复算）。
- **jal/j/bal/b + 条件分支直达面**：922/80 目标，均不含 net 簇未知函数。
- **lui+addiu 直构址面**：900 对，无一构 0x9DC0xxxx 码址（跨单元呼调全走 GOT）。

## 前案勘误（重要）
1. **0x9DC0135C ≠ "DHCP handler"** —— 真身 = **eth_hdr_size()**：读全局半字做 VLAN 判定，返 14/18。8 个呼点均为"算头长"语义（呼点邻 printf/malloc）。
2. **0x9DC01A20 / 0x9DC02F78 = 死代码**（0x806/eth_hdr_size 使用者）：jal/j/条件分支/gp-slot/lui-addiu/全文件字面量（含非对齐）**六法皆零引用**。旧"NetReceive 顺藤 0x9DC0135C"计划两头皆错（错标+死码）。
3. **find_cmd(0x9DC0CE3C) 真机构**：表界**不在码内即时数**，来自槽——gp-0x7964(0x9DC2CF68)=表起点指针、gp-0x7ce8(0x9DC2CAE4)=表终点指针；stride=0x18(24B) 实证（`addiu $s0,$s0,0x18`）；行内 name@0 strncmp 前缀 + strlen 精确匹配双判，唯一性经 `xori $s1,1` 折叠。**但槽值所指区域（0x9DC2CCF8–0x9DC2D118）在文件中为 GOT 叠影 soup**（行 cmd 字位恰落 printf/stdio 等 GOT 槽）——文件内容≠运行时表内容，成因未解（运行时重建/映射异位）。**结论：run_command→find_cmd 派发未经实机验证，载荷自测链首启即印 row+handler 实证裁决。**
4. **do_printenv 真入口 = 0x9DC0C870**（va_table 旧值 0x9DC0C8A0 为函数中段 +0x30）。"printenv" 名指针字现于 0x9DC2D2BC（行 cmd 字 0x9DC0C870）。
5. 行格式定案：{name@0, maxargs@4, repeatable@8, cmd@12, usage@16, help@20} = 24B（find_cmd 代码 + printenv 行双向实证）。

## eth 硬件簇
- 驱动域 0x9DC17800–0x9DC1B000 外呼面：printf×45、puts×13、0x9DC1B0AC×11、0x9DC0BDEC×8、setenv×7（SROM 写 env）、0x9DC00F78×5、strlen×3、SROM 读写对（0x9DC19158 起）等；**收包推送未现于 gp 面**（经运行时指针/表驱，或 recv 拉式）。
- eth_hdr_size 槽 gp-0x7b60=0x9DC2CD6C；全局基槽 gp-0x7fe4→0x9DC30000；串基槽 gp-0x7fe0→0x9DC20000（格式串=0x9DC20000+imm）。

## M2 收包钩（载荷侧，netglue_hook.c v2）
静态链断→**运行时自寻**：dev=*(0x9DC33FB0)，recv=dev->recv@0x24，逐字扫 lw $t9(0x8F99xxxx)+jalr $t9(0x0320F809) 对→非 libc 槽全换转发适配器（$t9=原入口 jr，o32 参帧原样）；帧形判定（proto@+12∈{0x0800,0x0806}、len∈[14,1522]）命中即喂 net_rx_input 并印槽址自锁。首启自识别，不硬编码。
