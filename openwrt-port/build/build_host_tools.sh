#!/bin/sh
# Build host tools for the WIXFBR-131 OpenWrt port image build:
#   - xz/liblzma 5.4.1        (host, for squashfs-tools)
#   - squashfs-tools 4.7.5    (mksquashfs/unsquashfs with legacy LZMA, id 2)
#   - pkg-config shim         (reads .pc files; CMake FindPkgConfig needs it)
#
# Usage: build_host_tools.sh [BUILD_DIR]
# Requires: gcc, make, cmake (e.g. `pip install cmake ninja`), python3.
set -eu

BUILD_DIR="${1:-${WIXFBR_BUILD_DIR:-$HOME/wixfbr-build}}"
SRC_DIR="$BUILD_DIR/src"
HOST_PREFIX="$BUILD_DIR/host"
REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
NPROC="$(nproc 2>/dev/null || echo 2)"

command -v cmake >/dev/null || { echo "FATAL: cmake not found (pip install cmake)" >&2; exit 1; }
[ -d "$SRC_DIR/xz-5.4.1" ] && [ -d "$SRC_DIR/squashfs-tools-4.7.5" ] || {
    echo "FATAL: sources missing; run fetch_sources.sh first" >&2; exit 1; }

mkdir -p "$HOST_PREFIX/bin"

# --- xz / liblzma (host) -----------------------------------------------------
if [ ! -f "$HOST_PREFIX/lib/liblzma.a" ]; then
    echo "== building xz (host liblzma) =="
    cmake -S "$SRC_DIR/xz-5.4.1" -B "$BUILD_DIR/xz-build" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOST_PREFIX" \
        -DXZ_NLS=OFF -DXZ_TOOL_LZMA=OFF -DXZ_TOOL_LZMAINFO=OFF -DXZ_TOOL_XZ=OFF \
        -DXZ_TOOL_XZDIFF=OFF -DXZ_TOOL_XZGREP=OFF -DXZ_TOOL_XZLESS=OFF -DXZ_TOOL_XZMORE=OFF \
        > "$BUILD_DIR/xz-cmake.log" 2>&1
    cmake --build "$BUILD_DIR/xz-build" -j"$NPROC" >> "$BUILD_DIR/xz-cmake.log" 2>&1
    cmake --install "$BUILD_DIR/xz-build" >> "$BUILD_DIR/xz-cmake.log" 2>&1
fi

# --- squashfs-tools 4.7.5 with legacy LZMA (compression id 2) ----------------
if [ ! -x "$HOST_PREFIX/bin/mksquashfs" ]; then
    echo "== building squashfs-tools 4.7.5 (legacy LZMA) =="
    make -C "$SRC_DIR/squashfs-tools-4.7.5/squashfs-tools" -j"$NPROC" \
        GZIP_SUPPORT=0 XZ_SUPPORT=0 LZO_SUPPORT=0 LZ4_SUPPORT=0 ZSTD_SUPPORT=0 \
        LZMA_XZ_SUPPORT=1 COMP_DEFAULT=lzma \
        INCLUDEDIR="-I$HOST_PREFIX/include" LDFLAGS="-L$HOST_PREFIX/lib" \
        > "$BUILD_DIR/squashfs-build.log" 2>&1
    cp "$SRC_DIR/squashfs-tools-4.7.5/squashfs-tools/mksquashfs" "$HOST_PREFIX/bin/mksquashfs"
    cp "$SRC_DIR/squashfs-tools-4.7.5/squashfs-tools/unsquashfs" "$HOST_PREFIX/bin/unsquashfs"
fi

# --- pkg-config shim ---------------------------------------------------------
cp "$REPO_DIR/openwrt-port/build/pkg-config-shim" "$HOST_PREFIX/bin/pkg-config"
chmod +x "$HOST_PREFIX/bin/pkg-config"

"$HOST_PREFIX/bin/mksquashfs" -version | head -1
"$HOST_PREFIX/bin/unsquashfs" -version | head -1
echo "Host tools installed in $HOST_PREFIX/bin"
