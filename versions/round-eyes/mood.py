# Reactions to what the PC is doing, sent over USB by tools/pc_mood.py.
import select
import sys
import time

from gallery import HAPPY, ROUND, sin

QUIET_MS = 3000  # back to normal this long after the PC's last message


class Link:
    # Each message is one line: #m MOOD CPU LEVEL BEATS
    # MOOD is n (nothing special), b (busy) or m (music); CPU and LEVEL go from
    # 0 to 100; BEATS counts up. The # makes it a harmless comment if the eyes
    # are stopped and the line reaches the Python prompt instead.
    def __init__(self):
        self.poller = select.poll()
        self.poller.register(sys.stdin, select.POLLIN)
        self.line = ""
        self.heard = None
        self.sent = "n"
        self.cpu = self.level = self.beats = 0

    def read(self, now):
        for _ in range(100):  # never hold up a frame for long
            if not self.poller.poll(0):
                break
            c = sys.stdin.read(1)
            if c in "\r\n":
                self.take(self.line, now)
                self.line = ""
            elif len(self.line) < 40:
                self.line += c

    def take(self, line, now):
        parts = line.split()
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


# Animations, in the same form as those in gallery.py; g.link is the Link.

def busy(g, t, s):  # trembling and sweating, more so the busier it gets
    hard = g.link.cpu / 100
    if g.every(1.3 - 0.8 * hard):
        g.drop(160 + 122 * s, 62, 0.6 * s, -1, 6)
    shake = 2.5 * hard * sin(t * 40)
    return (ROUND, shake + 5 * sin(t * 1.7), 6, 1.06,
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
