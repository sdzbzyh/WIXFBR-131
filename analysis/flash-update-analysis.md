# 原厂 `fwupgrade` 与 RF 功率调整程序静态分析

## 范围与方法

对 U7/U9 rootfs 中的 `bin/fwupgrade` 和 `bin/adjust_power` 做了 ELF 字符串、符号与指令层面的静态检查；两版本对应程序均逐字节一致。助手没有执行目标程序、运行这些命令或写入 Flash。用户之后报告 U7 候选在设备上启动，并提供了当次只读 `/proc/mtd`，其中 mtd5 标为 `dsd1`；这为该次 Linux 运行提供了逻辑设备名对应关系，但不确定程序在其他版本上的参数，也不证明 raw Flash、DSD section 与物理地址的完整映射。`fwupgrade` 的可复现 MIPS32 大端静态反汇编由 [`disassemble_flash_tools.py`](disassemble_flash_tools.py) 生成，输出见 [`flash-tool-disassembly.txt`](flash-tool-disassembly.txt)；`adjust_power` 的 `main` 函数与只读字符串清单由 [`disassemble_adjust_power.py`](disassemble_adjust_power.py) 生成，输出见 [`adjust-power-disassembly.txt`](adjust-power-disassembly.txt)。

## `fwupgrade` 的可见行为

U7/U9 的 `bin/fwupgrade` 字节完全相同（7,528 字节，SHA-256 `94cc36a33d30a9d7b7d74b62163f3764de3d29d87c0b3b0a1e65b8d9308d95a0`）；`bin/adjust_power` 也完全相同（23,884 字节，SHA-256 `381c6b97657011432e56eae6e7df174b698ab3775115acfc2d59d7c5caa7ffba`）。该程序是 32 位大端 MIPS ET_EXEC，ELF 保留了 `main`、`mtd_erase`、`mtd_write` 函数符号。静态反汇编可见：

1. `main` 在有参数时先以第一个参数调用 `mtd_erase`；随后根据参数个数分支。擦除返回值未见用于阻止之后分支的检查，不能把它当成可靠的事务式更新器。
2. 三个 `argc`（程序名加两个参数）分支将参数不加 shell 转义地格式化为 `cat <argv[2]> > /dev/<argv[1]>`，然后交给 `system()`。可见路径是 shell 重定向到设备节点，没有在该分支发现镜像头、签名或完整镜像校验；如果参数来源不可信，这种拼接方式还会带来 shell 元字符风险。
3. 五个 `argc`（程序名加四个参数）分支把 `argv[1]`、`argv[2]`、`atol(argv[3])`、`atol(argv[4])` 传给 `mtd_write`。因此从调用约定看，这两个末尾参数是源文件偏移和读取长度（字节）；不代表它们是分区偏移/长度，也不应据此设定目标分区。目标 MTD 是新打开的 `/dev/mtdN`，反汇编中没有目标端 seek，写入从设备文件当前初始位置开始。
4. `mtd_erase` 与 `mtd_write` 共用的无名内部函数读取 `/proc/mtd`，逐行解析 `mtd%d:`，对分区标签执行子串匹配，生成 `/dev/mtd%d` 并打开相应设备。`mtd_erase` 的静态代码查询 MTD 几何信息并按擦除块循环调用 MTD ioctl；`mtd_write` 检查源文件长度至少覆盖指定偏移加长度，再以 0x8000 字节缓冲区分块写入。
5. 二进制还含 `/tmp/firmware.out` 字符串，并在写函数中打开该路径；其具体作用未从这轮反汇编可靠还原，故不作推断。

以上只描述 U7/U9 一致二进制中可见的实现，不证明 updater 的调用者、设备上当前使用的命令行、参数单位或 boot fallback 行为。

## 适配与安全含义

- 现有固件的更新路径与实际 `/proc/mtd` 标签、设备编号及运行时 flash 几何耦合。新系统不能复用猜测出来的 `mtdN`、偏移、长度或升级包格式。
- `fwupgrade` 的 erase/write 顺序及返回值处理不应被当作可恢复、原子升级流程。虽已有 U7 当前运行实例的 Linux `/proc/mtd` 逻辑分区表，但没有 U-Boot 环境核验、programmer 文件到物理芯片/地址范围的对应关系和经验证的恢复路径；因此不调用它，也不做实验性刷写。
- OpenWrt 适配工程可以先构建在独立介质或可恢复的开发板环境；在明确 bootloader、flash map、rootfs/kernel 分区和救援方法前，不生成面向此设备的可刷镜像。
- `adjust_power` 静态引用 `/dev/mtd5`；用户提供的当前 U7 `/proc/mtd` 将 mtd5 标为 `dsd1`。这是当次 Linux MTD 逻辑编号与名称的对应，不证明程序读写的实际内容/偏移、DSD 内部结构、其它固件版本映射，或可安全读写。不得为验证而运行 `adjust_power` 或相关写入路径。

## `adjust_power` 的交叉证据

静态字符串显示此程序以 `/dev/mtd5` 为来源，处理 `/tmp/dsd_temp.bin`、`/tmp/dsd_temp2.bin`、`/tmp/dsd.bin`，并保留 `band0`/`band1` 的总功率及 `PA1`/`PA2` 项目和 checksum 文本。`main` 的选项处理对应帮助信息中的 `-g`（读取配置）、`-s <arguments>`（设置）与 `-r`（成功后重启）；设置路径构造 `cmscfg -s -nwimax_current_max_tx_power -v%d` 命令，重启分支可见 `reboot 2` 命令。分析仅静态确认命令字符串与调用路径，未执行程序或这些命令。结合用户确认型号 `MGFS39E2527A-01` 为 2.5–2.7 GHz PA，这支持固件存在 WiMAX 射频功率/校准管理路径；但不能据此推断 `/dev/mtd5` 的分区用途、DSD 结构、各值的物理单位，或具体哪颗 PA 对应 PA1/PA2。

## 复现

```sh
python3 -m pip install -r analysis/requirements-analysis.txt
python3 analysis/disassemble_flash_tools.py
python3 analysis/disassemble_adjust_power.py
```

脚本读取已归档 U7 rootfs 中的 ELF，并写出静态汇编文本；不会运行 ELF。
