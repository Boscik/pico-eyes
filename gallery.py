# A numbered gallery of eye animations.
#   A: previous   B: next   X: keep or drop   Y: play only the kept ones
# The numbers of the kept ones are saved on the Pico in picks.txt.
import picture  # first, see there

import framebuf
import math
import random
import time
from array import array

from machine import PWM, Pin

import eyes
from eyes import N, SHAPES, outline, turned

PICKS_FILE = "picks.txt"
PREVIEW_MS = 6000  # how long each kept animation plays after pressing Y

sin, cos, pi = math.sin, math.cos, math.pi


# ------------------------------------------------------------ extra shapes

def polygon(corners):  # N evenly spaced points along straight edges
    ends = corners[1:] + corners[:1]
    lengths = [math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)
               for a, b in zip(corners, ends)]
    total = sum(lengths)

    def fn(x, y, t):
        d = t / (2 * pi) * total
        i = 0
        while i < len(lengths) - 1 and d > lengths[i]:
            d -= lengths[i]
            i += 1
        (x0, y0), (x1, y1) = corners[i], ends[i]
        f = d / lengths[i]
        return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
    return outline(fn)


def mirrored(a):  # left to right, still running clockwise
    out = array("i", a)
    for i in range(N):
        j = (N - i) % N
        out[2 * i], out[2 * i + 1] = -a[2 * j], a[2 * j + 1]
    return out


def soft(v):  # square root that keeps the sign: turns circles into boxes
    return math.sqrt(v) if v > 0 else -math.sqrt(-v)


ROUND = SHAPES["normal"][0]
HAPPY = SHAPES["happy"][0]
ASLEEP = SHAPES["sleep"][0]
HEART = SHAPES["love"][0]
FLAT = SHAPES["sleepy"][0]
CHEEK = turned(FLAT)
STAR = polygon([((62 if i % 2 == 0 else 30) * sin(pi * i / 5),
                 -(62 if i % 2 == 0 else 30) * cos(pi * i / 5))
                for i in range(10)])
BOX = outline(lambda x, y, t: (46 * soft(x), 48 * soft(y)))
PLAIN = BOX  # the everyday eye; use ROUND for round ones
TEAR = outline(lambda x, y, t: (50 * x * abs(sin(t / 2)), 58 * y))
SQUEEZE = polygon([(-30, -46), (40, -10), (40, 10), (-30, 46), (-38, 26),
                   (0, 0), (-38, -26)])  # like >
SQUEEZED = (SQUEEZE, mirrored(SQUEEZE))


# -------------------------------------------------------------- animations
# Each gets the gallery, the seconds since it started and the side (-1 left,
# 1 right) and returns: shape, x and y offset, width, height, tilt.

SHUT = (1.16, 0.08)
OPEN = (1.0, 1.0)


def lids(t, every):  # blink at a steady interval
    return SHUT if t % every > every - 0.14 else OPEN


SPOTS = ((0, 0), (26, -12), (26, 10), (-28, 4), (-10, -18), (0, 0), (-26, 14))


def look(g, t, s):
    x, y = SPOTS[int(t / 2.8) % len(SPOTS)]
    return (PLAIN, x, y) + lids(t, 4.3) + (0,)


def bounce(g, t, s):
    hop = abs(sin(t * 5))
    return HAPPY, 0, 14 - 30 * hop, 1.1 - 0.15 * hop, 0.85 + 0.25 * hop, 0


def heartbeat(g, t, s):
    p = t % 1.1
    big = 1.28 if p < 0.12 or 0.27 < p < 0.39 else 0.95
    return HEART, 0, 4, big, big, 0


def sleep(g, t, s):
    b = sin(t * 1.5)
    if s > 0 and g.every(0.9):
        g.bubble(268, 84)
    return ASLEEP, 0, 16 + 5 * b, 1 + 0.04 * b, 1, 0


def shock(g, t, s):
    p = t % 2.6
    if p < 0.9:
        return PLAIN, 0, 0, 0.8, 0.75, 0
    if s > 0 and g.at(p, 0.95):
        g.splash(92, 60, 3)
        g.splash(228, 60, 3)
    j = 3 * sin(t * 45)
    return PLAIN, j, -4, 1.15, 1.22, 0


