"""Optional: install Void packages into the ARM rootfs from the host via qemu."""

from __future__ import annotations

import re
import shlex
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from . import rootfs
from .util import PMError, ensure_sudo, run_sudo

BASE_PACKAGES = ["nano", "htop", "git", "curl", "wget", "ca-certificates", "tar", "less"]
STANDARD_PACKAGES = BASE_PACKAGES + ["vim", "tmux", "python3", "mc", "openssh", "file"]
DESKTOP_PACKAGES = STANDARD_PACKAGES + [
    # X11 stack. fbdev is the driver the 3DS framebuffer exposes.
    "xorg-minimal",
    "xf86-video-fbdev",
    "xf86-input-libinput",
    "xinit",
    "xkeyboard-config",
    "setxkbmap",
    "xrandr",
    "xset",
    "xsetroot",
    # Desktop: Openbox + tint2 panel + rofi launcher + light compositor.
    "openbox",
    "tint2",
    "rofi",
    "dmenu",
    "xcompmgr",
    "feh",
    "xterm",
    "xdotool",
    "wmctrl",
    # GTK3 runs the custom on-screen keyboard + trackpad panel.
    "gtk+3",
    "python3-gobject",
    "python3-cairo",
    "adwaita-icon-theme",
    "dejavu-fonts-ttf",
    # Everyday apps so the launcher is useful out of the box.
    "pcmanfm",
    "dillo",
    "leafpad",
    "gpicview",
    "epdfview",
    "xarchiver",
    "galculator",
    "xcalc",
    "xclock",
    "sc-im",
    "calcurse",
    "xboard",
    "gnuchess",
    "frotz",
    "nnn",
    "scrot",
    # Networking and audio helpers.
    "wpa_supplicant",
    "dhcpcd",
    "iw",
    "alsa-utils",
]

PACKAGE_SETS = {
    "minimal": BASE_PACKAGES,
    "standard": STANDARD_PACKAGES,
    "desktop": DESKTOP_PACKAGES,
}


def package_list(mode: str, extra: str | None = None) -> list[str]:
    packages = list(PACKAGE_SETS.get(mode, STANDARD_PACKAGES))
    if extra:
        for item in re.split(r"[,\s]+", extra.strip()):
            if not item:
                continue
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", item):
                raise PMError(f"Invalid package name: {item!r}")
            if item not in packages:
                packages.append(item)
    return packages


def qemu_ready() -> bool:
    path = Path("/proc/sys/fs/binfmt_misc/qemu-arm")
    if not path.exists():
        return False
    try:
        return "enabled" in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def _distro_id() -> str:
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if line.startswith("ID="):
                return line.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        pass
    return ""


def qemu_hint() -> str:
    distro = _distro_id()
    if distro in ("arch", "manjaro", "endeavouros"):
        return (
            "Install ARM binfmt support:\n"
            "    sudo pacman -S qemu-user-binfmt\n"
            "    sudo systemctl restart systemd-binfmt"
        )
    if distro in ("debian", "ubuntu", "linuxmint", "pop"):
        return (
            "Install ARM binfmt support:\n"
            "    sudo apt install qemu-user-binfmt\n"
            "    sudo systemctl restart systemd-binfmt"
        )
    if distro == "void":
        return (
            "Install ARM binfmt support:\n"
            "    sudo xbps-install qemu-user binfmt-support\n"
            "    sudo ln -s /etc/sv/binfmt-support /var/service/"
        )
    if distro in ("fedora", "rhel", "centos"):
        return "Install ARM binfmt support:\n    sudo dnf install qemu-user-binfmt"
    return (
        "Install qemu-user + binfmt_misc support for ARM, then register /usr/bin/qemu-arm-static.\n"
        "Debian/Ubuntu: qemu-user-binfmt; Arch: qemu-user-binfmt; Void: qemu-user binfmt-support."
    )


@contextmanager
def _chroot_binds(mountpoint: Path, *, dry_run: bool = False) -> Iterator[None]:
    pairs = [("proc", "/proc"), ("sys", "/sys"), ("dev", "/dev"), ("dev/pts", "/dev/pts"), ("run", "/run")]
    targets: list[Path] = []
    for relative, _host in pairs:
        target = mountpoint / relative
        run_sudo(["mkdir", "-p", str(target)], dry_run=dry_run)
        targets.append(target)
    for target, (relative, host) in zip(targets, pairs):
        run_sudo(["mount", "--bind", host, str(target)], dry_run=dry_run)

    try:
        resolv = Path("/etc/resolv.conf")
        if resolv.exists():
            rootfs.write_file(
                mountpoint,
                "etc/resolv.conf",
                resolv.read_text(encoding="utf-8", errors="replace"),
                dry_run=dry_run,
            )
        yield
    finally:
        for target in reversed(targets):
            if dry_run:
                continue
            proc = run_sudo(["umount", str(target)], check=False, capture=True)
            if proc.returncode != 0:
                run_sudo(["umount", "-l", str(target)], check=False)


def _chroot(mountpoint: Path, script: str, *, dry_run: bool = False, capture: bool = False):
    wrapper = (
        "export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin; "
        "export HOME=/root; "
        + script
    )
    return run_sudo(
        ["chroot", str(mountpoint), "/bin/sh", "-c", wrapper],
        check=False,
        capture=capture,
        dry_run=dry_run,
    )


def install_packages(
    rootfs_device: str,
    packages: list[str],
    *,
    update: bool = False,
    dry_run: bool = False,
) -> list[str]:
    """Install packages. Returns the packages that could not be installed."""
    if not packages:
        return []
    if not qemu_ready():
        # No qemu? Unpack the same ARM packages directly. This needs no
        # emulation and no network on the console.
        from . import offline

        return offline.install_packages(rootfs_device, packages, update=update, dry_run=dry_run)
    if not dry_run:
        ensure_sudo()

    failed: list[str] = []
    with rootfs.mounted(rootfs_device, dry_run=dry_run) as mountpoint:
        with _chroot_binds(mountpoint, dry_run=dry_run):
            if update:
                _chroot(mountpoint, "xbps-install -Suy || true", dry_run=dry_run)
            else:
                _chroot(mountpoint, "xbps-install -S || true", dry_run=dry_run)
            joined = " ".join(shlex.quote(pkg) for pkg in packages)
            proc = _chroot(mountpoint, f"xbps-install -y {joined}", dry_run=dry_run)
            if proc.returncode != 0:
                # Retry one by one so a single unavailable package does not block the rest.
                for pkg in packages:
                    proc = _chroot(mountpoint, f"xbps-install -y {shlex.quote(pkg)}", dry_run=dry_run)
                    if proc.returncode != 0:
                        failed.append(pkg)
            rootfs.sync(dry_run=dry_run)
    return failed
