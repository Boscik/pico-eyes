# Runs on the Pico, started by `pico.py screenshot`. Reads the picture back out
# of the display's own memory, so it shows what is really on the screen.
# Each column of 240 RGB565 pixels is printed as 12 short lines of hex, because
# long ones can lose characters over USB: column, piece, data, checksum.
import binascii

import micropython
from machine import SPI, Pin

DC, CS, SCK, DATA = 16, 17, 18, 19

spi = SPI(0, baudrate=20_000_000, sck=Pin(SCK), mosi=Pin(DATA))
cs = Pin(CS, Pin.OUT, value=1)
dc = Pin(DC, Pin.OUT, value=1)


def command(c, data=b""):
    dc.value(0)
    cs.value(0)
    spi.write(bytes((c,)))
    dc.value(1)
    if data:
        spi.write(data)
    cs.value(1)


@micropython.viper
def read_pixels(out: ptr8, count: int):
    # The display answers on the data pin, so work both SPI pins by hand.
    sio = ptr32(0xD0000000)  # 1: read, 5: set, 6: clear, 9: output, 10: input
    pins = ptr32(0x40014000)
    sio[6] = 0xF0000
    sio[9] = 0xC0000
    pins[37] = 5
    pins[39] = 5
    v = 0x2E  # "read memory"
    i = 0
    while i < 8:
        if v & 0x80:
            sio[5] = 0x80000
        else:
            sio[6] = 0x80000
        v <<= 1
        sio[5] = 0x40000
        i += 1
        sio[6] = 0x40000
    sio[10] = 0x80000
    sio[5] = 0x10000
    n = -1  # the first 8 bits mean nothing
    while n < count:
        bits = 24
        if n < 0:
            bits = 8
        v = 0
        i = 0
        while i < bits:
            j = 0
            while j < 3:  # give the display time to put up each bit
                j += 1
            v = (v << 1) | ((sio[1] >> 19) & 1)
            sio[5] = 0x40000
            j = 0
            while j < 3:
                j += 1
            sio[6] = 0x40000
            i += 1
        if n >= 0:  # one byte per colour in, 5 + 6 + 5 bits out
            c = ((v >> 8) & 0xF800) | ((v >> 5) & 0x7E0) | ((v >> 3) & 0x1F)
            out[n * 2] = c >> 8
            out[n * 2 + 1] = c & 255
        n += 1
    sio[5] = 0x20000
    pins[37] = 1
    pins[39] = 1


column = bytearray(480)
for x in range(320):
    at = bytes((x >> 8, x & 255))
    command(0x2A, b"\x00\x00\x00\xef")
    command(0x2B, at + at)
    read_pixels(column, 240)
    for i in range(12):
        piece = bytes((x >> 8, x & 255, i)) + column[i * 40:i * 40 + 40]
        print("#" + binascii.hexlify(piece).decode()
              + "%08x" % (binascii.crc32(piece) & 0xFFFFFFFF))
