"""python linux/run.py [-v]: does the Linux kernel accept the chip as a USB mouse?

An unchanged Ubuntu kernel boots in QEMU. Its driver for USB over a network (USB/IP) sends every transfer here, and a host controller of ours
(partner/usb.py) carries it out packet by packet on the wires of the simulated chip. Simulated time runs only while something is on the bus.

The kernel's driver does two things by itself that a real port does on the wires: the bus reset and SET_ADDRESS. The host controller here does
them instead, in the order that Linux uses for a low-speed device.

fetch.sh gets QEMU and the kernel. FIRMWARE=DIR takes test_usb_ls.py from another place."""

import glob
import os
import re
import select
import socket
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "../partner"), os.path.join(HERE, "..")]
from lib.needs import needs  # noqa: E402
if "FIRMWARE" in os.environ:
    sys.path[:0] = [os.environ["FIRMWARE"], os.path.join(HERE, "../../sw"), os.path.join(HERE, "../../test")]
    import test_usb_ls  # noqa: F401
KERNEL = os.environ.get("KERNEL", os.path.join(HERE, "kernel"))
MODULES = ["usbip-core", "vhci-hcd", "hid", "usbhid", "hid-generic"]
SUBMIT, UNLINK, RET_SUBMIT, RET_UNLINK = 1, 2, 3, 4
EPIPE, ECONNRESET, EPROTO = -32, -104, -71


def image(folder, port, seconds, *flags):
    """The initial RAM disk: one program and the modules. `flags`: for the compiler"""
    needs(f"{KERNEL}/boot", "a Linux kernel: run linux/fetch.sh first")
    root = os.path.join(folder, "root")
    os.makedirs(root)
    names = []
    for m in MODULES:
        (packed,) = glob.glob(f"{KERNEL}/lib/modules/*/kernel/drivers/**/{m}.ko.zst", recursive=True)
        subprocess.run(["zstd", "-dq", packed, "-o", f"{root}/{m}.ko"], check=True)
        names.append(f'"/{m}.ko"')
    subprocess.run(["gcc", "-static", "-O1", f"-DPORT={port}", f"-DSECONDS={seconds}", "-DMODULES=" + ",".join(names), *flags, os.path.join(HERE, "init.c"),
                    "-o", f"{root}/init"], check=True)
    with open(f"{folder}/initrd", "wb") as f:
        subprocess.run(["cpio", "-o", "-H", "newc", "--quiet"], cwd=root, input="\n".join(sorted(os.listdir(root))).encode(), stdout=f, check=True)
    return f"{folder}/initrd"


