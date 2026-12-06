"""Destructive operations: write the MBR and create filesystems."""

from __future__ import annotations

import os
import time

from .detect import partition_path
from .layout import Layout
from .util import PMError, ensure_sudo, have, run, run_sudo, wait_for_path


def assert_safe_target(device: str, *, allow_non_removable: bool = False) -> None:
    """Final guard: never write to a device that backs the running system."""
    from .detect import is_system_disk, load_devices, disks

    if not os.path.exists(device):
        raise PMError(f"Device does not exist: {device}")
    nodes = load_devices()
    node = next((d for d in disks(nodes) if d.path == device), None)
    if node is None:
        raise PMError(f"{device} is not a whole disk (pass e.g. /dev/sdb, not a partition).")
    if is_system_disk(node, nodes):
        raise PMError(f"Refusing to erase {device}: it backs the running system.")
    if not node.rm and not allow_non_removable:
        raise PMError(
            f"Refusing to erase {device}: it is not marked removable. "
            "Use --force-unsafe only if you are certain."
        )
    for part in node.partitions():
        if part.mounted:
            raise PMError(f"Refusing to erase {device}: {part.path} is mounted at {part.mountpoints}.")


def unmount_all(node: object) -> None:
    """Unmount every mounted partition of a disk (desktop auto-mounts, etc.)."""
    partitions = getattr(node, "partitions", lambda: [])()
    for part in partitions:
        for mountpoint in part.mountpoints:
            run_sudo(["umount", mountpoint], check=False)


def write_partition_table(layout: Layout, *, dry_run: bool = False) -> None:
    if not dry_run:
        ensure_sudo()
    script = layout.sfdisk_script()
    if dry_run:
        print("  [dry-run] sfdisk input:")
        for line in script.splitlines():
            print(f"      {line}")
    run_sudo(
        ["sfdisk", "--wipe", "always", "--wipe-partitions", "always", "--force", layout.device],
        input=script,
        dry_run=dry_run,
    )
    # Ask the kernel to re-read the table.
    if have("partprobe"):
        run_sudo(["partprobe", layout.device], check=False, dry_run=dry_run)
    else:
        run_sudo(["blockdev", "--rereadpt", layout.device], check=False, dry_run=dry_run)
    if have("udevadm"):
        run(["udevadm", "settle"], check=False, dry_run=dry_run)


def format_partitions(layout: Layout, *, dry_run: bool = False) -> tuple[str, str]:
    p1 = partition_path(layout.device, 1)
    p2 = partition_path(layout.device, 2)
    if not dry_run:
        wait_for_path(p1)
        wait_for_path(p2)
        missing = [p for p in (p1, p2) if not os.path.exists(p)]
        if missing:
            raise PMError(
                "New partitions did not appear: " + ", ".join(missing) + ". "
                "Try re-inserting the card or re-running the tool."
            )
    run_sudo(["mkfs.vfat", "-F", "32", "-n", "3DS-SD", p1], dry_run=dry_run)
    run_sudo(["mkfs.ext4", "-F", "-L", "void", "-m", "1", p2], dry_run=dry_run)
    return p1, p2


def wipe_and_format(layout: Layout, *, dry_run: bool = False) -> tuple[str, str]:
    write_partition_table(layout, dry_run=dry_run)
    return format_partitions(layout, dry_run=dry_run)


def settle(seconds: float = 1.0) -> None:
    time.sleep(seconds)