def curious(g, t, s):
    d = 1 if t % 3.2 < 1.6 else -1
    big = 1.2 if s == d else 0.78
    return (PLAIN, 18 * d, -6 * s * d, big, big) + (0.2 * d,)


def angry(g, t, s):
    p = t % 2.4
    j = 4 * sin(t * 50) if p > 1.5 else 0
    return FLAT, j - 8 * s, 4, 1.1, 1.05, -0.42 * s


def sad(g, t, s):
    if g.every(1.4):
        g.drop(160 + 80 * s, 142, 0, 1, 7)
    return FLAT, 0, 8 + 4 * sin(t * 1.6), 1, 0.95 + 0.06 * sin(t * 1.6), 0.4 * s


def dizzy(g, t, s):
    a = t * 6 * s
    return (PLAIN, 24 * cos(a), 24 * sin(a), 0.8 + 0.15 * sin(t * 3),
            0.72, 0.5 * sin(t * 3))


def laugh(g, t, s):
    if s > 0 and g.every(0.5):
        d = random.choice((-1, 1))
        g.drop(160 + d * 118, 80, d * 2, -4, 5)
    return (SQUEEZED[s > 0], 0, 8 * sin(t * 22), 1,
            1 + 0.08 * sin(t * 22), 0)


def wink(g, t, s):
    p = t % 3
    if s == (1 if p < 1.5 else -1) and 0.6 < p % 1.5 < 1.1:
        return HAPPY, 0, 8, 1, 0.9, 0.12 * s
    return PLAIN, 0, 0, 1, 1, 0.08


def splat(g, t, s):
    p = t % 2.6
    if p < 0.5:
        return PLAIN, 0, -190, 0.85, 1.25, 0
    if p < 0.85:
        if s > 0 and g.at(p, 0.7):
            g.splash(92, 140, 4)
            g.splash(228, 140, 4)
        return PLAIN, 0, 52, 1.25, 0.4, 0
    return PLAIN, 0, 0, 1, 1, 0


def dance(g, t, s):
    a = sin(t * 4.5)
    return (HAPPY, 24 * a, 10 - 12 * abs(a), 1, 1, 0.35 * a)


def wave(g, t, s):
    a = sin(t * 4 + (0 if s < 0 else pi / 2))
    return PLAIN, 0, 30 * a, 0.9 + 0.12 * a, 0.9 - 0.12 * a, 0


def stars(g, t, s):
    b = 1 + 0.12 * sin(t * 7)
    return STAR, 0, 0, b, b, 0.5 * sin(t * 2.5) * s


def suspicious(g, t, s):
    x = 30 * max(-1, min(1, 1.6 * sin(t * 1.5)))
    return (FLAT, x, 0, 1.12, 0.5 if s < 0 else 0.68, 0)


ROBOT = ((-28, 0), (28, 0), (28, -18), (-28, -18), (0, 0))


def robot(g, t, s):
    x, y = ROBOT[int(t / 0.7) % len(ROBOT)]
    return (BOX, x, y) + lids(t, 2.8) + (0,)


def merge(g, t, s):
    p = t % 4
    if p < 1.2:
        return PLAIN, 0, 0, 0.95, 0.95, 0
    if p < 1.6:
        return PLAIN, -40 * s, 0, 1.15, 0.85, 0
    if p < 3:
        return (PLAIN, -68 * s, 0, 1.3 + 0.1 * sin(t * 6),
                1.15 - 0.1 * sin(t * 6), 0)
    return PLAIN, 14 * s, 0, 0.9, 1.05, 0


def breathe(g, t, s):
    b = sin(t * 1.4)
    return PLAIN, 0, -3 * b, 1 + 0.12 * b, 1 + 0.12 * b, 0


