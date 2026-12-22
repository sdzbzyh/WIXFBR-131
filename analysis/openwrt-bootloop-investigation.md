# WIXFBR-131 OpenWrt boot-loop investigation (U7 baseline)

Status: investigation only; no new image has been prepared or flashed for this report. Preserve the existing OpenWrt hybrid candidate and U7 original. This note is intended to be updated as evidence arrives.

## User-reported device evidence

The serial capture shows U-Boot trying its normal `bootmngr; run stage1; ... run stage2` chain, loading both `/boot/uImageWP` and `/boot/uImageNP`. The WP kernel reports `#200`, then its application at `0xBFC00000` returns; the NP kernel reports `#199`, then BusyBox init starts `/setup_np.msh`, which prints `System startup...`. The capture then returns to U-Boot. On the next pass U-Boot prints `boot_count=1`, `boot_select=0`, `boot_stage=2`. The user reports this is a reboot loop and historically the serial console does not provide useful additional boot information.

This record does not prove the OpenWrt rootfs or `/etc/openwrt.rc` was reached; there is no `openwrt.rc: start ...` marker in the excerpt. Nor does missing output alone prove that the init script did not execute (serial output may be suppressed or cut off).

## Concrete source finding: vendor sysinit is a blocking gate

The candidate image builder changes `/etc/inittab` from the original single entry to:

```
::sysinit:/setup_np.msh
::sysinit:/etc/openwrt.rc
ttyS0::respawn:-/bin/ash
```

The original U7 `/setup_np.msh` is not a short setup routine. In its NP branch it loads `watchdog.ko`, then calls `check_WP_NFS`, which has three indefinite retry loops mounting WP-exported NFS paths (`/var/log`, `/tmp/share`, `/mnt/jffs2`). Only after those mounts does it launch `msg_center` and reset the boot counter. BusyBox init processes `sysinit` entries in order. Therefore the OpenWrt script is gated behind the entire vendor script and cannot run while a vendor NFS wait is stuck. This is a high-priority, source-proven architectural risk that the earlier emulator did not model.

The boot-count sequence is a useful independent clue: the first pass reports `boot_count=0`, while the next pass reports `boot_count=1` and `boot_stage=2`. In the extracted NP `setup_np.msh`, `reset_boot_count` is called only at the end of the non-factory path, after module startup, the WP NFS wait, and `start_process`. If the log is consecutive and the firmware's counter semantics match the script, the prior run did not reach the reset call. This narrows the likely failure window to NP bring-up before that point; it does not identify which command or wait failed.

The vendor watchdog module is a heartbeat monitor, not just a conventional `/dev/watchdog` timer: `analysis/elf-inventory.json` and `strings analysis/extracted/.../watchdog.ko` identify `verify_heartbeat_np/wp/firmware`, `hbfail_limit`, and reboot-on-heartbeat-fail messages. `openwrt.rc` currently tries to feed `/dev/watchdog` every ten seconds, but that cannot be assumed to satisfy the driver's NP/WP/firmware shared-register heartbeat checks. Thus the existing feeder is not evidence that the watchdog reset risk was handled.

## Artifact comparison from the user-confirmed TFTP history

The user confirms: the loop followed TFTP writing `U7-openwrt-rootfs.bin` from Actions run `51039151472` (v7.21, run head `5212c0c`), not a full-chip image. Their fixed command transfers `11,055,104` bytes (`0xa8b000`), erases the `fs0` 12 MiB range (`0xc00000`), then writes exactly `0xa8b000` bytes at offset zero. This rules out accidentally choosing the 16 MiB programmer image. It does not independently verify the bytes served by the TFTP host or a post-write readback; only the transfer size is observed. The earlier image that reached LuCI was v7.15, whose banner was stale (`v7.12`). The CI-committed v7.15 rootfs was recovered from commit `6f1faef`; its SHA-256 is `f260d9edf0ef00cb0fdf90b77c22847be44e377676b4343ebddf105aeb568780` (11,051,008 bytes). The v7.21 rootfs from the run output, preserved in `fbcc788`, has SHA-256 `41b9de46360242fac9a40176c67b3fb342b7d0283f301db2a497fadf45cc4a48` (11,055,104 bytes).

Extracted SquashFS member comparison shows only these five paths differ between those CI rootfs artifacts:

- `etc/openwrt.rc` — ubus socket/rpcd/uhttpd startup configuration changed at v7.18;
- `etc/shadow` — added;
- `ubkk.bin` — updated payload file (not automatically executed by Linux);
- `usr/share/rpcd/acl.d/zz-open.json` — added;
- `usr/share/ucode/luci/dispatcher.uc` — changed LuCI session fallback.

`/etc/inittab` and `/setup_np.msh` are byte-identical between v7.15 and v7.21. Therefore the vendor NFS-gate theory alone does not explain why the known-good v7.15 reaches `openwrt.rc` but the reported v7.21 run appears not to. The cause must be sought in the changed startup file or in how the v7.21 artifact was transferred/selected/read back. The log's missing marker is not sufficient proof that it never executed. The v7.18 socket change in `/etc/openwrt.rc` is the only changed file in this comparison that directly participates in startup; prioritize an exact line-by-line startup-control-flow review there. Do not alter the vendor init ordering until this delta is tested.