class Bridge:
    """Transfers from the kernel (USB/IP) to packets on the chip's wires."""

    def __init__(self, link, reports, talk=print, **clock):
        import usb
        self.u, self.h, self.link, self.talk = usb, usb.Host(**clock), link, talk
        self.reports, self.waiting, self.log, self.fresh = list(reports), [], [], True
        self.opened = None                                      # when a program first listened to the mouse

    def reply(self, seq, status, data=b"", length=None):
        self.link.sendall(struct.pack(">5I iIIII 8x", RET_SUBMIT, seq, 0, 0, 0, status, len(data) if length is None else length, 0, 0, 0) + data)

    def control(self, setup, data):
        """(status, data): what a host controller makes of a transfer."""
        kind, number, value, _, length = struct.unpack("<BBHHH", setup)
        try:
            if length and kind & 0x80:
                got = self.h.read(setup)
                out = (EPIPE, b"") if got is None else (0, got)
            else:
                assert not length, "data from the computer: not in this bridge"
                out = (0, b"") if self.h.write(setup) else (EPIPE, b"")
        except AssertionError as e:
            self.talk("bridge:", e)
            out = EPROTO, b""
        self.log.append((setup.hex(), out[0], out[1].hex()))
        self.talk(f"bridge: {setup.hex()} -> {out[0]} {out[1].hex()}")
        if self.fresh:                                          # the first answer came from address 0; now what a port does
            self.fresh = False
            self.h.reset()
            if self.h.write(self.u.set_address(3)):
                self.h.address = 3
        return out

    def take(self, n):
        out = b""
        while len(out) < n:
            part = self.link.recv(n - len(out))
            if not part:
                raise EOFError
            out += part
        return out

    def serve(self):
        """Until the kernel hangs up."""
        while True:
            if not self.waiting or select.select([self.link], [], [], 0)[0]:
                try:
                    head = self.take(48)
                except (EOFError, ConnectionError):
                    return
                command, seq, _, inward, ep = struct.unpack(">5I", head[:20])
                if command == UNLINK:
                    other = struct.unpack(">I", head[20:24])[0]
                    found = [w for w in self.waiting if w[0] == other]
                    self.waiting = [w for w in self.waiting if w[0] != other]
                    self.link.sendall(struct.pack(">5I i 24x", RET_UNLINK, seq, 0, 0, 0, ECONNRESET if found else 0))
                    continue
                length = struct.unpack(">I", head[24:28])[0]
                data = b"" if inward else self.take(length)
                if ep == 0:
                    status, got = self.control(head[40:48], data)
                    self.reply(seq, status, got, None if inward else len(data))
                else:
                    self.waiting.append((seq, ep, length))
                    self.opened = self.opened or time.time()
                continue
            seq, ep, length = self.waiting[0]                   # the kernel waits for a report: ask the chip
            # Linux throws away what comes in the first 50 ms after a program opens the device
            if self.reports and time.time() > self.opened + 0.5 and hasattr(self.u.fw, "send_report") and self.u.run(self.u.fw.send_report(self.h.b.host, self.reports[0])):
                self.reports.pop(0)
            r = self.h.in_(endpoint=ep)
            if r and r.name in self.u.usb.DATAS:
                self.waiting.pop(0)
                self.reply(seq, 0, r.payload[:length])
            else:
                self.h.wait(500)
                time.sleep(0.02)


def linux(reports=(), seconds=20, talk=lambda *_: None, bridge=Bridge, flags=(), **clock):
    """Boots, plugs the chip in, moves the mouse. `clock`: how bad the computer's is. Returns (what the kernel and init printed, the control transfers)."""
    door = socket.create_server(("127.0.0.1", 0))
    with tempfile.TemporaryDirectory() as folder:
        initrd = image(folder, door.getsockname()[1], seconds, *flags)
        (kernel,) = glob.glob(f"{KERNEL}/boot/vmlinuz-*")
        with open(f"{folder}/console", "w") as out:
            q = subprocess.Popen(["qemu-system-x86_64", "-nographic", "-no-reboot", "-m", "256", "-kernel", kernel, "-initrd", initrd,
                                  "-append", "console=ttyS0 rdinit=/init net.ifnames=0 loglevel=7", "-nic", "user,model=virtio-net-pci", "-monitor", "none"],
                                 stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        try:
            door.settimeout(180)
            link, _ = door.accept()
            port = bridge(link, reports, talk, **clock)
            port.serve()
            q.wait(60)
        finally:
            q.kill()
            q.wait()
        return open(f"{folder}/console", errors="replace").read(), port.log


def moves(text):
    """What a program in that Linux sees: for each report a dictionary of (type, code): value."""
    out = [{}]
    for t, code, value in re.findall(r"BENCH event (\d+) (\d+) (-?\d+)", text):
        if t == "0":
            out.append({})
        else:
            out[-1][int(t), int(code)] = int(value)
    return out[:-1]


if __name__ == "__main__":
    REPORTS = [bytes(r) for r in ((0, 10, 0, 0), (0, 0, 10, 0), (0, 246, 0, 0), (0, 0, 246, 0), (1, 0, 0, 0), (0, 0, 0, 0), (0, 0, 0, 1), (4, 127, 129, 255))]
    text, log = linux(REPORTS, talk=print if "-v" in sys.argv else lambda *_: None)
    print("\n".join(line for line in text.splitlines() if re.search(r"BENCH|usb 1|hid|input:|vhci", line)))
