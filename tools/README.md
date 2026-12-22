# Talking to the Pico

Everything goes through `pico.py`. Install what it needs once:

```powershell
py -m pip install mpremote
```

Then, from the project folder:

| Command | What it does |
|---|---|
| `py tools/pico.py status` | Shows the port, MicroPython version, free memory and files |
| `py tools/pico.py deploy` | Copies the eyes over, checks the copies, starts them and reports errors |
| `py tools/pico.py deploy eyes.py` | The same, for just one file |
| `py tools/pico.py start` / `stop` | Starts or stops the eyes |
| `py tools/pico.py log` | Shows what the Pico prints, such as an error |
| `py tools/pico.py run test.py` | Runs a script from the PC once, without saving it on the Pico |
| `py tools/pico.py screenshot` | Saves what the display really shows as `screenshot.png` |
| `py tools/pico.py picks` | Lists the animations kept in the gallery |
| `py tools/pico.py flash` | Installs MicroPython and keeps your files |
| `py tools/pico.py flash --wipe` | Installs MicroPython and erases everything else |

`status`, `picks` and `screenshot` stop the eyes for a moment and then restart them.

## Round or square eyes

The everyday eyes are square-ish. For round ones, change `PLAIN = BOX` to
`PLAIN = ROUND` in `gallery.py` and run `deploy`. `versions/round-eyes` holds a full
copy from before the change, to be loaded as a whole:
`py versions/round-eyes/tools/pico.py deploy`. Plain `deploy` brings the current
eyes back.

## Letting the eyes react to the PC

```powershell
py tools/pc_mood.py
```

This opens a window where you can click an animation to play it and stay on it,
tick the ones to keep in the mix, choose or mix a colour, set how often animations
change and how often quick ones come up, and switch dancing on or off. The Pico
remembers all of that except dancing. Closing the window stops the
program; `--text` runs it without a window.

While this runs, the eyes sweat for 8 seconds when the processor load jumps (30
points above its usual level, and over 50%) and dance when sound has been playing
for a moment. They get used to a load that stays high, as in a game, and wait at
least 90 seconds before sweating again. When the music stops, they are sad for 15
seconds. Once it stops, the eyes
go back to normal about 3 seconds later. Add `--demo busy` or `--demo music` to
see a reaction without the real thing. The limits are at the top of the file.

**Hold Y on the Pico to switch dancing off**, for example while playing a game, and
hold it again to switch it back on. The light turns red for off and green for on.
The eyes still sweat when the processor load jumps. Dancing is on again after the
Pico restarts, which some `pico.py` commands also cause.

Pressing a button on the Pico pauses the reactions for 10 seconds, and staying on
an animation (X) or sleeping (short press of Y) turns them off until you end that.

`pico.py` can be used at the same time: this program lets go of the Pico while a
command runs, then carries on.

It sends one line of text 15 times a second: `#m MOOD CPU LEVEL BEATS`, for
example `#m m 20 85 41`. MOOD is `n` for normal, `b` for stressed or `m`
for music. `mood.py` on the Pico reads it. The window's orders
(`#a`, `#k`, `#c`, `#d` and `#p`) are explained there too.

The Pico answers on every change and every 2 seconds, and the program shows it:
the animation, whether dancing is on, the colour, frames per second, free memory
and the chip's temperature (only a rough reading).

## How it works

The Pico shows up on USB as a serial port. MicroPython listens there, and a few
control characters do most of the work:

| Sent | Effect |
|---|---|
| Ctrl+C | Stops the running program |
| Ctrl+B | Goes to the normal prompt |
| Ctrl+D | Soft restart: runs `main.py` again and keeps USB connected |

`mpremote`, the official MicroPython tool, handles copying files and running
scripts.

In BOOTSEL mode the Pico is a USB drive instead, and copying a `.uf2` file onto
it installs that firmware.

## Good to know

- **Do not use `mpremote reset`.** That hard restart often made this Pico vanish
  from USB until it was unplugged. `start` does a soft restart instead.
- **If the Pico is not found,** unplug it and plug it back in. If that does not
  help, hold **Y** while plugging it in: that skips the eyes.
- **Only one program can use the port at a time.** Close `log` before using
  another command. `pc_mood.py` steps aside by itself.
- **After changing how things are drawn,** take a `screenshot`. The eyes can run
  without errors while nothing reaches the display.
