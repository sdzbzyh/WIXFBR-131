# U7 v7.15 known-good rootfs recovery candidate

This exact CI-built rootfs was used in the user's earlier test that reached the LuCI login screen (the user notes its runtime banner was stale and displayed v7.12). It is preserved as a rollback candidate while the v7.21 startup regression is investigated.

- File: `U7-openwrt-rootfs-v7.15-known-good.bin`
- Size: 11,051,008 bytes
- SHA-256: `f260d9edf0ef00cb0fdf90b77c22847be44e377676b4343ebddf105aeb568780`
- Provenance: CI image artifact committed at `6f1faef` (`build_tag=ci-f3f22b8`), extracted from the U7 full programmer image and checked as a complete SquashFS rootfs.
- Scope: rootfs only. This is **not** the 16 MiB programmer image and does not contain/write the U-Boot partition or other flash partitions.

This file is retained for forensic comparison and recovery planning; its presence is not a recommendation to flash immediately. Before any write, independently verify the target is the intended fs0/rootfs path, preserve a complete known-good device backup and recovery method, and confirm the exact transfer/write procedure. Do not send it to a whole-chip programmer as though it were a full image.
