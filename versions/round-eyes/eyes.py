# Liquid single-colour eyes for a Raspberry Pi Pico with a Pimoroni Pico
# Display 2.0 (320x240 ST7789). Each eye is a blob that stretches,
# bends, ripples and melts from one shape into the next.
import framebuf
import gc
import math
import random
import time
from array import array

import micropython
import rp2
import uctypes
from machine import PWM, SPI, Pin, freq, mem32

COLOURS = (  # red, green, blue; the first is used until another is chosen
    ("MINT", (70, 248, 173)),
    ("NEON", (70, 255, 61)),
    ("MOONLIGHTER", (3, 236, 147)),  # the portal in the game's artwork
    ("MOONLIGHT", (150, 255, 185)),
    ("AQUA", (0, 255, 200)),
    ("LIME", (120, 255, 0)),
    ("SKY", (50, 160, 255)),
    ("VIOLET", (160, 80, 255)),
    ("PINK", (255, 80, 170)),
    ("CORAL", (255, 85, 50)),
    ("AMBER", (255, 170, 0)),
    ("MOON", (235, 240, 255)),
)
COLOUR_FILE = "colour.txt"

SCK, MOSI, CS, DC, BACKLIGHT = 18, 19, 17, 16, 20
SPI_DATA, SPI_STATUS, SPI_TX_REQUEST = 0x4003C008, 0x4003C00C, 16
BUTTONS = (12, 13, 14, 15)  # A, B, X, Y
LED = (6, 7, 8)

W, H = 320, 200   # the animated band; the rest of the screen stays black
TOP = 20          # first screen row of the band
FRAME_MS = 33
TIDY_EVERY = 30  # frames

# Allocate the large frame buffer before the heap gets fragmented.
gc.collect()
BUF = bytearray(W * H * 2)
# The panel refreshes from left to right, so the buffer is stored the same way:
# column by column. In `fb`, x and y are therefore swapped.
fb = framebuf.FrameBuffer(BUF, H, W, framebuf.RGB565)


