# The Loft bus

*An invented protocol. No chip has hardware for it. This page is all that both sides may rely on: the chip's program and the peer that
judges it were each written from it.*

A controller in the hall asks sensors in the loft over one wire.

1. **Wire.** A pull-up holds it high. Everybody only pulls it low or lets go. At rest it is high.
2. **Bit.** A bit begins when the wire falls and lasts 2 us. The wire is low for 0.5 us in a **1** and for 1.25 us in a **0**, and high for the rest.
3. **Message.** A mark (low for 2.5 us, high for 1 us), then 16 bits, highest first, then 7 check bits, highest first.
   A mark always begins a new message, also in the middle of another one, which is then void.
4. **Check bits.** The remainder of the 16 bits by x^7 + x^3 + 1. The register starts at `1111111` for a request and at `0101010` for an
   answer, so that nobody takes an answer for a request.
5. **Request.** Bits 15-12 address, 11 write, 10-8 register, 7-0 value.
6. **Sensor.** It has eight registers of 16 bits. A write puts the value into the low byte of the register and adds one to its high byte
   (255 becomes 0). Then, for a read and for a write, it answers with the register's 16 bits.
7. **When.** The answer's mark begins 8 to 12 us after the wire fell for the last check bit of the request.
8. **Silence.** To a request with a wrong check, for another address, or not complete, nobody answers, and nothing is written.
9. **Tolerance.** Every sender is within 3 % of these times, and every edge within 0.1 us of its place in the bit.
   After an answer, or 20 us after a request without one, the controller may ask again.
