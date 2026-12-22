import picture  # first, see there
import eyes  # then the largest file, while there is room to load it

import time

from machine import Pin

time.sleep(2)  # let USB connect before the eyes keep the Pico busy


def held(n):
    return not Pin(n, Pin.IN, Pin.PULL_UP).value()


# While plugging in: hold Y to leave the Pico free, or X to choose again.
if held(14):
    import gallery

    gallery.run()
elif not held(15):
    import show

    show.run()