def rgb(r, g, b):
    c = (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3
    return (c & 0xFF) << 8 | c >> 8  # the panel wants the high byte first




@micropython.viper
def refresh_line() -> int:
    # Ask the panel which line it is refreshing. It answers on the data pin, so
    # borrow both SPI pins and work them by hand. Pins 16 to 19 are DC, CS,
    # clock and data. The answer is where it was at the previous request, so
    # ask twice after a pause.
    sio = ptr32(0xD0000000)  # 1: read, 5: set, 6: clear, 9: output, 10: input
    pins = ptr32(0x40014000)
    sio[6] = 0xF0000
    sio[9] = 0xC0000
    pins[37] = 5
    pins[39] = 5
    v = 0x45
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
    v = 0
    i = 0
    while i < 17:
        j = 0
        while j < 3:  # the panel needs a moment for each bit
            j += 1
        v = (v << 1) | ((sio[1] >> 19) & 1)
        sio[5] = 0x40000
        j = 0
        while j < 3:
            j += 1
        sio[6] = 0x40000
        i += 1
    sio[5] = 0x20000
    pins[37] = 1
    pins[39] = 1
    return v & 0x3FF


class Display:
    def __init__(self):
        # The peripheral clock defaults to 48 MHz, which caps SPI at 24 MHz.
        freq(125_000_000, 125_000_000)
        self.spi = SPI(0, baudrate=62_500_000, sck=Pin(SCK), mosi=Pin(MOSI))
        self.dma = rp2.DMA()
        self.ctrl = self.dma.pack_ctrl(size=0, inc_write=False,
                                       treq_sel=SPI_TX_REQUEST)
        self.busy = False
        self.untidy = 0
        # Set these up after SPI: its default MISO is the same pin as DC.
        self.cs = Pin(CS, Pin.OUT, value=1)
        self.dc = Pin(DC, Pin.OUT, value=1)
        self.bl = PWM(Pin(BACKLIGHT), freq=1000, duty_u16=0)
        self.cmd(0x01)                # software reset
        time.sleep_ms(150)
        self.cmd(0x11)                # leave sleep mode
        time.sleep_ms(120)
        self.cmd(0x3A, b"\x55")       # 16-bit colour
        self.cmd(0x36, b"\x40")       # written in the order it refreshes
        self.cmd(0x21)                # inversion on, as this panel needs
        self.window(0, 240)
        fb.fill(0)
        self.data(BUF)                # 200 of the 240 rows...
        self.data(memoryview(BUF)[:W * 40 * 2])  # ...and the other 40
        self.cmd(0x29)                # display on
        self.left, self.right = 0, W
        self.measure()
        self.bl.duty_u16(50000)

    def wait(self):  # until the frame being sent no longer needs BUF
        if self.busy:
            while self.dma.active() or mem32[SPI_STATUS] & 16:
                pass
            self.cs.value(1)
            self.busy = False

    def cmd(self, c, data=None):
        self.wait()
        self.dc.value(0)
        self.cs.value(0)
        self.spi.write(bytes((c,)))
        self.cs.value(1)
        if data:
            self.data(data)

    def data(self, d):
        self.wait()
        self.dc.value(1)
        self.cs.value(0)
        self.spi.write(d)
        self.cs.value(1)

    def window(self, y, h, x=0, w=W):
        a, b, c, d = y, y + h - 1, x, x + w - 1
        self.cmd(0x2A, bytes((a >> 8, a & 255, b >> 8, b & 255)))
        self.cmd(0x2B, bytes((c >> 8, c & 255, d >> 8, d & 255)))
        self.cmd(0x2C)

    def measure(self):  # how long a refresh takes and how many lines it has
        self.lines = self.period = 0
        self.next = time.ticks_us()
        last = top = 0
        wraps = []
        start = time.ticks_us()
        while len(wraps) < 6:
            now = time.ticks_us()
            if time.ticks_diff(now, start) > 200_000:
                return  # the panel does not say, so just run on time
            line = refresh_line()
            if line < last - 100:
                wraps.append(now)
            top = max(top, line)
            last = line
        self.period = time.ticks_diff(wraps[5], wraps[0]) // 5
        self.lines = top + 1

    def sync(self, left, right):
        # Hold on until the refresh has just passed the part to be sent. The
        # refresh moves faster than the data, so it stays ahead, and the next
        # one arrives too late to catch up: it never shows half a frame.
        early = time.ticks_diff(self.next, time.ticks_us())
        if early > 1000:
            time.sleep_ms(early // 1000)
        if not self.lines:
            self.next = time.ticks_add(time.ticks_us(), FRAME_MS * 1000)
            return
        line_us = self.period / self.lines
        first = left + 16
        # Sending one column takes 65 microseconds.
        final = self.lines + right - int((right - left) * 65 / line_us) - 35
        refresh_line()
        line = refresh_line()
        if not first <= line <= final:
            time.sleep_us(int((first - line) % self.lines * line_us))
        # Every second refresh, waking a little early to line up again.
        self.next = time.ticks_add(time.ticks_us(), 2 * self.period - 1500)

    def show(self):
        # Send only the columns in use now or in the last frame. This returns
        # at once and sends in the background: wait() before drawing again.
        left = max(0, min(W - 1, BOX[1] >> 8))
        right = max(left + 1, min(W, (BOX[3] >> 8) + 1))
        a, b = min(left, self.left), max(right, self.right)
        self.left, self.right = left, right
        self.wait()
        self.window(TOP, H, a, b - a)
        self.sync(a, b)
        self.cmd(0x2C)  # last, as asking for the refresh line cancels it
        self.dc.value(1)
        self.cs.value(0)
        self.busy = True
        self.dma.config(read=memoryview(BUF)[a * H * 2:b * H * 2],
                        write=SPI_DATA, count=(b - a) * H * 2,
                        ctrl=self.ctrl, trigger=True)
        # Tidy memory now, on our own terms, while the screen is being fed.
        self.untidy += 1
        if self.untidy >= TIDY_EVERY:
            self.untidy = 0
            gc.collect()


# ----------------------------------------------------------------- shapes
# Outlines as x, y pairs in pixels around the eye's centre. They all start at
# the top and run clockwise, so any shape can melt into any other.

N = 32


def outline(fn):
    a = array("i", [0] * (N * 2))
    for i in range(N):
        t = 2 * math.pi * i / N
        x, y = fn(math.sin(t), -math.cos(t), t)
        a[2 * i], a[2 * i + 1] = round(x), round(y)
    return a


def blob(rx, ry):
    return outline(lambda x, y, t: (x * rx, y * ry))


def smile():
    # A thick arc with round ends, its points evenly spaced along the edge.
    r, h, bend = 50, 11, 1.1
    outer, cap, inner = (r + h) * bend, math.pi * h, (r - h) * bend
    ex, ey = r * math.sin(bend), -r * math.cos(bend)

    def fn(x, y, t):
        d = t / math.pi * (outer + cap + inner)
        flip = d > outer + cap + inner
        if flip:
            d = 2 * (outer + cap + inner) - d
        if d < outer:
            a = d / (r + h)
            x, y = (r + h) * math.sin(a), -(r + h) * math.cos(a)
        elif d < outer + cap:
            a = bend + (d - outer) / h
            x, y = ex + h * math.sin(a), ey - h * math.cos(a)
        else:
            a = bend - (d - outer - cap) / (r - h)
            x, y = (r - h) * math.sin(a), -(r - h) * math.cos(a)
        return (-x if flip else x), y + 38
    return outline(fn)


def turned(a):  # upside down, still starting at the top
    return array("i", [-a[(i + N) % (N * 2)] for i in range(N * 2)])


def heart():
    # Walk round the curve so its points end up evenly spaced along the edge.
    def at(t):
        return (52 * math.sin(t) ** 3,
                -3.2 * (13 * math.cos(t) - 5 * math.cos(2 * t)
                        - 2 * math.cos(3 * t) - math.cos(4 * t)))

    steps = 240
    walked = [0.0]
    x0, y0 = at(0)
    for i in range(1, steps + 1):
        x, y = at(2 * math.pi * i / steps)
        walked.append(walked[-1] + math.sqrt((x - x0) ** 2 + (y - y0) ** 2))
        x0, y0 = x, y

    def fn(x, y, t):
        goal = t / (2 * math.pi) * walked[-1]
        i = 0
        while walked[i + 1] < goal:
            i += 1
        part = (goal - walked[i]) / (walked[i + 1] - walked[i])
        return at(2 * math.pi * (i + part) / steps)
    return outline(fn)


ROUND = blob(45, 58)
HAPPY = smile()
ASLEEP = turned(HAPPY)
SHAPES = {  # left eye, right eye
    "normal": (ROUND, ROUND),
    "surprised": (blob(54, 72),) * 2,
    "curious": (blob(35, 42), blob(54, 70)),
    "sleepy": (outline(lambda x, y, t: (x * 48, max(y * 48, -4) + 8)),) * 2,
    "happy": (HAPPY, HAPPY),
    "love": (heart(),) * 2,
    "sleep": (ASLEEP, ASLEEP),
}

SINE = array("i", [round(256 * math.sin(2 * math.pi * i / 256))
                   for i in range(256)])


# ---------------------------------------------------------------- physics
# Whole-number maths compiled to machine code; positions are pixels * 256.
# An outline only ever blends between shapes and is then stretched and bent as
# a whole. None of that can push one part of the edge through another.
# par: centre x, y; scale x, y (256 = 1); ripple height, phase;
#      stretch and tilt xx, xy, yy (256 = 1); bend x, y; tilt yx

@micropython.viper
def step(loc: ptr32, vel: ptr32, shape: ptr32, sine: ptr32, par: ptr32,
         out: ptr32, n: int):
    phase = par[5]
    i = 0
    while i < n:
        j = i * 2
        # Every point eases to the new shape in step with the others.
        v = ((vel[j] + ((((shape[j] << 8) - loc[j]) * 44) >> 8)) * 164) >> 8
        vel[j] = v
        loc[j] += v
        x = loc[j]
        j += 1
        v = ((vel[j] + ((((shape[j] << 8) - loc[j]) * 44) >> 8)) * 164) >> 8
        vel[j] = v
        loc[j] += v
        y = loc[j]
        # Two slow waves travel round the edge in opposite directions.
        a = i * 256 // n
        w = sine[(a * 3 + phase) & 255] + sine[(a * 2 - phase) & 255]
        r = 256 + ((w * par[4]) >> 8)
        x = (((x * r) >> 8) * par[2]) >> 8
        y = (((y * r) >> 8) * par[3]) >> 8
        # Tilt, and stretch along the direction of travel...
        a = (x * par[6] + y * par[7]) >> 8
        y = (x * par[11] + y * par[8]) >> 8
        x = a
        # ...and let the far ends trail behind the middle.
        a = y >> 8
        x -= (a * a * par[9]) >> 8
        a = x >> 8
        y -= (a * a * par[10]) >> 8
        out[j - 1] = par[0] + x
        out[j] = par[1] + y
        i += 1


# ---------------------------------------------------------------- drawing
# Smooth-edged shapes: trace() notes in the frame buffer how much of each
# pixel an outline covers, then resolve() turns that into blended colour.

@micropython.viper
def clear(buf: ptr32):
    i = 0
    while i < 4000:  # 8 words of 2 pixels each time round
        buf[0] = 0
        buf[1] = 0
        buf[2] = 0
        buf[3] = 0
        buf[4] = 0
        buf[5] = 0
        buf[6] = 0
        buf[7] = 0
        buf = ptr32(uint(buf) + 32)
        i += 1


@micropython.viper
def smooth(pos: ptr32, out: ptr32, n: int):
    # Three points per spring point, along a rounded B-spline curve.
    m = n * 2
    j = 0
    while j < m:
        a = pos[(j + m - 2) % m]
        b = pos[j]
        c = pos[(j + 2) % m]
        d = pos[(j + 4) % m]
        o = (j >> 1) * 6 + 1 - (j & 1)  # stored as y, x like the buffer
        out[o] = (a * 43 + b * 170 + c * 43) >> 8
        out[o + 2] = (a * 13 + b * 147 + c * 94 + d * 2) >> 8
        out[o + 4] = (a * 2 + b * 94 + c * 147 + d * 13) >> 8
        j += 1


@micropython.viper
def oval(out: ptr32, unit: ptr32, n: int, cx: int, cy: int, rx: int, ry: int):
    j = 0
    while j < n * 2:
        out[j + 1] = cx + unit[j] * rx
        out[j] = cy + unit[j + 1] * ry
        j += 2


@micropython.viper
def trace(buf: ptr16, pts: ptr32, n: int, box: ptr32):
    # Points are y, x in pixels * 256; a row here is a column on the screen.
    m = n * 2
    x0 = pts[m - 2]
    y0 = pts[m - 1]
    j = 0
    while j < m:
        x1 = pts[j]
        y1 = pts[j + 1]
        if x1 < box[0]:
            box[0] = x1
        if y1 < box[1]:
            box[1] = y1
        if x1 > box[2]:
            box[2] = x1
        if y1 > box[3]:
            box[3] = y1
        if y0 != y1:
            if y0 < y1:
                sign = -1
                x = x0
                y = y0
                xb = x1
                yb = y1
            else:
                sign = 1
                x = x1
                y = y1
                xb = x0
                yb = y0
            slope = ((xb - x) << 8) // (yb - y)
            if y < 0:
                x -= (y * slope) >> 8
                y = 0
            end = yb
            if end > 81920:
                end = 81920
            while y < end:
                row = y >> 8
                ny = (row + 1) << 8
                if ny > end:
                    ny = end
                d = (ny - y) * sign
                nx = x + ((slope * (ny - y)) >> 8)
                if ny == yb:
                    nx = xb
                lo = x
                hi = nx
                if lo > hi:
                    lo = nx
                    hi = x
                if lo < 0:
                    lo = 0
                if hi < 0:
                    hi = 0
                if lo > 50687:
                    lo = 50687
                if hi > 50687:
                    hi = 50687
                p = row * 200
                if (lo >> 8) == (hi >> 8):
                    f = ((lo + hi) >> 1) & 255
                    a = (d * (256 - f)) >> 8
                    p += lo >> 8
                    buf[p] = buf[p] + a
                    buf[p + 1] = buf[p + 1] + d - a
                else:
                    part = (d << 8) // (hi - lo)
                    left = d
                    while lo < hi:
                        px = lo >> 8
                        e = (px + 1) << 8
                        if e >= hi:
                            e = hi
                            q = left
                        else:
                            q = ((e - lo) * part) >> 8
                        left -= q
                        f = ((lo + e) >> 1) - (px << 8)
                        a = (q * (256 - f)) >> 8
                        px += p
                        buf[px] = buf[px] + a
                        buf[px + 1] = buf[px + 1] + q - a
                        lo = e
                x = nx
                y = ny
        x0 = x1
        y0 = y1
        j += 2


@micropython.asm_thumb
def colour_in(r0, r1, r2, r3):  # first word, words per row, rows, shades
    mov(r4, 128)
    add(r4, r4, r3)
    ldrh(r7, [r4, 0])       # r7: two pixels of full colour
    lsl(r4, r7, 16)
    orr(r7, r4)
    lsl(r1, r1, 2)
    label(ROW)
    push({r0, r1, r2})
    add(r1, r0, r1)         # r1: end of the row
    mov(r5, 0)              # r5: coverage so far, 256 is all of a pixel
    label(NEXT)
    cmp(r0, r1)
    bge(ROW_DONE)
    ldr(r4, [r0, 0])
    cmp(r4, 0)
    bne(EDGE)
    cmp(r5, 0)
    beq(SKIP)               # outside: leave it black
    asr(r6, r5, 8)
    cmp(r6, 1)
    blt(EDGE)
    str(r7, [r0, 0])        # inside: full colour
    label(SKIP)
    add(r0, 4)
    b(NEXT)
    label(EDGE)             # blend each of the two pixels
    lsl(r6, r4, 16)
    asr(r6, r6, 16)
    add(r5, r5, r6)
    mov(r6, r5)
    cmp(r6, 0)
    bge(PLUS1)
    neg(r6, r6)
    label(PLUS1)
    lsr(r6, r6, 2)
    cmp(r6, 64)
    ble(FITS1)
    mov(r6, 64)
    label(FITS1)
    lsl(r6, r6, 1)
    add(r6, r6, r3)
    ldrh(r6, [r6, 0])
    strh(r6, [r0, 0])
    asr(r6, r4, 16)
    add(r5, r5, r6)
    mov(r6, r5)
    cmp(r6, 0)
    bge(PLUS2)
    neg(r6, r6)
    label(PLUS2)
    lsr(r6, r6, 2)
    cmp(r6, 64)
    ble(FITS2)
    mov(r6, 64)
    label(FITS2)
    lsl(r6, r6, 1)
    add(r6, r6, r3)
    ldrh(r6, [r6, 0])
    strh(r6, [r0, 2])
    add(r0, 4)
    b(NEXT)
    label(ROW_DONE)
    pop({r0, r1, r2})
    mov(r4, 100)
    lsl(r4, r4, 2)
    add(r0, r0, r4)
    sub(r2, 1)
    bgt(ROW)


def resolve(buf, shades, box):  # only the box that holds something
    left = max(0, box[0] >> 9)  # in pixels * 256; words hold 2 pixels
    right = min(H // 2, (box[2] >> 9) + 2)
    top = max(0, box[1] >> 8)
    end = min(W, (box[3] >> 8) + 1)
    if left < right and top < end:
        colour_in(uctypes.addressof(buf) + top * H * 2 + left * 4,
                  right - left, end - top, shades)


# How bright each step from black to the full colour is, corrected for the eye.
LEVELS = array("H", [int(256 * (i / 64) ** 0.55) for i in range(65)])
SHADES = array("H", [0] * 65)


class Paint:
    # The colour in use, and the fade when it changes.
    def __init__(self):
        self.index = 0
        try:
            with open(COLOUR_FILE) as f:
                name = f.read().strip()
            self.index = [n for n, c in COLOURS].index(name)
        except (OSError, ValueError):
            pass
        self.colour = COLOURS[self.index][1]
        self.steps = 0
        self.mix()

    def mix(self):
        r, g, b = self.colour
        for i, level in enumerate(LEVELS):
            SHADES[i] = rgb(r * level >> 8, g * level >> 8, b * level >> 8)

    def next(self):
        self.index = (self.index + 1) % len(COLOURS)
        self.steps = 8

    def save(self):
        with open(COLOUR_FILE, "w") as f:
            f.write(COLOURS[self.index][0])

    def update(self):  # once a frame
        if self.steps:
            goal = COLOURS[self.index][1]
            self.colour = tuple([c + (g - c) // self.steps
                                 for c, g in zip(self.colour, goal)])
            self.steps -= 1
            self.mix()


paint = Paint()
BOX = array("i", [0] * 4)  # top, left, bottom, right of what is drawn
CURVE = array("i", [0] * (N * 6))
UNIT = array("i", [round(256 * f(2 * math.pi * i / 16))
                   for i in range(16) for f in (math.sin, lambda t: -math.cos(t))])


def drop(x, y, rx, ry):
    oval(CURVE, UNIT, 16, int(x * 256), int(y * 256), int(rx), int(ry))
    trace(BUF, CURVE, 16, BOX)


def begin():
    clear(BUF)
    BOX[0] = BOX[1] = 1 << 20
    BOX[2] = BOX[3] = -(1 << 20)


def finish():
    resolve(BUF, SHADES, BOX)


def include_columns(left, right):  # for anything drawn after finish()
    BOX[1] = min(BOX[1], left << 8)
    BOX[3] = max(BOX[3], right << 8)


@micropython.viper
def glide(now: ptr32, to: ptr32, par: ptr32):
    # Springs for x, y, width, height and tilt, all * 4096. `now` holds each
    # value and its speed; `to` the five targets and the size spring's pull.
    i = 0
    while i < 5:
        k = 51
        if i > 1:
            k = to[5]
        if i == 4:
            k = 77
        j = i * 2
        v = ((now[j + 1] + (((to[i] - now[j]) * k) >> 8)) * 184) >> 8
        now[j + 1] = v
        now[j] = now[j] + v
        i += 1
    if now[2] > 655360:  # land on the floor, 160 pixels down
        now[2] = 655360
        now[3] = 0 - ((now[3] * 77) >> 8)
    par[0] = now[0] >> 4
    par[1] = now[2] >> 4
    # Never past flat, which would turn the eye inside out.
    w = now[4] >> 4
    if w < 20:
        w = 20
    h = now[6] >> 4
    if h < 20:
        h = 20
    par[2] = w
    par[3] = h
    # Stretch along the direction of travel; speeds are pixels * 256.
    vx = now[1] >> 4
    vy = now[3] >> 4
    ax = vx
    if ax < 0:
        ax = 0 - ax
    ay = vy
    if ay < 0:
        ay = 0 - ay
    speed = ax + ((ay * 3) >> 3)
    if ay > ax:
        speed = ay + ((ax * 3) >> 3)
    xx = 256
    yy = 256
    xy = 0
    if speed > 2:
        s = (speed * 10) >> 8
        if s > 77:
            s = 77
        q = (s * 3) >> 1
        ux = (vx << 8) // speed
        uy = (vy << 8) // speed
        xx = 256 - (s >> 1) + ((q * ((ux * ux) >> 8)) >> 8)
        yy = 256 - (s >> 1) + ((q * ((uy * uy) >> 8)) >> 8)
        xy = (q * ((ux * uy) >> 8)) >> 8
    # Sine and cosine by series, plenty for tilts this small.
    a = now[8]
    b = (a * a) >> 12
    d = a - ((a * b) >> 12) // 6
    c = 4096 - (b >> 1) + ((b * b) >> 12) // 24
    par[6] = (xx * c + xy * d) >> 12
    par[7] = (xy * c - xx * d) >> 12
    par[11] = (xy * c + yy * d) >> 12
    par[8] = (yy * c - xy * d) >> 12
    v = (vx * 27) >> 8
    if v > 252:
        v = 252
    if v < -252:
        v = -252
    par[9] = v
    v = (vy * 27) >> 8
    if v > 180:
        v = 180
    if v < -180:
        v = -180
    par[10] = v


class Eye:
    def __init__(self, x, side):
        self.home = x
        self.side = side
        self.loc = array("i", [v * 256 for v in ROUND])
        self.vel = array("i", [0] * (N * 2))
        self.par = array("i", [0] * 12)
        self.pts = array("i", [0] * (N * 2))
        self.now = array("i", [x << 12, 0, 100 << 12, 0, 4096, 0, 4096, 0,
                               0, 0])
        self.to = array("i", [0] * 6)
        self.wobble = 0

    def update(self, mood, gx, gy, shut, ripple, phase):
        w, h, k = (1.16, 0.08, 128) if shut else (1.0, 1.0, 67)
        self.pose(SHAPES[mood][self.side], gx, gy, w, h, 0, k, ripple, phase)

    def pose(self, shape, dx, dy, w, h, tilt, k, ripple, phase):
        # Ease towards this shape, offset, size and tilt; k (of 256) is how
        # briskly it changes size.
        to = self.to
        to[0] = int((self.home + dx) * 4096)
        to[1] = int((100 + dy) * 4096)
        to[2] = int(w * 4096)
        to[3] = int(h * 4096)
        to[4] = int(tilt * 4096)
        to[5] = k
        p = self.par
        glide(self.now, to, p)
        self.wobble = self.wobble * 230 >> 8
        p[4] = ripple + (self.wobble >> 8)
        p[5] = phase + self.side * 70
        step(self.loc, self.vel, shape, SINE, p, self.pts, N)

    def kick(self, power):  # make the whole blob wobble for a moment
        self.wobble = power * 256

    def draw(self):
        smooth(self.pts, CURVE, N)
        trace(BUF, CURVE, N * 3, BOX)


# --------------------------------------------------------------- behaviour

BLINK_MS = 130
NAP_AFTER_MS = 90_000
NAP_MS = 25_000


class Face:
    def __init__(self):
        now = time.ticks_ms()
        self.mood = "normal"
        self.eyes = (Eye(92, 0), Eye(228, 1))
        self.drops = []
        self.gx = self.gy = 0
        self.shut_until = now
        self.wink = None
        self.again = False
        self.next_blink = time.ticks_add(now, 1500)
        self.next_gaze = time.ticks_add(now, 800)
        self.next_mood = time.ticks_add(now, 6000)
        self.touched = now

    def set_mood(self, mood, now, ms):
        self.mood = mood
        self.next_mood = time.ticks_add(now, ms)
        if mood in ("sleep", "sleepy"):
            return
        power = 14 if mood == "surprised" else 7
        for e in self.eyes:
            e.kick(power)
            self.splash(e, 3 if mood == "surprised" else 1)

    def splash(self, eye, n):
        for _ in range(n):
            if len(self.drops) < 8:
                side = random.choice((-1, 1))
                self.drops.append([eye.home + self.gx + side * 38,
                                   70 + self.gy, side * random.uniform(1, 4),
                                   random.uniform(-7, -4),
                                   random.randint(4, 8)])

    def press(self, i, now):
        self.touched = now
        if self.mood == "sleep":
            self.set_mood("surprised", now, 1800)
        else:
            self.set_mood(("happy", "love", "surprised", "sleep")[i], now,
                          NAP_MS if i == 3 else 5000)

    def think(self, now):
        def due(t):
            return time.ticks_diff(now, t) >= 0

        if due(self.next_mood):
            if self.mood == "sleep":
                self.touched = now
                self.set_mood("surprised", now, 1500)
            elif self.mood == "sleepy":
                self.set_mood("sleep", now, NAP_MS)
            elif time.ticks_diff(now, self.touched) > NAP_AFTER_MS:
                self.set_mood("sleepy", now, 5000)
            elif self.mood != "normal":
                self.set_mood("normal", now, random.randint(6000, 12000))
            else:
                self.set_mood(random.choice(("happy", "happy", "curious",
                                             "curious", "surprised", "love")),
                              now, random.randint(2500, 4500))

        if due(self.next_blink):
            self.again = not self.again and random.random() < 0.2
            self.wink = random.randint(0, 1) if random.random() < 0.08 else None
            self.shut_until = time.ticks_add(now, BLINK_MS)
            self.next_blink = time.ticks_add(
                now, 400 if self.again else random.randint(1800, 5000))

        if due(self.next_gaze):
            x = y = 0
            if random.random() > 0.35:
                x, y = random.randint(-28, 28), random.randint(-18, 18)
            self.gx, self.gy = x, y
            self.next_gaze = time.ticks_add(now, random.randint(600, 2400))

    def update(self, now):
        self.think(now)
        m = self.mood
        gx, gy = self.gx, self.gy
        if m in ("sleep", "sleepy"):
            gx, gy = 0, 14 + 5 * math.sin(now / 700)
        elif m in ("happy", "love"):
            gx, gy = gx * 0.4, gy * 0.4 + 5 * math.sin(now / 130)
        shut = m != "sleep" and time.ticks_diff(self.shut_until, now) > 0
        ripple = 3 if m in ("happy", "sleep") else 5
        phase = (now // 11) & 255
        for i, e in enumerate(self.eyes):
            e.update(m, gx, gy, shut and self.wink in (None, i), ripple, phase)
        for d in self.drops:
            d[0] += d[2]
            d[1] += d[3]
            d[3] += 0.7
        self.drops = [d for d in self.drops if d[1] < H + 12]

    def draw(self, now):
        begin()
        for e in self.eyes:
            e.draw()
        for x, y, vx, vy, r in self.drops:
            long = r + int(abs(vy) * 0.6)  # drops stretch as they fall
            drop(x, y, r, long)
        if self.mood == "sleep":  # bubbles drift up
            for i in range(3):
                t = ((now // 4 + i * 333) % 1000) / 1000
                r = 3 + 6 * t
                drop(262 + 8 * math.sin(t * 9) + 34 * t, 82 - 72 * t, r, r)
        finish()


def run(ms=None):
    lcd = Display()
    buttons = [Pin(n, Pin.IN, Pin.PULL_UP) for n in BUTTONS]
    was = [1] * len(buttons)
    for n, v in zip(LED, paint.colour):  # a faint matching glow; active low
        PWM(Pin(n), freq=1000, duty_u16=65535 - v * 20)
    face = Face()
    start = time.ticks_ms()
    frames = 0
    while ms is None or time.ticks_diff(time.ticks_ms(), start) < ms:
        now = time.ticks_ms()
        for i, b in enumerate(buttons):
            v = b.value()
            if was[i] and not v:
                face.press(i, now)
            was[i] = v
        face.update(now)
        lcd.wait()
        face.draw(now)
        lcd.show()  # also sets the pace
        frames += 1
    return frames
