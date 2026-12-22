# Plays the animations kept in the gallery, mixed by itself.
#   A: previous   B: next   X: stay on this one, or carry on   Y: sleep or wake
#   Hold X: change colour   Hold Y: dancing to sound off or on
# While tools/pc_mood.py runs on the PC, it also reacts to what the PC is doing.
import picture  # first, see there

import random
import time

from machine import PWM, Pin

import eyes
from gallery import ANIMATIONS, Gallery, load_picks, save_picks, send_line
from mood import REACTIONS, Link, Report

NUMBER = {name: i + 1 for i, (name, fn) in enumerate(ANIMATIONS)}
SLEEP = NUMBER["SLEEP"]
SAD = NUMBER["SAD"]
SAD_MS = 15_000  # how long it is sad after the music stops
NAME_MS = 3000  # how long the name shows after a button
ALONE_MS = 10_000  # no reactions for this long after a button
CALM = (NUMBER["LOOK"], NUMBER["BREATHE"])  # played between the others
# These quick ones play through once, which takes this many milliseconds.
ONCE = {NUMBER["YAWN"]: 7000, NUMBER["PEEK"]: 5500, NUMBER["EYE ROLL"]: 4500,
        NUMBER["SNEEZE"]: 4600, NUMBER["GLITCH"]: 6400}
QUICK = tuple([NUMBER[n] for n in ("ANGRY", "LAUGH", "ROBOT")]) + tuple(ONCE)
# How long the others play, in percent of the times below, and how often in a
# hundred the one between two calm ones is a quick one. The PC can change both.
PACE = (100, 30)
PACE_FILE = "pace.txt"
# Shortest and longest time each kind plays, in seconds
CALM_TIME, QUICK_TIME, SLEEP_TIME, OTHER_TIME = (40, 90), (4, 7), (45, 90), (15, 30)


def load_pace():
    try:
        with open(PACE_FILE) as f:
            length, quick = [int(v) for v in f.read().split()]
        return length, quick
    except (OSError, ValueError):
        return PACE


class HoldButton:
    # Tells a short press from a long one, which goes on as "again" while held.
    LONG_MS = 600

    def __init__(self):
        self.since = None
        self.long = False

    def update(self, down, now):
        if down:
            if self.since is None:
                self.since = now
                self.long = False
            elif time.ticks_diff(now, self.since) >= self.LONG_MS:
                self.since = now
                event = "again" if self.long else "long"
                self.long = True
                return event
        elif self.since is not None:
            held = time.ticks_diff(now, self.since)
            self.since = None
            if self.long:
                return "released"
            if held > 20:  # shorter is just contact bounce
                return "short"
        return None


