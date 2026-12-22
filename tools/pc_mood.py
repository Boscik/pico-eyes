"""Let the eyes on the Pico react to what this PC is doing.

    py tools/pc_mood.py                 open its window
    py tools/pc_mood.py --text          the same without a window
    py tools/pc_mood.py --demo busy     pretend the processor load spikes
    py tools/pc_mood.py --demo music    pretend music is playing

It reads two numbers from Windows, how busy the processor is and how loud the
sound output is, and sends them to the Pico over USB. It records no sound and
sends nothing anywhere else.
"""
import argparse
import ctypes
import math
import os
import shutil
import sys
import threading
import time
from collections import deque
from ctypes import POINTER, byref, c_float, c_int, c_ulong, c_ulonglong, c_void_p

import pico  # the other script in this folder

if sys.platform != "win32":
    sys.exit("This program reads the processor and sound from Windows.")

LOOK_EVERY = 1 / 40   # seconds between readings
SEND_EVERY = 1 / 15   # seconds between messages

# A spike is a jump in processor load compared with the last half minute or so,
# so a game that keeps the processor busy only counts when it starts.
SPIKE_JUMP = 30      # percentage points above the usual load
SPIKE_ABOVE = 50     # percent; lower loads never count
SPIKE_AFTER = 1.5    # seconds it has to last
STRESSED_FOR = 8     # seconds the eyes sweat
REST_AFTER = 90      # seconds before they can sweat again
USUAL_OVER = 30      # seconds it takes to get used to a new load
SOUND_ABOVE = 0.01               # of full volume; below this is silence
MUSIC_AFTER, SILENT_AFTER = 1.5, 3


# ------------------------------------------------------ readings from Windows

class Processor:
    def __init__(self):
        self.last = self.times()
        self.at = time.monotonic()
        self.load = 0.0

    @staticmethod
    def times():
        idle, kernel, user = c_ulonglong(), c_ulonglong(), c_ulonglong()
        ctypes.windll.kernel32.GetSystemTimes(byref(idle), byref(kernel),
                                              byref(user))
        return idle.value, kernel.value + user.value  # kernel includes idle

    def read(self):
        if time.monotonic() - self.at >= 0.5:
            idle, total = self.times()
            spent = total - self.last[1]
            if spent > 0:
                now = 100 * (1 - (idle - self.last[0]) / spent)
                self.load += (max(0, min(100, now)) - self.load) * 0.5
            self.last = idle, total
            self.at = time.monotonic()
        return self.load


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__()
        ctypes.oledll.ole32.CLSIDFromString("{" + text + "}", byref(self))


def call(thing, number, *args):  # method `number` of a Windows COM object
    table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
    kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else c_void_p
             for a in args]
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *kinds)(table[number])(
        thing, *args)


def release(thing):
    if thing:
        table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(thing)


