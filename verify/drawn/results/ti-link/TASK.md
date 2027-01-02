# A TI-83 Plus on the calculator link (DBUS)

Calculators of Texas Instruments talk to each other and to a computer over a cable with two wires. There is no clock: each bit is a handshake, in which the receiver acknowledges the bit on the other wire.
**You are the calculator, a TI-83 Plus. At the other end is a computer.** It asks whether you are ready, asks for your version, and may send you packets of data, whose sum you check.

## Wires

| Name | Kind | At rest |
|---|---|---|
| `TIP` | `od`: open drain with pull-up, both sides pull it low or let go | high |
| `RING` | `od`, the same | high |

Never drive a wire high. At rest you pull neither wire. You start to send only to answer a packet.

## A bit

Both wires are high. Then, for either direction:

1. The **sender** pulls one wire low: **`TIP` for a 0, `RING` for a 1**. It leaves the other wire alone.
2. The **receiver** pulls the **other** wire low. That acknowledges the bit.
3. The sender sees this and lets go of its wire.
4. The receiver sees that wire high and lets go of the other. Both wires are high again, and the next bit may begin.

Each side holds its wire until the step of the other side has come, however long that takes (up to the 100 ms below). Bytes go **least significant bit first**, and nothing marks where a byte begins or ends.
Example: 73h is 1 1 0 0 1 1 1 0 on the wires, so the sender pulls `RING RING TIP TIP RING RING RING TIP`.

Your limits, measured on the wires:

| | |
|---|---|
| Your steps 2, 3 and 4, each after the edge that it follows | at most 50 us |
| Both wires high before you begin a bit (any bit of yours, also the first of a packet) | at least 5 us |
| ... and at most, between two bits of one packet, also from byte to byte | 200 us |
| ... and at most, before the first bit of a packet that you have to send | 5 ms |

What the computer keeps:

| | |
|---|---|
| Its steps 2, 3 and 4 | 1 to 200 us after yours |
| Both wires high before it begins a bit | at least 2 us inside a packet, at most about 1 ms |
| Both wires high before it begins a packet, also right after one of yours or one that wants no answer | at least 20 us; inside an exchange at most 20 ms, otherwise any time |
| Slow moments: now and then it takes longer in one of its steps or between two bits, perhaps more than once in a packet | less than 85 ms each |

It doesn't send while you have to answer.

## Packets

| Byte | |
|---|---|
| 0 | machine ID of the **sender**: **23h** the computer, **73h** you |
| 1 | command |
| 2, 3 | length of the data, low byte first |
| 4 ... | only in packets with data: the data, then the sum in two bytes, low byte first |

The **sum** is the sum of all data bytes, as a 16-bit number (start value 0, a carry beyond 16 bits is dropped). The four bytes before the data are not in it. There is no other check.
Worked example: the data `02 16 01 00 00 03 09 01 00 00 00` have the sum 0026h, so your packet is `73 15 0B 00 02 16 01 00 00 03 09 01 00 00 00 26 00`. The data `FF 80 90` have the sum 020Fh, sent as `0F 02`.

| Command | Name | Data |
|---|---|---|
| 68h | ready? | no |
| 2Dh | request version | no |
| 09h | CTS (clear to send) | no |
| 15h | DATA | yes, and a sum |
| 56h | ACK | no |
| 5Ah | ERR (the sum was wrong, send again) | no |

There are no other commands here. Whether a packet has data depends on the **command alone**. In a packet without data, bytes 2 and 3 have no meaning and **need not be 0**: take them and ignore them; the packet ends after them.
In your own packets without data they are `00 00`. DATA packets that you receive have 1 to 32 bytes of data.

## What you do

| The computer sends | You |
|---|---|
| ready? (comes only outside a version exchange) | send ACK: `73 56 00 00` |
| request version (the same) | send ACK |
| CTS (comes only after a request for the version) | send ACK, and then DATA with the 11 bytes of your version |
| ERR, after your DATA | send the same DATA packet again, without an ACK before it; as often as ERR comes |
| ACK, after your DATA | nothing: the exchange is over |
| DATA with the right sum (comes only outside a version exchange) | send ACK. The contents are not used |
| DATA with a wrong sum | send ERR: `73 5A 00 00`. The computer may send a next packet of any kind |

**Packets of other machines.** A packet whose machine ID is not 23h is not for you. (Real calculators also accept some other IDs, such as 02h or 82h; here you don't.) Take it to its end like any other: acknowledge each of its bits, and if its command is DATA, take its data and its sum. But send no packet in answer,
whatever its command and whether or not its sum is right. It changes nothing: if it comes in the middle of an exchange (say between your ACK and CTS, or after your DATA), the exchange goes on after it.

## When the other side hangs

If a packet or a bit has begun and **neither wire changes for 100 ms (90 to 110 ms)**, give up. (Real calculators wait 2 s.) The time counts from the last change on either wire, not from the start of the packet. This holds

- in every step of the handshake, as receiver and as sender, and also when the computer holds both wires low at once;
- between two bits of a packet, with both wires high: the computer has stopped inside its packet.

To give up means:

- Let go of both wires, if you still hold one. So a wire that you hold is released 90 to 110 ms after the last change.
- Forget the packet, whether you were receiving or sending it, and the exchange it was part of. Don't send it again on your own.
- Pull nothing until **both** wires have been high together. A wire that the computer still holds low is not a new bit.
- Then wait for a new packet, which begins with its first bit.

A computer that hangs leaves its side of the wires as it is for at least 112 ms, counted from the same change as your 100 ms, also when you have let go before. If it held both wires, it lets go of both at the same time. After a hang both wires are high for at least 1 ms, and then it begins with a new packet.
While no packet and no bit is under way, nothing hangs: you wait for the next packet without a limit.

## Host command

| Command | Argument | Result | When |
|---|---|---|---|
| `set_version` | `bytes`, 11 of them, each 0 to 255 | none | only while both wires are at rest and no exchange is under way. The computer begins after the command is done |

These are the data of your DATA packet, in the order in which they are sent. They hold until the next `set_version`, for any number of exchanges. Each DATA packet, also one that is sent again, has the contents of the last `set_version`.
The computer asks for the version only after the first `set_version`, but the other packets, such as ready?, may come before it.
