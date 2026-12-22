# Temporary: choose the eye colour with the buttons.
#   A: pick red, green or blue   B: undo all changes   X: more   Y: less
# Hold X or Y to go faster. The colour is saved in tuned.txt after each change.
#   Put it on the Pico:   py tools/pico.py deploy tune/main.py
#   Back to normal:       py tools/pico.py deploy
import picture  # first, see there

import time

from machine import Pin

TUNED_FILE = "tuned.txt"


class Tuner:
    def __init__(self, colour):
        self.first = tuple(colour)
        self.colour = list(colour)
        self.channel = 0
        self.was = (False,) * 4
        self.since = 0
        self.unsaved = False

    def update(self, down, now):  # down: A, B, X, Y; True when it changed
        new = [d and not w for d, w in zip(down, self.was)]
        self.was = tuple(down)
        before = (self.channel, tuple(self.colour))
        if new[0]:
            self.channel = (self.channel + 1) % 3
        if new[1]:
            self.colour = list(self.first)
        way = down[2] - down[3]
        if new[2] or new[3]:
            self.since = now
            self.step(way)
        elif way:
            held = time.ticks_diff(now, self.since)
            if held > 1800:
                self.step(way * 4)
            elif held > 400:
                self.step(way)
        if tuple(self.colour) != before[1]:
            self.unsaved = True
        return (self.channel, tuple(self.colour)) != before

    def step(self, by):
        c = self.colour
        c[self.channel] = max(0, min(255, c[self.channel] + by))

    def save(self):
        with open(TUNED_FILE, "w") as f:
            f.write("%d %d %d" % tuple(self.colour))
        self.unsaved = False


def run():
    import framebuf

    import eyes
    import gallery

    def strip(row, parts):  # borrows the frame buffer between frames
        s = framebuf.FrameBuffer(eyes.BUF, 20, 320, framebuf.RGB565)
        s.fill(0)
        for x, msg, colour in parts:
            gallery.write(s, msg, x, 2, 2, colour)
        lcd.window(row, 20)
        lcd.data(memoryview(eyes.BUF)[:320 * 20 * 2])

    start = eyes.paint.colour
    try:
        with open(TUNED_FILE) as f:
            r, g, b = [max(0, min(255, int(v))) for v in f.read().split()]
        start = (r, g, b)
    except (OSError, ValueError):
        pass

    lcd = eyes.Display()
    buttons = [Pin(n, Pin.IN, Pin.PULL_UP) for n in eyes.BUTTONS]
    for n in eyes.LED:
        Pin(n, Pin.OUT, value=1)  # off
    tuner = Tuner(start)
    face = gallery.Gallery()
    face.play(0, time.ticks_ms())
    strip(220, [(0, "A:RGB B:UNDO X:+ Y:-", gallery.GREY)])
    changed = True
    while True:
        now = time.ticks_ms()
        changed |= tuner.update([not b.value() for b in buttons], now)
        face.update(now)
        lcd.wait()
        if changed:
            changed = False
            eyes.paint.colour = tuple(tuner.colour)
            eyes.paint.mix()
            strip(0, [(4 + 112 * i, "RGB"[i] + "%4d" % v,
                       gallery.WHITE if i == tuner.channel else gallery.GREY)
                      for i, v in enumerate(tuner.colour)])
        if tuner.unsaved and not any(tuner.was):
            tuner.save()
        face.draw()
        lcd.show()


if __name__ == "__main__":
    time.sleep(2)  # let USB connect first
    if Pin(15, Pin.IN, Pin.PULL_UP).value():  # hold Y to skip
        run()
