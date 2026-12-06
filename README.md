# post-morte-3ds

Turn a Nintendo 3DS microSD card into a **real Linux system**.

`post-morte-3ds` is a host-side installer for
[**3DS-Linux**](https://3dslinux.org) — a working Void Linux (ARMv6) port that
boots on original 3DS, 2DS, 3DS XL and New 3DS consoles through the Luma3DS
chainloader. It detects the card, asks a short setup questionnaire, partitions
it (FAT32 + ext4), downloads the official images, and adds a post-morte-3ds
starter layer: **Xorg + JWM**, helper commands, WiFi and sound scripts, and
first-boot package provisioning.

> **What this is not:** it is not a fake "Linux-like" app. It installs the real
> Linux kernel and userland. It is also not magic: the 3DS still boots Linux
> **only** when you hold **Y** at power-on, and the console must already have
> custom firmware (Luma3DS + GodMode9). The SD card cannot install CFW or force
> the 3DS to boot by itself.
>
> **There is no GodMode9 installer step.** You run `pm3ds` on a Linux PC. The
> prepared card is then inserted into the 3DS and Linux is started with **Y**.
> GodMode9 is used once, separately, to dump the WiFi firmware.

---

## What actually works (upstream 3DS-Linux)

| Feature | Status |
| --- | --- |
| Boot to a TTY | ✅ original 3DS / 2DS / 3DS XL, and New models |
| 128 MB RAM usable (256 MB on New) | ✅ |
| SD card access | ✅ |
| **Virtual keyboard on the bottom screen** | ✅ (built into 3DS-Linux) |
| Top screen 400×240 framebuffer | ✅ |
| WiFi (Atheros AR6014) | ✅ after importing firmware from your own console |
| X11 / lightweight desktops | ✅ |
| Battery status, circle pad as mouse | ✅ |
| Sound | ❌ not supported upstream |
| Power-off from Linux | ⚠️ kernel panics just before power-off |

This tool does not pretend otherwise. The **desktop profile is the default**:
it installs Xorg with the `fbdev` driver, **JWM** (Joe's Window Manager, about
0.4 MiB), `xterm`, DejaVu fonts, and a right-click menu with Terminal, `mc`,
WiFi, sound, calculator and clock. `startx` launches it. Upstream's built-in
bottom-screen keyboard works in the console; for X11 the desktop profile
installs `onboard` (GTK on-screen keyboard), with `matchbox-keyboard` and
`xvkbd` fallbacks for other setups. The custom matchbox layout includes Shift,
Backspace, Enter, Tab, Ctrl, Alt, space and arrows.

Packages are installed **without qemu** by resolving the ARMv6 repository and
unpacking the `.xbps` archives into the rootfs. qemu-user is still supported if
you have it, but it is no longer required for the desktop.

---

## Requirements

**On the 3DS**
- Custom firmware already installed: **Luma3DS** + **GodMode9**
  (follow [3ds.hacks.guide](https://3ds.hacks.guide) if needed).
- The console must support chainloading `.firm` payloads.

**On the Linux PC**
- A microSD card of **4 GB or more** (8 GB+ recommended) and a card reader.
  The desktop profile uses roughly 1 GB of space once unpacked.
- Python 3.9+.
- `sfdisk`, `mkfs.vfat`, `mkfs.ext4`, `tar`, `curl`, `lsblk`, `findmnt`,
  `partprobe`/`blockdev`. These are standard on Arch, Debian/Ubuntu, Fedora and
  Void.
- Optional: `qemu-user` + binfmt support. Not needed: the installer unpacks the
  ARM packages directly. It is only useful if you want to run ARM programs on
  the PC side.

---

## Install the tool

```sh
cd post-morte-3ds
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

Or run it without installing:

```sh
./post-morte-3ds --help          # wrapper in this repo
python3 -m pm3ds --help          # module form
```

---

## Use it

### 1. Plug in the card

```sh
pm3ds detect       # show disks, flag the likely 3DS card
pm3ds doctor       # check host tools, qemu, and network
```

### 2. Install (asks the setup questions)

```sh
pm3ds install
```

The questionnaire asks:

- which 3DS model (New vs original),
- FAT32 partition size (default 1024 MiB),
- install profile: `desktop` (default), `standard`, or `minimal`,
- hostname, timezone, keyboard layout (us / uk / de / fr / dvorak / colemak),
- root password (Enter keeps the upstream default `a`),
- window manager for the desktop profile (default **jwm**),
- whether to download and unpack packages from this PC now.

Then it shows a summary and requires you to **type the full device path**
(e.g. `/dev/sdb`) before erasing anything. In non-interactive mode (`--yes`)
the explicit `--device` you passed is treated as the confirmation, so only use
`--yes` when you are certain of the path.

### 3. Boot the 3DS

1. Power off.
2. Hold **Y** and press power.
3. `FIRM Linux Loader` appears, then Linux boots.
4. Log in as `root`, password `a` (or the one you chose).

### 4. First boot on the console

```sh
pm3ds-status       # system / battery / network summary
pm3ds-wifi         # connect to a WiFi network
pm3ds-sound        # probe/unmute audio, report the upstream limitation
startx             # JWM desktop + xterm
pm3ds-keyboard     # X11 on-screen keyboard (onboard)
```

The installer also puts Luma3DS's `boot.firm` on the FAT partition, because it
reformats that partition. If the console has Luma3DS in CTRNAND it would still
boot without it, but having `boot.firm` on the card makes the card self-contained.

---

## Command reference

```text
pm3ds detect                 list block devices, identify the SD card
pm3ds doctor                 check prerequisites and connectivity
pm3ds install                interactive installer
pm3ds watch                  wait for a card to be plugged in, then install
pm3ds wifi                   stage the GM9 script / import WiFi firmware
pm3ds customize              install Void packages into an existing rootfs
```

Useful install flags:

```text
--device /dev/sdb            non-interactive target
--model new|old
--fat-size 1024              MiB
--rootfs-size 4096           MiB (default: rest of card)
--install-mode minimal|standard|desktop
--keymap dvorak
--image-dir ./images         use pre-downloaded images (offline)
--no-download                only use the cache
--no-extras                  plain upstream 3DS-Linux install
--modules                    also apply the optional modules.tar overlay
--no-customize               stage packages for first boot instead
--dry-run                    print every action, change nothing
```

### Offline install

Download these files from <https://3dslinux.org/downloads> into one
directory, then:

```sh
pm3ds install --image-dir ./images --no-download
```

```
rootfs.tar.gz       required
sd_files.tar.gz     required
boot.firm           optional in the directory; otherwise downloaded from Luma3DS
modules.tar         optional (only with --modules)
```

`wifi_fw.gm9` ships inside this package, so it is not downloaded. The bundled
GM9 script dumps the NWM module's decompressed `.code`; `pm3ds wifi` converts
it to the AR6014 container locally.

If the upstream host is unreachable, point the downloader at a mirror:

```sh
PM3DS_MIRROR=https://your.mirror/3dslinux-files pm3ds install
```

By default the downloader automatically falls back to the project's GitHub LFS
mirror for `rootfs.tar.gz` and `sd_files.tar.gz`.

---

## WiFi firmware (experimental; the shipped kernel has no driver module)

Nintendo/Atheros firmware cannot legally be redistributed, so it is extracted
from **your own** console:

1. The installer already copied `gm9/scripts/wifi_fw.gm9` to the card.
2. On the 3DS: power off, hold **START**, press power → GodMode9.
3. `HOME` → `Scripts...` → `wifi_fw`. This writes `wifi_fw.code` (NWM's
   decompressed ExeFS code) to the FAT partition.
4. Power off, put the card in the PC.
5. Import it:

```sh
pm3ds wifi --rootfs-dev /dev/sdb2 --app /path/to/wifi_fw.code
```

`pm3ds` finds the NWM firmware blocks in the dump and writes the `AR6014FW`
container to `/usr/lib/firmware/ath6k/AR6014/hw1.0/fw-ar6014.bin` on the ext4
partition. `--fat-dev /dev/sdb1` also (re)stages the GodMode9 script.

**Honest limitation:** the published `sd_files.tar.gz` kernel builds `ath6kl`
as a module (`CONFIG_ATH6KL=m`), but the published rootfs contains no matching
`/lib/modules`. So the AR6014 driver cannot load with the stock images, and
WiFi will not come up even with the firmware file present. `pm3ds-wifi` checks
for the driver and says so instead of claiming success. WiFi becomes usable
only after installing a kernel + modules build that includes `ath6kl_sdio`.

---

## Partition layout

MBR, 1 MiB aligned:

| # | Type | Label | Contents |
| - | ---- | ----- | -------- |
| 1 | FAT32 | `3DS-SD` | Luma3DS `boot.firm`, `luma/payloads`, `/linux` kernel + DTB, save data |
| 2 | ext4 | `void` | Void Linux ARMv6 root filesystem, Xorg + JWM |

The card is fully erased and re-partitioned. **Back up game saves first.**

---

## Safety model

- Refuses to touch the disk that backs the running system (`/`, `/boot`, swap).
- Refuses non-removable disks unless `--force-unsafe` is given.
- Requires the exact device path to be typed before erasing.
- Unmounts desktop auto-mounts first.
- Downloads images **before** wiping, so a failed download leaves the card intact.
- `--dry-run` prints every command without executing it.

Still: partitioning is destructive. Double-check `pm3ds detect` before you
confirm.

---

## How it is put together

```
pm3ds/
  cli.py         argparse commands
  install.py     questionnaire + install orchestration
  detect.py      lsblk parsing, system-disk protection, card guessing
  layout.py      MBR partition math (unit tested)
  partition.py   sfdisk + mkfs
  downloads.py   official image cache with resume
  rootfs.py      mount / extract / write files as root
  extras.py      JWM/xterm session, helper scripts, keyboard, identity
  offline.py     resolve + unpack ARMv6 .xbps packages without qemu
  customize.py   qemu/chroot path, with offline fallback
  wifi.py        GM9 staging + firmware import
  ui.py          prompts and non-interactive defaults
tests/           layout, detection, extras, package tests
```

Run the tests:

```sh
pytest -q
```

---

## Troubleshooting

**"No removable SD card detected."**
Use a USB card reader; some internal readers report `rm=0`. `pm3ds detect`
shows all disks. Only use `--force-unsafe` if you are certain of the device.

**The desktop does not start (`startx` fails).**
Check `/var/log/Xorg.0.log`. The desktop profile needs the packages to have been
installed; if you skipped them, run `pm3ds-provision` on the console (WiFi
required) or rerun `pm3ds customize --rootfs-dev /dev/sdX2 --mode desktop` from
the PC. The fbdev driver only works on the 3DS framebuffer, not on a PC.

**No qemu / ARM binfmt.**
That is fine. Package installation uses direct `.xbps` extraction and does not
need qemu. `pm3ds doctor` will say so.

**Linux does not appear when holding Y.**
Make sure Luma3DS is installed (on the card or in CTRNAND), the payload is in
`luma/payloads/`, and you are holding Y *before* pressing power. If Horizon OS
boots, power off and retry. The installer now writes `boot.firm` to the card.

**New 3DS.**
3DS-Linux supports New models, but upstream marks them as less tested. The
installer warns you; the DTB for both families is included in the SD files.

**No sound / power-off panic.**
Upstream limitations, not installer bugs. See <https://3dslinux.org>.

---

## Credits

- **3DS-Linux / Void Linux ARMv6 port** — ToyotaAE86Trueno, Techflash, Wolfvak
  and the linux-3ds team: <https://3dslinux.org>
- **Luma3DS** — LumaTeam
- **GodMode9** — d0k3 and contributors
- `post-morte-3ds` installer — this project.

Licensed MIT. The upstream images keep their own licenses.
