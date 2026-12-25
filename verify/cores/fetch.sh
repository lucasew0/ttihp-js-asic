#!/bin/sh
# Get the independent cores at the commits that the tests were written against. They are other
# people's work under their own licences (MIT, Apache, GPL, LGPL, CC0), so they are not copied here.
set -e
cd "$(dirname "$0")" && mkdir -p ip && cd ip
get() {
  [ -d "$3" ] && return
  git init -q "$3" && git -C "$3" fetch -q --depth 1 "https://github.com/$1" "$2" && git -C "$3" checkout -q FETCH_HEAD
}
get alexforencich/verilog-uart 1b867e53af738e4a8bc7c839ca2f1c07f40382dc uart
get alexforencich/verilog-i2c a65be4045e898a52e791c6ee71f8f79a7cd2e129 i2c
# nandland/spi-slave is no use here: its MISO moves at the edge on which the controller reads it
get janschiefer/verilog_spi b7ecd170f107e060fb57e267755bde7228b71fe9 spi-slave
get nandland/spi-master 1ab581969f8ea2f794072a144b55cd74e5a54f34 spi-master
get WangXuan95/FPGA-CAN 49e4413d2cd74747e42d00c2f079e4d8253147b3 can
get nand2mario/usb_hid_host 746c9aa58e8b0990bd207361a25322c6dc5fc148 usb
get freecores/jtag 1a0d7572ddbde137c3c7d0a80928f8894c3e6d7d jtag
get freecores/ps2 b2c3d78332fe4943feac65286c9949114e1d4560 ps2
get Wren6991/OpenDAP 0fdf995be06c9f26379d811d08d0cbc104f34c03 swd
