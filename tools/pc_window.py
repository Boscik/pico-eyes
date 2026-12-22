"""The window of pc_mood.py: choose animations and the colour of the eyes."""
import ctypes
import re
import threading
import time
import tkinter as tk

import pico

BACK, PANEL, HOVER = "#151917", "#202623", "#2d3531"
TEXT, FAINT = "#e6eeea", "#93a29b"
# The steps of the slider, from rarely to often: how long animations play, in
# percent of the usual time
LENGTHS = (400, 300, 200, 150, 125, 100, 75, 50, 35, 25, 15, 10)
CALM = (40, 90)  # seconds; CALM_TIME in show.py
SETTLE = 0.6  # seconds the Pico gets to confirm a change before we believe it


def colours():  # the named ones, from eyes.py
    source = (pico.PROJECT / "eyes.py").read_text(encoding="utf-8")
    found = re.findall(r'\("([A-Z]+)", \((\d+), (\d+), (\d+)\)\)', source)
    return {name: tuple(map(int, rgb)) for name, *rgb in found}


def code(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def on_top(rgb):  # a text colour that can be read on this one
    r, g, b = rgb
    return "#0c100e" if 0.3 * r + 0.59 * g + 0.11 * b > 110 else "#ffffff"


class Window:
    def __init__(self, connection):
        self.link = connection
        self.names = pico.animation_names()
        self.colours = colours()
        self.rgb = self.sent = next(iter(self.colours.values()))
        self.pace = (100, 30)  # as in show.py
        self.touched = 0.0     # when something was last changed here
        self.usable = None

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        self.root = root = tk.Tk()
        root.title("Pico eyes")
        root.configure(bg=BACK)
        root.resizable(False, False)
        self.k = root.winfo_fpixels("1i") / 96  # screen scaling
        self.controls = []
        self.header()
        self.animations()
        self.timing()
        self.colour()
        self.footer = tk.Label(root, bg=BACK, fg=FAINT, justify="left",
                               anchor="w", font=("Consolas", 8), height=2,
                               width=1)  # so its text never sets the size
        self.footer.pack(fill="x", padx=self.px(16), pady=self.px(10))
        self.paint()
        self.paint_pace()
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        self.tick()

    def px(self, n):
        return round(n * self.k)

    # ------------------------------------------------------------- the parts

    def button(self, parent, text, command, **more):
        look = dict(bg=PANEL, fg=TEXT, activebackground=HOVER,
                    activeforeground=TEXT, disabledforeground="#59645f",
                    relief="flat", bd=0, font=("Segoe UI", 10),
                    padx=self.px(10), pady=self.px(4), cursor="hand2")
        b = tk.Button(parent, text=text, command=command, **(look | more))
        self.controls.append(b)
        return b

    def tick_box(self, parent, variable, command, text=""):
        c = tk.Checkbutton(parent, text=text, variable=variable,
                           command=command, bg=BACK, fg=TEXT, selectcolor=PANEL,
                           activebackground=BACK, activeforeground=TEXT,
                           disabledforeground="#59645f", font=("Segoe UI", 10),
                           bd=0, cursor="hand2")
        self.controls.append(c)
        return c

    def heading(self, text, hint):
        row = tk.Frame(self.root, bg=BACK)
        row.pack(fill="x", padx=self.px(16), pady=(self.px(12), self.px(6)))
        tk.Label(row, text=text, bg=BACK, fg=TEXT,
                 font=("Segoe UI Semibold", 12)).pack(side="left")
        tk.Label(row, text=hint, bg=BACK, fg=FAINT,
                 font=("Segoe UI", 9)).pack(side="left", padx=self.px(10))

    def header(self):
        row = tk.Frame(self.root, bg=BACK)
        row.pack(fill="x", padx=self.px(16), pady=(self.px(16), 0))
        self.face = tk.Canvas(row, width=self.px(120), height=self.px(72),
                              bg="#000000", highlightthickness=0)
        self.face.pack(side="left")
        middle = tk.Frame(row, bg=BACK)
        middle.pack(side="left", padx=self.px(14))
        self.now = tk.Label(middle, bg=BACK, fg=TEXT, anchor="w", width=16,
                            font=("Segoe UI Semibold", 16))
        self.now.pack(anchor="w")
        self.how = tk.Label(middle, bg=BACK, fg=FAINT, anchor="w",
                            font=("Segoe UI", 10))
        self.how.pack(anchor="w")
        right = tk.Frame(row, bg=BACK)
        right.pack(side="right")
        self.mix_button = self.button(right, "Back to the mix", self.back)
        self.mix_button.pack(anchor="e")
        self.dancing = tk.BooleanVar(value=True)
        self.tick_box(right, self.dancing, self.switch_dancing,
                      "Dance to sound").pack(anchor="e", pady=(self.px(6), 0))

    def animations(self):
        self.heading("Animations",
                     "Click a name to play it. Tick the ones to keep in the mix.")
        grid = tk.Frame(self.root, bg=BACK)
        grid.pack(padx=self.px(16))
        rows = -(-len(self.names) // 3)
        self.kept, self.plays = [], []
        for i, name in enumerate(self.names):
            cell = tk.Frame(grid, bg=BACK)
            cell.grid(row=i % rows, column=i // rows, sticky="w",
                      padx=(0, self.px(10)), pady=self.px(1))
            keep = tk.BooleanVar()
            self.tick_box(cell, keep, lambda n=i: self.keep(n)).pack(side="left")
            play = self.button(cell, name.title(), lambda n=i: self.play(n),
                               width=16, anchor="w", pady=self.px(2))
            play.pack(side="left")
            self.kept.append(keep)
            self.plays.append(play)

    def timing(self):
        self.heading("Timing", "Applies to the mix.")
        row = tk.Frame(self.root, bg=BACK)
        row.pack(fill="x", padx=self.px(16))
        self.pace_sliders = []
        for i, (label, top) in enumerate((("Changes", len(LENGTHS) - 1),
                                          ("Quick ones", 10))):
            line = tk.Frame(row, bg=BACK)
            line.grid(row=0, column=i, sticky="ew",
                      padx=(0, self.px(18)) if i == 0 else 0)
            row.columnconfigure(i, weight=1, uniform="timing")
            self.pace_sliders.append(self.slider(
                line, label, top, 9, self.slide_pace, self.keep_pace))
        self.pace_note = tk.Label(self.root, bg=BACK, fg=FAINT, anchor="w",
                                  font=("Segoe UI", 9))
        self.pace_note.pack(fill="x", padx=self.px(16))

    def slider(self, line, label, top, width, moved, released):
        tk.Label(line, text=label, bg=BACK, fg=FAINT, width=width, anchor="w",
                 font=("Segoe UI", 10)).pack(side="left")
        value = tk.Label(line, bg=BACK, fg=TEXT, width=6 if width > 6 else 4,
                         anchor="e", font=("Consolas", 10))
        value.pack(side="right")
        s = tk.Scale(line, from_=0, to=top, orient="horizontal",
                     showvalue=False, bg=TEXT, troughcolor=PANEL,
                     activebackground=TEXT, highlightthickness=0, bd=0,
                     relief="flat", sliderrelief="flat", width=self.px(12),
                     sliderlength=self.px(16), command=moved)
        s.pack(side="left", fill="x", expand=True)
        s.bind("<ButtonRelease-1>", released)
        s.bind("<KeyRelease>", released)
        s.value = value
        self.controls.append(s)
        return s

    def colour(self):
        self.heading("Colour", "Pick one, or mix your own with the sliders.")
        row = tk.Frame(self.root, bg=BACK)
        row.pack(fill="x", padx=self.px(16))
        for i, (name, rgb) in enumerate(self.colours.items()):
            self.button(row, name.title(), lambda c=rgb: self.choose(c),
                        bg=code(rgb), fg=on_top(rgb), font=("Segoe UI", 9),
                        activebackground=code(rgb), activeforeground=on_top(rgb),
                        disabledforeground=on_top(rgb), padx=0,
                        ).grid(row=i // 6, column=i % 6, sticky="ew",
                               padx=self.px(2), pady=self.px(2))
            row.columnconfigure(i % 6, weight=1, uniform="colours")
        self.sliders = []
        for label in ("Red", "Green", "Blue"):
            line = tk.Frame(self.root, bg=BACK)
            line.pack(fill="x", padx=self.px(16), pady=(self.px(4), 0))
            self.sliders.append(self.slider(line, label, 255, 6, self.slide,
                                            self.keep_colour))

    # ----------------------------------------------------- what the user does

    def order(self, text):
        self.touched = time.monotonic()
        self.link.order(text)

    def play(self, i):
        self.order(f"#a {i + 1}")

    def back(self):
        self.order("#a 0")

    def switch_dancing(self):
        self.order(f"#d {int(self.dancing.get())}")

    def keep(self, i):
        if not any(k.get() for k in self.kept):
            self.kept[i].set(True)  # something has to be left to play
            return
        self.order(f"#k {i + 1} {int(self.kept[i].get())}")

    def choose(self, rgb):
        self.rgb = self.sent = rgb
        self.paint()
        self.order("#c %d %d %d 1" % rgb)

    def slide(self, _):  # also called when the sliders are moved by paint()
        rgb = tuple(s.get() for s in self.sliders)
        if rgb != self.rgb:
            self.rgb = rgb
            self.touched = time.monotonic()
            self.paint()

    def keep_colour(self, _):
        self.choose(self.rgb)

    def slide_pace(self, _):  # also called when paint_pace() moves them
        length, often = (s.get() for s in self.pace_sliders)
        pace = (LENGTHS[length], often * 10)
        if pace != self.near(self.pace):
            self.pace = pace
            self.touched = time.monotonic()
            self.paint_pace()

    def keep_pace(self, _):
        self.order("#p %d %d" % self.pace)

    # ----------------------------------------------------- keeping up to date

    @staticmethod
    def near(pace):  # the closest the sliders can show
        length, often = pace
        return (min(LENGTHS, key=lambda v: abs(v - length)), round(often / 10) * 10)

    def paint_pace(self):
        length, often = self.near(self.pace)
        for s, v in zip(self.pace_sliders, (LENGTHS.index(length), often // 10)):
            if s.get() != v:
                s.configure(state="normal")
                s.set(v)
                s.configure(state="normal" if self.usable else "disabled")
        low, high = (max(3, v * self.pace[0] / 100) for v in CALM)
        times = (f"{low / 60:.1f} to {high / 60:.1f} minutes" if low >= 60
                 else f"{low:.0f} to {high:.0f} seconds")
        self.pace_sliders[0].value.configure(
            text="rarely" if length > 150 else "often" if length < 50 else "medium")
        self.pace_sliders[1].value.configure(
            text="never" if often == 0 else f"{often}%")
        self.pace_note.configure(
            text=f"Look and Breathe play {times}. "
                 + ("No quick ones, like Sneeze, in between." if often == 0 else
                    f"In between, {often}% are quick, like Sneeze."))

    def paint(self):
        c, k = self.face, self.k
        c.delete("all")
        # Two square-ish eyes. Smoothing rounds the corners, and the points
        # given twice keep the sides straight.
        side = ((0, 0), (12, 0), (12, 0), (28, 0), (28, 0), (40, 0), (40, 12),
                (40, 12), (40, 30), (40, 30), (40, 42), (28, 42), (28, 42),
                (12, 42), (12, 42), (0, 42), (0, 30), (0, 30), (0, 12), (0, 12))
        for x in (14, 66):
            c.create_polygon([v * k for dx, dy in side for v in (x + dx, 15 + dy)],
                             fill=code(self.rgb), smooth=True)
        for s, v in zip(self.sliders, self.rgb):
            if s.get() != v:
                s.configure(state="normal")
                s.set(v)
                s.configure(state="normal" if self.usable else "disabled")
            s.value.configure(text=v)

    def tick(self):
        eyes, now = self.link.eyes, time.monotonic()
        if self.rgb != self.sent:  # a slider is moving
            self.sent = self.rgb
            self.order("#c %d %d %d 0" % self.rgb)
        usable = self.link.connected and eyes.fresh(now)
        if usable != self.usable:
            self.usable = usable
            for c in self.controls:
                c.configure(state="normal" if usable else "disabled")
        if usable and eyes.at > self.touched + SETTLE:
            self.follow(eyes)
        if usable:
            name = eyes.name.title()
            self.how.configure(text="Staying on this one" if eyes.staying
                               else "Reacting to the PC"
                               if eyes.name in ("DANCING", "STRESSED")
                               else "Playing the mix")
        else:
            name = "Not connected"
            self.how.configure(text="See below")
        self.now.configure(text=name)
        if not usable or not eyes.staying:
            self.mix_button.configure(state="disabled")
        else:
            self.mix_button.configure(state="normal")
        for n, b in zip(self.names, self.plays):
            on = usable and n == eyes.name
            b.configure(bg=code(self.rgb) if on else PANEL,
                        fg=on_top(self.rgb) if on else TEXT)
        self.footer.configure(text="\n".join(self.link.lines).replace("   ", "  "))
        self.root.after(60, self.tick)

    def follow(self, eyes):  # the Pico's buttons can change things as well
        self.dancing.set(eyes.dancing)
        if self.pace != (eyes.length, eyes.often):
            self.pace = (eyes.length, eyes.often)
            self.paint_pace()
        for i, k in enumerate(self.kept):
            k.set(bool(eyes.picks >> i & 1))
        rgb = self.colours.get(eyes.colour)
        if rgb is None and re.fullmatch("#[0-9A-F]{6}", eyes.colour):
            rgb = tuple(bytes.fromhex(eyes.colour[1:]))
        if rgb and rgb != self.rgb:
            self.rgb = self.sent = rgb
            self.paint()


def run(connection):
    worker = threading.Thread(target=connection.run, daemon=True)
    window = Window(connection)
    worker.start()
    try:
        window.root.mainloop()
    except KeyboardInterrupt:
        pass
    connection.stopping.set()
    worker.join(3)