## User's successful JFFS2 restore and page access

The user reports that after loading `/boot/openwmx_Ulysses_SPANISH.jffs2` into RAM with `sqload`, erasing `0x140000` bytes at `0xC40000`, and writing the same length back at `0xC40000`, the device reaches the web page, although most functions do not work. The runtime MTD map identifies `0xC40000..0xD80000` as the 1,310,720-byte (`0x140000`) `jffs2` partition (mtd2). The rootfs image's Spanish factory JFFS2 blob has exactly this length (SHA-256 `6ee75204ee618fcc31de50db5dd545b90bf4738c3d3411bb9efe5dd7f57abf22`). The operation therefore restores the vendor writable JFFS2/config partition from the copy embedded in the rootfs; it is not a rootfs replacement. It may overwrite existing persistent configuration. The observed page access is useful evidence that the system progressed farther after this restore, but no post-write readback or detailed boot trace was supplied, so causal attribution to the reboot loop remains provisional.

The large v7.21-vs-v7.15 web-function regression has a direct explanation from the prior harness comparison: v7.21's ubus socket mismatch makes rpcd/uhttpd ubus integration fail. Current v7.22 restores the default socket. Beyond that, this is still vendor Linux 2.6.29 with no procd/netifd `system` or `network` ubus services. Stock LuCI pages that require those services will remain non-functional even after RPC transport works; only pages backed by implemented vendor-compatible RPC/data sources can be expected to work. The current custom device status view was changed to read `/proc` via rpcd, but the full OpenWrt network/system feature set has not been ported.

## Versioned service startup reproduction

Ran both exact CI SquashFS rootfs artifacts under the existing qemu-user Linux 2.6.29 harness, invoking their shipped `/etc/openwrt.rc` and probing HTTP:

- v7.15: rc exits 0, `uhttpd` listens, LuCI login POST returns 302 and sets `sysauth_http` (same observed success class as the user's earlier device report). Its rpcd still logs `Failed to connect to ubus`, so the earlier login used the fallback path.
- v7.21: rc also exits 0 and prints `ready`, but HTTP port 80 refuses connections. `/tmp/openwrt/uhttpd.log` says `Unable to connect to ubus socket` / `Failed to connect to ubus`. Root cause in the exact source delta: v7.18 moved `ubusd` to `/var/run/ubus.sock`, while rpcd/uhttpd/libubus clients continued using their compiled-in `/var/run/ubus/ubus.sock`; the v7.21 script reports “web up” without checking whether uhttpd stayed alive. This conclusively explains why v7.21 loses LuCI access compared with v7.15, though it does not itself explain the observed hardware reboot.
- Current v7.22 source-built rootfs in the same harness: rc exits 0, ubusd and rpcd session object are up, empty-password login returns 302, bad password is rejected, and anonymous ubus/uci access is denied. This remains emulation-only, not proof of hardware boot stability.

The user-reported hardware reset still needs a separate explanation. The serial trace lacks the v7.21 `openwrt.rc` markers, but v7.21 does run to `ready` in the isolated userland harness. The Linux kernel/vendor init/watchdog orchestration is not represented there. Do not claim the socket mismatch caused the reset; it explains the unavailable web server. Between v7.21 and v7.22, `/etc/inittab` and `/setup_np.msh` are unchanged; v7.22 restores the default ubus socket and hardens anonymous RPC access.

## Next diagnostic and repair sequence (no flash until recovery is agreed)

1. Preserve and verify the U7 dump and latest candidate image hashes. Do not alter the normal boot selection or U-Boot environment.
2. Reproduce the actual BusyBox init semantics and source ordering in a disposable rootfs/harness; determine whether `/setup_np.msh` returns in the observed NP path and how init schedules the second sysinit. Do not infer this from a host shell.
3. Check the extracted `init_np`, `/setup_np.msh`, and U7 inittab against exact source, then trace the no-hardware-serial fallback via externally observable network service/packet presence and, if possible, read-only existing logs. No new service should be placed ahead of vendor hardware bring-up without proving it does not interfere with NP/WP.
4. If the sysinit gate is confirmed, make the smallest recoverable scheduling change that allows OpenWrt to start after vendor initialization has launched its required processes, while handling the indefinite NFS wait explicitly. Preserve the normal vendor path and give OpenWrt a bounded, non-destructive start condition. First test offline and in a faithful harness; no change to kernel/U-Boot or flash-write behavior.
5. Keep the current LuCI state as a regression target: reach the login page, authenticate as intended, and remain stable through a cold boot. Validate watchdog behavior and boot-count reset before calling the loop fixed.

## Known limits

The current CI and Unicorn results prove artifact consistency and the payload HTTP state machine, not U7 Linux's two-domain boot orchestration, the vendor watchdog heartbeat contract, or real-device stability. No real-device root cause is yet confirmed. The WP->NP sequence could be part of the intended two-role startup; the precise boot manager/hand-off semantics must be established before changing it.
