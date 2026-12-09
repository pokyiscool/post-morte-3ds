"""Content written into the Void rootfs: identity, desktop, helper commands."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import rootfs
from .util import PMError, have, run

SHARE = "usr/local/share/post-morte-3ds"
KEYBOARD_DIR = f"{SHARE}/keyboard"
DATA_DIR = Path(__file__).with_name("data")
HOME_LAUNCHER = (DATA_DIR / "pm3ds-home").read_text(encoding="utf-8")

MOTD = r"""
 ___  ___  ___  _____   __  __  ___  ___ _____ ___
| _ \/ _ \/ __||_   _| |  \/  |/ _ \| _ \_   _| __|
|  _/ (_) \__ \  | |   | |\/| | (_) |   / | | | _|
|_|  \___/|___/  |_|   |_|  |_|\___/|_|_\ |_| |___|

  post-morte-3ds :: Void Linux on your Nintendo 3DS

  pm3ds-status     show system, battery, network
  pm3ds-wifi       connect to WiFi
  pm3ds-sound      probe/unmute audio (upstream has no driver)
  pm3ds-home       3DS-style direct-framebuffer app menu
  startx           JWM desktop + xterm
  pm3ds-keyboard   X11 on-screen keyboard
  pm3ds-provision  retry the starter package set (needs WiFi)

  Boot back into Linux: power off, hold Y, press power.
"""

BASHRC_BLOCK = r"""
# >>> post-morte-3ds >>>
export PS1='\[\033[1;35m\]pm3ds\[\033[0m\]:\w\$ '
alias ls='ls --color=auto'
alias ll='ls -alF'
alias la='ls -A'
alias x='startx'
alias kb='pm3ds-keyboard &'
# <<< post-morte-3ds <<<
"""

# Login shell startup. The 3DS has no keyboard attached to tty1, so after
# login show the direct-framebuffer home menu instead of a bare prompt.
# B (or Ctrl-C) drops to a shell, and `pm3ds-home` shows the menu again.
BASH_PROFILE_BLOCK = r"""
# >>> post-morte-3ds >>>
[ -f /root/.bashrc ] && . /root/.bashrc

if [ -z "$PM3DS_HOME_SHOWN" ] && [ -z "$PM3DS_NO_HOME" ] \
   && [ -t 0 ] && [ -c /dev/fb0 ] \
   && [ "$(tty 2>/dev/null)" = "/dev/tty1" ] \
   && command -v pm3ds-home >/dev/null 2>&1; then
    export PM3DS_HOME_SHOWN=1
    pm3ds-home
fi
# <<< post-morte-3ds <<<
"""

# Boot straight into the home menu: auto-login root on the console VT. Other
# VTs (tty2-tty6) still ask for the root password. The console is a handheld
# game system, so the alternative is typing the password with a d-pad every
# boot. Set PM3DS_NO_HOME=1 in /root/.bash_profile to skip the menu and land in
# a shell instead.
GETTY_CONF = """# post-morte-3ds: auto-login on tty1 so the console opens pm3ds-home.
# tty2-tty6 keep the normal password prompt (root / a).
if [ -x /sbin/agetty -o -x /bin/agetty ]; then
    if [ "${tty}" = "tty1" ]; then
        GETTY_ARGS="--noclear --autologin root"
    fi
fi

BAUD_RATE=38400
TERM_NAME=linux
"""

# Run a single X client from the home menu. startx executes this as the X
# session, so the physical buttons keep working and the app gets a window
# manager, tray and titlebar.
XAPP_SCRIPT = """#!/bin/sh
# post-morte-3ds: open one application on top of the X desktop.
# JWM stays the session process, so its "Exit to console" ends X cleanly and
# returns to the framebuffer home menu instead of leaving an orphan window.
/usr/local/bin/pm3ds-buttons >/tmp/pm3ds-buttons.log 2>&1 &
xsetroot -solid '#101820' >/dev/null 2>&1 || true
if command -v jwm >/dev/null 2>&1; then
    "$@" >/tmp/pm3ds-app.log 2>&1 &
    exec jwm
