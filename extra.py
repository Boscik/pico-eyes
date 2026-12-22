# Ten more animations, numbered on from those in gallery.py, which loads this
# file. They have the same form; preview/animations.html shows them on the PC.
from gallery import (BOX, FLAT, HAPPY, PLAIN, ROUND, SHUT, SQUEEZED, cos,
                     lids, pi, random, sin)


def yawn(g, t, s):
    p = t % 7
    if p < 2:  # heavy lids
        return FLAT, 0, 6 + 3 * p, 1, 0.8 - 0.15 * p, 0.08 * s
    if p < 4.2:  # the yawn itself, with a tear at the end
        big = sin((p - 2) / 2.2 * pi)
        if g.at(p, 3.7):
            g.drop(160 + 116 * s, 120, 0.3 * s, 0, 6)
        return (HAPPY, 0, 10 - 26 * big, 1 + 0.12 * big, 0.8 + 0.5 * big,
                0.22 * s * big)
    if p < 4.35 or 4.6 < p < 4.75:
        return (PLAIN, 0, 4) + SHUT + (0,)
    return PLAIN, 0, 2, 1, 0.85, 0


def reading(g, t, s):  # along three lines, then back to the top
    line = int(t / 2.2) % 3
    p = t % 2.2
    x = -30 + 15 * int(p / 0.36) if p < 1.8 else -30
    return PLAIN, x, -8 + 11 * line, 0.78, 0.08 if t % 6.6 > 6.45 else 0.62, 0


def peek(g, t, s):  # hides below the edge and looks out
    p = t % 5.5
    if p < 1.2 or p >= 4.9:
        return PLAIN, 0, 60, 1.05, 0.08, 0
    if p < 1.9:
        return PLAIN, 0, 44, 1, 0.42, 0
    if p < 3.5:
        return PLAIN, -26 if p < 2.7 else 26, 40, 1, 0.5, 0
    return PLAIN, 0, 0, 1, 0.08 if 4.2 < p < 4.34 else 1, 0


def eye_roll(g, t, s):
    p = t % 4.5
    if p < 1.2:
        return FLAT, 0, 4, 1.05, 0.75, 0
    if p < 2.8:  # up and over the top
        a = pi * (p - 1.2) / 1.6
        return PLAIN, -34 * cos(a), 8 - 40 * sin(a), 0.9, 0.85, 0.12 * cos(a)
    return FLAT, 24 if p < 3.3 else 0, 6, 1.05, 0.6, 0


def sneeze(g, t, s):
    p = t % 4.6
    if p < 1:
        return PLAIN, 0, 0, 1, 1, 0
    if p < 2.5:  # ah... ah...
        n = int((p - 1) / 0.5)
        return (FLAT, 0, -6 - 9 * n, 1 + 0.05 * n, 0.9 - 0.15 * n,
                0.12 * s * (n + 1))
    if p < 3.1:  # choo!
        if s > 0 and g.at(p, 2.55):
            g.splash(160, 130, 6)
        return SQUEEZED[s > 0], -6 * s, 30, 1.15, 0.85, 0
    if p < 3.3 or 3.6 < p < 3.75:
        return (PLAIN, 0, 4) + SHUT + (0,)
    return PLAIN, 0, 4, 1, 0.9, 0


def puppy(g, t, s):  # big, pleading and a little shaky
    b = sin(t * 2)
    return (ROUND, 1.5 * sin(t * 26), -8 + 3 * b, 1.18 + 0.03 * b,
            0.08 if t % 4 > 3.86 else 1.05 + 0.04 * b, 0.24 * s)


def follow(g, t, s):  # watches a ball being thrown to and fro
    p = t / 1.3 % 2
    d = p if p < 1 else 2 - p
    x = 22 + 276 * d
    if s < 0:
        g.dot(x, 46 - 120 * d * (1 - d), 9)
    return PLAIN, (x - 160) * 0.2, 26 - 40 * d * (1 - d), 0.85, 0.72, 0


def nodding_off(g, t, s):  # sinks, then jerks awake
    p = t % 6.5
    if p < 4:
        d = p / 4
        return FLAT, 0, 4 + 34 * d * d, 1.02, 0.95 - 0.8 * d, 0.1 * d
    if p < 4.7:
        return PLAIN, 0, -6, 1.02, 1.12, 0
    if p < 5.7:
        return PLAIN, -24 if p < 5.2 else 24, 0, 1, 1, 0
    return PLAIN, 0, 0, 1, 0.08 if p < 5.85 else 0.95, 0


def glitch(g, t, s):  # a picture that keeps slipping
    p = t % 3.2
    if p < 1.9:
        return (BOX, 0, 0) + lids(p, 1.5) + (0,)
    n = int(t * 14)

    def r(k):  # from -0.5 to 0.5, new 14 times a second
        return sin(n * 12.9 + k * 78.2 + s * 3.1) * 43758.5 % 1 - 0.5
    return BOX, 34 * r(1), 40 * r(2), 1 + 0.5 * r(3), 0.7 + 1.1 * r(4), 0


def floating(g, t, s):  # drifting under water
    a = t * 1.1 + 0.8 * s
    if g.every(1.7 if s < 0 else 2.3):
        g.bubble(160 + 68 * s + random.uniform(-20, 20), 60)
    return (ROUND, 9 * sin(t * 0.7), 14 * sin(a), 0.95 + 0.06 * cos(a),
            0.08 if t % 5 > 4.86 else 0.85 - 0.06 * cos(a),
            0.14 * sin(t * 0.7))


EXTRA = (
    ("YAWN", yawn), ("READING", reading), ("PEEK", peek),
    ("EYE ROLL", eye_roll), ("SNEEZE", sneeze), ("PUPPY", puppy),
    ("FOLLOW", follow), ("NODDING OFF", nodding_off), ("GLITCH", glitch),
    ("FLOAT", floating),
)
