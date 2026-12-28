#!/bin/sh
# OpenOCD as built by the xPack project, unpacked beside this script (not installed). 0.12.0 itself cannot do SWD over a socket yet.
set -e
cd "$(dirname "$0")"
V=0.12.0-7
curl -fL -o openocd.tar.gz "https://github.com/xpack-dev-tools/openocd-xpack/releases/download/v$V/xpack-openocd-$V-linux-x64.tar.gz"
tar xzf openocd.tar.gz
mv "xpack-openocd-$V" ip
rm openocd.tar.gz
