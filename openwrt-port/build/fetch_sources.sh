#!/bin/sh
# Fetch pinned sources for the WIXFBR-131 OpenWrt port (host tools + userland).
#
# Only github.com / codeload.github.com are required. Every tarball is
# SHA-256 verified against the pins below before extraction.
#
# Usage: fetch_sources.sh [BUILD_DIR]
#   BUILD_DIR defaults to $WIXFBR_BUILD_DIR or ~/wixfbr-build.
set -eu

BUILD_DIR="${1:-${WIXFBR_BUILD_DIR:-$HOME/wixfbr-build}}"
SRC_DIR="$BUILD_DIR/src"
mkdir -p "$SRC_DIR"

fetch() {
    # fetch <url> <sha256> <output-name> <target-dir>
    url="$1"; sha="$2"; name="$3"; dir="$4"
    if [ -f "$SRC_DIR/$name.sha256" ] && [ "$(cat "$SRC_DIR/$name.sha256")" = "$sha" ] \
        && [ -d "$SRC_DIR/$dir" ]; then
        echo "skip: $dir (already fetched)"
        return 0
    fi
    if [ ! -f "$SRC_DIR/$name" ] || [ "$(cat "$SRC_DIR/$name.sha256" 2>/dev/null)" != "$sha" ]; then
        echo "fetch: $url"
        curl -sL --retry 3 -o "$SRC_DIR/$name" "$url"
    fi
    echo "$sha  $SRC_DIR/$name" | sha256sum -c - >/dev/null || {
        echo "FATAL: sha256 mismatch for $name (expected $sha); delete $SRC_DIR/$name and retry" >&2
        exit 1
    }
    echo "$sha" > "$SRC_DIR/$name.sha256"
    top="$(tar tzf "$SRC_DIR/$name" | head -1 | cut -d/ -f1)"
    rm -rf "$SRC_DIR/$dir"
    tar xzf "$SRC_DIR/$name" -C "$SRC_DIR"
    if [ "$top" != "$dir" ]; then
        mv "$SRC_DIR/$top" "$SRC_DIR/$dir"
    fi
    echo "ok: $dir"
}

# Host: squashfs-tools 4.7.5 (legacy LZMA / squashfs compression id 2)
fetch "https://codeload.github.com/plougher/squashfs-tools/tar.gz/refs/tags/4.7.5" \
    "547b7b7f4d2e44bf91b6fc554664850c69563701deab9fd9cd7e21f694c88ea6" \
    "squashfs-tools-4.7.5.tar.gz" "squashfs-tools-4.7.5"

# Host: xz 5.4.1 (liblzma for the squashfs-tools LZMA_XZ backend)
fetch "https://codeload.github.com/tukaani-project/xz/tar.gz/refs/tags/v5.4.1" \
    "65909aecb4a82556b19cead60ea6b10ae93332162ad2406f9639c10ac62d2ad1" \
    "xz-v5.4.1.tar.gz" "xz-5.4.1"

# Target userland (OpenWrt components), pinned by commit:
fetch "https://codeload.github.com/json-c/json-c/tar.gz/51c007087ff0b86f228be5ef918fac6542f7b7c2" \
    "51f4a9b151c3a92289e5e161a5841fc02d0b3171caf4710e9072818b4f8e7af1" \
    "json-c.tar.gz" "json-c"

fetch "https://codeload.github.com/openwrt/libubox/tar.gz/859f7dc923ed3bc9c4f33f8acbd4487fcf1d0bf7" \
    "40ab177efbe89d7a9ff64c11a684689b5e20cc43afe0af663c40ae6218f35055" \
    "libubox.tar.gz" "libubox"

fetch "https://codeload.github.com/openwrt/ubus/tar.gz/faa929a7e720815e972768ce1bb04c4e572a1332" \
    "1ad860340f13b18225890456bdb80950babcad5f3a4145640bf2457b35bd6ed2" \
    "ubus.tar.gz" "ubus"

fetch "https://codeload.github.com/openwrt/uci/tar.gz/74f6277aabffc943d026f406df57c22595134c42" \
    "cb6d18d21b23f9416e8ebbfb5ee1f598ca8ff3f127da8f4ca2008b4e06b77ed5" \
    "uci.tar.gz" "uci"

echo "All sources fetched into $SRC_DIR"
