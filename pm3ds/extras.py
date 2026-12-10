"""Content written into the Void rootfs: identity, desktop, helper commands."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import rootfs
from .util import PMError, have, run, run_sudo

SHARE = "usr/local/share/post-morte-3ds"
KEYBOARD_DIR = f"{SHARE}/keyboard"
DATA_DIR = Path(__file__).with_name("data")

# Generic desktop account. The console auto-logs in as this user, so there is
# no password to type with a d-pad. Root keeps its password for recovery.
USER_NAME = "3ds"
USER_UID = 1000
USER_GID = 1000
USER_HOME = f"home/{USER_NAME}"


def _data(name: str) -> str:
    return (DATA_DIR / name).read_text(encoding="utf-8")


HOME_LAUNCHER = _data("pm3ds-home")
SESSION_SCRIPT = _data("pm3ds-session")
LAUNCHER_SCRIPT = _data("pm3ds-launcher")
STATUSLINE_SCRIPT = _data("pm3ds-statusline")
SPLASH_SCRIPT = _data("pm3ds-splash")
BOOTSPLASH_SCRIPT = _data("pm3ds-bootsplash")
KEYBOARD_PANEL_SCRIPT = _data("pm3ds-keyboard-panel")
OPENBOX_RC = _data("pm3ds-openbox-rc.xml")
OPENBOX_MENU = _data("pm3ds-menu.xml")
TINT2RC = _data("pm3ds-tint2rc")
ROFI_THEME = _data("pm3ds-rofi.rasi")
LAUNCHER_DESKTOP = _data("pm3ds-launcher.desktop")
TERMINAL_DESKTOP = _data("pm3ds-terminal.desktop")
FILES_DESKTOP = _data("pm3ds-files.desktop")

MOTD = r"""
 ___  ___  ___  _____   __  __  ___  ___ _____ ___
| _ \/ _ \/ __||_   _| |  \/  |/ _ \| _ \_   _| __|
|  _/ (_) \__ \  | |   | |\/| | (_) |   / | | | _|
|_|  \___/|___/  |_|   |_|  |_|\___/|_|_\ |_| |___|

  post-morte-3ds :: Void Linux on your Nintendo 3DS

  Linux boots straight into the Openbox desktop as the user '3ds'.

  pm3ds-status     show system, battery, network
  pm3ds-wifi       connect to WiFi
  pm3ds-sound      probe/unmute audio (upstream has no driver)
  pm3ds-launcher   open the app launcher (physical Start)
  pm3ds-keyboard-panel  toggle the on-screen keyboard + trackpad
  pm3ds-home       optional framebuffer app menu
  startx           start the desktop again from a text console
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
alias kb='pm3ds-keyboard-panel --toggle'
alias apps='pm3ds-launcher'
# <<< post-morte-3ds <<<
"""

# The generic desktop user. .bash_profile starts X automatically on tty1, so
# powering on lands straight in the desktop. Logging out of X gives a shell;
# `startx` brings the desktop back. Set PM3DS_NO_X=1 to stay in text mode.
USER_BASHRC = r"""
# >>> post-morte-3ds >>>
export PS1='\[\033[1;36m\]3ds\[\033[0m\]:\w\$ '
alias ls='ls --color=auto'
alias ll='ls -alF'
alias la='ls -A'
alias x='startx'
alias apps='pm3ds-launcher'
alias kb='pm3ds-keyboard-panel --toggle'
# <<< post-morte-3ds <<<
"""

USER_BASH_PROFILE = r"""
# >>> post-morte-3ds >>>
[ -f "$HOME/.bashrc" ] && . "$HOME/.bashrc"

if [ -z "$DISPLAY" ] && [ -z "$PM3DS_NO_X" ] \
   && [ -t 0 ] && [ "$(tty 2>/dev/null)" = "/dev/tty1" ] \
   && command -v startx >/dev/null 2>&1; then
    command -v pm3ds-bootsplash >/dev/null 2>&1 && pm3ds-bootsplash
    exec startx
fi
# <<< post-morte-3ds <<<
"""

# Root still gets a normal shell and can run startx manually, but it does not
# auto-start the desktop; the handheld account is '3ds'.
ROOT_BASH_PROFILE = r"""
# >>> post-morte-3ds >>>
[ -f /root/.bashrc ] && . /root/.bashrc
# <<< post-morte-3ds <<<
"""

# Auto-login the generic desktop user on tty1. tty2-tty6 keep the normal
# password prompt (root / the card password).
GETTY_CONF = """# post-morte-3ds: auto-login the desktop user on tty1.
# tty2-tty6 keep the normal password prompt (root / a).
if [ -x /sbin/agetty -o -x /bin/agetty ]; then
    if [ "${{tty}}" = "tty1" ]; then
        GETTY_ARGS="--noclear --autologin {user}"
    fi
