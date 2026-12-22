# Plays the animations kept in the gallery, mixed by itself.
#   A: previous   B: next   X: stay on this one, or carry on   Y: sleep or wake
#   Hold X: change colour   Hold Y: dancing to sound off or on
# While tools/pc_mood.py runs on the PC, it also reacts to what the PC is doing.
import random
import time

from machine import PWM, Pin

import eyes
from gallery import ANIMATIONS, Gallery, load_picks
from mood import REACTIONS, Link

NUMBER = {name: i + 1 for i, (name, fn) in enumerate(ANIMATIONS)}
SLEEP = NUMBER["SLEEP"]
SAD = NUMBER["SAD"]
SAD_MS = 15_000  # how long it is sad after the music stops
ALONE_MS = 10_000  # no reactions for this long after a button
CALM = (NUMBER["LOOK"], NUMBER["BREATHE"])  # played between the others
QUICK = tuple([NUMBER[n] for n in ("ANGRY", "DIZZY", "LAUGH", "ROBOT")])
QUICK_CHANCE = 0.3  # how often the one between two calm ones is a quick one
# Shortest and longest time each kind plays, in seconds
CALM_TIME, QUICK_TIME, SLEEP_TIME, OTHER_TIME = (40, 90), (4, 7), (45, 90), (15, 30)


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
        self.order = sorted(picks) or list(range(1, len(ANIMATIONS) + 1))
        self.calm = [n for n in self.order if n in CALM]
        self.moods = [n for n in self.order if n not in CALM]
        self.quick = [n for n in self.moods if n in QUICK]
        self.gentle = [n for n in self.moods if n not in QUICK]
        self.bags = {True: [], False: []}  # quick ones and gentle ones
        self.held = False
        self.until = 0
        self.link = Link()
        self.reaction = "n"
        self.dancing = True
        self.alone_until = None
        self.pop = 0.0  # for the music reaction: hop, side and last beat
        self.sway = 1
        self.beats = 0

    def begin(self, number, now):
        low, high = (SLEEP_TIME if number == SLEEP else
                     CALM_TIME if number in CALM else
                     QUICK_TIME if number in QUICK else OTHER_TIME)
        self.until = time.ticks_add(now, random.randint(low * 1000, high * 1000))
        self.reaction = "n"
        self.play(number - 1, now)

    def advance(self, now):
        if self.calm and (self.index + 1 not in CALM or not self.moods):
            self.begin(random.choice(self.calm), now)
            return
        quick = bool(self.quick) and (not self.gentle
                                      or random.random() < QUICK_CHANCE)
        bag = self.bags[quick]
        if not bag:  # all of a kind come up once before any repeats
            left = list(self.quick if quick else self.gentle)
            while left:
                bag.append(left.pop(random.randrange(len(left))))
        self.begin(bag.pop(), now)

    def press(self, button, now):
        self.alone_until = time.ticks_add(now, ALONE_MS)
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

    def update(self, now):
        self.link.read(now)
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
        show.draw()
        lcd.show()  # also sets the pace
