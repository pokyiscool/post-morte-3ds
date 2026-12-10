# post-morte-3ds

Turn a Nintendo 3DS microSD card into a **real Linux system**.

`post-morte-3ds` is a host-side installer for
[**3DS-Linux**](https://3dslinux.org): a working Void Linux (ARMv6) port that
boots on original 3DS, 2DS, 3DS XL and New 3DS consoles through the Luma3DS
chainloader. It detects the card, asks a short setup questionnaire, partitions
it (FAT32 + ext4), downloads the official images, and adds a post-morte-3ds
starter layer: an **Openbox desktop** with a panel, app launcher, on-screen
keyboard/trackpad and auto-login, plus helper commands, WiFi and sound scripts,
and first-boot package provisioning.

> **What this is not:** it is not a fake "Linux-like" app. It installs the real
> Linux kernel and userland. It is also not magic: the 3DS boots Linux **only**
> when you hold **Y** at power-on, and the console must already have custom
> firmware (Luma3DS + GodMode9). The SD card cannot install CFW or force the
> 3DS to boot Linux by itself.

---

## Status at a glance

| Feature | Status |
| --- | --- |
| Boot to a TTY | ✅ original 3DS / 2DS / 3DS XL, and New models |
| 128 MB RAM usable (256 MB on New) | ✅ |
| SD card access | ✅ |
| Virtual keyboard on the bottom screen | ✅ built into 3DS-Linux |
| Top screen 400×240 (2D), auto-rotated for X | ✅ |
| New 3DS / 2DS XL CPU clock | ✅ 804 MHz via bundled patched loader (upstream loader drops to 268 MHz) |
| 3DS-style home menu | ✅ optional `pm3ds-home`, direct framebuffer, no X |
| X11 / lightweight desktops | ✅ Xorg + Openbox + tint2 + rofi |
| Auto-login desktop | ✅ boots straight into X as the user `3ds` (no password prompt) |
| On-screen keyboard + trackpad | ✅ custom GTK3 slide-up panel (Select toggles) |
| Light animations | ✅ xcompmgr fades/shadows, sliding panel, splash |
| App suite | ✅ Dillo, pcmanfm, mc, nnn, epdfview, gpicview, xarchiver, leafpad, sc-im, calcurse, galculator, xboard/GNU Chess, frotz, scrot |
| Circle pad as mouse + A/B/Start/d-pad in X | ✅ `pm3ds-buttons` bridge |
| Sound | ❌ no working audio driver upstream |
| Power-off from Linux | ⚠️ kernel panics just before power-off |
| WiFi (Atheros AR6014) | ⚠️ matching `ath6kl_sdio` modules now ship; you still must import the console's AR6014 firmware — see [WiFi](#wifi-firmware-experimental) |

The **desktop profile is the default**. Linux auto-logs in as the passwordless
user **`3ds`** on tty1 and starts X straight into **Openbox** — no login prompt
and no `startx` needed. The desktop is made of small, fast pieces:

- **Openbox** window manager with a dark theme and a right-click desktop menu.
- **tint2** panel at the bottom: launcher button, task list, live CPU/network
  text, clock and battery.
- **rofi** as the app launcher. The physical **Start** button (and `Super+D`)
  opens it at any time.
- A custom **GTK3 slide-up panel** with a full on-screen keyboard *and* a
  laptop-style trackpad. **Select** slides it in or out. Drag inside the pad to
  move the pointer, tap to click, and use L/M/R for mouse buttons.
- **feh** wallpaper and **xcompmgr** for light window fades and shadows.

The circle pad moves the pointer and `pm3ds-buttons` maps **A/B/X/Y/Start/
Select/d-pad** to clicks and keys, so the desktop is usable without a USB
keyboard. The optional `pm3ds-home` framebuffer menu is still installed; run it
from a shell if you want the old 3DS-style grid.

Packages are installed **without qemu** by resolving the ARMv6 repository and
unpacking the `.xbps` archives directly into the rootfs. qemu-user is still
supported if you have it, but it is not required.

---

## Contents

1. [Status at a glance](#status-at-a-glance)
2. [Before you start](#before-you-start)
3. [Back up the card first](#step-0--back-up-the-card-first)
4. [Install the host prerequisites](#step-1--install-the-host-prerequisites)
5. [Get the installer](#step-2--get-the-installer)
6. [Detect the card](#step-3--detect-the-card)
7. [Install 3DS-Linux](#step-4--install-3ds-linux)
8. [Verify the card](#step-5--verify-the-card)
9. [Boot on the 3DS](#step-6--boot-on-the-3ds)
10. [First boot inside Linux](#step-7--first-boot-inside-linux)
11. [Everyday use](#everyday-use)
12. [WiFi firmware](#wifi-firmware-experimental)
13. [Sound](#sound)
14. [Offline install](#offline-install)
15. [Command reference](#command-reference)
16. [Troubleshooting](#troubleshooting)
17. [Restore your backup](#restore-your-backup)
18. [How it is put together](#how-it-is-put-together)

---

## Before you start

**You need:**

- A Nintendo 3DS, 2DS, 3DS XL, New 3DS or New 2DS XL with **Luma3DS** and
  **GodMode9** already installed. If it is not modded yet, follow
  [3ds.hacks.guide](https://3ds.hacks.guide) first.
- A microSD card of **4 GB or more** (8 GB+ recommended). The desktop profile
  uses roughly 1 GB once unpacked, before your own files.
- A microSD card reader for your PC.
- A Linux PC with Python 3.9+ and the tools listed in
  [Step 1](#step-1--install-the-host-prerequisites).
- A **backup of the card**. The installer erases and repartitions the whole
  device.

**Read this once:**

- The FAT32 partition is the one the 3DS and Luma3DS see. Your original 3DS
  data (games, saves, `Nintendo 3DS/`, `luma/`, `gm9/`) will be erased.
- The ext4 partition is the Linux root filesystem. Windows cannot read it.
- Linux starts with **Y**, not by default. Normal power-on still boots the 3DS
  home menu.
- New 3DS support exists upstream but is less tested than original models.
  The installer warns you and includes both device trees.

---

## Step 0 — Back up the card first

Do not skip this. The installer wipes the card.

### Option A: full image (safest, recommended especially with an emuNAND)

A full image preserves the partition table, hidden emuNAND partitions, boot
sectors and every file exactly.

```sh
# Find the whole-disk device, for example /dev/sdb (not /dev/sdb1).
lsblk -o NAME,SIZE,TYPE,RM,FSTYPE,LABEL,MOUNTPOINTS

# Unmount anything the desktop mounted.
sudo umount /dev/sdb?* 2>/dev/null || true

# Copy the entire device to a file. Use the whole disk, not a partition.
sudo dd if=/dev/sdb of="$HOME/3ds-card-backup.img" bs=16M status=progress conv=fsync

# Record and check the checksum.
sha256sum "$HOME/3ds-card-backup.img" | tee "$HOME/3ds-card-backup.img.sha256"
sha256sum -c "$HOME/3ds-card-backup.img.sha256"
```

A 117 GB card needs 117 GB of free space. If that is too much, use option B
**only if you are sure the card has no emuNAND/hidden partitions**.

### Option B: file-level backup (space-saving)

```sh
sudo mkdir -p /mnt/3ds-card
sudo mount /dev/sdb1 /mnt/3ds-card
mkdir -p "$HOME/3ds-card-backup"
sudo rsync -aH --info=progress2 /mnt/3ds-card/ "$HOME/3ds-card-backup/"
sudo umount /mnt/3ds-card

# Compare file lists and sizes.
diff -r --no-dereference /mnt/3ds-card "$HOME/3ds-card-backup" 2>/dev/null || true
du -sh "$HOME/3ds-card-backup"
```

If you use option B, keep the card's partition table information too:

```sh
sudo sfdisk -d /dev/sdb > "$HOME/3ds-card-backup/partition-table.txt"
```

Now you can safely continue.

---

## Step 1 — Install the host prerequisites

The installer uses standard system tools. It does not need a compiler, Docker,
or an ARM emulator.

### Arch Linux / Manjaro

```sh
sudo pacman -S --needed python sudo util-linux dosfstools e2fsprogs \
  tar curl openssl
```

### Debian / Ubuntu / Linux Mint

```sh
sudo apt update
sudo apt install -y python3 python3-pip sudo util-linux dosfstools \
  e2fsprogs tar curl openssl
```

### Fedora

```sh
sudo dnf install -y python3 sudo util-linux dosfstools e2fsprogs \
  tar curl openssl
```

### Void Linux

```sh
sudo xbps-install -Sy python3 sudo util-linux dosfstools e2fsprogs \
  tar curl openssl
```

`qemu-user` and binfmt are **optional**. Leave them out unless you specifically
want to run ARM binaries on the PC.

---

## Step 2 — Get the installer

```sh
git clone https://github.com/pokyiscool/post-morte-3ds.git
cd post-morte-3ds
```

Run it directly from the checkout:

```sh
./post-morte-3ds --help
```

Or install it into a virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
pm3ds --help
```

The GitHub releases/images are downloaded on demand and cached in
`~/.cache/post-morte-3ds/images/`.

---

## Step 3 — Detect the card

Insert the microSD card into the PC and run:

```sh
./post-morte-3ds detect
```

You should see one removable disk that matches the card's size, for example:

```text
NAME    SIZE TYPE  RM  FSTYPE LABEL      MOUNTPOINTS
sda    117G disk   1
└─sda1 117G part   1  vfat   AMAZON SD  /run/media/you/AMAZON SD
```

Check the host environment too:

```sh
./post-morte-3ds doctor
```

This reports missing tools, qemu availability and network access. Fix anything
marked as a problem before continuing.

> **Important:** the device you pass to the installer is the **whole disk**
> (`/dev/sda`), not a partition (`/dev/sda1`). Passing the wrong disk will
> destroy it.

---

## Step 4 — Install 3DS-Linux

### Interactive install (recommended)

```sh
./post-morte-3ds install
```

Run it from a terminal. It asks for your administrator password when it needs
to mount, format or write the card. If you launch it from a GUI without a
terminal, use a graphical polkit prompt instead:

```sh
pkexec env HOME="$HOME" XDG_CACHE_HOME="$HOME/.cache" \
  "$PWD/post-morte-3ds" install
```

The questionnaire looks like this (defaults in **bold**):

| Question | Recommended answer |
| --- | --- |
| Which 3DS model? | **New 3DS / New 2DS XL** or Original 3DS / 2DS / 3DS XL |
| FAT32 partition size | **1024 MiB** (enough for Luma3DS, kernel, saves) |
| Install profile | **desktop** — Xorg + Openbox + tint2 + rofi |
| Desktop | **openbox** (fully configured; the desktop also auto-logs in) |
| Hostname | **3ds** |
| Timezone | your local zone, e.g. `America/New_York` |
| Keyboard layout | **us**, or `uk`, `de`, `fr`, `dvorak`, `colemak` |
| Root password | your choice; press Enter for the upstream default `a` |
| Install packages now? | **yes** — downloads and unpacks them on this PC |

Then the installer prints a summary and asks you to **type the exact device
path** before erasing anything.

### Non-interactive install

Use this only when you are certain of the device path:

```sh
./post-morte-3ds install \
  --device /dev/sda \
  --model new \
  --install-mode desktop \
  --wm openbox \
  --fat-size 1024 \
  --hostname 3ds \
  --timezone America/New_York \
  --keymap us \
  --password 'choose-a-password' \
  --yes
```

With `--yes`, the explicit `--device` you passed is treated as the destructive
confirmation. There is no second prompt.

### What the installer does

1. Validates the target and refuses the disk that backs your running system.
2. Downloads `rootfs.tar.gz` and `sd_files.tar.gz` **before** touching the card.
3. Repartitions the card: 1 GiB FAT32 + the rest as ext4.
4. Writes Luma3DS `boot.firm`, then overlays the **fixed** kernel, device trees
   and 804 MHz `y_firm_linux_loader.firm` that ship inside this installer (the
   upstream archive still contains the slow 268 MHz loader and the pre-fix
   kernel, so the overlay is not optional).
5. Extracts the Void Linux root filesystem to ext4, then installs the matching
   `7.2.0` kernel modules (including `ath6kl_sdio`).
6. Writes the WiFi helper, sound helper, status helper, the Openbox session,
   panel/launcher themes, on-screen keyboard panel, gamepad bridge
   (`pm3ds-buttons`), the desktop user `3ds`, console auto-login and boot splash.
7. Resolves and unpacks the ARMv6 packages directly (no qemu).
8. Prints the login details and boot instructions.

A desktop install normally installs about 300 packages, including
dependencies.

---

## Step 5 — Verify the card

The installer prints `post-morte-3ds 0.4.0 is installed on /dev/sda`. You can
also verify the two partitions yourself:

```sh
lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL
sudo mkdir -p /mnt/3ds-fat /mnt/3ds-root
sudo mount /dev/sda1 /mnt/3ds-fat
sudo mount /dev/sda2 /mnt/3ds-root

ls /mnt/3ds-fat
# boot.firm  linux  luma  gm9  pm3ds  POST-MORTE-3DS-README.txt

ls /mnt/3ds-fat/linux
# zImage  nintendo3ds_ctr.dtb  nintendo3ds_ktr.dtb  arm9linuxfw.bin

ls /mnt/3ds-fat/luma/payloads
# y_firm_linux_loader.firm

ls /mnt/3ds-root/usr/local/bin
# pm3ds-keyboard  pm3ds-sound  pm3ds-status  pm3ds-wifi ...

sudo umount /mnt/3ds-root /mnt/3ds-fat
```

`boot.firm` is Luma3DS. Without it, the console needs Luma3DS in CTRNAND to
start the Y payload. With it, the card is self-contained.

---

## Step 6 — Boot on the 3DS

1. **Eject the card** from the PC. The installer has already unmounted and
   synced it, but run `sync` if you want to be extra sure.
2. Insert the card into the 3DS.
3. Power the 3DS **off completely**.
4. **Hold Y**, then press the power button. Keep holding Y until the
   **FIRM Linux Loader** appears.
5. Wait for the kernel messages to finish. Linux **auto-logs in as `3ds`** on
   tty1 and starts the Openbox desktop with the panel, wallpaper and a short
   splash animation.
6. `tty2`–`tty6` still show a password prompt:
   - username: `root`
   - password: the one you chose in Step 4 (or `a` if you kept the default)

If the 3DS home menu boots instead of Linux, see
[Linux does not start when holding Y](#linux-does-not-start-when-holding-y).

---

## Step 7 — First boot inside Linux

The console auto-logs in and drops you straight into the desktop. To reach a
shell, press **Start**, choose **Terminal**, or switch to a text VT with
`Ctrl+Alt+F2` (root / your password). Useful checks:

```sh
pm3ds-status       # hostname, uptime, memory, battery, network interfaces
pm3ds-sound        # probes audio and honestly reports the upstream limitation
pm3ds-wifi         # WiFi wizard (see the limitation below)
```

You should see the **Openbox** desktop with the **tint2** panel along the
bottom of the top screen. Right-click the desktop for a small menu, or press
**Start** for the full app launcher:

- App launcher (**rofi**)
- Terminal (`xterm`)
- Files (`pcmanfm`)
- Web (`dillo`)
- Tools: on-screen keyboard, system status, sound check, WiFi setup, screenshot
- Reboot, power off, exit desktop

The top screen is a **240×400 portrait framebuffer** driven as a 400×240
upright image. The kernel text console rotates it with `fbcon=rotate:1`; the
installer gives Xorg the matching `Option "Rotate" "CW"` in
`/etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf`, so the desktop is upright and the
logical X screen is 400×240. Keep windows small: Xorg uses the CPU-only
`fbdev` driver, so scrolling is visibly slower than on a PC. If the desktop is
slow, set `PM3DS_NO_COMPOSITOR=1` before `startx` to disable xcompmgr fades.

The bundled loader also starts the New 3DS CPU at **804 MHz** instead of the
268 MHz that upstream's loader falls back to, roughly tripling desktop speed.

#### Controls in X

The circle pad already moves the pointer. The installer also runs
`pm3ds-buttons`, which turns the physical buttons into normal X input:

| Button | Action |
| --- | --- |
| Circle pad | Move the pointer |
| **A** | Left click |
| **B** | Right click |
| **X** | Middle click |
| **Y** | Escape |
| **Start** | Open the app launcher (rofi) |
| **Select** | Slide the on-screen keyboard + trackpad panel in/out |
| D-pad | Arrow keys |
| L / R | PageUp / PageDown |

#### On-screen keyboard and trackpad

Select toggles a custom GTK3 panel that slides up from the bottom. It contains
a full keyboard and a laptop-style trackpad:

- **Drag** inside the trackpad to move the pointer.
- **Tap** the trackpad for a left click.
- **L / M / R** send left, middle and right clicks.
- **APPS** opens the launcher and **HIDE** slides the panel away.
- The panel never steals keyboard focus, so typed keys go to the app below.

The historical `pm3ds-keyboard` command is a thin wrapper around
`pm3ds-keyboard-panel --toggle`.

#### Optional 3DS-style home menu

`pm3ds-home` is still installed. It runs before X and writes the 400×240 grid
straight into the framebuffer, which is handy on a slow card. Run
`pm3ds-home` from a shell; the d-pad/A interaction is identical to the older
build.

#### Apps included

Everything below is installed and works offline (except the browser, which
needs WiFi):

| Group | App |
| --- | --- |
| Desktop | Openbox, tint2, rofi, xcompmgr, feh, xterm, `scrot` |
| Files | `pcmanfm` (graphical), `mc`, `nnn`, `xarchiver` |
| Internet | `dillo` (tiny browser), WiFi setup, status |
| Documents | `epdfview` (PDF), `gpicview` (images), `leafpad` (text) |
| Office | `sc-im` (spreadsheet), `calcurse` (calendar), `galculator`, `xclock` |
| Games | `xboard` + GNU Chess, `frotz` (text adventures) |
| System | `htop`, sound check, restart/exit/reboot/power off |

Only launch one heavy GTK app at a time; 256 MB is shared with the system.

Useful first commands:

```sh
passwd                 # change the root password (the desktop user has none)
pm3ds-provision        # retry the starter packages (needs working WiFi)
xbps-install -Syu      # update the system (needs working WiFi)
poweroff               # may kernel-panic just before shutting down
```

To leave the desktop, choose **Exit desktop** from the right-click menu or
press `Ctrl+Alt+Backspace`; you will land in a shell as `3ds`. Run `startx` to
return, or log out and use a text VT for root.

---

## Everyday use

- **Boot Linux:** hold **Y** at power-on.
- **Boot the 3DS home menu:** power on normally.
- **FAT32 partition:** visible to the 3DS, Luma3DS and GodMode9 as usual.
- **Linux partition:** ext4; Windows cannot read it. From Linux, mount it with
  `sudo mount /dev/sdX2 /mnt`.
- **Card in a PC:** Linux can read both partitions; Windows sees only FAT32.
- **Saves and games:** keep them on FAT32 if you also use the 3DS home menu.

---

## WiFi firmware (experimental)

The 3DS uses an Atheros **AR6014** with no usable firmware in ROM. Nintendo's
firmware must be dumped from **your own** console; it cannot be redistributed.

The installer already copies the dump script to the card:

`gm9/scripts/wifi_fw.gm9`

### Dump the firmware from your console

1. Power off, hold **START**, press power → GodMode9.
2. `HOME` → `Scripts...` → `wifi_fw`.
3. Confirm the prompt. GodMode9 reads the NWM system module from SysNAND
   (read-only) and writes `wifi_fw.code` to the FAT partition.
4. Power off, put the card back in the PC.

### Convert and install it

```sh
./post-morte-3ds wifi \
  --rootfs-dev /dev/sda2 \
  --app /path/to/wifi_fw.code
```

`pm3ds` finds the NWM firmware blocks in the dump and writes the `AR6014FW`
container to:

```text
/usr/lib/firmware/ath6k/AR6014/hw1.0/fw-ar6014.bin
```

`--fat-dev /dev/sda1` also re-stages the GodMode9 script.

### Honest limitation

The published `sd_files.tar.gz` kernel builds `ath6kl` as a module
(`CONFIG_ATH6KL=m`), but the published rootfs contains no matching
`/lib/modules`. The AR6014 driver therefore cannot load with the stock images,
and WiFi will not come up even with the firmware file present. `pm3ds-wifi`
checks for the driver and reports this instead of pretending the network is
configured.

WiFi becomes usable only after installing a kernel + modules build that
includes `ath6kl_sdio`. The firmware side of this installer is already in
place for that case.

---

## Sound

Upstream 3DS-Linux has **no working audio driver**. `pm3ds-sound` probes the
ALSA devices, tries the available mixers, and reports failure honestly. This is
not an installer bug and cannot be fixed by changing a setting.

---

## Offline install

If the 3DS-Linux host is unreachable or you want a fully offline install,
download these files into one directory:

```text
rootfs.tar.gz       required
sd_files.tar.gz     required
boot.firm           optional here; otherwise downloaded from Luma3DS
modules.tar         optional, only with --modules
```

Then:

```sh
./post-morte-3ds install --image-dir ./images --no-download
```

`wifi_fw.gm9` ships inside this package, so it is not downloaded.

If the upstream host is unreachable, point the downloader at a mirror:

```sh
PM3DS_MIRROR=https://your.mirror/3dslinux-files ./post-morte-3ds install
```

By default the downloader falls back to the project's GitHub LFS mirror for
`rootfs.tar.gz` and `sd_files.tar.gz`.

---

## Command reference

```text
pm3ds detect                 list block devices and identify the SD card
pm3ds doctor                 check prerequisites and connectivity
pm3ds install                interactive installer
pm3ds watch                  wait for a card to be plugged in, then install
pm3ds wifi                   stage the GM9 script / import WiFi firmware
pm3ds customize              install Void packages into an existing rootfs
```

Useful `install` flags:

```text
--device /dev/sdb            whole disk to erase
--model new|old
--fat-size 1024              MiB
--rootfs-size 4096           MiB (default: rest of card)
--install-mode minimal|standard|desktop
--wm openbox|jwm|twm|icewm|none
--hostname 3ds
--timezone America/New_York
--keymap us|uk|de|fr|dvorak|colemak
--password 'secret'          root password
--packages 'nano git htop'   extra Void packages
--image-dir ./images         use pre-downloaded images (offline)
--no-download                only use the cache
--no-extras                  plain upstream 3DS-Linux install
--modules                    also apply the optional modules.tar overlay
--no-customize               skip PC-side package install; write a first-boot
                             pm3ds-provision script that needs WiFi instead
--update                     full xbps update before installing packages
--wifi-app ./wifi_fw.code    import WiFi firmware during install
--force-unsafe               allow a non-removable disk (dangerous)
--dry-run                    print every action, change nothing
--yes, -y                    no prompts; use defaults
```

`pm3ds wifi` flags:

```text
--fat-dev /dev/sdb1          stage gm9/scripts/wifi_fw.gm9 on FAT32
--rootfs-dev /dev/sdb2       ext4 partition that receives fw-ar6014.bin
--app ./wifi_fw.code         NWM .code dump (or AR6014FW container)
--skip-gm9                   do not copy the GodMode9 script
```

`pm3ds customize` flags:

```text
--rootfs-dev /dev/sdb2       ext4 partition of an already-installed card
--mode minimal|standard|desktop
--packages 'nano git htop'
--update
```

---

## Troubleshooting

### "No removable SD card detected."

Use a USB card reader; some internal readers report `rm=0`. Run
`pm3ds detect` and look for the disk whose size matches the card. Only use
`--force-unsafe` if you are certain of the device.

### "Linux does not start when holding Y"

Check, in order:

1. Luma3DS is installed and boots at all (power on normally; the home menu
   should appear).
2. The card contains `luma/payloads/y_firm_linux_loader.firm`.
3. The card contains `boot.firm` at the FAT root, or the console has Luma3DS
   in CTRNAND.
4. You hold **Y before** pressing power and keep holding it until the loader
   appears.
5. Try another button name only if the payload file was renamed accordingly
   (`x_*.firm`, `y_*.firm`, etc.).

If the home menu boots, power off and retry. Do not remove the card while the
3DS is writing save data.

### The screen stays on the FIRM Linux Loader / black screen

Wait 30–60 seconds; some cards are slow. If it never reaches the desktop,
power off, put the card back in the PC, and re-check the FAT partition with the
commands in [Step 5](#step-5--verify-the-card). The kernel and DTBs must exist.

### It stops at a login prompt instead of the desktop

The desktop user is auto-logged in by `/etc/sv/agetty-tty1/conf`. Check it on the
card from a PC:

```sh
grep autologin /mnt/3ds-root/etc/sv/agetty-tty1/conf
# GETTY_ARGS="--noclear --autologin 3ds"
ls -l /mnt/3ds-root/etc/runit/runsvdir/default/agetty-tty1
```

If the link is missing, enable the service again with
`pm3ds customize`/a reinstall, or from a root shell on the console:

```sh
ln -sfn /etc/sv/agetty-tty1 /etc/runit/runsvdir/default/agetty-tty1
```

You can always log in at tty2–tty6 as `root` with your password and run `startx`
once you are logged in as `3ds` (or set `PM3DS_NO_X=1` to keep a text console).

### `startx` fails or exits immediately

Read the log:

```sh
cat /var/log/Xorg.0.log
```

The `fbdev` driver only works on the 3DS framebuffer, not on a PC. If the
desktop packages are missing, install them from the PC:

```sh
./post-morte-3ds customize --rootfs-dev /dev/sda2 --mode desktop
```

or, on the console with working WiFi:

```sh
pm3ds-provision
```

### The desktop is sideways, or the terminal is bigger than the screen

The 3DS top LCD is a 240×400 portrait framebuffer and the kernel console
rotates it with `fbcon=rotate:1`. Xorg needs the same rotation. Check the
fbdev config:

```sh
cat /etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf
```

It must contain:

```text
Option "Rotate" "CW"
```

If it is missing, add it and restart X. On the console, with the card in a PC:

```sh
sudo sed -i '/Driver "fbdev"/a\    Option "Rotate" "CW"' \
  /mnt/etc/X11/xorg.conf.d/10-pm3ds-fbdev.conf
```

The `fbdev` driver then presents a 400×240 logical screen. The tint2 panel is
24 px tall, so windows should stay below 216 px; old sessions can start a
terminal with:

```sh
xterm -fa "DejaVu Sans Mono" -fs 9 -geometry 60x14+0+0 &
```

### The A/B/Start buttons do nothing in X

libinput rejects the 3DS `hid_buttons` device because it is a gamepad, so the
installer runs `pm3ds-buttons`, a small daemon that reads it and issues
`xdotool` clicks/keys. Check that it is running and that it found the device:

```sh
pgrep -af pm3ds-buttons
cat /tmp/pm3ds-buttons.log      # should say: watching /dev/input/eventN
```

To start it by hand:

```sh
nohup /usr/local/bin/pm3ds-buttons >/tmp/pm3ds-buttons.log 2>&1 &
```

It needs the physical device, so it only works on the 3DS, not in a PC chroot.

### Select does not show the on-screen keyboard

The panel is one long-running GTK process with a pidfile. Check it and read its
log:

```sh
pgrep -af pm3ds-keyboard-panel
cat /tmp/pm3ds-panel.log
```

Start it by hand, visible, to test it:

```sh
/usr/local/bin/pm3ds-keyboard-panel --show &
```

If it errors, confirm `gtk+3`, `python3-gobject` and `python3-cairo` are
installed (`xbps-query -l | grep -E 'gtk\+3|python3-gobject'`).

### Animations feel too slow

xcompmgr adds fades and soft shadows but runs on the CPU. Disable it and restart
the session:

```sh
PM3DS_NO_COMPOSITOR=1 startx
```

The slide-up panel and splash are independent of the compositor.

### The desktop is still slow, or the CPU looks stuck at 268 MHz

Make sure the card is booting the bundled loader, not the one from the upstream
archive. On the FAT partition:

```sh
sha256sum /mnt/3ds-fat/luma/payloads/y_firm_linux_loader.firm
# should be f1d7173fe597192159faa57765ab70c8371915b81b68c5f35ff165f94f1cd403
```

On the console, confirm the kernel version:

```sh
uname -r        # 7.2.0
```

Upstream's loader upclocks to 804 MHz and then deliberately drops back to
268 MHz before booting Linux; the bundled loader keeps the 804 MHz mode. If you
reinstalled with an older copy of this project, the overlay step that writes
the fixed loader was missing.

### Packages are missing

The installer normally unpacks packages on the PC. If you chose
`--no-customize` or the package step failed, run `pm3ds customize` from the PC
while the card is plugged in. Do not run it against a mounted partition you are
also using.

### "No qemu / ARM binfmt"

That is fine. Package installation uses direct `.xbps` extraction and does not
need qemu. `pm3ds doctor` says so explicitly.

### New 3DS support

3DS-Linux supports New models, but upstream marks them as less tested. The
installer warns you and includes the device trees for both families.

### No sound / power-off panic

Upstream limitations, not installer bugs. See <https://3dslinux.org>.

### I used the wrong device

Stop immediately. If the installer has not started writing, cancel it. If it
has repartitioned another disk, restore that disk from its own backup; this
tool cannot undo it.

---

## Restore your backup

### Full image restore

```sh
sudo umount /dev/sdb?* 2>/dev/null || true
sudo dd if="$HOME/3ds-card-backup.img" of=/dev/sdb bs=16M status=progress conv=fsync
sync
```

This restores the partition table, every partition and every file exactly as
they were.

### File-level restore

If you only copied files:

```sh
sudo umount /dev/sdb?* 2>/dev/null || true

# Recreate a single FAT32 partition spanning the card.
sudo sfdisk /dev/sdb <<'EOF'
label: dos
, , c
EOF
sudo mkfs.vfat -F 32 -n 3DS-SD /dev/sdb1

sudo mkdir -p /mnt/3ds-card
sudo mount /dev/sdb1 /mnt/3ds-card
sudo rsync -aH --info=progress2 "$HOME/3ds-card-backup/" /mnt/3ds-card/
sudo sync
sudo umount /mnt/3ds-card
```

If the original card had an emuNAND or extra partitions, use the full image
restore instead; file-level restore cannot recreate hidden partitions.

---

## How it is put together

```text
pm3ds/
  cli.py         argparse commands
  install.py     questionnaire + install orchestration
  detect.py      lsblk parsing, system-disk protection, card guessing
  layout.py      MBR partition math (unit tested)
  partition.py   sfdisk + mkfs
  downloads.py   official image cache with resume and LFS fallback
  rootfs.py      mount / extract / write files as root
  extras.py      Openbox/panel/session, auto-login, helper scripts, identity
  offline.py     resolve + unpack ARMv6 .xbps packages without qemu
  customize.py   package profiles and install entry points
  wifi.py        GM9 staging + firmware import
  nwm.py         NWM .code -> AR6014FW container
  data/          bundled GodMode9 WiFi dump script
  ui.py          prompts and non-interactive defaults
tests/           layout, detection, extras, package, NWM tests
```

Run the tests:

```sh
python3 -m pytest -q
```

The current test suite covers partition math, device detection, package-set
construction, offline `.xbps` unpacking, xbps pkgdb reconstruction, keyboard
configuration, the bundled GM9 script, and the AR6014 container builder.

---

## Credits

- **3DS-Linux / Void Linux ARMv6 port** — ToyotaAE86Trueno, Techflash, Wolfvak
  and the linux-3ds team: <https://3dslinux.org>
- **Luma3DS** — LumaTeam
- **GodMode9** — d0k3 and contributors
- `post-morte-3ds` installer — this project.

Licensed MIT. The upstream images keep their own licenses.
