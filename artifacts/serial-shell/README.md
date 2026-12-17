# U7/U9 serial-shell candidate images (offline build only)

These are separate 16 MiB candidates built from the two programmer-read inputs. **Per the user's confirmation, U7 is the main/currently running firmware and U9 is the backup firmware.** This confirms their logical roles, not which physical Flash chip or address range each file represents. Verify the actual hardware mapping before any device-side operation.

The sole rootfs change is one line appended to `/etc/inittab`:

```text
ttyS0::respawn:-/bin/ash
```

On a system that boots this rootfs and routes `ttyS0` to its console, this starts an **unauthenticated root shell** (not a `getty` or login prompt). Anyone with console access can obtain root. Use only in a physically controlled test setup; remove/disable the line after recovery work. The shell's availability, serial pinout/electrical levels, and console routing have not been tested on hardware.

## Files

- `U7-programmer-read-shell.bin` — modified candidate based on the user-confirmed main/current U7 firmware
- `U9-programmer-read-shell.bin` — modified candidate based on the user-confirmed backup U9 firmware
- `image-manifest.txt` — SHA-256 hashes, input/output lengths, SquashFS sizes, and build details
- `../../analysis/build_serial_shell_images.py` — reproducible offline builder and in-script extraction/metadata validation

The original `U7.bin` and `U9.bin` remain unchanged. Each candidate replaces the SquashFS at offset zero, retaining its own input image bytes from the end of the rebuilt SquashFS file onward. The rebuilt SquashFS file is 8,728,576 bytes in both cases, safely below the conservative 0x00c00000 boundary; bytes from offset 0x00c00000 to EOF match the corresponding original exactly. This byte-preservation observation does **not** establish the flash chip, full-chip read coverage, partition map, boot slot mapping, or whether full-image programming is appropriate.

## Verification performed

- Both outputs are exactly 16 MiB and contain a valid SquashFS 4:0 filesystem using legacy LZMA and 131,072-byte blocks.
- U7 retains 795 inodes; U9 retains 793. Rootfs extraction was compared against each source archive: all paths, file contents, symlink targets, modes, owners, timestamps, and device nodes match except for the intended `/etc/inittab` addition.
- The builder checks hashes and image size, SquashFS format/size bounds, and source bytes outside the rebuilt filesystem file; it then writes `image-manifest.txt`.
- No programmer/device was accessed and no image was written by the assistant. The user subsequently reported that the U7 candidate built here was run on the device and supplied output showing the exact U7 BusyBox banner, an NP ash prompt, `console=ttyS0`, `boot_select=0`, root on `fs0`, and a live Linux MTD map. This is user-reported evidence that the U7 candidate booted into NP Linux for that run; it is not an assistant-performed test, a recovery test, or proof that full-chip programming was safe.
- The U9 candidate has not been reported tested. The U7 run does not establish that U9 is bootable or that future writes to either physical Flash are safe.

## Rebuild

Requires root privileges to preserve ownership and device nodes, Python 3, GNU tar, and matching SquashFS-tools 4.7.5 binaries built with legacy LZMA support. From the repository root:

```sh
sudo python3 analysis/build_serial_shell_images.py \
  --mksquashfs /path/to/squashfs-tools/mksquashfs \
  --unsquashfs /path/to/squashfs-tools/unsquashfs
```

The default output path is `artifacts/serial-shell/`. The script is an offline file builder; it contains no programmer or device-write operation. Preserve the original inputs and independently verify the selected file and its SHA-256 before any user-directed hardware operation. Confirm the correct device, flash identity/capacity, acquisition coverage, write offset/mode, and recovery path first; this repository does not establish those facts or provide a safe programming recipe.
