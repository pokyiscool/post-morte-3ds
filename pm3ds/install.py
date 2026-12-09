"""The interactive install flow."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from . import __version__, customize, downloads, extras, partition, rootfs, wifi
from .detect import (
    Node,
    describe_device,
    guess_candidate,
    is_system_disk,
    load_devices,
    render_table,
)
from .layout import Layout, make_layout
from .ui import Prompter, banner, detail, header, info, ok, step, warn
from .util import MiB, PMError, human_bytes

BOOT_README = """POST-MORTE-3DS — 3DS-Linux on your microSD
================================================

BOOT IT
  1. Power the console off.
  2. Hold Y and press the power button. Keep holding Y.
  3. The FIRM Linux Loader appears, then Linux boots.
  4. The console auto-logs in as root and opens the home menu.
     tty2-tty6 still use: root / {password}

WHAT IS INSTALLED
  Partition 1  FAT32 "3DS-SD"  Luma3DS boot.firm, payloads, /linux kernel + dtb
  Partition 2  ext4  "void"    Void Linux ARMv6 + Xorg/JWM desktop

  The console must already have custom firmware (Luma3DS + GodMode9) in order
  to chainload the Linux payload. The card cannot install CFW by itself.

HOME MENU
  After login the console opens pm3ds-home: a 3DS-style icon grid drawn
  directly into the framebuffer, with no X server and no software rotation, so
  it responds immediately. D-pad moves, A opens, B returns to the shell,
  Start opens the full desktop. Run `pm3ds-home` again at any prompt, or set
  PM3DS_NO_HOME=1 before login to skip it.

FIRST THINGS TO RUN
  pm3ds-status       system / battery / network summary
  pm3ds-wifi         connect to WiFi
  pm3ds-sound        check audio (no working driver upstream)
  pm3ds-home         3DS-style direct-framebuffer app menu
  startx             JWM desktop + xterm
  pm3ds-keyboard     X11 on-screen keyboard
  passwd             change your root password

WIFI (needed before installing more packages on the console)
  1. Boot the 3DS with START held to open the Luma3DS chainloader.
  2. Choose GodMode9 -> HOME -> Scripts... -> wifi_fw.
  3. Power off, put the card back in the PC.
  4. From this project run:
       pm3ds wifi --rootfs-dev <ext4 device> --app <wifi_fw.code>
  Then on the console run: pm3ds-wifi
  Note: this installer now ships matching 7.2.0 modules, including
  ath6kl_sdio, so the AR6014 driver can load. You still must supply the
  console-specific AR6014 firmware dumped by the GM9 script; without it the
  radio cannot start. pm3ds-wifi reports this honestly.

DESKTOP
  Launched from the home menu, or with `startx`. Press Start (or right-click
  the desktop) for the menu. It has Terminal, Files (pcmanfm/mc), Run command,
  and submenus:
    Internet   Dillo browser, WiFi setup, system status
    Documents  PDF viewer, image viewer, archive manager, text editor
    Office     spreadsheet (sc-im), calendar (calcurse), calculator, clock
    Games      chess (xboard + GNU Chess), text adventures (Frotz)
    System     sound check, screenshot, restart/exit/reboot/power off
  The top screen runs at 400x240 in 2D mode; its framebuffer is 240x400
  portrait, and the X fbdev config rotates it so the desktop is upright. The
  bundled loader runs the CPU at 804 MHz (not 268 MHz), about three times
  faster. X still uses software rendering, so keep windows small and run one
  heavy app at a time. If X fails, read /var/log/Xorg.0.log.

CONTROLS (X desktop)
  Circle pad .... pointer        A .... left click     B .... right click
  X ............. middle click   Y .... Escape         Start .. menu
  Select ........ on-screen keyboard
  D-pad ......... arrow keys     L / R .. PageUp / PageDown

