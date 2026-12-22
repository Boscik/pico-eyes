# Cute animated eyes for a Raspberry Pi Pico with a 320x240 ST7789 display.
import framebuf
import gc
import math
import random
import time
from array import array
from machine import PWM, SPI, Pin, freq

BOARD = "pimoroni"  # or "waveshare" for the Waveshare Pico-LCD-2

PINS = {
    "pimoroni": dict(spi=0, sck=18, mosi=19, cs=17, dc=16, rst=None, bl=20,
                     buttons=(12, 13, 14, 15), led=(6, 7, 8)),
    "waveshare": dict(spi=1, sck=10, mosi=11, cs=9, dc=8, rst=12, bl=13,
                      buttons=(15, 17, 19, 21), led=None),
}

W, H = 320, 200   # the animated band; the rest of the screen stays black
TOP = 20          # first screen row of the band

# Allocate the large frame buffer before the heap gets fragmented.
gc.collect()
BUF = bytearray(W * H * 2)
fb = framebuf.FrameBuffer(BUF, W, H, framebuf.RGB565)


def rgb(r, g, b):
    c = (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3
    return (c & 0xFF) << 8 | c >> 8  # the panel wants the high byte first


BG = 0
WHITE = rgb(255, 250, 240)
IRIS = rgb(40, 190, 200)
IRIS_DARK = rgb(15, 110, 150)
PUPIL = rgb(15, 15, 35)
SHINE = rgb(255, 255, 255)
BLUSH = rgb(240, 110, 130)
HEART = rgb(255, 60, 110)
ZZZ = rgb(130, 160, 255)


class Display:
    def __init__(self, p):
        # The peripheral clock defaults to 48 MHz, which caps SPI at 24 MHz.
        freq(125_000_000, 125_000_000)
        self.spi = SPI(p["spi"], baudrate=62_500_000,
                       sck=Pin(p["sck"]), mosi=Pin(p["mosi"]))
        # Set these up after SPI: its default MISO is the same pin as DC.
        self.cs = Pin(p["cs"], Pin.OUT, value=1)
        self.dc = Pin(p["dc"], Pin.OUT, value=1)
        self.bl = PWM(Pin(p["bl"]), freq=1000, duty_u16=0)
        if p["rst"] is not None:
            rst = Pin(p["rst"], Pin.OUT, value=0)
            time.sleep_ms(20)
            rst.value(1)
            time.sleep_ms(120)
        self.cmd(0x01)                # software reset
        time.sleep_ms(150)
        self.cmd(0x11)                # leave sleep mode
        time.sleep_ms(120)
        self.cmd(0x3A, b"\x55")       # 16-bit colour
        self.cmd(0x36, b"\x70")       # landscape
        self.cmd(0x21)                # inversion on, as this panel needs
        self.window(0, 240)
        fb.fill(BG)
        self.data(BUF)                # 200 rows...
        self.data(memoryview(BUF)[:W * 40 * 2])  # ...and the other 40
        self.cmd(0x29)                # display on
        self.window(TOP, H)
        self.bl.duty_u16(50000)

    def cmd(self, c, data=None):
        self.dc.value(0)
        self.cs.value(0)
        self.spi.write(bytes((c,)))
        self.cs.value(1)
        if data:
            self.data(data)

    def data(self, d):
        self.dc.value(1)
        self.cs.value(0)
        self.spi.write(d)
        self.cs.value(1)

    def window(self, y, h):
        e = y + h - 1
        self.cmd(0x2A, bytes((0, 0, (W - 1) >> 8, (W - 1) & 255)))
        self.cmd(0x2B, bytes((y >> 8, y & 255, e >> 8, e & 255)))
        self.cmd(0x2C)

    def show(self):
        self.cmd(0x2C)
        self.data(BUF)


# ---------------------------------------------------------------- drawing

LX, RX, CY = 92, 228, 92
EW, EH = 52, 64


def ell(x, y, rx, ry, c):
    if rx >= 1 and ry >= 1:
        fb.ellipse(int(x), int(y), int(rx), int(ry), c, True)


def open_eye(x, y, w, h, op, gx, gy, iris, lid):
    # Every height scales with `op`, so the iris stays inside a closing eye.
    rx, ry = EW * w, EH * h
    if op < 0.09:
        fb.fill_rect(int(x - rx), int(y - 3), int(rx * 2), 6, WHITE)
        return
    ell(x, y, rx, ry * op, WHITE)
    ix, iy, r = x + gx, y + gy * op, 33 * iris
    ell(ix, iy, r, r * op, IRIS_DARK)
    ell(ix, iy + 2 * op, r * 0.86, r * 0.86 * op, IRIS)
    ell(ix, iy, r * 0.62, r * 0.62 * op, PUPIL)
    ell(ix - r * 0.32, iy - r * 0.38 * op, r * 0.27, r * 0.27 * op, SHINE)
    ell(ix + r * 0.34, iy + r * 0.36 * op, r * 0.13, r * 0.13 * op, SHINE)
    if lid > 0.02:  # drooping upper lid
        top = y - ry * op
        fb.fill_rect(int(x - rx - 1), int(top - 1), int(rx * 2 + 3),
                     int(ry * op * 2 * lid) + 1, BG)


def arc_eye(x, y, up, op=1.0):
    # A thick crescent: up is a smiling eye, down is a sleeping one.
    s = 1 if up else -1
    ell(x, y, 50, 36 * op, WHITE)
    ell(x, y + s * 20 * op, 50, 36 * op, BG)


_heart = array("h", [0] * 10)


def heart(x, y, s, op):
    r = s * 0.55
    ell(x - s * 0.5, y - s * 0.25 * op, r, r * op, HEART)
    ell(x + s * 0.5, y - s * 0.25 * op, r, r * op, HEART)
    pts = (-0.88, 0.145, 0, 1, 0.88, 0.145, 0.5, -0.25, -0.5, -0.25)
    for i in range(0, 10, 2):
        _heart[i] = int(pts[i] * s)
        _heart[i + 1] = int(pts[i + 1] * s * op)
    fb.poly(int(x), int(y), _heart, HEART, True)
    ell(x - s * 0.58, y - s * 0.42 * op, s * 0.17, s * 0.13 * op, SHINE)


def zed(x, y, s):
    x, y, s = int(x), int(y), int(s)
    t = max(2, s // 5)
    fb.fill_rect(x, y, s, t, ZZZ)
    fb.fill_rect(x, y + s - t, s, t, ZZZ)
    for i in range(t):
        fb.line(x + s - t + i, y + t, x + i, y + s - t, ZZZ)


def blush():
    ell(44, 172, 22, 10, BLUSH)
    ell(276, 172, 22, 10, BLUSH)


# --------------------------------------------------------------- behaviour

# mood: left size, right size, iris size, upper lid
LOOKS = {
    "normal": (1.0, 1.0, 1.0, 0.0),
    "surprised": (1.14, 1.14, 0.68, 0.0),
    "curious": (0.82, 1.15, 1.05, 0.0),
    "sleepy": (1.0, 1.0, 1.0, 0.5),
}
LED = {"love": (40, 0, 12), "happy": (25, 14, 0), "sleep": (0, 0, 8)}
BLINK_MS = 190
NAP_AFTER_MS = 90_000
NAP_MS = 25_000


class Face:
    def __init__(self):
        now = time.ticks_ms()
        self.mood = "normal"
        self.pending = None
        self.look = list(LOOKS["normal"])
        self.gx = self.gy = self.tx = self.ty = 0.0
        self.blink_at = None
        self.wink = False
        self.again = False
        self.next_blink = time.ticks_add(now, 1500)
        self.next_gaze = time.ticks_add(now, 800)
        self.next_mood = time.ticks_add(now, 6000)
        self.touched = now

    def blink(self, now, wink=False):
        self.blink_at = now
        self.wink = wink

    def set_mood(self, mood, now, ms):
        # The change happens behind closed eyes, halfway through a blink.
        self.pending = mood
        self.blink(now)
        self.next_mood = time.ticks_add(now, ms)

    def press(self, i, now):
        self.touched = now
        if self.mood == "sleep":
            self.set_mood("surprised", now, 1800)
        else:
            self.set_mood(("happy", "love", "surprised", "sleep")[i], now,
                          NAP_MS if i == 3 else 5000)

    def update(self, now):
        due = lambda t: time.ticks_diff(now, t) >= 0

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

        if self.blink_at is None and due(self.next_blink):
            if self.again:
                self.again = False
            else:
                self.again = random.random() < 0.2
            self.blink(now, not self.again and random.random() < 0.08)
            self.next_blink = time.ticks_add(
                now, 280 if self.again else random.randint(1800, 5000))

        if due(self.next_gaze):
            if random.random() < 0.35:
                self.tx = self.ty = 0.0
            else:
                self.tx = random.uniform(-15, 15)
                self.ty = random.uniform(-15, 15)
            self.next_gaze = time.ticks_add(now, random.randint(500, 2400))

        # Ease everything towards its target; eyes dart, lids drift.
        self.gx += (self.tx - self.gx) * 0.45
        self.gy += (self.ty - self.gy) * 0.45
        want = LOOKS.get(self.mood)
        if want:
            for i in range(4):
                self.look[i] += (want[i] - self.look[i]) * 0.25

        op = 1.0
        if self.blink_at is not None:
            t = time.ticks_diff(now, self.blink_at) / BLINK_MS
            if t >= 0.5 and self.pending:
                self.mood, self.pending = self.pending, None
            if t >= 1:
                self.blink_at = None
            else:
                op = abs(2 * t - 1)
        return op

    def draw(self, now, op):
        fb.fill(BG)
        m = self.mood
        if m == "happy":
            y = CY + 10 + 5 * math.sin(now / 130)
            arc_eye(LX, y, True, max(op, 0.2))
            arc_eye(RX, y, True, max(op, 0.2))
            blush()
        elif m == "love":
            s = 44 + 5 * math.sin(now / 140)
            heart(LX, CY, s, max(op, 0.08))
            heart(RX, CY, s, max(op, 0.08))
            blush()
        elif m == "sleep":
            y = CY + 16 + 4 * math.sin(now / 700)
            arc_eye(LX, y, False)
            arc_eye(RX, y, False)
            for i in range(3):
                t = ((now // 4 + i * 333) % 1000) / 1000
                zed(252 + 6 * math.sin(t * 6) + 42 * t, 66 - 64 * t,
                    7 + 9 * t)
        else:
            a, b, iris, lid = self.look
            gx, gy = self.gx, self.gy
            if m == "sleepy":
                gx, gy = gx * 0.3, 14
                lid += 0.06 * math.sin(now / 500)
            open_eye(LX, CY, a, a, op, gx * a, gy * a, iris * min(a, 1), lid)
            open_eye(RX, CY, b, b, 1.0 if self.wink else op,
                     gx * b, gy * b, iris * min(b, 1), lid)


def run(ms=None):
    p = PINS[BOARD]
    lcd = Display(p)
    buttons = [Pin(n, Pin.IN, Pin.PULL_UP) for n in p["buttons"]]
    was = [1] * len(buttons)
    led = None
    if p["led"]:  # active low
        led = [PWM(Pin(n), freq=1000, duty_u16=65535) for n in p["led"]]
    face = Face()
    shown = None
    start = time.ticks_ms()
    frames = 0
    while ms is None or time.ticks_diff(time.ticks_ms(), start) < ms:
        now = time.ticks_ms()
        for i, b in enumerate(buttons):
            v = b.value()
            if was[i] and not v:
                face.press(i, now)
            was[i] = v
        face.draw(now, face.update(now))
        lcd.show()
        frames += 1
        if led and face.mood != shown:
            shown = face.mood
            for ch, v in zip(led, LED.get(shown, (0, 0, 0))):
                ch.duty_u16(65535 - v * 257)
        rest = 33 - time.ticks_diff(time.ticks_ms(), now)  # about 30 fps
        if rest > 0:
            time.sleep_ms(rest)
    return frames
