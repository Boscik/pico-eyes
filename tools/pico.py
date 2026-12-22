"""Talk to the Raspberry Pi Pico that runs the eyes.

    py tools/pico.py status            what is connected and what is on it
    py tools/pico.py deploy            copy the eyes over and start them
    py tools/pico.py start | stop      start or stop the program on the Pico
    py tools/pico.py log               show what it prints (Ctrl+C to end)
    py tools/pico.py run FILE          run a script from the PC, once
    py tools/pico.py screenshot        save what the display really shows
    py tools/pico.py picks             list the animations you kept
    py tools/pico.py flash             install MicroPython (needs BOOTSEL)

Needs mpremote:  py -m pip install mpremote
"""
import argparse
import atexit
import binascii
import ctypes
import hashlib
import os
import re
import shutil
import string
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

try:
    import mpremote  # noqa: F401  (run as a separate program below)
    import serial
    from serial.tools import list_ports
except ImportError:
    sys.exit("mpremote is missing. Install it with:  py -m pip install mpremote")

TOOLS = Path(__file__).resolve().parent
PROJECT = TOOLS.parent
FILES = ["picture.py", "eyes.py", "gallery.py", "extra.py", "mood.py", "show.py", "main.py"]
# While this file exists, pc_mood.py leaves the connection to us.
WAITING = Path(tempfile.gettempdir()) / "pico-eyes-waiting"
RASPBERRY_PI, MICROPYTHON = 0x2E8A, 0x0005  # USB ids

CTRL_B, CTRL_C, CTRL_D = b"\x02", b"\x03", b"\x04"


# -------------------------------------------------------------- connection

def alive(pid):
    if sys.platform != "win32":
        return True
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return code.value == 259  # still running


def someone_waiting():  # used by pc_mood.py
    try:
        return alive(int(WAITING.read_text()))
    except (OSError, ValueError):
        return False


def take_over(port):
    """Ask pc_mood.py to let go of the port, and wait until it is free."""
    WAITING.write_text(str(os.getpid()))
    atexit.register(lambda: WAITING.unlink(missing_ok=True))
    for attempt in range(20):
        try:
            serial.Serial(port, 115200).close()
            return
        except serial.SerialException:
            time.sleep(0.2)
    sys.exit(f"{port} is in use by another program. Close it and try again.")


def boards():
    return [p for p in list_ports.comports()
            if p.vid == RASPBERRY_PI and p.pid == MICROPYTHON]


def find_port(wanted=None):
    found = boards()
    if wanted:
        if wanted.upper() not in [p.device.upper() for p in found]:
            sys.exit(f"No MicroPython board on {wanted}.")
        take_over(wanted)
        return wanted
    if not found:
        sys.exit("No Pico found. Unplug it and plug it back in. If that does "
                 "not help, hold Y while plugging it in to skip the eyes.")
    if len(found) > 1:
        names = ", ".join(p.device for p in found)
        sys.exit(f"Several boards found ({names}). Pick one with --port.")
    take_over(found[0].device)
    return found[0].device