fi
exec "$@"
"""

# matchbox-keyboard layout: every key uses the documented <default>/<shifted>
# structure. The 3DS touchscreen is small, so the layout is deliberately compact
# but still has Shift, Backspace, Enter, Tab, Ctrl, Alt, space and arrow keys.
# This is optional: Void ARMv6 does not package matchbox-keyboard. The stock
# 3DS-Linux virtual keyboard lives on the bottom screen and works in the
# console; onboard is the installable X11 option.
KEYBOARD_XML = """<?xml version="1.0" encoding="UTF-8"?>
<keyboard>
  <options></options>
  <layout id="pm3ds">
    <row>
      <key width="10" obey-caps="true"><default display="1"/><shifted display="!"/></key>
      <key width="10" obey-caps="true"><default display="2"/><shifted display="@"/></key>
      <key width="10" obey-caps="true"><default display="3"/><shifted display="#"/></key>
      <key width="10" obey-caps="true"><default display="4"/><shifted display="$"/></key>
      <key width="10" obey-caps="true"><default display="5"/><shifted display="%"/></key>
      <key width="10" obey-caps="true"><default display="6"/><shifted display="^"/></key>
      <key width="10" obey-caps="true"><default display="7"/><shifted display="&amp;"/></key>
      <key width="10" obey-caps="true"><default display="8"/><shifted display="*"/></key>
      <key width="10" obey-caps="true"><default display="9"/><shifted display="("/></key>
      <key width="10" obey-caps="true"><default display="0"/><shifted display=")"/></key>
      <key width="10" obey-caps="true"><default display="-"/><shifted display="_"/></key>
      <key fill="true"><default display="Bksp" action="backspace"/></key>
    </row>
    <row>
      <key width="10" obey-caps="true"><default display="q"/><shifted display="Q"/></key>
      <key width="10" obey-caps="true"><default display="w"/><shifted display="W"/></key>
      <key width="10" obey-caps="true"><default display="e"/><shifted display="E"/></key>
      <key width="10" obey-caps="true"><default display="r"/><shifted display="R"/></key>
      <key width="10" obey-caps="true"><default display="t"/><shifted display="T"/></key>
      <key width="10" obey-caps="true"><default display="y"/><shifted display="Y"/></key>
      <key width="10" obey-caps="true"><default display="u"/><shifted display="U"/></key>
      <key width="10" obey-caps="true"><default display="i"/><shifted display="I"/></key>
      <key width="10" obey-caps="true"><default display="o"/><shifted display="O"/></key>
      <key width="10" obey-caps="true"><default display="p"/><shifted display="P"/></key>
      <key width="10" obey-caps="true"><default display="["/><shifted display="{"/></key>
      <key fill="true" obey-caps="true"><default display="]"/><shifted display="}"/></key>
    </row>
    <row>
      <key width="10" obey-caps="true"><default display="a"/><shifted display="A"/></key>
      <key width="10" obey-caps="true"><default display="s"/><shifted display="S"/></key>
      <key width="10" obey-caps="true"><default display="d"/><shifted display="D"/></key>
      <key width="10" obey-caps="true"><default display="f"/><shifted display="F"/></key>
      <key width="10" obey-caps="true"><default display="g"/><shifted display="G"/></key>
      <key width="10" obey-caps="true"><default display="h"/><shifted display="H"/></key>
      <key width="10" obey-caps="true"><default display="j"/><shifted display="J"/></key>
      <key width="10" obey-caps="true"><default display="k"/><shifted display="K"/></key>
      <key width="10" obey-caps="true"><default display="l"/><shifted display="L"/></key>
      <key width="10" obey-caps="true"><default display=";"/><shifted display=":"/></key>
      <key width="10" obey-caps="true"><default display="'"/><shifted display="&quot;"/></key>
      <key fill="true"><default display="Enter" action="return"/></key>
    </row>
    <row>
      <key width="22"><default display="Shift" action="modifier:shift"/></key>
      <key width="10" obey-caps="true"><default display="z"/><shifted display="Z"/></key>
      <key width="10" obey-caps="true"><default display="x"/><shifted display="X"/></key>
      <key width="10" obey-caps="true"><default display="c"/><shifted display="C"/></key>
      <key width="10" obey-caps="true"><default display="v"/><shifted display="V"/></key>
      <key width="10" obey-caps="true"><default display="b"/><shifted display="B"/></key>
      <key width="10" obey-caps="true"><default display="n"/><shifted display="N"/></key>
      <key width="10" obey-caps="true"><default display="m"/><shifted display="M"/></key>
      <key width="10" obey-caps="true"><default display=","/><shifted display="&lt;"/></key>
      <key width="10" obey-caps="true"><default display="."/><shifted display="&gt;"/></key>
      <key width="10" obey-caps="true"><default display="/"/><shifted display="?"/></key>
      <key fill="true"><default display="Shift" action="modifier:shift"/></key>
    </row>
    <row>
      <key width="16"><default display="Tab" action="tab"/></key>
      <key width="16"><default display="Ctrl" action="modifier:ctrl"/></key>
      <key width="16"><default display="Alt" action="modifier:alt"/></key>
      <key fill="true"><default display="Space" action="space"/></key>
      <key width="12"><default display="&lt;-" action="left"/></key>
      <key width="12"><default display="^" action="up"/></key>
      <key width="12"><default display="v" action="down"/></key>
      <key width="12"><default display="-&gt;" action="right"/></key>
    </row>
  </layout>
</keyboard>
"""

KEYBOARD_LAUNCHER = """#!/bin/sh
# Start the best available X11 on-screen keyboard.
# 3DS-Linux also has a built-in bottom-screen keyboard in the console; this
# helper is for X11, where the console keyboard is not visible.
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if command -v onboard >/dev/null 2>&1; then
    exec onboard