def melt(g, t, s):
    p = t % 2
    if p < 1.1:
        return TEAR, 0, 4 + 10 * p, 1 - 0.15 * p, 0.9 + 0.25 * p, 0
    if g.at(p, 1.15) and s < 0:
        g.drop(92, 170, 0, 1, 9)
        g.drop(228, 170, 0, 1, 9)
    return PLAIN, 0, -4, 1.05, 0.85, 0


ANIMATIONS = (
    ("LOOK", look), ("BOUNCE", bounce), ("HEARTBEAT", heartbeat),
    ("SLEEP", sleep), ("SHOCK", shock), ("CURIOUS", curious),
    ("ANGRY", angry), ("SAD", sad), ("DIZZY", dizzy), ("LAUGH", laugh),
    ("WINK", wink), ("SPLAT", splat), ("DANCE", dance), ("WAVE", wave),
    ("STARS", stars), ("SUSPICIOUS", suspicious), ("ROBOT", robot),
    ("MERGE", merge), ("BREATHE", breathe), ("MELT", melt),
)

from extra import EXTRA  # only here, as it needs the shapes above

ANIMATIONS += EXTRA


# ----------------------------------------------------------------- gallery

class Gallery:
    def __init__(self, picks=()):
        self.eyes = (eyes.Eye(92, 0), eyes.Eye(228, 1))
        self.picks = set(picks)
        self.index = 0
        self.preview = False
        self.drops = []    # x, y, x speed, y speed, size
        self.bubbles = []  # x, y, age
        self.dots = []     # x, y, size; for one frame only
        self.play(0, 0)

    def play(self, index, now):
        self.index = index % len(ANIMATIONS)
        self.fn = ANIMATIONS[self.index][1]
        self.start = now
        self.t = self.before = 0.0
        for e in self.eyes:
            e.kick(8)

    # Helpers for the animations
    def every(self, seconds):
        return int(self.t / seconds) != int(self.before / seconds)

    def at(self, p, moment):  # true for the one frame that passes `moment`
        return p - (self.t - self.before) < moment <= p

    def drop(self, x, y, vx, vy, r):
        if len(self.drops) < 8:
            self.drops.append([x, y, vx, vy, r])

    def splash(self, x, y, n):
        for i in range(n):
            d = 1 if i % 2 else -1
            self.drop(x + d * 36, y, d * random.uniform(1.5, 5),
                      random.uniform(-8, -4), random.randint(4, 7))

    def bubble(self, x, y):
        self.bubbles.append([x, y, 0])

    def dot(self, x, y, r):
        self.dots.append((x, y, r))

    # Buttons; returns True when the picks changed
    def press(self, button, now):
        if button == 2:  # X
            self.picks ^= {self.index + 1}
            if self.preview and not self.picks:
                self.preview = False
            return True
        if button == 3:  # Y
            self.preview = bool(self.picks) and not self.preview
            if self.preview and self.index + 1 not in self.picks:
                self.move(1, now)
        else:
            self.move(1 if button else -1, now)
        return False

    def move(self, way, now):
        i = self.index
        while True:
            i = (i + way) % len(ANIMATIONS)
            if not self.preview or i + 1 in self.picks or i == self.index:
                break
        self.play(i, now)

    def update(self, now):
        ms = time.ticks_diff(now, self.start)
        if self.preview and ms > PREVIEW_MS and len(self.picks) > 1:
            self.move(1, now)
            ms = 0
        self.before, self.t = self.t, ms / 1000
        fn = self.fn
        phase = (now // 11) & 255
        self.dots.clear()
        for e, s in zip(self.eyes, (-1, 1)):
            shape, x, y, w, h, tilt = fn(self, self.t, s)
            e.pose(shape, x, y, w, h, tilt, 77, 4, phase)
        for d in self.drops:
            d[0] += d[2]
            d[1] += d[3]
            d[3] += 0.7
        if self.drops:
            self.drops = [d for d in self.drops if d[1] < 212]
        for b in self.bubbles:
            b[0] += 0.5 + sin(b[2] / 6)
            b[1] -= 1.1
            b[2] += 1
        if self.bubbles:
            self.bubbles = [b for b in self.bubbles if b[1] > -10]

    def draw(self):
        eyes.begin()
        for e in self.eyes:
            e.draw()
        for x, y, vx, vy, r in self.drops:
            eyes.drop(x, y, r, r + int(abs(vy) * 0.6))
        for x, y, age in self.bubbles:
            r = 3 + min(6, age // 9)
            eyes.drop(x, y, r, r)
        for x, y, r in self.dots:
            eyes.drop(x, y, r, r)
        eyes.finish()


# ------------------------------------------------------------------ screen

WHITE = eyes.rgb(255, 255, 255)
GREY = eyes.rgb(120, 130, 130)


def write(target, msg, x, y, scale, colour):  # x and y swapped, as in eyes.fb
    w = len(msg) * 8
    small = framebuf.FrameBuffer(bytearray(w), w, 8, framebuf.MONO_HLSB)
    small.text(msg, 0, 0, 1)
    for py in range(8):
        for px in range(w):
            if small.pixel(px, py):
                target.fill_rect(y + py * scale, x + px * scale, scale, scale,
                                 colour)


def send_line(lcd, row, msg, colour, right="", middle=False):
    # Fills 20 rows of the screen. Borrows the frame buffer, so call it before
    # the eyes are drawn.
    strip = framebuf.FrameBuffer(eyes.BUF, 20, 320, framebuf.RGB565)
    strip.fill(0)
    if msg:
        write(strip, msg, 160 - len(msg) * 8 if middle else 0, 2, 2, colour)
    if right:
        write(strip, right, 320 - len(right) * 16, 2, 2, eyes.SHADES[64])
    lcd.window(row, 20)
    lcd.data(memoryview(eyes.BUF)[:320 * 20 * 2])


class Labels:
    # Name above and button help below, in the rows the eyes never use, plus
    # a large number that is drawn into every frame.
    def __init__(self, lcd):
        self.lcd = lcd
        self.number = framebuf.FrameBuffer(bytearray(48 * 24 * 2), 24, 48,
                                           framebuf.RGB565)
        self.shown = None
        self.fresh = False
        send_line(lcd, 220, "A< B> X:KEEP Y:PICKS", GREY)

    def update(self, g):
        n = g.index + 1
        now = (n, n in g.picks, g.preview)
        if now != self.shown:
            self.shown = now
            self.fresh = True
            self.number.fill(0)
            write(self.number, str(n), 0, 0, 3, WHITE)
            send_line(self.lcd, 0,
                      ("PICK " if g.preview else "") + ANIMATIONS[n - 1][0],
                      WHITE, "KEPT" if n in g.picks else "")

    def draw(self):
        eyes.fb.blit(self.number, 4, 4, 0)
        if self.fresh:  # otherwise it is still on the screen
            self.fresh = False
            eyes.include_columns(4, 52)


def load_picks():
    try:
        with open(PICKS_FILE) as f:
            found = {int(x) for x in f.read().split()}
        return {n for n in found if 1 <= n <= len(ANIMATIONS)}
    except (OSError, ValueError):
        return set()


def save_picks(picks):
    with open(PICKS_FILE, "w") as f:
        f.write("\n".join(str(n) for n in sorted(picks)))


def run():
    lcd = eyes.Display()
    buttons = [Pin(n, Pin.IN, Pin.PULL_UP) for n in eyes.BUTTONS]
    was = [1] * len(buttons)
    pressed = [0] * len(buttons)
    for n in eyes.LED:  # active low, so this is off
        PWM(Pin(n), freq=1000, duty_u16=65535)
    g = Gallery(load_picks())
    labels = Labels(lcd)
    g.play(0, time.ticks_ms())
    while True:
        now = time.ticks_ms()
        for i, b in enumerate(buttons):
            v = b.value()
            # Ignore the contact bounce just after a press.
            if was[i] and not v and time.ticks_diff(now, pressed[i]) > 150:
                pressed[i] = now
                if g.press(i, now):
                    save_picks(g.picks)
            was[i] = v
        g.update(now)
        lcd.wait()
        labels.update(g)
        g.draw()
        labels.draw()
        lcd.show()  # also sets the pace
