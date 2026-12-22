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

The user also confirms that an earlier attempt reached a LuCI login screen. So the sysinit/NFS gate is a source-backed risk and fits the current trace, but cannot by itself explain every prior run. We must preserve that known-good milestone and compare the exact image/version and boot-selection state used then against the current attempt. Between the committed v7.21 artifact and v7.22, `/etc/inittab` is unchanged; current changes affecting boot include rpcd/ubusd/ACL configuration and a few OpenWrt service-start details, while the vendor `setup_np.msh` stays identical.

## Next diagnostic and repair sequence (no flash until recovery is agreed)

1. Preserve and verify the U7 dump and latest candidate image hashes. Do not alter the normal boot selection or U-Boot environment.
2. Reproduce the actual BusyBox init semantics and source ordering in a disposable rootfs/harness; determine whether `/setup_np.msh` returns in the observed NP path and how init schedules the second sysinit. Do not infer this from a host shell.
3. Check the extracted `init_np`, `/setup_np.msh`, and U7 inittab against exact source, then trace the no-hardware-serial fallback via externally observable network service/packet presence and, if possible, read-only existing logs. No new service should be placed ahead of vendor hardware bring-up without proving it does not interfere with NP/WP.
4. If the sysinit gate is confirmed, make the smallest recoverable scheduling change that allows OpenWrt to start after vendor initialization has launched its required processes, while handling the indefinite NFS wait explicitly. Preserve the normal vendor path and give OpenWrt a bounded, non-destructive start condition. First test offline and in a faithful harness; no change to kernel/U-Boot or flash-write behavior.
5. Keep the current LuCI state as a regression target: reach the login page, authenticate as intended, and remain stable through a cold boot. Validate watchdog behavior and boot-count reset before calling the loop fixed.

## Known limits

The current CI and Unicorn results prove artifact consistency and the payload HTTP state machine, not U7 Linux's two-domain boot orchestration, the vendor watchdog heartbeat contract, or real-device stability. No real-device root cause is yet confirmed. The WP->NP sequence could be part of the intended two-role startup; the precise boot manager/hand-off semantics must be established before changing it.
