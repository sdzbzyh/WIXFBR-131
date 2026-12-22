#!/bin/sh
# Cross-build the OpenWrt userland components for WIXFBR-131:
# json-c -> libubox -> ubus (ubusd, ubus, jshn) -> uci
#
# Toolchain: Zig (pip install ziglang) as mips-linux-musleabi, MIPS32R1 保守档（-mcpu=mips32，r2 专属指令零发射，4KEc/24KEc 通吃），
# big-endian, o32, soft-float, statically linked against musl. The binaries
# are static on purpose: the vendor rootfs keeps uClibc 0.9.30 for all
# vendor binaries and nothing must collide with it.
#
# Usage: build_components.sh [BUILD_DIR]
set -eu

BUILD_DIR="${1:-${WIXFBR_BUILD_DIR:-$HOME/wixfbr-build}}"
SRC_DIR="$BUILD_DIR/src"
TOOLCHAIN="$BUILD_DIR/toolchain"
PREFIX="$BUILD_DIR/target/usr"
NPROC="$(nproc 2>/dev/null || echo 2)"
PATCH_DIR="$(cd "$(dirname "$0")" && pwd)/patches"

command -v cmake >/dev/null || { echo "FATAL: cmake not found (pip install cmake)" >&2; exit 1; }

# --- locate zig --------------------------------------------------------------
if [ -n "${ZIG:-}" ] && [ -x "$ZIG" ]; then
    :
elif ZIG="$(python3 -c 'import ziglang, os; print(os.path.join(os.path.dirname(ziglang.__file__), "zig"))' 2>/dev/null)" && [ -x "$ZIG" ]; then
    :
else
    echo "FATAL: zig not found. Install with: pip install --user --break-system-packages ziglang" >&2
    exit 1
fi
echo "zig: $ZIG ($("$ZIG" version))"

# --- toolchain wrappers ------------------------------------------------------
mkdir -p "$TOOLCHAIN"
cat > "$TOOLCHAIN/mips-openwrt-linux-musl-gcc" <<EOF
#!/bin/sh
# Zig/musl cross wrapper for WIXFBR-131 OpenWrt port builds.
# Trailing -Wno-sign-compare: newer musl CMSG macros trip upstream -Werror builds.
exec "$ZIG" cc -target mips-linux-musleabi -mcpu=mips32+soft_float "\$@" -Wno-sign-compare
EOF
chmod +x "$TOOLCHAIN/mips-openwrt-linux-musl-gcc"

# jshn (libubox) links the shared blobmsg_json target; force the static one so
# every shipped binary is a self-contained static musl executable (nothing may
# collide with the vendor uClibc 0.9.30 loader namespace).
sed -i 's/TARGET_LINK_LIBRARIES(jshn blobmsg_json ${json})/TARGET_LINK_LIBRARIES(jshn blobmsg_json-static ubox-static ${json})/' \
    "$SRC_DIR/libubox/CMakeLists.txt"

cat > "$TOOLCHAIN/mips-toolchain.cmake" <<EOF
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR mips)
set(CMAKE_C_COMPILER $TOOLCHAIN/mips-openwrt-linux-musl-gcc)
set(CMAKE_CXX_COMPILER $TOOLCHAIN/mips-openwrt-linux-musl-gcc)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
EOF

export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig"
PKGCONF="$BUILD_DIR/host/bin/pkg-config"
[ -x "$PKGCONF" ] || { echo "FATAL: $PKGCONF missing; run build_host_tools.sh first" >&2; exit 1; }

build_one() {
    name="$1"; shift
    echo "== building $name =="
    rm -rf "$BUILD_DIR/$name-build"
    cmake -S "$SRC_DIR/$name" -B "$BUILD_DIR/$name-build" \
        -DCMAKE_TOOLCHAIN_FILE="$TOOLCHAIN/mips-toolchain.cmake" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DCMAKE_PREFIX_PATH="$PREFIX" \
        -DPKG_CONFIG_EXECUTABLE="$PKGCONF" \
        -DCMAKE_EXE_LINKER_FLAGS="-static -Wl,--strip-all" \
        "$@" > "$BUILD_DIR/$name-cmake.log" 2>&1 &&
        cmake --build "$BUILD_DIR/$name-build" -j"$NPROC" >> "$BUILD_DIR/$name-cmake.log" 2>&1 &&
        cmake --install "$BUILD_DIR/$name-build" >> "$BUILD_DIR/$name-cmake.log" 2>&1 || {
            echo "FATAL: $name build failed; tail of $BUILD_DIR/$name-cmake.log:" >&2
            tail -25 "$BUILD_DIR/$name-cmake.log" >&2
            exit 1
        }
}

# local fixes for the 2.6.29 device kernel (idempotent)
for p in "$PATCH_DIR"/ubus-*.patch; do
    patch -d "$SRC_DIR/ubus" -p1 -R -s -f --dry-run < "$p" >/dev/null 2>&1 ||
        patch -d "$SRC_DIR/ubus" -p1 -s -f < "$p"
done

build_one json-c -DBUILD_SHARED_LIBS=OFF -DBUILD_STATIC_LIBS=ON -DDISABLE_WERROR=ON
build_one libubox -DBUILD_LUA=OFF -DBUILD_EXAMPLES=OFF
build_one ubus    -DBUILD_LUA=OFF -DBUILD_EXAMPLES=OFF -DBUILD_STATIC=ON
build_one uci     -DBUILD_LUA=OFF -DBUILD_STATIC=ON

# --- verify ABI: ELF32 big-endian MIPS, statically linked --------------------
python3 - "$PREFIX" <<'EOF'
import struct, sys
from pathlib import Path
prefix = Path(sys.argv[1])
expected = {
    "bin/jshn": None, "bin/ubus": None, "bin/uci": None, "sbin/ubusd": None,
}
for rel in expected:
    data = (prefix / rel).read_bytes()
    assert data[:4] == b"\x7fELF", rel
    assert data[4] == 1, f"{rel}: not ELF32"
    assert data[5] == 2, f"{rel}: not big-endian"
    e_type, e_machine = struct.unpack_from(">HH", data, 16)
    assert e_type in (2, 3), f"{rel}: not an executable ELF"
    assert e_machine == 8, f"{rel}: not MIPS"
    e_flags = struct.unpack_from(">I", data, 36)[0]
    abi = e_flags & 0x0000F000
    arch = (e_flags >> 28) & 0xF
    assert abi == 0x1000, f"{rel}: not o32 (e_flags={e_flags:#x})"
    assert arch == 5, f"{rel}: not EF_MIPS_ARCH_32/mips32r1 (e_flags={e_flags:#x}) — R1 保守档契约 2026-12-18"
    print(f"{rel}: ELF32 BE MIPS o32 mips32r1 static OK ({len(data)} bytes)")
EOF

echo "OpenWrt userland components installed in $PREFIX"