fi
if command -v matchbox-keyboard >/dev/null 2>&1; then
    # MB_KBD_CONFIG is the portable way to load a custom layout. (-f means
    # font-family in newer matchbox-keyboard releases, so do not use it here.)
    export MB_KBD_CONFIG="$DIR/matchbox-keyboard.xml"
    exec matchbox-keyboard
fi
if command -v xvkbd >/dev/null 2>&1; then
    exec xvkbd -geometry 400x140 -no-keypad
fi
echo "No X11 on-screen keyboard is installed."
echo "3DS-Linux's built-in bottom-screen keyboard still works in the console."
echo "Install the optional X11 keyboard with: xbps-install -y onboard"
exit 1
"""

XINITRC_TEMPLATE = """#!/bin/sh
# post-morte-3ds X session
export XKB_DEFAULT_LAYOUT="{layout}"
export XKB_DEFAULT_VARIANT="{variant}"

# Bridge the physical 3DS buttons (A/B/X/Y/Start/Select/d-pad) into normal X
# clicks and keys. libinput refuses the gamepad, so this daemon does it.
/usr/local/bin/pm3ds-buttons >/tmp/pm3ds-buttons.log 2>&1 &

xsetroot -solid '#101820' >/dev/null 2>&1 || true

# The LCD is 400x240 in 2D mode (see 10-pm3ds-fbdev.conf). Keep the first
# terminal small enough to fit the top screen above the tray.
xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 \\
      -xrm 'XTerm*cursorBlink: false' -bg black -fg white >/dev/null 2>&1 &

if command -v {wm} >/dev/null 2>&1; then
    exec {wm}
fi
echo "Window manager '{wm}' not found; staying in xterm."
exec xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 \\
      -xrm 'XTerm*cursorBlink: false'
"""

JWM_CONFIG = """<?xml version="1.0"?>
<JWM>
    <!-- Start button (mapped to F10 by pm3ds-buttons) opens the menu -->
    <Key key="F10">root:3</Key>

    <RootMenu onroot="3">
        <Program label="Terminal">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -xrm 'XTerm*cursorBlink: false'</Program>
        <Program label="File manager">pcmanfm</Program>
        <Program label="Files (mc)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e mc</Program>
        <Program label="Run command...">dmenu_run</Program>
        <Separator/>
        <Menu label="Internet">
            <Program label="Web browser (Dillo)">dillo</Program>
            <Program label="WiFi setup">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e pm3ds-wifi</Program>
            <Program label="System status">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e sh -c 'pm3ds-status; echo; echo "Press Enter to close"; read x'</Program>
        </Menu>
        <Menu label="Documents">
            <Program label="PDF viewer (epdfview)">epdfview</Program>
            <Program label="Image viewer">gpicview</Program>
            <Program label="Archive manager">xarchiver</Program>
            <Program label="Text editor (Leafpad)">leafpad</Program>
            <Program label="Editor (nano)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e nano</Program>
        </Menu>
        <Menu label="Office">
            <Program label="Spreadsheet (sc-im)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e sc-im</Program>
            <Program label="Calendar (calcurse)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e calcurse</Program>
            <Program label="Calculator">galculator</Program>
            <Program label="Clock">xclock -digital -geometry 220x80+10+10</Program>
        </Menu>
        <Menu label="Games">
            <Program label="Chess (xboard)">xboard</Program>
            <Program label="Text adventure (Frotz)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e frotz</Program>
        </Menu>
        <Separator/>
        <Program label="Task manager (htop)">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e htop</Program>
        <Program label="On-screen keyboard">pm3ds-keyboard</Program>
        <Separator/>
        <Menu label="System">
            <Program label="Sound check">xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 -e pm3ds-sound</Program>
            <Program label="Screenshot">scrot '/root/shot-%Y%m%d-%H%M%S.png'</Program>
            <Restart label="Restart JWM"/>
            <Exit label="Exit to console"/>
            <Program label="Reboot">reboot</Program>
            <Program label="Power off">poweroff</Program>
        </Menu>
    </RootMenu>

    <Tray x="0" y="-1" height="24">
        <TrayButton label="Menu">root:3</TrayButton>
        <TrayButton label="Term">exec:xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0</TrayButton>
        <TrayButton label="Files">exec:pcmanfm</TrayButton>
        <TrayButton label="Apps">exec:dmenu_run</TrayButton>
        <TrayButton label="Kbd">exec:pm3ds-keyboard</TrayButton>
        <TaskList maxwidth="160"/>
        <Clock format="%H:%M"/>
    </Tray>

    <StartupCommand>xsetroot -solid '#101820'</StartupCommand>
</JWM>
"""

XORG_KEYBOARD = """Section "InputClass"
    Identifier "post-morte-3ds keyboard"
    MatchIsKeyboard "on"
    Option "XkbLayout" "{layout}"
{extra}EndSection
"""

XORG_FBDEV = """# The 3DS top LCD is driven as a 240x400 portrait framebuffer. The kernel
# console compensates with fbcon=rotate:1; X needs the same 90-degree
# rotation, otherwise the whole desktop appears sideways in a narrow strip.
# The framebuffer is native 16bpp, so Depth 16 avoids a slow 24->16 pass.
Section "Device"
    Identifier "3DS framebuffer"
    Driver "fbdev"
    Option "fbdev" "/dev/fb0"
    Option "Rotate" "CW"