Project: https://3dslinux.org
Installed by post-morte-3ds {version} on {timestamp}
"""


@dataclass
class Options:
    device: str
    model: str = "new"
    fat_mib: int = 1024
    rootfs_mib: int = 0
    hostname: str = "3ds"
    timezone: str = "UTC"
    keymap: str = "us"
    password: str = "a"
    install_mode: str = "desktop"
    wm: str = "jwm"
    packages: list[str] = field(default_factory=list)
    extras: bool = True
    modules: bool = False
    customize: bool = True
    update: bool = False
    image_dir: str | None = None
    no_download: bool = False
    wifi_app: str | None = None
    force_unsafe: bool = False
    dry_run: bool = False
    assume_yes: bool = False


def _host_timezone() -> str:
    try:
        link = os.readlink("/etc/localtime")
        match = re.search(r"zoneinfo/(.+)$", link)
        if match:
            return match.group(1)
    except OSError:
        pass
    return "UTC"


def _choose_device(prompter: Prompter, requested: str | None) -> Node:
    nodes = load_devices()
    disks = [node for node in nodes if node.is_disk]

    if requested:
        node = next((d for d in disks if d.path == requested), None)
        if node is None:
            raise PMError(
                f"{requested} is not a whole disk.\n\nDetected devices:\n{render_table(nodes)}"
            )
        return node

    system = {d.path for d in disks if is_system_disk(d, nodes)}
    candidates = [d for d in disks if d.rm and d.path not in system]
    if not candidates:
        raise PMError(
            "No removable SD card detected. Insert the card (or a USB reader) and retry.\n\n"
            f"Detected devices:\n{render_table(nodes)}"
        )
    if len(candidates) == 1:
        return candidates[0]

    guess = guess_candidate(nodes) or candidates[0]
    print(f"\nDetected removable disks:\n{render_table(nodes)}")
    labels = [describe_device(d) for d in candidates]
    chosen = prompter.choice(
        "Which device is the 3DS microSD card?",
        [d.path for d in candidates],
        default=guess.path,
        labels=labels,
    )
    return next(d for d in candidates if d.path == chosen)


def _ask_options(prompter: Prompter, args: object, node: Node) -> Options:
    total_mib = node.size // MiB
    max_fat = max(64, total_mib - 700)

    model = getattr(args, "model", None) or prompter.choice(
        "Which 3DS model?",
        ["new", "old"],
        "new",
        labels=[
            "New 3DS / New 2DS XL (256 MB RAM)",
            "Original 3DS / 2DS / 3DS XL (128 MB RAM)",
        ],
    )
    fat_mib = getattr(args, "fat_size", None)
    if fat_mib is None:
        fat_mib = prompter.integer(
            "FAT32 partition size in MiB (Luma3DS + kernel + save data)",
            default=1024,
            minimum=64,
            maximum=max_fat,
        )

    mode = getattr(args, "install_mode", None) or prompter.choice(
        "Install profile",
        ["desktop", "standard", "minimal"],
        "desktop",
        labels=[
            "desktop  — Xorg + JWM + xterm, ready to use (recommended)",
            "standard — shell tools, git, python, editor, ssh",
            "minimal  — base system only, nothing extra",
        ],
    )

    wm = getattr(args, "wm", None)
    if mode == "desktop" and not wm:
        wm = prompter.choice(
            "Desktop window manager",
            ["jwm", "twm", "icewm", "none"],
            "jwm",
            labels=[
                "jwm (tiny, taskbar + menu, recommended)",
                "twm (tiny, no taskbar)",
                "icewm (taskbar, a little heavier)",
                "none (xterm only)",
            ],
        )

    hostname = getattr(args, "hostname", None) or prompter.ask("Hostname", default="3ds")
    timezone = getattr(args, "timezone", None) or prompter.ask(
        "Timezone (e.g. Europe/Paris)", default=_host_timezone()
    )
    keymap = getattr(args, "keymap", None) or prompter.ask(
        "Keyboard layout (us, uk, de, fr, dvorak, colemak)", default="us"
    )
    password = getattr(args, "password", None) or prompter.ask(
        "Root password (press Enter for the upstream default 'a')", default="a"
    )

    packages = customize.package_list(mode, getattr(args, "packages", None))
    customize_now = getattr(args, "customize", True)
    if customize_now and mode != "minimal" and prompter.interactive:
        if customize.qemu_ready():
            customize_now = prompter.yes_no(
                "Install those packages now from this PC (qemu ARM emulation available)?",
                default=True,
            )
        else:
            customize_now = prompter.yes_no(
                "Install those packages now by unpacking the ARM packages on this PC?",
                default=True,
            )
            if customize_now:
                info("No qemu needed: packages are downloaded and unpacked directly.")
            else:
                warn("Packages will be staged for first-boot install instead.")
                warn("On the 3DS run: pm3ds-provision")

    return Options(
        device=node.path,
        model=model,
        fat_mib=fat_mib,
        rootfs_mib=getattr(args, "rootfs_size", 0) or 0,
        hostname=hostname,
        timezone=timezone,
        keymap=keymap,
        password=password,
        install_mode=mode,
        wm=wm or "jwm",
        packages=packages,
        extras=not getattr(args, "no_extras", False),
        modules=getattr(args, "modules", False),
        customize=customize_now,
        update=getattr(args, "update", False),
        image_dir=getattr(args, "image_dir", None),
        no_download=getattr(args, "no_download", False),
        wifi_app=getattr(args, "wifi_app", None),
        force_unsafe=getattr(args, "force_unsafe", False),
        dry_run=getattr(args, "dry_run", False),
        assume_yes=getattr(args, "yes", False),
    )


def _print_summary(opts: Options, layout: Layout, node: Node) -> None:
    header("Install summary")
    detail("Console", "New 3DS / New 2DS" if opts.model == "new" else "Original 3DS / 2DS")
    detail("Device", f"{node.path}  ({human_bytes(node.size)})")
    detail("FAT32", f"{opts.fat_mib} MiB")
    detail("Rootfs", f"{layout.rootfs_bytes // MiB} MiB")
    detail("Profile", opts.install_mode)
    if opts.install_mode == "desktop":
        detail("Desktop", f"Xorg + {opts.wm}")
    detail("Hostname", opts.hostname)
    detail("Timezone", opts.timezone)
    detail("Keymap", opts.keymap)
    detail("Root password", "(upstream default 'a')" if opts.password == "a" else "(custom)")
    detail("WiFi firmware", opts.wifi_app or "not provided (can be added later)")
    if opts.customize:
        detail("Packages", "install now from this PC (no ARM emulation needed)")
    else:
        detail("Packages", "staged for first boot on the 3DS")
    if opts.dry_run:
        warn("Dry run: no device will be modified.")


def _write_boot_readme(mountpoint: Path, opts: Options, *, dry_run: bool) -> None:
    content = BOOT_README.format(
        password=opts.password or "a",
        version=__version__,
        timestamp=datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    )
    rootfs.write_file(mountpoint, "POST-MORTE-3DS-README.txt", content, dry_run=dry_run)


def _write_manifest(
    mountpoint: Path, opts: Options, layout: Layout, images: downloads.Images, *, dry_run: bool
) -> None:
    manifest = {
        "tool": "post-morte-3ds",
        "version": __version__,
        "installed_at": datetime.now(dt_timezone.utc).isoformat(),
        "upstream": "3DS-Linux / Void Linux ARMv6 (https://3dslinux.org)",
        "device": opts.device,
        "model": opts.model,
        "layout": {
            "fat_mib": opts.fat_mib,
            "rootfs_mib": layout.rootfs_bytes // MiB,
        },
        "hostname": opts.hostname,
        "timezone": opts.timezone,
        "keymap": opts.keymap,
        "install_mode": opts.install_mode,
        "desktop": opts.wm if opts.install_mode == "desktop" else None,
        "packages": opts.packages,
        "images": {
            "rootfs": images.rootfs.name,
            "sd_files": images.sd_files.name,
            "modules": images.modules.name,
            "luma": images.luma.name,
        },
    }
    rootfs.write_file(
        mountpoint,
        "pm3ds/install.json",
        json.dumps(manifest, indent=2) + "\n",
        dry_run=dry_run,
    )


def _install_fat(
    fat_device: str,
    opts: Options,
    layout: Layout,
    images: downloads.Images,
    *,
    dry_run: bool,
) -> None:
    step(4, 8, "Writing the FAT32 partition (Luma3DS, loader, kernel)")
    with rootfs.mounted(fat_device, dry_run=dry_run) as mountpoint:
        rootfs.extract_sd_files(images.sd_files, mountpoint, dry_run=dry_run)
        # Overlay the fixed kernel / device trees / 804 MHz loader over the
        # copies inside sd_files.tar.gz (which ship the old 268 MHz loader and
        # the pre-DMA-fix kernel).
        overlaid: list[str] = []
        for name, relative in downloads.BOOT_ASSETS:
            source = downloads.BOOT_DIR / name
            if source.exists() or dry_run:
                rootfs.install_file(mountpoint, relative, source, dry_run=dry_run)
                overlaid.append(name)
        if overlaid:
            info("Installed fixed boot files: " + ", ".join(overlaid))
        else:
            warn(
                "Bundled boot files are missing; the card will use the upstream "
                "kernel/loader (slower, may fail on New 3DS)."
            )
        if images.luma.exists() or dry_run:
            rootfs.install_file(mountpoint, "boot.firm", images.luma, dry_run=dry_run)
        else:
            warn(
                "No Luma3DS boot.firm available. The Linux payload is installed, "
                "but the console needs Luma3DS (SD or CTRNAND) to boot it."
            )
        if opts.extras:
            rootfs.ensure_dir(mountpoint, "gm9/scripts", dry_run=dry_run)
            rootfs.install_file(
                mountpoint, wifi.GM9_REL, images.wifi_gm9, dry_run=dry_run
            )
        _write_boot_readme(mountpoint, opts, dry_run=dry_run)
        _write_manifest(mountpoint, opts, layout, images, dry_run=dry_run)
        if not dry_run:
            if not (mountpoint / "linux").exists():
                warn("The SD files archive has no /linux directory; check the upstream layout.")
            payload_dir = mountpoint / "luma" / "payloads"
            payloads = sorted(payload_dir.glob("*.firm")) if payload_dir.exists() else []
            if not payloads:
                warn("No .firm payload found in luma/payloads; Linux may not appear in the chainloader.")
            else:
                info("Chainload payloads: " + ", ".join(payload.name for payload in payloads))
        rootfs.sync(dry_run=dry_run)
    ok("FAT32 partition ready")


def _install_rootfs(
    rootfs_device: str,
    opts: Options,
    images: downloads.Images,
    *,
    dry_run: bool,
) -> None:
    step(5, 8, "Extracting the Void Linux root filesystem (this can take a while)")
    with rootfs.mounted(rootfs_device, dry_run=dry_run) as mountpoint:
        rootfs.extract_rootfs(images.rootfs, mountpoint, dry_run=dry_run)
        if opts.modules and (images.modules.exists() or dry_run):
            step(6, 8, "Installing the optional module overlay")
            rootfs.extract_modules(images.modules, mountpoint, dry_run=dry_run)
        # rootfs.tar.gz ships no modules at all, and the kernel now has a
        # version (7.2.0) that must match them exactly. Install the bundled
        # matching set last so it wins over any stale overlay above.
        if downloads.FIXED_MODULES.exists() or dry_run:
            step(6, 8, "Installing the matching 7.2.0 kernel modules")
            rootfs.extract_modules(downloads.FIXED_MODULES, mountpoint, dry_run=dry_run)
        if opts.extras:
            step(7, 8, "Adding post-morte-3ds extras")
            extras_opts = extras.ExtrasOptions(
                hostname=opts.hostname,
                timezone=opts.timezone,
                keymap=opts.keymap,
                password=opts.password,
                install_mode=opts.install_mode,
                wm=opts.wm,
                packages=opts.packages,
                install_desktop=opts.install_mode == "desktop",
            )
            extras.apply_extras(mountpoint, extras_opts, dry_run=dry_run)
        rootfs.sync(dry_run=dry_run)
    ok("Root filesystem ready")


def _install_wifi(opts: Options, rootfs_device: str, images: downloads.Images) -> None:
    if not opts.wifi_app:
        return
    step(8, 8, "Importing the WiFi firmware")
    info = wifi.extract_and_install(
        rootfs_device,
        Path(opts.wifi_app).expanduser(),
        images.wifi_extractor,
        dry_run=opts.dry_run,
    )
    if not opts.dry_run:
        if info.get("main_type"):
            detail("NWM firmware", f"{info['main_type']} ({info.get('main_size')} bytes)")
        ok("WiFi firmware installed")


def _maybe_customize(opts: Options, rootfs_device: str) -> list[str]:
    if not opts.customize or not opts.packages:
        return []
    header("Installing packages into the ARM rootfs")
    if customize.qemu_ready():
        info("This uses qemu-user + binfmt_misc and needs network access.")
    else:
        info("qemu is not configured; the ARM packages are unpacked directly (no emulation).")
    failed = customize.install_packages(
        rootfs_device, opts.packages, update=opts.update, dry_run=opts.dry_run
    )
    if failed:
        warn("Not installed (unavailable or out of space): " + ", ".join(failed))
        warn("Run 'pm3ds-provision' on the console to retry.")
    elif opts.dry_run:
        info("Dry run: package commands were only printed.")
    else:
        ok("Package installation finished")
    return failed


def run_install(args: object) -> int:
    banner()
    prompter = Prompter(interactive=False if getattr(args, "yes", False) else None)

    header("Detecting the microSD card")
    node = _choose_device(prompter, getattr(args, "device", None))
    ok(f"Using {describe_device(node)}")

    opts = _ask_options(prompter, args, node)
    layout = make_layout(opts.device, opts.fat_mib, opts.rootfs_mib)
    _print_summary(opts, layout, node)

    if layout.rootfs_bytes < 1024 * MiB:
        warn("Root filesystem is under 1 GiB; upstream recommends 1 GiB minimum, 4 GiB+ ideal.")
    if opts.model == "new":
        warn("New 3DS support exists upstream but is less tested than the original models.")
    if not opts.extras:
        warn("Extras are disabled; you will get a plain 3DS-Linux install.")

    if not opts.dry_run:
        if node.partitions() and any(p.mounted for p in node.partitions()):
            warn("Unmounting partitions that the desktop mounted automatically.")
            partition.unmount_all(node)
        partition.assert_safe_target(opts.device, allow_non_removable=opts.force_unsafe)
        prompter.confirm_destructive(opts.device, assume_yes=opts.assume_yes)

    step(1, 8, "Preparing host tools and images")
    if opts.dry_run:
        warn("Dry run: downloads are skipped, device operations are only printed.")
    images = downloads.resolve_images(
        image_dir=opts.image_dir,
        no_download=opts.no_download,
        dry_run=opts.dry_run,
        need_modules=opts.modules,
        need_gm9=opts.extras,
        need_extractor=bool(opts.wifi_app),
    )
    ok("Images ready")

    step(2, 8, "Writing the partition table")
    partition.write_partition_table(layout, dry_run=opts.dry_run)
    step(3, 8, "Creating FAT32 + ext4 filesystems")
    fat_device, rootfs_device = partition.format_partitions(layout, dry_run=opts.dry_run)
    ok(f"Created {fat_device} (FAT32) and {rootfs_device} (ext4)")

    _install_fat(fat_device, opts, layout, images, dry_run=opts.dry_run)
    _install_rootfs(rootfs_device, opts, images, dry_run=opts.dry_run)
    _install_wifi(opts, rootfs_device, images)
    _maybe_customize(opts, rootfs_device)

    header("Done")
    ok(f"post-morte-3ds {__version__} is installed on {opts.device}")
    info("")
    info("Boot on the 3DS: power off, hold Y, then press power.")
    info(f"Login: root   password: {'a' if opts.password == 'a' else '(the one you chose)'}")
    info("")
    info("Next steps:")
    info("  • Insert the card and boot with Y held.")
    info("  • Log in as root, then run: pm3ds-status")
    info("  • Start the desktop with: startx")
    if not opts.wifi_app:
        info("  • Add WiFi firmware later with: pm3ds wifi --app <wifi_fw.code>")
    info("")
    if opts.dry_run:
        warn("This was a dry run; nothing was written to the card.")
    return 0
