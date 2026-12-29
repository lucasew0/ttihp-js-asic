# Run BRAAVOS on a DE10-Lite: step by step

You need the DE10-Lite, its USB cable, and a computer with Windows 10, Windows 11 or Linux. Quartus does not run on a Mac.
Nothing has to be wired. Nothing is stored on the board: unplug it and it is as it was.

This has only run in simulation so far. You are the first to try it on a board, so what goes wrong is as useful as what works.

## 1. Install Quartus

1. Get the free **Quartus Prime Lite** installer from <https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-current>
   (for Linux, pick the Lite edition for Linux in Altera's download center). It asks for a free account. Any version from 20.1 on should do.
2. In the installer tick **Quartus Prime** and **MAX 10** device support. Leave out the other device families, they are large.

## 2. Get the project

1. Download <https://github.com/lucasew0/ttihp-js-asic/archive/refs/heads/claude/project-thread-ym6kp4.zip>.
2. Unpack all of it to a short path without spaces, such as `C:\braavos`. The project uses files from other folders of it.

## 3. Compile

1. In Quartus: File > Open Project, and choose `fpga/de10_lite/braavos.qpf`.
2. Processing > Start Compilation. Wait until it says it was successful.
3. If it ends with a red error, copy the first red line and send it. That is all we need.

## 4. Load it onto the board

1. Plug the board into USB. Tools > Programmer.
2. Hardware Setup: choose **USB-Blaster**. (Not in the list? See the end.)
3. If the list of files is empty: Add File, `output_files/braavos.sof`.
4. Put **all ten switches down**, press **Start**, wait for 100 %.

## 5. First demo: tilt (all switches down)

- The left two digits show **E5**. That is the name of the tilt sensor on the board, and our chip has just read it.
- Tilt the board to the left and right: a red dot rolls along the LEDs, and the right three digits change.
- Hold KEY1: the dot follows tilting forward and back.

## 6. Second demo: counting (SW8 up)

A circuit beside the chip plays the other end of a bus that we made up. It asks the chip about 10,000 times a second, over one wire,
sometimes with a damaged message or one for somebody else, and checks every answer and the time of every edge.

- Put **SW8** up. The digits count the right exchanges in **thousands**, about ten steps a second. The leftmost LED (LEDR9) is on: nothing has gone wrong.
- Put **SW0** up as well: the digits now show the **wrong** exchanges, one by one. It should be 000000. Put SW0 down again.
- Hold **KEY1** for a second: it cuts the wire. LEDR9 goes out, and with SW0 up you see the wrong ones that this made. So the counter does notice.
- Press **KEY0**: everything starts again from zero.

## 7. What to film

One video of about a minute, without cuts, the whole board in the picture:

1. Switches down, E5 on the digits, tilt the board a few times.
2. SW8 up, let it count for 20 seconds. SW0 up: zero wrong. SW0 down.
3. Hold KEY1 for a second, SW0 up: now there are wrong ones, LEDR9 is out.
4. KEY0, SW0 down: it counts from zero again.

Then leave it counting for as long as you like, overnight is best, and take two photos: one of the digits, one with SW0 up. Write down how long it ran.

## 8. What to send back

- the video and the two photos, or a description of what you saw instead
- from `fpga/de10_lite/output_files`: `braavos.fit.summary`, `braavos.sta.summary` and `braavos.flow.rpt`
- the version of Quartus (Help > About)

If `braavos.sta.summary` has a negative slack, send it all the same: we then have to change the project, and the results don't count yet.

## The USB-Blaster is missing

**Windows:** open Device Manager with the board plugged in and find USB-Blaster (it may stand under Other devices). Update driver > Browse my computer,
and choose the folder `quartus\drivers\usb-blaster` inside the folder where Quartus was installed. Then close the Programmer and open it again.
If Windows refuses the driver, send us the message. Please don't switch off Windows' security for this; another computer is the better way.

**Linux:** as root, write this one line into `/etc/udev/rules.d/51-usbblaster.rules`, then unplug the board and plug it in again:

```
SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="09fb", ATTR{idProduct}=="6001", MODE="0666"
```

Sources: [Altera's list of systems](https://www.altera.com/design/guidance/software/os-support),
[driver under Linux](https://www.intel.com/content/www/us/en/docs/programmable/683719/current/installing-the-driver-on-linux-systems.html),
[a course that uses the same board under Windows](https://eel3701.ece.ufl.edu/assets/misc/Lab%20Software%20Installation%20(Windows).pdf).