EndSection

Section "Screen"
    Identifier "3DS screen"
    Device "3DS framebuffer"
    DefaultDepth 16
EndSection
"""

# The 3DS buttons appear as the "hid_buttons" joystick, which libinput throws
# away, so A/B/Start do nothing in X. This daemon reads that raw device and
# turns the buttons into xdotool clicks/keys. Keep it dependency-free (python3
# and xdotool are already in the desktop package set).
BUTTONS_SCRIPT = r'''#!/usr/bin/env python3
"""post-morte-3ds gamepad bridge.

A/B/X/Y/Start/Select/d-pad are exposed as the "hid_buttons" joystick, which
libinput refuses to use in X. This daemon reads that raw event device and turns
the buttons into normal mouse clicks and key presses via xdotool. The circle
pad already moves the X pointer by itself, so together you get pointer + click
navigation on the top screen.

A ......... left click        B ......... right click
X ......... middle click      Y ......... Escape
Start ..... open menu (F10)   Select .... toggle on-screen keyboard
D-pad ..... arrow keys        L/R ....... PageUp / PageDown
"""
import os, struct, subprocess, sys, time

# Linux input-event-codes.h
BTN_A, BTN_B, BTN_X, BTN_Y = 0x130, 0x131, 0x133, 0x134
BTN_TL, BTN_TR = 0x136, 0x137
BTN_SELECT, BTN_START = 0x13a, 0x13b
KEY_UP, KEY_LEFT, KEY_RIGHT, KEY_DOWN = 103, 105, 106, 108

CLICKS = {BTN_A: "1", BTN_B: "3", BTN_X: "2"}
KEYS = {
    BTN_Y: "Escape",
    BTN_START: "F10",
    BTN_TL: "Page_Up",
    BTN_TR: "Page_Down",
    KEY_UP: "Up",
    KEY_DOWN: "Down",
    KEY_LEFT: "Left",
    KEY_RIGHT: "Right",
}

def log(msg):
    try:
        print(msg, flush=True)
    except Exception:
        pass

def xdotool(*args):
    try:
        subprocess.Popen(["xdotool", *args],
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception as e:
        log("xdotool failed: %s" % e)

def find_event_device():
    try:
        with open("/proc/bus/input/devices") as f:
            blocks = f.read().split("\n\n")
    except OSError as e:
        log("cannot read /proc/bus/input/devices: %s" % e)
        return None
    for b in blocks:
        if "hid_buttons" in b:
            for line in b.splitlines():
                if line.startswith("H: Handlers="):
                    for tok in line.split("=", 1)[1].split():
                        if tok.startswith("event"):
                            return "/dev/input/" + tok
    return None

def toggle_keyboard():
    try:
        running = subprocess.run(["pgrep", "-f", "onboard|matchbox-keyboard|xvkbd"],
                                 stdout=subprocess.DEVNULL).returncode == 0
    except Exception:
        running = False
    if running:
        subprocess.Popen(["pkill", "-f", "onboard|matchbox-keyboard|xvkbd"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(["pm3ds-keyboard"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def main():
    dev = os.environ.get("PM3DS_BUTTONS_DEV") or find_event_device()
    if not dev:
        log("hid_buttons device not found; nothing to do")
        return 1
    log("watching %s" % dev)
    last = 0.0
    try:
        fd = open(dev, "rb", buffering=0)
    except OSError as e:
        log("cannot open %s: %s" % (dev, e))
        return 1
    fmt = "<IIHHi"         # 32-bit struct input_event (16 bytes)
    size = struct.calcsize(fmt)
    while True:
        data = fd.read(size)
        if not data or len(data) < size:
            continue
        _, _, etype, code, value = struct.unpack(fmt, data)
        if etype != 1 or value == 0:   # EV_KEY press/repeat only
            continue
        now = time.time()
        if now - last < 0.04:
            continue
        last = now
        if code in CLICKS:
            xdotool("click", CLICKS[code])
        elif code == BTN_SELECT:
            toggle_keyboard()
        elif code in KEYS:
            xdotool("key", KEYS[code])
    return 0

if __name__ == "__main__":
    sys.exit(main())
'''

WELCOME = """POST-MORTE-3DS
==============

This card boots 3DS-Linux (Void Linux, ARMv6) instead of the stock 3DS OS.

BOOTING
  Power the console off. Hold Y, then press power. Keep holding Y until the
  Linux loader appears. The console auto-logs in as root and opens the home
  menu; other VTs (tty2-tty6) still use root / {password}.

HOME MENU
  The console auto-logs in as root and starts pm3ds-home, a 3DS-style icon grid
  drawn straight into the framebuffer (no X, no software rotation), so it
  responds immediately. Move with the d-pad, A opens the selected app, B
  returns to the shell. Start opens the full JWM desktop. To skip the menu at
  boot, add `export PM3DS_NO_HOME=1` to /root/.bash_profile; run `pm3ds-home`
  at any prompt to show it again. tty2-tty6 keep the normal password login.

