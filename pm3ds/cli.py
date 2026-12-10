"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import shutil
import time
import urllib.request
from pathlib import Path

from . import __version__, customize, detect, downloads, install, ui, wifi
from .util import PMError, UserAbort, human_bytes, parse_size

COMMON = argparse.ArgumentParser(add_help=False)
COMMON.add_argument("--dry-run", action="store_true", help="print actions without changing anything")
COMMON.add_argument("--yes", "-y", action="store_true", help="use defaults; do not prompt")
COMMON.add_argument("--debug", action="store_true", help="show Python tracebacks on error")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pm3ds",
        description="Install 3DS-Linux (Void Linux ARMv6) on a Nintendo 3DS microSD card.",
        epilog="Upstream project: https://3dslinux.org",
    )
    parser.add_argument("--version", action="version", version=f"post-morte-3ds {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_detect = sub.add_parser("detect", parents=[COMMON], help="list block devices and find the SD card")
    p_detect.add_argument("--json", action="store_true", help="machine-readable output")

    sub.add_parser("doctor", parents=[COMMON], help="check host prerequisites")

    p_install = sub.add_parser(
        "install", parents=[COMMON], help="detect the card, ask setup questions, install 3DS-Linux"
    )
    p_install.add_argument("--device", help="whole disk to erase, e.g. /dev/sdb")
    p_install.add_argument("--model", choices=["new", "old"], help="3DS model")
    p_install.add_argument("--fat-size", type=parse_size, help="FAT32 size in MiB (default 1024)")
    p_install.add_argument("--rootfs-size", type=parse_size, default=0, help="ext4 size in MiB (default: rest)")
    p_install.add_argument("--hostname", help="hostname for the Linux system")
    p_install.add_argument("--timezone", help="e.g. Europe/Paris")
    p_install.add_argument("--keymap", help="console/X keyboard layout (us, uk, de, fr, dvorak...)")
    p_install.add_argument("--password", help="root password (default: upstream 'a')")
    p_install.add_argument(
        "--install-mode", choices=["minimal", "standard", "desktop"], help="package profile"
    )
    p_install.add_argument(
        "--wm",
        choices=["openbox", "jwm", "twm", "icewm", "none"],
        default="openbox",
        help="desktop window manager (only openbox is configured)",
    )
    p_install.add_argument("--packages", help="extra Void packages, space or comma separated")
    p_install.add_argument("--image-dir", help="use local images instead of downloading")
    p_install.add_argument("--no-download", action="store_true", help="only use cached images")
    p_install.add_argument("--no-extras", action="store_true", help="skip extras and helper scripts")
    p_install.add_argument("--modules", action="store_true", help="also apply the optional modules.tar overlay")
    p_install.add_argument("--no-customize", dest="customize", action="store_false", help="do not install packages now")
    p_install.add_argument("--update", action="store_true", help="full xbps update before installing packages")
    p_install.add_argument("--wifi-app", help="NWM .code dump from the GodMode9 wifi_fw script")
    p_install.add_argument(
        "--force-unsafe",
        action="store_true",
        help="allow a disk that is not marked removable (dangerous)",
    )

    p_watch = sub.add_parser("watch", parents=[COMMON], help="wait for a card to be plugged in, then install")
    p_watch.add_argument("--interval", type=float, default=2.0, help="poll interval in seconds")

    p_wifi = sub.add_parser("wifi", parents=[COMMON], help="stage the GM9 script and import WiFi firmware")
    p_wifi.add_argument("--fat-dev", help="FAT32 partition of the card, e.g. /dev/sdb1")
    p_wifi.add_argument("--rootfs-dev", help="ext4 partition of the card, e.g. /dev/sdb2")
    p_wifi.add_argument("--app", help="wifi_fw.code from the GM9 script (or an AR6014FW container)")
    p_wifi.add_argument("--image-dir", help="directory containing an optional extract_wifi.py override")
    p_wifi.add_argument("--no-download", action="store_true", help="only use cached helper scripts")
    p_wifi.add_argument("--skip-gm9", action="store_true", help="do not copy the GM9 script")

    p_customize = sub.add_parser(
        "customize", parents=[COMMON], help="install Void packages into an existing rootfs"
    )
    p_customize.add_argument("--rootfs-dev", required=True, help="ext4 partition of the card")
    p_customize.add_argument(
        "--mode", choices=["minimal", "standard", "desktop"], default="desktop", help="package set"
    )
    p_customize.add_argument("--packages", help="extra packages, space or comma separated")
    p_customize.add_argument("--update", action="store_true", help="full xbps update first")

    return parser


def _device_payload() -> list[dict[str, object]]:
    nodes = detect.load_devices()
    system = detect.system_disk_paths(nodes)
    out: list[dict[str, object]] = []
    for disk in detect.disks(nodes):
        out.append(
            {
                "path": disk.path,
                "size_bytes": disk.size,
                "size": human_bytes(disk.size),
                "removable": disk.rm,
                "system": disk.path in system,
                "model": disk.model,
                "transport": disk.tran,
                "partitions": [
                    {
                        "path": part.path,
                        "fstype": part.fstype,
                        "label": part.label,
                        "mountpoints": part.mountpoints,
                        "size": human_bytes(part.size),
                    }
                    for part in disk.partitions()
                ],
            }
        )
    return out


def cmd_detect(args: argparse.Namespace) -> int:
    nodes = detect.load_devices()
    if args.json:
        print(json.dumps(_device_payload(), indent=2))
        return 0
    ui.header("Block devices")
    print(detect.render_table(nodes))
    guess = detect.guess_candidate(nodes)
    print()
    if guess:
        ui.ok(f"Likely 3DS SD card: {detect.describe_device(guess)}")
    else:
        ui.warn("No removable SD card detected. Insert the card and retry.")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    ui.header("Host prerequisites")
    required = ["lsblk", "findmnt", "sfdisk", "mkfs.vfat", "mkfs.ext4", "tar", "mount", "umount"]
    optional = ["curl", "partprobe", "blockdev", "udevadm", "openssl"]
    problems = 0
    for name in required:
        if shutil.which(name):
            ui.ok(name)
        else:
            ui.error(f"{name} is missing")
            problems += 1
    for name in optional:
        if shutil.which(name):
            ui.ok(f"{name} (optional)")
        else:
            ui.warn(f"{name} not found (optional)")

    if customize.qemu_ready():
        ui.ok("qemu ARM binfmt (xbps-install can run in the chroot)")
    else:
        ui.ok("no qemu needed (packages are unpacked directly from the ARM repo)")

    reachable = False
    for base in (downloads.BASE_URL, downloads.LFS_BASE):
        try:
            request = urllib.request.Request(f"{base}/sd_files.tar.gz", method="HEAD")
            with urllib.request.urlopen(request, timeout=6) as response:
                ui.ok(f"image server reachable: {base} (HTTP {response.status})")
            reachable = True
            break
        except Exception as exc:  # noqa: BLE001 - report any network failure
            ui.warn(f"Could not reach {base}: {exc}")
    if not reachable:
        ui.warn("Use --image-dir if you already downloaded the images.")

    if problems:
        ui.error(f"{problems} required tool(s) missing.")
        return 1
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    return install.run_install(args)


def _default_install_args(device: str, parent: argparse.Namespace) -> argparse.Namespace:
    return argparse.Namespace(
        command="install",
        device=device,
        model=None,
        fat_size=None,
        rootfs_size=0,
        hostname=None,
        timezone=None,
        keymap=None,
        password=None,
        install_mode=None,
        wm=None,
        packages=None,
        image_dir=None,
        no_download=False,
        no_extras=False,
        modules=False,
        customize=True,
        update=False,
        wifi_app=None,
        force_unsafe=False,
        dry_run=parent.dry_run,
        yes=parent.yes,
        debug=parent.debug,
    )


def cmd_watch(args: argparse.Namespace) -> int:
    ui.banner()
    ui.header("Watching for a microSD card")
    ui.info("Insert the 3DS card (or a USB card reader). Ctrl-C to stop.")
    initial = detect.load_devices()
    initial_system = detect.system_disk_paths(initial)
    # Start "known" with everything that is not an installable removable card,
    # so a card that is already inserted is detected on the first pass.
    known = {
        disk.path
        for disk in detect.disks(initial)
        if not disk.rm or disk.path in initial_system
    }
    prompter = ui.Prompter(interactive=False if args.yes else None)
    while True:
        nodes = detect.load_devices()
        system = detect.system_disk_paths(nodes)
        for disk in detect.disks(nodes):
            if disk.path in known:
                continue
            known.add(disk.path)
            if not disk.rm or disk.path in system:
                continue
            print()
            ui.ok(f"New removable card: {detect.describe_device(disk)}")
            if prompter.interactive:
                if not prompter.yes_no(f"Install post-morte-3ds to {disk.path} now?", True):
                    ui.info("Ignoring this card; still watching.")
                    continue
            return install.run_install(_default_install_args(disk.path, args))
        time.sleep(max(0.5, args.interval))


def cmd_wifi(args: argparse.Namespace) -> int:
    ui.banner()
    if not args.fat_dev and not (args.rootfs_dev and args.app):
        raise PMError(
            "Give at least --fat-dev (to stage the GodMode9 script) or "
            "--rootfs-dev plus --app (to import firmware)."
        )
    if not args.skip_gm9 and args.fat_dev:
        gm9 = downloads.bundled(downloads.WIFI_GM9)
        if getattr(args, "image_dir", None):
            candidate = Path(args.image_dir).expanduser().resolve() / downloads.WIFI_GM9
            if candidate.exists():
                gm9 = candidate
        ui.header("Staging the GodMode9 WiFi script")
        wifi.stage_gm9(args.fat_dev, gm9, dry_run=args.dry_run)
        ui.ok(f"Copied wifi_fw.gm9 to {args.fat_dev}:gm9/scripts/")
    if args.rootfs_dev and args.app:
        extractor = downloads.bundled(downloads.WIFI_EXTRACTOR)
        if getattr(args, "image_dir", None):
            candidate = Path(args.image_dir).expanduser().resolve() / downloads.WIFI_EXTRACTOR
            if candidate.exists():
                extractor = candidate
        ui.header("Importing WiFi firmware")
        info = wifi.extract_and_install(
            args.rootfs_dev,
            Path(args.app).expanduser(),
            extractor,
            dry_run=args.dry_run,
        )
        if info.get("kind") == "NWM .code":
            ui.detail("NWM pool", info.get("layout", "?"))
            ui.detail("Main firmware", f"{info.get('main_type')} ({info.get('main_size')} bytes)")
        ui.ok("WiFi firmware installed")
    return 0


def cmd_customize(args: argparse.Namespace) -> int:
    ui.banner()
    packages = customize.package_list(args.mode, args.packages)
    ui.header("Installing packages")
    ui.detail("Rootfs", args.rootfs_dev)
    ui.detail("Packages", " ".join(packages))
    failed = customize.install_packages(
        args.rootfs_dev, packages, update=args.update, dry_run=args.dry_run
    )
    if failed:
        ui.warn("Not installed: " + ", ".join(failed))
        return 1
    ui.ok("Done")
    return 0


def dispatch(args: argparse.Namespace) -> int:
    if args.command == "detect":
        return cmd_detect(args)
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "install":
        return cmd_install(args)
    if args.command == "watch":
        return cmd_watch(args)
    if args.command == "wifi":
        return cmd_wifi(args)
    if args.command == "customize":
        return cmd_customize(args)
    raise PMError(f"Unknown command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return dispatch(args)
    except UserAbort as exc:
        ui.error(str(exc))
        return 130
    except PMError as exc:
        if getattr(args, "debug", False):
            raise
        ui.error(str(exc))
        return 1
    except KeyboardInterrupt:
        print()
        ui.warn("Interrupted.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