fi

BAUD_RATE=38400
TERM_NAME=linux
"""

# Run a single X client from the optional framebuffer menu. startx executes
# this as the X session, so the physical buttons keep working and the app gets
# a window manager, panel and titlebar.
XAPP_SCRIPT = """#!/bin/sh
# post-morte-3ds: open one application on top of the X desktop.
# Openbox stays the session process, so closing it ends X cleanly and returns
# to the framebuffer menu instead of leaving an orphan window.
/usr/local/bin/pm3ds-buttons >/tmp/pm3ds-buttons.log 2>&1 &
xsetroot -solid '#0b1020' >/dev/null 2>&1 || true
if command -v openbox >/dev/null 2>&1; then
    "$@" >/tmp/pm3ds-app.log 2>&1 &
    exec openbox
fi
exec "$@"
"""

# startx runs this small wrapper; the real session is pm3ds-session.
XINITRC_TEMPLATE = """#!/bin/sh
# post-morte-3ds X session
export XKB_DEFAULT_LAYOUT="{layout}"
export XKB_DEFAULT_VARIANT="{variant}"
exec /usr/local/bin/pm3ds-session
"""

# The on-screen keyboard is a GTK3 slide-up panel with its own trackpad.
# This wrapper keeps the historical `pm3ds-keyboard` command working.
KEYBOARD_WRAPPER = """#!/bin/sh
exec /usr/local/bin/pm3ds-keyboard-panel --toggle "$@"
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
Start ..... app launcher      Select .... on-screen keyboard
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