FIRST STEPS
  pm3ds-status       system + battery + network summary
  pm3ds-wifi         connect to a WiFi network
  pm3ds-sound        check audio (upstream has no working driver)
  pm3ds-home         3DS-style direct-framebuffer app menu
  startx             start JWM and a terminal
  pm3ds-keyboard     X11 on-screen keyboard
  xbps-install -Syu  update the whole system
  passwd             change the root password

WIFI
  {wifi_note}

DESKTOP
  The desktop profile installs Xorg, JWM, xterm and DejaVu fonts. JWM gives a
  taskbar at the bottom of the top screen; press Start (or right-click the
  desktop) for Terminal, file managers (pcmanfm, mc, nnn), a command runner
  (dmenu), and submenus:
    Internet   Dillo browser, WiFi setup, system status
    Documents  PDF viewer (epdfview), image viewer (gpicview), archives
               (xarchiver), text editor (leafpad/nano)
    Office     spreadsheet (sc-im), calendar (calcurse), calculator, clock
    Games      chess (xboard + GNU Chess), text adventures (Frotz)
    System     sound check, screenshot (scrot), restart/exit/reboot/power off

  The top screen runs at 400x240 in 2D mode. Its native framebuffer is a
  240x400 portrait image, and the installer tells the X fbdev driver to rotate
  it (Option "Rotate" "CW"), so the desktop is upright. If you ever see it
  sideways in a narrow strip, that config file is missing or was overwritten:
  /etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf

  The bundled bootloader runs the CPU at 804 MHz instead of 268 MHz, roughly
  tripling desktop speed. X still uses a software framebuffer, so very large
  full-screen redraws remain slow; keep windows small. After a failed start,
  read /var/log/Xorg.0.log.

CONTROLS (X desktop)
  Circle pad .... move the pointer
  A ............. left click         B ............. right click
  X ............. middle click       Y ............. Escape
  Start ......... open the menu      Select ........ on-screen keyboard
  D-pad ......... arrow keys         L / R ......... PageUp / PageDown

USB / PACKAGES
  Mount the ext4 partition from a Linux PC and use qemu-user + chroot, or on
  the console run xbps-install once WiFi is working.

