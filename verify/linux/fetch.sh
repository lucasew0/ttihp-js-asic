#!/bin/sh
# QEMU, and an Ubuntu kernel with its modules, unpacked beside this script (not installed). For Ubuntu 24.04.
set -e
cd "$(dirname "$0")"
V=${1:-$(apt-cache depends linux-image-generic | sed -n 's/.*linux-image-\([0-9].*-generic\)$/\1/p' | head -n 1)}
apt-get install -y --no-install-recommends qemu-system-x86 seabios ipxe-qemu cpio zstd gcc libc6-dev
mkdir -p kernel download
cd download
apt-get download "linux-image-unsigned-$V" "linux-modules-$V" "linux-modules-extra-$V"
for f in *.deb; do dpkg -x "$f" ../kernel; done