def run(*args):
    try:
        subprocess.Popen(list(args),
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except Exception as e:
        log("spawn failed: %s" % e)

def toggle_keyboard():
    run("/usr/local/bin/pm3ds-keyboard-panel", "--toggle")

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
        elif code == BTN_START:
            run("/usr/local/bin/pm3ds-launcher")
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
  Linux loader appears. Linux auto-logs in as the user '3ds' on tty1 and
  starts the Openbox desktop. Other VTs (tty2-tty6) still ask for a password;
  use root / {password}.

DESKTOP
  The desktop is Openbox with a tint2 panel at the bottom, a rofi launcher on
  the Start button, the feh wallpaper, and xcompmgr for light fades/shadows.
  The panel has a launcher, task list, live CPU/network text, clock and battery.
  Right-click the desktop for a small menu.

  Start ...... open the rofi app launcher at any time
  Select ..... slide the on-screen keyboard + trackpad panel up or down
  The custom panel has a full keyboard and a drag-to-move trackpad: drag inside
  the pad to move the pointer, tap to click, and use L/M/R for mouse buttons.

  The top screen runs at 400x240 in 2D mode. Its native framebuffer is a
  240x400 portrait image, and the X fbdev config rotates it so the desktop is
  upright: /etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf

  The bundled bootloader runs the CPU at 804 MHz instead of 268 MHz, roughly
  tripling desktop speed. X still uses a software framebuffer, so very large
  full-screen redraws remain slow; keep windows small. After a failed start,
  read /var/log/Xorg.0.log.

FIRST STEPS
  pm3ds-status       system + battery + network summary
  pm3ds-wifi         connect to a WiFi network
  pm3ds-sound        check audio (upstream has no working driver)
  pm3ds-launcher     open the app launcher (also the Start button)
  pm3ds-keyboard-panel  toggle the on-screen keyboard + trackpad
  pm3ds-home         optional framebuffer app menu
  xbps-install -Syu  update the whole system
  passwd             change the root password

WIFI
  {wifi_note}

CONTROLS (X desktop)
  Circle pad .... move the pointer
  A ............. left click         B ............. right click
  X ............. middle click       Y ............. Escape
  Start ......... app launcher       Select ........ keyboard panel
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
    wm: str = "openbox"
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
    _ensure_user(mountpoint, dry_run=dry_run)
    _write_identity_files(mountpoint, opts, dry_run=dry_run)
    _write_helper_scripts(mountpoint, opts, dry_run=dry_run)
    if opts.install_desktop or opts.install_mode == "desktop":
        _write_desktop(mountpoint, opts, dry_run=dry_run)
    _chown_home(mountpoint, dry_run=dry_run)


def _ensure_user(mountpoint: Path, *, dry_run: bool) -> None:
    """Create the passwordless desktop account and its groups offline."""
    passwd = rootfs.read_file(mountpoint, "etc/passwd", dry_run=dry_run)
    if not re.search(rf"(?m)^{re.escape(USER_NAME)}:", passwd):
        line = (
            f"{USER_NAME}:x:{USER_UID}:{USER_GID}:3DS User:"
            f"/home/{USER_NAME}:/bin/bash\n"
        )
        passwd = (passwd.rstrip("\n") + "\n" if passwd else "") + line
        rootfs.write_file(mountpoint, "etc/passwd", passwd, dry_run=dry_run)

    shadow = rootfs.read_file(mountpoint, "etc/shadow", dry_run=dry_run)
    if not re.search(rf"(?m)^{re.escape(USER_NAME)}:", shadow):
        # Empty password field: the account has no password. The console
        # auto-login means nobody has to type it.
        shadow = (shadow.rstrip("\n") + "\n" if shadow else "") + (
            f"{USER_NAME}::19000:0:99999:7:::\n"
        )
        rootfs.write_file(mountpoint, "etc/shadow", shadow, mode=0o600, dry_run=dry_run)

    group = rootfs.read_file(mountpoint, "etc/group", dry_run=dry_run)
    lines = group.splitlines()
    names = {line.split(":", 1)[0] for line in lines if line}
    if USER_NAME not in names:
        lines.append(f"{USER_NAME}:x:{USER_GID}:")
    wanted = {"audio", "video", "input", "wheel", "users", "plugdev"}
    updated: list[str] = []
    for line in lines:
        fields = line.split(":")
        if len(fields) >= 4 and fields[0] in wanted:
            members = [m for m in fields[3].split(",") if m]
            if USER_NAME not in members:
                members.append(USER_NAME)
            fields[3] = ",".join(members)
            line = ":".join(fields)
        updated.append(line)
    new_group = "\n".join(updated) + ("\n" if updated else "")
    if new_group != group:
        rootfs.write_file(mountpoint, "etc/group", new_group, dry_run=dry_run)

    rootfs.ensure_dir(mountpoint, USER_HOME, mode=0o700, dry_run=dry_run)


def _chown_home(mountpoint: Path, *, dry_run: bool) -> None:
    target = mountpoint / USER_HOME
    if dry_run:
        print(f"  [dry-run] chown -R {USER_UID}:{USER_GID} {target}")
        return
    run_sudo(["chown", "-R", f"{USER_UID}:{USER_GID}", str(target)], check=False)
    run_sudo(["chmod", "700", str(target)], check=False)


def _inject(mountpoint: Path, relative: str, block: str, *, dry_run: bool) -> None:
    """Replace a marked block, or append it if the file does not have one."""
    existing = rootfs.read_file(mountpoint, relative, dry_run=dry_run)
    marker = "# >>> post-morte-3ds >>>"
    end_marker = "# <<< post-morte-3ds <<<"
    start = existing.find(marker)
    end = existing.find(end_marker, start) if start != -1 else -1
    if start != -1 and end != -1:
        end += len(end_marker)
        combined = existing[:start] + block.strip("\n") + existing[end:]
    else:
        combined = (existing.rstrip("\n") + "\n" if existing else "") + block.lstrip("\n")
    rootfs.write_file(mountpoint, relative, combined.lstrip("\n"), dry_run=dry_run)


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
    rootfs.write_file(
        mountpoint,
        f"{USER_HOME}/POST-MORTE-3DS.txt",
        WELCOME.format(password=opts.password or "a", wifi_note=opts.wifi_note),
        dry_run=dry_run,
    )
    _inject(mountpoint, "root/.bashrc", BASHRC_BLOCK, dry_run=dry_run)
    _inject(mountpoint, "root/.bash_profile", ROOT_BASH_PROFILE, dry_run=dry_run)
    _inject(mountpoint, f"{USER_HOME}/.bashrc", USER_BASHRC, dry_run=dry_run)
    _inject(mountpoint, f"{USER_HOME}/.bash_profile", USER_BASH_PROFILE, dry_run=dry_run)


def _write_helper_scripts(mountpoint: Path, opts: ExtrasOptions, *, dry_run: bool) -> None:
    scripts = {
        "pm3ds-status": STATUS_SCRIPT,
        "pm3ds-wifi": WIFI_SCRIPT,
        "pm3ds-sound": SOUND_SCRIPT,
        "pm3ds-desktop": '#!/bin/sh\nexec startx "$@"\n',
        "pm3ds-home": HOME_LAUNCHER,
        "pm3ds-xapp": XAPP_SCRIPT,
        "pm3ds-session": SESSION_SCRIPT,
        "pm3ds-launcher": LAUNCHER_SCRIPT,
        "pm3ds-statusline": STATUSLINE_SCRIPT,
        "pm3ds-splash": SPLASH_SCRIPT,
        "pm3ds-bootsplash": BOOTSPLASH_SCRIPT,
        "pm3ds-keyboard-panel": KEYBOARD_PANEL_SCRIPT,
        "pm3ds-buttons": BUTTONS_SCRIPT,
        "pm3ds-keyboard": KEYBOARD_WRAPPER,
    }
    for name, content in scripts.items():
        rootfs.write_file(mountpoint, f"usr/local/bin/{name}", content, mode=0o755, dry_run=dry_run)

    packages = " ".join(opts.packages) if opts.packages else "true"
    rootfs.write_file(
        mountpoint,
        "usr/local/bin/pm3ds-provision",
        PROVISION_TEMPLATE.format(packages=packages),
        mode=0o755,
        dry_run=dry_run,
    )

    rootfs.ensure_dir(mountpoint, f"{SHARE}/apps", dry_run=dry_run)
    for name, content in (
        ("pm3ds-launcher.desktop", LAUNCHER_DESKTOP),
        ("pm3ds-terminal.desktop", TERMINAL_DESKTOP),
        ("pm3ds-files.desktop", FILES_DESKTOP),
    ):
        rootfs.write_file(mountpoint, f"{SHARE}/apps/{name}", content, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{SHARE}/pm3ds.rasi", ROFI_THEME, dry_run=dry_run)

    wallpaper = DATA_DIR / "wallpaper.png"
    if wallpaper.exists() or dry_run:
        rootfs.install_file(mountpoint, f"{SHARE}/wallpaper.png", wallpaper, mode=0o644, dry_run=dry_run)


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

    xinitrc = XINITRC_TEMPLATE.format(layout=layout, variant=variant or "")
    home = USER_HOME
    for directory in (
        home,
        f"{home}/.config/openbox",
        f"{home}/.config/tint2",
        f"{home}/.config/rofi",
        f"{home}/.config/gtk-3.0",
        f"{home}/Desktop",
    ):
        rootfs.ensure_dir(mountpoint, directory, mode=0o700 if directory == home else 0o755, dry_run=dry_run)

    rootfs.write_file(mountpoint, f"{home}/.xinitrc", xinitrc, mode=0o755, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{home}/.config/openbox/rc.xml", OPENBOX_RC, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{home}/.config/openbox/menu.xml", OPENBOX_MENU, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{home}/.config/tint2/tint2rc", TINT2RC, dry_run=dry_run)
    rootfs.write_file(mountpoint, f"{home}/.config/rofi/pm3ds.rasi", ROFI_THEME, dry_run=dry_run)
    rootfs.write_file(
        mountpoint,
        f"{home}/.config/gtk-3.0/settings.ini",
        """[Settings]
gtk-theme-name=Adwaita
gtk-icon-theme-name=Adwaita
gtk-application-prefer-dark-theme=1
gtk-font-name=DejaVu Sans 8
""",
        dry_run=dry_run,
    )

    # System-wide fallbacks, so `startx` also works as root or from another user.
    rootfs.ensure_dir(mountpoint, "etc/xdg/openbox", dry_run=dry_run)
    rootfs.ensure_dir(mountpoint, "etc/xdg/tint2", dry_run=dry_run)
    rootfs.write_file(mountpoint, "etc/xdg/openbox/rc.xml", OPENBOX_RC, dry_run=dry_run)
    rootfs.write_file(mountpoint, "etc/xdg/openbox/menu.xml", OPENBOX_MENU, dry_run=dry_run)
    rootfs.write_file(mountpoint, "etc/xdg/tint2/tint2rc", TINT2RC, dry_run=dry_run)
    rootfs.write_file(mountpoint, "root/.xinitrc", xinitrc, mode=0o755, dry_run=dry_run)

    # Auto-login the desktop user on tty1 and make sure the service is enabled
    # in the runit default runlevel (this image does not use /var/service).
    rootfs.write_file(
        mountpoint,
        "etc/sv/agetty-tty1/conf",
        GETTY_CONF.format(user=USER_NAME),
        dry_run=dry_run,
    )
    rootfs.ensure_dir(mountpoint, "etc/runit/runsvdir/default", dry_run=dry_run)
    rootfs.symlink(
        mountpoint,
        "/etc/sv/agetty-tty1",
        "etc/runit/runsvdir/default/agetty-tty1",
        dry_run=dry_run,
    )