def mp(port, *args):
    """Run an mpremote command and return what it printed."""
    r = subprocess.run([sys.executable, "-m", "mpremote", "connect", port,
                        *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"mpremote {args[0]} failed:\n{r.stdout}{r.stderr}")
    return r.stdout


def stop(port):
    with serial.Serial(port, 115200, timeout=0.3) as s:
        s.write(b"\r" + CTRL_C + CTRL_C + CTRL_B)
        time.sleep(0.5)
        s.reset_input_buffer()


def start(port, watch=5):
    """Start main.py and return whatever it prints in the first seconds.

    This is a soft restart (Ctrl+D). A hard one, such as `mpremote reset`,
    made this Pico vanish from USB until it was unplugged, so nothing here
    uses it.
    """
    with serial.Serial(port, 115200, timeout=0.3) as s:
        s.write(b"\r" + CTRL_C + CTRL_C + CTRL_B)
        time.sleep(0.5)
        s.reset_input_buffer()
        s.write(CTRL_D)
        out, end = b"", time.time() + watch
        while time.time() < end:
            out += s.read(1000)
    return out.decode(errors="replace").replace("MPY: soft reboot", "").strip()


def start_and_report(port):
    out = start(port)
    if "Traceback" in out:
        sys.exit(f"The program stopped with an error:\n{out}")
    print("Running." if not out else f"Running. It printed:\n{out}")


# ---------------------------------------------------------------- commands

def cmd_status(a):
    port = find_port(a.port)
    print(f"Connected on {port}")
    print(mp(port, "exec",
             "import sys, os, gc; gc.collect(); "
             "print('MicroPython', '.'.join(map(str, sys.implementation[1][:3]))); "
             "print('Free memory', gc.mem_free(), 'bytes'); "
             "[print('%8d  %s' % (os.stat(f)[6], f)) for f in os.listdir()]"
             ).rstrip())
    start_and_report(port)  # looking at the files stopped it


def cmd_deploy(a):
    port = find_port(a.port)
    files = [Path(f) for f in a.files] or [PROJECT / f for f in FILES]
    for f in files:
        if not f.is_file():
            sys.exit(f"{f} does not exist; nothing was copied.")
        if f.suffix == ".py":  # catch typing mistakes before copying
            try:
                compile(f.read_text(encoding="utf-8"), f.name, "exec")
            except SyntaxError as e:
                sys.exit(f"{f.name}, line {e.lineno}: {e.msg}. "
                         "Nothing was copied.")
    mp(port, "fs", "cp", *files, ":")
    # Compare checksums, so a bad copy cannot go unnoticed.
    for f in files:
        there = mp(port, "fs", "sha256sum", f":{f.name}")
        if hashlib.sha256(f.read_bytes()).hexdigest() not in there:
            sys.exit(f"{f.name} did not arrive intact. Try again.")
        print(f"Copied {f.name}")
    start_and_report(port)


def cmd_start(a):
    start_and_report(find_port(a.port))


def cmd_stop(a):
    stop(find_port(a.port))
    print("Stopped. The screen keeps its last picture.")


def cmd_log(a):
    port = find_port(a.port)
    print("Listening; Ctrl+C to end. The eyes only print something if they "
          "fail.")
    try:
        with serial.Serial(port, 115200, timeout=0.3) as s:
            while True:
                print(s.read(1000).decode(errors="replace"), end="", flush=True)
    except KeyboardInterrupt:
        pass
    except serial.SerialException:
        sys.exit("The Pico was disconnected.")


def cmd_run(a):
    port = find_port(a.port)
    if not Path(a.file).is_file():
        sys.exit(f"{a.file} does not exist.")
    subprocess.run([sys.executable, "-m", "mpremote", "connect", port,
                    "run", a.file])
    print("Done. Use `start` to bring the eyes back.")


def animation_names():  # in the order they are numbered
    source = (PROJECT / "gallery.py").read_text(encoding="utf-8")
    listed = source[source.index("ANIMATIONS = ("):]
    listed = listed[:listed.index("\n)")]
    listed += (PROJECT / "extra.py").read_text(encoding="utf-8")
    return re.findall(r'\("([A-Z ]+)", \w+\)', listed)


def cmd_picks(a):
    port = find_port(a.port)
    out = mp(port, "exec",
             "import os; print(open('picks.txt').read().split() "
             "if 'picks.txt' in os.listdir() else [])")
    names = animation_names()
    for n in map(int, re.findall(r"\d+", out)):
        print(f"{n:3}  {names[n - 1].title() if n <= len(names) else '?'}")
    start_and_report(port)


def cmd_screenshot(a):
    port = find_port(a.port)
    # The panel keeps its picture while the program is stopped, so a piece that
    # arrives damaged can simply be read again.
    pieces = {}
    for _ in range(3):
        for line in mp(port, "run", TOOLS / "read_screen.py").splitlines():
            try:
                raw = binascii.unhexlify(line.strip().lstrip("#"))
            except ValueError:
                continue
            if (len(raw) == 47 and binascii.crc32(raw[:-4])
                    == int.from_bytes(raw[-4:], "big")):
                pieces[raw[0] << 8 | raw[1], raw[2]] = raw[3:-4]
        if len(pieces) == 320 * 12:
            break
    else:
        start(port)
        sys.exit(f"{320 * 12 - len(pieces)} of 3840 pieces of the picture "
                 "arrived damaged. Try again.")
    columns = [b"".join(pieces[x, i] for i in range(12)) for x in range(320)]
    rows = b""
    for y in range(240):
        rows += b"\0"
        for column in columns:
            c = column[2 * y] << 8 | column[2 * y + 1]
            rows += bytes(((c >> 11) * 255 // 31, (c >> 5 & 63) * 255 // 63,
                           (c & 31) * 255 // 31))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    Path(a.output).write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 320, 240, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    lit = sum(any(column) for column in columns)
    print(f"Saved {a.output}" + ("" if lit else " (the screen is all black)"))
    start_and_report(port)


# ------------------------------------------------------------------- flash

UF2_START, UF2_NEXT, UF2_END = 0x0A324655, 0x9E5D5157, 0x0AB16F30
RP2040 = 0xE48BFF56
FLASH, FLASH_END = 0x10000000, 0x10200000  # the Pico has 2 MB


def wiped(uf2):
    """Extend a firmware file so that it also blanks the rest of the memory."""
    blocks = {}
    for i in range(0, len(uf2), 512):
        h = struct.unpack("<8I", uf2[i:i + 32])
        if h[0] != UF2_START or h[1] != UF2_NEXT or h[4] != 256 or h[7] != RP2040:
            sys.exit("This is not a firmware file for the Pico (RP2040).")
        blocks[h[3]] = uf2[i + 32:i + 288]
    for address in range(FLASH, FLASH_END, 256):
        blocks.setdefault(address, b"\xff" * 256)
    out = b""
    for n, address in enumerate(sorted(blocks)):
        out += struct.pack("<8I", UF2_START, UF2_NEXT, 0x2000, address, 256, n,
                           len(blocks), RP2040)
        out += blocks[address].ljust(476, b"\0") + struct.pack("<I", UF2_END)
    return out


def boot_drives():
    for letter in string.ascii_uppercase:
        info = Path(f"{letter}:/INFO_UF2.TXT")
        try:
            if "RPI-RP2" in info.read_text():
                yield info.parent
        except OSError:
            pass


def cmd_flash(a):
    firmware = Path(a.firmware) if a.firmware else max(
        (PROJECT / "firmware").glob("RPI_PICO-*.uf2"), default=None)
    if not firmware or not firmware.is_file():
        sys.exit("No firmware file. Download one from "
                 "https://micropython.org/download/RPI_PICO/")
    data = firmware.read_bytes()
    clean = wiped(data)  # also checks that the file is for this board
    if a.wipe:
        data = clean
    print("Unplug the Pico, then hold BOOTSEL while plugging it back in...")
    end = time.time() + 300
    while not (drives := list(boot_drives())):
        if time.time() > end:
            sys.exit("It did not appear within 5 minutes. Nothing was written.")
        time.sleep(1)
    if len(drives) > 1:
        sys.exit("More than one board is in BOOTSEL mode. Unplug the others.")
    print(f"Found it on {drives[0]}. This installs {firmware.name}"
          + (" and ERASES every file on the board." if a.wipe
             else " and keeps the files on the board."))
    # Any RP2040 board looks the same here, a Badger 2040 included.
    if input("Is this the right board? Type yes to go on: ").strip() != "yes":
        sys.exit("Nothing was written.")
    temporary = TOOLS / "_flash.uf2"
    temporary.write_bytes(data)
    try:
        shutil.copyfile(temporary, drives[0] / "firmware.uf2")
    except OSError:
        pass  # the drive vanishes as soon as the last block has arrived
    finally:
        os.remove(temporary)
    end = time.time() + 60
    while not boards():
        if time.time() > end:
            sys.exit("Written, but the Pico did not come back. Replug it.")
        time.sleep(0.5)
    print(f"MicroPython is running on {boards()[0].device}."
          + (" Now run `deploy`." if a.wipe else ""))


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", help="such as COM4, if several boards are connected")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for name in ("status", "start", "stop", "log", "picks"):
        sub.add_parser(name)
    sub.add_parser("deploy").add_argument("files", nargs="*")
    sub.add_parser("run").add_argument("file")
    sub.add_parser("screenshot").add_argument("output", nargs="?",
                                              default="screenshot.png")
    f = sub.add_parser("flash")
    f.add_argument("firmware", nargs="?")
    f.add_argument("--wipe", action="store_true",
                   help="also erase every file on the board")
    a = p.parse_args()
    globals()["cmd_" + a.command](a)


if __name__ == "__main__":
    main()