class Show(Gallery):
    def __init__(self, picks):
        super().__init__()
        self.use(picks)
        self.length, self.often = load_pace()
        self.held = False
        self.until = 0
        self.link = Link()
        self.reaction = "n"
        self.dancing = True
        self.alone_until = None
        self.name_until = None
        self.pop = 0.0  # for the music reaction: hop, side and last beat
        self.sway = 1
        self.beats = 0

    def use(self, picks):  # the animations to mix
        self.order = sorted(picks) or list(range(1, len(ANIMATIONS) + 1))
        self.mix = sum([1 << (n - 1) for n in self.order])
        self.calm = [n for n in self.order if n in CALM]
        self.moods = [n for n in self.order if n not in CALM]
        self.quick = [n for n in self.moods if n in QUICK]
        self.gentle = [n for n in self.moods if n not in QUICK]
        self.bags = {True: [], False: []}  # quick ones and gentle ones

    def obey(self, kind, n, now):  # an order from the PC; see Link in mood.py
        if kind == "c":
            eyes.paint.set(tuple([max(0, min(255, v)) for v in n[:3]]), 3)
            if n[3]:
                eyes.paint.save()
        elif kind == "d":
            self.dancing = bool(n[0])
        elif kind == "p":
            self.length = max(5, min(1000, n[0]))
            self.often = max(0, min(100, n[1]))
            with open(PACE_FILE, "w") as f:
                f.write("%d %d" % (self.length, self.often))
            if self.reaction == "n":  # goes for the one playing now as well
                self.until = time.ticks_add(self.start,
                                            self.playtime(self.index + 1))
        elif kind == "a" and n[0] == 0:
            self.held = False
            self.alone_until = None
            self.advance(now)
        elif 1 <= n[0] <= len(ANIMATIONS):
            if kind == "a":
                self.begin(n[0], now)
                self.held = True
                self.name_until = time.ticks_add(now, NAME_MS)
            else:
                picks = set(self.order)
                if n[1]:
                    picks.add(n[0])
                else:
                    picks.discard(n[0])
                if picks:  # something has to be left to play
                    self.use(picks)
                    save_picks(picks)

    def playtime(self, number):  # in milliseconds
        if number in ONCE:
            return ONCE[number]
        if number in QUICK:
            low, high = QUICK_TIME
            return random.randint(low * 1000, high * 1000)
        low, high = (SLEEP_TIME if number == SLEEP else
                     CALM_TIME if number in CALM else OTHER_TIME)
        return max(3000, random.randint(low, high) * 10 * self.length)

    def begin(self, number, now):
        self.until = time.ticks_add(now, self.playtime(number))
        self.reaction = "n"
        self.play(number - 1, now)

    def advance(self, now):
        if self.calm and (self.index + 1 not in CALM or not self.moods):
            self.begin(random.choice(self.calm), now)
            return
        quick = bool(self.quick) and (not self.gentle
                                      or random.randrange(100) < self.often)
        bag = self.bags[quick]
        if not bag:  # all of a kind come up once before any repeats
            left = list(self.quick if quick else self.gentle)
            while left:
                bag.append(left.pop(random.randrange(len(left))))
        self.begin(bag.pop(), now)

    def press(self, button, now):
        self.alone_until = time.ticks_add(now, ALONE_MS)
        self.name_until = time.ticks_add(now, NAME_MS)
        here = self.index + 1
        if button == 2:
            self.held = not self.held
            if not self.held:
                self.advance(now)
            elif self.reaction != "n":  # stay on the last normal one
                self.begin(here, now)
            return
        self.held = False
        if button == 3:
            if here == SLEEP and self.reaction == "n":
                self.advance(now)
            else:
                self.begin(SLEEP, now)
                self.held = True  # sleeps until a button is pressed
            return
        i = self.order.index(here) if here in self.order else 0
        self.begin(self.order[(i + (1 if button else -1)) % len(self.order)],
                   now)

    def switch_dancing(self):
        self.dancing = not self.dancing
        self.alone_until = None  # show the difference at once

    def name(self, now):  # what to show above the eyes
        if (self.name_until is not None
                and time.ticks_diff(now, self.name_until) >= 0):
            self.name_until = None
        if self.name_until is None or self.reaction != "n":
            return ""
        return ANIMATIONS[self.index][0]

    def update(self, now):
        self.link.read(now)
        while self.link.orders:
            self.obey(*self.link.orders.pop(0), now)
        if (self.alone_until is not None
                and time.ticks_diff(now, self.alone_until) >= 0):
            self.alone_until = None
        mood = self.link.mood(now, self.dancing)
        if self.held or self.alone_until is not None:
            mood = "n"
        if mood != self.reaction:
            # Not when dancing is switched off or the PC goes quiet: then the
            # last message still says music.
            if mood == "n" and self.reaction == "m" and self.link.sent == "n":
                self.begin(SAD, now)
                self.until = time.ticks_add(now, SAD_MS)
            elif mood == "n":
                self.advance(now)
            else:
                self.play(self.index, now)
                self.fn = REACTIONS[mood]
            self.reaction = mood
        elif (mood == "n" and not self.held
                and time.ticks_diff(now, self.until) >= 0):
            self.advance(now)
        super().update(now)


def run():
    lcd = eyes.Display()
    buttons = [Pin(n, Pin.IN, Pin.PULL_UP) for n in eyes.BUTTONS]
    was = [1] * len(buttons)
    pressed = [0] * len(buttons)
    led = [PWM(Pin(n), freq=1000, duty_u16=65535) for n in eyes.LED]
    show = Show(load_picks())
    show.begin(show.calm[0] if show.calm else show.order[0], time.ticks_ms())
    lit = None  # what the light shows now
    named = ""  # the name on the screen now
    report = Report()
    x_button, y_button = HoldButton(), HoldButton()
    notice, notice_until = None, 0  # a brief signal from the light
    while True:
        now = time.ticks_ms()
        for i, b in enumerate(buttons):
            v = b.value()
            if i == 2:
                event = x_button.update(not v, now)
                if event in ("long", "again"):
                    eyes.paint.next()
                elif event == "released":
                    eyes.paint.save()
                elif event == "short":
                    show.press(2, now)
                continue
            if i == 3:
                event = y_button.update(not v, now)
                if event == "long":
                    show.switch_dancing()
                    notice = (0, 1500, 0) if show.dancing else (1500, 0, 0)
                    notice_until = time.ticks_add(now, 1000)
                elif event == "short":
                    show.press(3, now)
                continue
            if was[i] and not v and time.ticks_diff(now, pressed[i]) > 150:
                pressed[i] = now
                show.press(i, now)
            was[i] = v
        # The light glows faintly while it stays on one animation, and turns
        # green or red for a moment when dancing is switched on or off.
        eyes.paint.update()
        glow = (eyes.paint.colour if show.held and show.index + 1 != SLEEP
                else (0, 0, 0))
        if notice and time.ticks_diff(now, notice_until) < 0:
            glow = notice
        else:
            notice = None
        if glow != lit:
            lit = glow
            for ch, v in zip(led, glow):  # active low
                ch.duty_u16(65535 - v * 20)
        show.update(now)
        lcd.wait()
        name = show.name(now)
        if name != named:
            named = name
            send_line(lcd, 0, name, eyes.SHADES[64], middle=True)
        show.draw()
        lcd.show()  # also sets the pace
        report.update(show, lcd.free, now)
