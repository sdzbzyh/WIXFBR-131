#!/bin/sh
# One-shot build for the WIXFBR-131 OpenWrt stage-1 hybrid image.
#
# Usage: run_all.sh [BUILD_DIR]
#   BUILD_DIR defaults to $WIXFBR_BUILD_DIR or ~/wixfbr-build.
#
# Requirements: gcc, make, python3, tar, curl, sudo; cmake via `pip install
# cmake ninja`; zig via `pip install --user --break-system-packages ziglang`.
# Network: github.com / codeload.github.com only.
set -eu

BUILD_DIR="${1:-${WIXFBR_BUILD_DIR:-$HOME/wixfbr-build}}"
export WIXFBR_BUILD_DIR="$BUILD_DIR"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== 1/5 fetch sources ==="
"$SCRIPT_DIR/fetch_sources.sh" "$BUILD_DIR"

echo "=== 2/5 host tools (xz, squashfs-tools 4.7.5) ==="
"$SCRIPT_DIR/build_host_tools.sh" "$BUILD_DIR"

echo "=== 3/5 cross components (json-c, libubox, ubus, uci) ==="
"$SCRIPT_DIR/build_components.sh" "$BUILD_DIR"

echo "=== 4/5 assemble image (root) ==="
sudo env WIXFBR_BUILD_DIR="$BUILD_DIR" python3 "$SCRIPT_DIR/assemble_image.py"

echo "=== 5/5 offline tests ==="
python3 -m unittest discover -s "$REPO_DIR/openwrt-port/tests" -v

echo "All done: $REPO_DIR/artifacts/openwrt-u7/"