Sound does not work on 3DS-Linux yet. That is an upstream limitation, not this
installer. Project home: https://3dslinux.org
"""

STATUS_SCRIPT = r"""#!/bin/sh
# post-morte-3ds status helper (runs on the console)
printf '\033[1;35mPost-Morte 3DS\033[0m\n'
uname -a 2>/dev/null
echo
printf 'Uptime: '; uptime -p 2>/dev/null || uptime 2>/dev/null
printf 'Memory:\n'; free -h 2>/dev/null || sed -n '1,3p' /proc/meminfo
printf 'Storage:\n'; df -h / 2>/dev/null
printf 'Network:\n'; ip -brief addr 2>/dev/null || ifconfig 2>/dev/null | grep 'inet ' || true
for b in /sys/class/power_supply/*/capacity; do
    [ -r "$b" ] && printf 'Battery: %s%%\n' "$(cat "$b")"
done
echo
echo 'Boot Linux: hold Y at power-on. Desktop: startx'
"""

WIFI_SCRIPT = r"""#!/bin/sh
# post-morte-3ds WiFi setup wizard (runs on the 3DS)
set -u
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

echo '== post-morte-3ds WiFi setup =='

if ! command -v iw >/dev/null 2>&1; then
    echo 'iw is not installed. Run: xbps-install -y iw wpa_supplicant dhcpcd'
    exit 1
fi

IFACE=$(iw dev 2>/dev/null | awk '$1 == "Interface" { print $2; exit }')
if [ -z "${IFACE:-}" ]; then
    echo 'No WiFi interface found.'
    echo
    if [ ! -d /sys/module/ath6kl_sdio ] && ! modprobe -n ath6kl_sdio >/dev/null 2>&1; then
        echo 'HONEST RESULT: this kernel has no AR6014 driver available.'
        echo 'ath6kl_sdio is not built in and the upstream rootfs image does not'
        echo 'ship matching kernel modules. Firmware import alone cannot fix that.'
        echo 'WiFi will not work until a kernel/modules build with ath6kl_sdio is'
        echo 'installed on the card.'
        echo
    fi
    echo 'The 3DS uses an Atheros AR6014 with no usable firmware in ROM.'
    echo 'Nintendo firmware must be imported from your own console:'
    echo '  1. Boot with START held -> GodMode9 -> HOME -> Scripts -> wifi_fw'
    echo '  2. Put the card back in a PC and run:'
    echo '       pm3ds wifi --rootfs-dev /dev/sdX2 --app wifi_fw.code'
    exit 1
fi

echo "Interface: $IFACE"
ip link set "$IFACE" up 2>/dev/null || true

echo 'Scanning...'
iw dev "$IFACE" scan 2>/dev/null \
    | sed -n 's/^[[:space:]]*SSID: //p' \
    | grep -v '^$' | sort -u | sed 's/^/  /'

printf 'WiFi name (SSID): '
read -r SSID
[ -n "${SSID:-}" ] || { echo 'No SSID given.'; exit 1; }

printf 'WiFi password (leave empty for an open network): '
stty -echo 2>/dev/null || true
read -r PSK
stty echo 2>/dev/null || true
echo

CONF=/etc/wpa_supplicant/wpa_supplicant.conf
mkdir -p /etc/wpa_supplicant
if grep -qF "ssid=\"$SSID\"" "$CONF" 2>/dev/null; then
    echo "Updating the existing entry for $SSID."
    # Simple block replacement: drop the old block and append a fresh one.
    awk -v ssid="ssid=\"$SSID\"" '
        /^network=\{/ { block=$0"\n"; inblock=1; keep=1; next }
        inblock { block=block $0"\n"; if ($0 ~ /^\}/) { if (block !~ ssid) printf "%s", block; inblock=0 } next }
        { print }
    ' "$CONF" > "$CONF.new" && mv "$CONF.new" "$CONF"
fi

{
    echo 'ctrl_interface=/run/wpa_supplicant'
    echo 'update_config=1'
    echo
    echo 'network={'
    echo "    ssid=\"$SSID\""
    if [ -n "${PSK:-}" ]; then
        echo "    psk=\"$PSK\""
    else
        echo '    key_mgmt=NONE'
    fi
    echo '}'
} >> "$CONF"
chmod 600 "$CONF"

# Enable the runit service so WiFi comes back after a reboot.
mkdir -p /etc/sv/pm3ds-wifi /var/service /etc/runit/runsvdir/default
if [ ! -x /etc/sv/pm3ds-wifi/run ]; then
    cat > /etc/sv/pm3ds-wifi/run <<'RUN'
#!/bin/sh
exec 2>&1
CONF=/etc/wpa_supplicant/wpa_supplicant.conf
[ -f "$CONF" ] || exit 0
i=0
while [ "$i" -lt 30 ]; do
    IFACE=$(iw dev 2>/dev/null | awk '$1 == "Interface" { print $2; exit }')
    [ -n "$IFACE" ] && break
    i=$((i + 1))
    sleep 1
done
[ -n "${IFACE:-}" ] || { echo 'pm3ds-wifi: no wlan interface'; exit 1; }
ip link set "$IFACE" up
exec wpa_supplicant -i "$IFACE" -c "$CONF" -D nl80211,wext
RUN
    chmod +x /etc/sv/pm3ds-wifi/run
fi
ln -sfn /etc/sv/pm3ds-wifi /var/service/pm3ds-wifi
ln -sfn /etc/sv/pm3ds-wifi /etc/runit/runsvdir/default/pm3ds-wifi
if [ -d /etc/sv/dhcpcd ]; then
    ln -sfn /etc/sv/dhcpcd /var/service/dhcpcd
    ln -sfn /etc/sv/dhcpcd /etc/runit/runsvdir/default/dhcpcd
fi

# Start it now as well.
if command -v sv >/dev/null 2>&1; then
    sv start pm3ds-wifi >/dev/null 2>&1 || sv up pm3ds-wifi >/dev/null 2>&1 || true
    sv start dhcpcd >/dev/null 2>&1 || sv up dhcpcd >/dev/null 2>&1 || true
fi
wpa_supplicant -B -i "$IFACE" -c "$CONF" -D nl80211,wext 2>/dev/null || true
sleep 2
dhcpcd "$IFACE" 2>/dev/null || true

echo
echo 'Network interfaces:'
ip -brief addr 2>/dev/null || ifconfig 2>/dev/null || true
echo
echo 'If you got an address above, WiFi is working.'
echo 'Try: ping -c 3 1.1.1.1'
"""

SOUND_SCRIPT = r"""#!/bin/sh
# post-morte-3ds sound probe. Upstream 3DS-Linux has no working audio driver.
set -u
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

echo '== post-morte-3ds sound check =='
echo

if [ ! -r /proc/asound/cards ]; then
    echo 'ALSA is not present in the kernel (/proc/asound missing).'
    echo '3DS-Linux has no working sound driver, so audio cannot be fixed here.'
    exit 1
fi

CARDS=$(cat /proc/asound/cards 2>/dev/null)
printf '%s\n' "$CARDS"
if ! printf '%s\n' "$CARDS" | grep -qE '^[[:space:]]*[0-9]+'; then
    echo
    echo 'No ALSA sound card is registered.'
    echo 'This is expected: upstream 3DS-Linux does not have a working audio driver.'
    echo 'Nothing in userspace can create a sound card that the kernel does not expose.'
    exit 1
fi

echo
echo 'Trying to unmute every mixer control...'
for card in /proc/asound/card[0-9]*; do
    [ -d "$card" ] || continue
    num=${card##*/card}
    command -v amixer >/dev/null 2>&1 || {
        echo 'amixer is missing. Run: xbps-install -y alsa-utils'
        exit 1
    }
    for control in Master PCM Speaker Headphone 'Auto-Mute'; do
        amixer -c "$num" sset "$control" unmute 2>/dev/null || true
        amixer -c "$num" sset "$control" 80% 2>/dev/null || true
    done
    amixer -c "$num" scontrols 2>/dev/null || true