class Speaker:
    """The loudness Windows shows in its volume mixer, from 0 to 1."""

    def __init__(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        self.meter = None
        self.checked = -10.0

    def connect(self):  # again now and then, as the output may change
        self.checked = time.monotonic()
        release(self.meter)
        self.meter = None
        finder, device, meter = c_void_p(), c_void_p(), c_void_p()
        try:
            ctypes.oledll.ole32.CoCreateInstance(
                byref(GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                byref(GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")),
                byref(finder))
            call(finder, 4, c_int(0), c_int(1), byref(device))
            call(device, 3, byref(GUID("C02216F6-8C67-4B5B-9D00-D008E73E0064")),
                 c_ulong(23), None, byref(meter))
            self.meter = meter
        except OSError:
            pass  # no sound output right now
        finally:
            release(device)
            release(finder)

    def read(self):
        if time.monotonic() - self.checked > 5:
            self.connect()
        peak = c_float()
        if self.meter:
            try:
                call(self.meter, 3, byref(peak))
            except OSError:
                release(self.meter)
                self.meter = None
        return peak.value


# ----------------------------------------------------------- what it all means

class Mood:
    """Turns raw readings into a mood, a loudness and a count of beats."""

    def __init__(self, now, rest=REST_AFTER):
        self.busy = self.playing = False
        self.rest = rest
        self.started = self.last = now
        self.usual = 0.0       # the load it is used to
        self.jumped = None     # when the load jumped above that
        self.stressed = None   # when the eyes last began to sweat
        self.first = None      # when the current sound began
        self.loud = -100.0     # when sound was last heard
        self.recent = deque()  # (time, volume) for the last two seconds
        self.last_beat = 0.0
        self.beats = self.level = 0
        self.cpu = 0

    def update(self, now, cpu, volume):
        self.cpu = round(cpu)
        if now - self.started < 5:  # just learn the load at first
            self.usual = cpu
        self.usual += (cpu - self.usual) * min(1, (now - self.last) / USUAL_OVER)
        self.last = now
        if cpu < SPIKE_ABOVE or cpu - self.usual < SPIKE_JUMP:
            self.jumped = None
        elif self.jumped is None:
            self.jumped = now
        elif (now - self.jumped >= SPIKE_AFTER
                and (self.stressed is None
                     or now - self.stressed >= STRESSED_FOR + self.rest)):
            self.stressed = now
        self.busy = (self.stressed is not None
                     and now - self.stressed < STRESSED_FOR)

        if volume > SOUND_ABOVE:
            if self.first is None:
                self.first = now
            self.loud = now
        elif now - self.loud > SILENT_AFTER:
            self.first = None
        # A short ping is over before it counts as music.
        if self.first is None:
            self.playing = False
        elif self.loud - self.first >= MUSIC_AFTER:
            self.playing = True

        self.recent.append((now, volume))
        while now - self.recent[0][0] > 2:
            self.recent.popleft()
        volumes = [v for _, v in self.recent]
        low, high = min(volumes), max(volumes)
        # Compare with the last two seconds, so quiet music works as well.
        level = (volume - low) / max(high - low, 0.03)
        rising = level > 0.7 and self.level < 60
        if self.playing and rising and now - self.last_beat > 0.25:
            self.beats = (self.beats + 1) % 1000
            self.last_beat = now
        # Up at once, down gently.
        self.level = round(max(level * 100, self.level * 0.85))

    @property
    def letter(self):
        # Stress is short, so it may interrupt the dancing.
        return "b" if self.busy else "m" if self.playing else "n"

    @property
    def message(self):
        return f"#m {self.letter} {self.cpu} {self.level} {self.beats}\n"


def pretend(kind, now):
    if kind == "busy":
        return (95 if now % 20 > 10 else 15), 0.0  # a spike every 20 seconds
    beat = now * 2 % 1  # 120 beats a minute
    return 20, 0.15 + 0.6 * math.exp(-6 * beat)


# ---------------------------------------------------------------- the program

# With dancing switched off on the Pico, sound is ignored there.
NAMES = {"n": "normal", "b": "stressed", "m": "music"}


drawn = 0  # lines on the screen now


def show(*lines):  # in place of the lines shown before
    global drawn
    width = shutil.get_terminal_size().columns - 1
    lines += ("",) * (drawn - len(lines))
    up = f"\x1b[{drawn - 1}A" if drawn > 1 else ""
    print(f"\r{up}" + "\n".join(f"\x1b[K{line[:width]}" for line in lines),
          end="", flush=True)
    drawn = len(lines)


class Eyes:
    """What the Pico says about itself; see Report in mood.py."""

    def __init__(self, now):
        self.rest = b""   # the start of a line still arriving
        self.at = now     # when it last said something
        self.name = self.colour = ""
        self.dancing = self.staying = False
        self.picks = 0    # a bit for each animation in the mix
        self.length = 100   # how long animations play, in percent
        self.often = 30     # how often in a hundred a quick one comes up
        self.text = ""

    def read(self, data, now):
        *lines, self.rest = (self.rest + data).split(b"\n")
        self.rest = self.rest[-200:]
        for line in lines:
            parts = line.decode("ascii", "replace").split()
            if len(parts) != 11 or parts[0] != "#s":
                continue  # something else, or damaged on the way
            _, name, dancing, staying, colour, *numbers, picks = parts
            try:
                frames, memory, warmth, length, often = map(int, numbers)
                self.picks = int(picks, 16)
            except ValueError:
                continue
            self.at = now
            self.length, self.often = length, often
            self.name, self.colour = name.replace("_", " "), colour
            self.dancing, self.staying = dancing == "1", staying == "1"
            self.text = (f"{self.name}{' (staying)' if self.staying else ''}   "
                         f"dancing {'on' if self.dancing else 'OFF'}   "
                         f"colour {colour}   {frames} fps   "
                         f"{memory} KB free   {warmth} C")

    def fresh(self, now):
        return bool(self.text) and now - self.at < 6

    def status(self, now):
        if now - self.at > 6:
            return "no report. Try: py tools/pico.py deploy"
        return self.text or "waiting for its first report"


class Connection:
    """Reads the PC, talks to the Pico and passes on orders for it."""

    def __init__(self, wanted=None, demo=None, on_show=None):
        self.wanted, self.demo, self.on_show = wanted, demo, on_show
        self.stopping = threading.Event()
        self.orders = deque()
        self.eyes = Eyes(time.monotonic())
        self.connected = False
        self.lines = ("Starting...",)

    def order(self, text):  # see Link in mood.py for what there is
        self.orders.append(text + "\n")

    def show(self, *lines):
        self.lines = lines
        if self.on_show:
            self.on_show(*lines)

    def open(self):
        found = [b.device for b in pico.boards()
                 if not self.wanted or b.device.upper() == self.wanted.upper()]
        if len(found) > 1:
            self.show(f"Several boards found ({', '.join(found)}). "
                      "Start again with --port to pick one.")
        elif not found:
            self.show("Waiting for the Pico to be plugged in...")
        else:
            try:
                return pico.serial.Serial(found[0], 115200, timeout=0,
                                          write_timeout=1)
            except pico.serial.SerialException:
                self.show(f"{found[0]} is in use by another program. Waiting...")
        return None

    def run(self):
        processor, speaker = Processor(), Speaker()
        started = time.monotonic()
        mood = Mood(started, rest=5 if self.demo else REST_AFTER)
        port, last_sent, last_shown, stopped_until = None, 0.0, 0.0, 0.0
        try:
            while not self.stopping.wait(LOOK_EVERY):
                now = time.monotonic()
                if self.demo:
                    mood.update(now, *pretend(self.demo, now - started))
                else:
                    mood.update(now, processor.read(), speaker.read())

                if pico.someone_waiting():  # pico.py needs the connection
                    if port:
                        port.close()
                        port = None
                        self.connected = False
                    self.show("Paused while pico.py is using the Pico.")
                    self.stopping.wait(0.1)
                    continue

                if port is None:
                    port = self.open()
                    if port is None:
                        self.stopping.wait(1)
                        continue
                    self.eyes = Eyes(now)
                    self.connected = True

                if now - last_sent >= SEND_EVERY:
                    last_sent = now
                    try:
                        port.write(mood.message.encode())
                        while self.orders:
                            port.write(self.orders[0].encode())
                            self.orders.popleft()
                        data = port.read(4000)
                        self.eyes.read(data, now)
                        if b">>>" in data:  # Python's prompt: the eyes stopped
                            stopped_until = now + 2
                    except (pico.serial.SerialException, OSError):
                        port.close()
                        port = None
                        self.connected = False
                        continue
                if now - last_shown >= 0.25:
                    last_shown = now
                    if now < stopped_until:
                        self.show("The eyes are stopped. "
                                  "Run: py tools/pico.py start")
                    else:
                        self.show(f"PC     processor {mood.cpu}%   "
                                  f"sound {mood.level}   "
                                  f"sending: {NAMES[mood.letter]}",
                                  f"Pico   {self.eyes.status(now)}")
        finally:
            self.connected = False
            if port:
                port.close()


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", help="such as COM4, if several boards are connected")
    p.add_argument("--demo", choices=("busy", "music"))
    p.add_argument("--text", action="store_true", help="no window")
    a = p.parse_args()
    if not a.text:
        import pc_window
        pc_window.run(Connection(a.port, a.demo))
        return
    os.system("")  # lets older consoles handle the updating lines
    try:
        Connection(a.port, a.demo, show).run()
    except KeyboardInterrupt:
        print("\nStopped. The eyes go back to normal by themselves.")


if __name__ == "__main__":
    main()
