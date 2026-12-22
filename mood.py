# Reactions to what the PC is doing, sent over USB by tools/pc_mood.py.
import select
import sys
import time

from machine import ADC

import eyes
from gallery import ANIMATIONS, HAPPY, PLAIN, sin

QUIET_MS = 3000  # back to normal this long after the PC's last message


class Link:
    # Each message is one line: #m MOOD CPU LEVEL BEATS
    # MOOD is n (nothing special), b (busy) or m (music); CPU and LEVEL go from
    # 0 to 100; BEATS counts up. The # makes it a harmless comment if the eyes
    # are stopped and the line reaches the Python prompt instead.
    # Orders, which Show.obey() carries out:
    #   #a N          play animation N and stay on it; 0 goes back to the mix
    #   #k N ON       keep animation N in the mix (1) or not (0)
    #   #c R G B SAVE change the colour, and remember it if SAVE is 1
    #   #d ON         dance to sound (1) or not (0)
    #   #p TIME QUICK set the pace; see PACE in show.py
    def __init__(self):
        self.poller = select.poll()
        self.poller.register(sys.stdin, select.POLLIN)
        self.byte = bytearray(1)
        self.line = bytearray(40)
        self.length = 0
        self.heard = None
        self.sent = "n"
        self.orders = []
        self.cpu = self.level = self.beats = 0

    def read(self, now):
        # One byte at a time into fixed buffers, which leaves no waste behind.
        for _ in range(100):  # never hold up a frame for long
            for _ in self.poller.ipoll(0):
                break
            else:
                return
            sys.stdin.buffer.readinto(self.byte)
            c = self.byte[0]
            if c == 10 or c == 13:
                if self.length:
                    self.take(self.line[:self.length], now)
                self.length = 0
            elif self.length < 40:
                self.line[self.length] = c
                self.length += 1

    def take(self, line, now):
        try:
            parts = str(line, "utf-8").split()
        except UnicodeError:
            return
        if parts and len(parts) == {"#a": 2, "#k": 3, "#c": 5, "#d": 2, "#p": 3}.get(parts[0]):
            try:
                self.orders.append((parts[0][1], [int(p) for p in parts[1:]]))
            except ValueError:
                pass
            return
        if len(parts) != 5 or parts[0] != "#m" or parts[1] not in ("n", "b", "m"):
            return
        try:
            cpu, level, beats = [int(p) for p in parts[2:]]
        except ValueError:
            return
        self.sent = parts[1]
        self.cpu = max(0, min(100, cpu))
        self.level = max(0, min(100, level))
        self.beats = beats
        self.heard = now

    def mood(self, now, dancing=True):  # n, b or m
        if self.heard is None or time.ticks_diff(now, self.heard) > QUIET_MS:
            return "n"
        return "n" if self.sent == "m" and not dancing else self.sent


class Report:
    # Tells the PC program what the eyes are doing, on every change and every
    # 2 seconds, as one line:
    #   #s ANIMATION DANCING STAYING COLOUR FRAMES MEMORY TEMPERATURE
    #      TIME QUICK MIX
    # DANCING and STAYING are 0 or 1, FRAMES is per second, MEMORY is free KB.
    # MIX has bit N - 1 set for each animation N in the mix, in hexadecimal.
    def __init__(self):
        self.sensor = ADC(4)  # inside the chip
        self.told = None
        self.at = self.since = time.ticks_ms()
        self.frames = self.rate = 0

    def update(self, show, free, now):  # once a frame
        self.frames += 1
        ms = time.ticks_diff(now, self.since)
        if ms >= 2000:
            self.rate = round(self.frames * 1000 / ms)
            self.frames = 0
            self.since = now
        heard = show.link.heard
        if heard is None or time.ticks_diff(now, heard) > 1000:
            self.told = None
            return  # nobody is listening
        name = {"b": "STRESSED", "m": "DANCING"}.get(
            show.reaction, ANIMATIONS[show.index][0].replace(" ", "_"))
        state = (name, int(show.dancing), int(show.held),
                 eyes.paint.goal, show.mix, show.length, show.often)
        if state != self.told or time.ticks_diff(now, self.at) >= 2000:
            self.told = state
            self.at = now
            volts = self.sensor.read_u16() * 3.3 / 65535
            print("#s %s %d %d" % state[:3], eyes.paint.name(), self.rate,
                  free // 1024, round(27 - (volts - 0.706) / 0.001721),
                  show.length, show.often, "%x" % show.mix)


# Animations, in the same form as those in gallery.py; g.link is the Link.

def busy(g, t, s):  # trembling and sweating, more so the busier it gets
    hard = g.link.cpu / 100
    if g.every(1.3 - 0.8 * hard):
        g.drop(160 + 122 * s, 62, 0.6 * s, -1, 6)
    shake = 2.5 * hard * sin(t * 40)
    return (PLAIN, shake + 5 * sin(t * 1.7), 6, 1.06,
            0.72 + 0.05 * sin(t * 6), 0.12 * s)


def music(g, t, s):  # sways on the beat and hops with the loudness
    if s < 0:
        g.pop *= 0.82
        if g.link.beats != g.beats:
            g.beats = g.link.beats
            g.sway = -g.sway
            g.pop = 1.0
    up = g.link.level / 200 + 0.6 * g.pop
    return (HAPPY, 10 * g.sway, 14 - 30 * up, 1.1 - 0.15 * up,
            0.85 + 0.25 * up, 0.2 * g.sway)


REACTIONS = {"b": busy, "m": music}