done

echo
echo 'Playback devices:'
aplay -l 2>/dev/null || true
echo
echo 'Playing a short test tone...'
if command -v speaker-test >/dev/null 2>&1; then
    speaker-test -t sine -f 440 -l 1 -c 2 2>&1 | tail -20
else
    echo 'speaker-test is missing (alsa-utils).'
fi
echo
echo 'If you heard nothing, that is the upstream driver limitation, not a mixer setting.'
"""

PROVISION_TEMPLATE = """#!/bin/sh
# post-morte-3ds first-boot provisioning (runs on the 3DS, needs WiFi)
set -u
echo '== post-morte-3ds provisioning =='
if ! command -v xbps-install >/dev/null 2>&1; then
    echo 'xbps-install not found; this does not look like the Void rootfs.' >&2
    exit 1
fi
echo '[*] syncing package index'
xbps-install -S || echo 'warning: could not sync the package index'
for pkg in {packages}; do
    if xbps-install -y "$pkg"; then
        echo "  installed $pkg"
    else
        echo "  skipped $pkg (not available or no space)"
    fi
done
echo '[*] done. Start the desktop with: startx'
"""

XKB_VARIANTS = {
    "dvorak": ("us", "dvorak"),
    "colemak": ("us", "colemak"),
    "uk": ("gb", None),
    "gb": ("gb", None),
    "us-intl": ("us", "intl"),
}


@dataclass
class ExtrasOptions:
    hostname: str = "3ds"
    timezone: str = "UTC"
    keymap: str = "us"
    password: str = "a"
    install_mode: str = "desktop"  # minimal | standard | desktop
    wm: str = "jwm"
    packages: list[str] = field(default_factory=list)
    wifi_note: str = "Run the wifi_fw GM9 script, then pm3ds wifi on your PC."
    install_desktop: bool = True


def _clean_keymap(keymap: str) -> str:
    value = (keymap or "us").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise PMError(f"Invalid keyboard layout: {keymap!r}")
    return value


def _xkb(keymap: str) -> tuple[str, str | None]:
    key = _clean_keymap(keymap).lower()
    if key in XKB_VARIANTS:
        return XKB_VARIANTS[key]
    return key, None


def apply_extras(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool = False) -> None:
    _set_hostname(mountpoint, opts, dry_run=dry_run)
    _set_keymap(mountpoint, opts, dry_run=dry_run)
    _set_timezone(mountpoint, opts, dry_run=dry_run)
    _set_root_password(mountpoint, opts, dry_run=dry_run)
    _write_identity_files(mountpoint, opts, dry_run=dry_run)
    _write_helper_scripts(mountpoint, opts, dry_run=dry_run)
    if opts.install_desktop or opts.install_mode == "desktop":
        _write_desktop(mountpoint, opts, dry_run=dry_run)


def _set_hostname(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    hostname = re.sub(r"[^A-Za-z0-9.-]", "", opts.hostname or "3ds") or "3ds"
    rootfs.write_file(mountpoint, "etc/hostname", hostname + "\n", dry_run=dry_run)
    hosts = rootfs.read_file(mountpoint, "etc/hosts", dry_run=dry_run)
    if hosts and "127.0.1.1" not in hosts:
        hosts = hosts.rstrip("\n") + f"\n127.0.1.1\t{hostname}\n"
        rootfs.write_file(mountpoint, "etc/hosts", hosts, dry_run=dry_run)


def _set_keymap(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    keymap = _clean_keymap(opts.keymap)
    rc = rootfs.read_file(mountpoint, "etc/rc.conf", dry_run=dry_run)
    if rc:
        line = f'KEYMAP="{keymap}"'
        if re.search(r"(?m)^\s*#?\s*KEYMAP=", rc):
            rc = re.sub(r"(?m)^\s*#?\s*KEYMAP=.*$", line, rc)
        else:
            rc = rc.rstrip("\n") + "\n" + line + "\n"
        rootfs.write_file(mountpoint, "etc/rc.conf", rc, dry_run=dry_run)


def _set_timezone(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    tz = (opts.timezone or "UTC").strip()
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]+", tz):
        raise PMError(f"Invalid timezone: {tz!r}")
    zone = f"usr/share/zoneinfo/{tz}"
    if not rootfs.exists(mountpoint, zone) and tz != "UTC":
        from .ui import warn

        warn(f"Timezone {tz} is not in the rootfs; leaving /etc/localtime alone.")
        return
    rootfs.symlink(mountpoint, f"../usr/share/zoneinfo/{tz}", "etc/localtime", dry_run=dry_run)


def _set_root_password(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    password = opts.password or "a"
    if password == "a":
        return  # upstream default already
    if not have("openssl"):
        from .ui import warn

        warn("openssl not found; keeping the upstream root password ('a').")
        return
    proc = run(["openssl", "passwd", "-6", "-stdin"], capture=True, input=password + "\n", dry_run=dry_run)
    hashed = proc.stdout.strip()
    if not hashed:
        from .ui import warn

        warn("Could not hash the new password; keeping the upstream default.")
        return
    shadow = rootfs.read_file(mountpoint, "etc/shadow", dry_run=dry_run)
    if not shadow:
        return
    updated = re.sub(r"(?m)^root:[^:]*:", f"root:{hashed}:", shadow, count=1)
    rootfs.write_file(mountpoint, "etc/shadow", updated, mode=0o600, dry_run=dry_run)


def _write_identity_files(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    rootfs.write_file(mountpoint, "etc/motd", MOTD.lstrip("\n"), dry_run=dry_run)
    rootfs.write_file(
        mountpoint,
        "root/POST-MORTE-3DS.txt",
        WELCOME.format(password=opts.password or "a", wifi_note=opts.wifi_note),
        dry_run=dry_run,
    )
    bashrc = rootfs.read_file(mountpoint, "root/.bashrc", dry_run=dry_run)
    if "# >>> post-morte-3ds >>>" not in bashrc:
        combined = (bashrc.rstrip("\n") + "\n" if bashrc else "") + BASHRC_BLOCK
        rootfs.write_file(mountpoint, "root/.bashrc", combined.lstrip("\n"), dry_run=dry_run)
    profile = rootfs.read_file(mountpoint, "root/.bash_profile", dry_run=dry_run)
    if "# >>> post-morte-3ds >>>" not in profile:
        combined = (profile.rstrip("\n") + "\n" if profile else "") + BASH_PROFILE_BLOCK
        rootfs.write_file(mountpoint, "root/.bash_profile", combined.lstrip("\n"), dry_run=dry_run)


def _write_helper_scripts(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    rootfs.write_file(mountpoint, "usr/local/bin/pm3ds-status", STATUS_SCRIPT, mode=0o755, dry_run=dry_run)
    rootfs.write_file(mountpoint, "usr/local/bin/pm3ds-wifi", WIFI_SCRIPT, mode=0o755, dry_run=dry_run)
    rootfs.write_file(mountpoint, "usr/local/bin/pm3ds-sound", SOUND_SCRIPT, mode=0o755, dry_run=dry_run)
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-desktop",
        '#!/bin/sh\nexec startx "$@"\n',
        mode=0o755,
        dry_run=dry_run,
    )
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-home",
        HOME_LAUNCHER,
        mode=0o755,
        dry_run=dry_run,
    )
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-xapp",
        XAPP_SCRIPT,
        mode=0o755,
        dry_run=dry_run,
    )
    packages = " ".join(opts.packages) if opts.packages else "true"
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-provision",
        PROVISION_TEMPLATE.format(packages=packages),
        mode=0o755,
        dry_run=dry_run,
    )


def _write_desktop(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    layout, variant = _xkb(opts.keymap)
    extra = f'    Option "XkbVariant" "{variant}"\n' if variant else ""
    rootfs.ensure_dir(mountpoint, "etc/X11/xorg.conf.d", dry_run=dry_run)
    rootfs.write_file(
        mountpoint,
        "etc/X11/xorg.conf.d/00-pm3ds-keyboard.conf",
        XORG_KEYBOARD.format(layout=layout, extra=extra),
        dry_run=dry_run,
    )
    rootfs.write_file(
        mountpoint,
        "etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf",
        XORG_FBDEV,
        dry_run=dry_run,
    )

    rootfs.ensure_dir(mountpoint, KEYBOARD_DIR, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{KEYBOARD_DIR}/matchbox-keyboard.xml", KEYBOARD_XML, dry_run=dry_run)
    rootfs.write_file(
        mountpoint,
        f"{KEYBOARD_DIR}/start-pm3ds-keyboard.sh",
        KEYBOARD_LAUNCHER,
        mode=0o755,
        dry_run=dry_run,
    )
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-keyboard",
        f'#!/bin/sh\nexec /{KEYBOARD_DIR}/start-pm3ds-keyboard.sh "$@"\n',
        mode=0o755,
        dry_run=dry_run,
    )
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-buttons",
        BUTTONS_SCRIPT,
        mode=0o755,
        dry_run=dry_run,
    )

    wm = opts.wm or "jwm"
    if wm == "none":
        wm = "xterm"
    xinitrc = XINITRC_TEMPLATE.format(
        layout=layout,
        variant=variant or "",
        wm=wm,
    )
    rootfs.write_file(mountpoint, "root/.xinitrc", xinitrc, mode=0o755, dry_run=dry_run)
    rootfs.write_file(mountpoint, "root/.jwmrc", JWM_CONFIG, dry_run=dry_run)
    rootfs.write_file(mountpoint, "etc/sv/agetty-tty1/conf", GETTY_CONF, dry_run=dry_run)
