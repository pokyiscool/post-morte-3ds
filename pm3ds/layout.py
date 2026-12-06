"""Partition layout math for the 3DS SD card.

Layout (MBR / DOS):
  p1  FAT32  label 3DS-SD  -> Luma3DS, payloads, /linux kernel + dtb
  p2  ext4   label void    -> Void Linux ARMv6 root filesystem
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .util import MiB, PMError, have, run

# 1 MiB alignment; the first partition starts at 1 MiB.
ALIGN_BYTES = MiB
FAT_TYPE = "c"  # W95 FAT32 (LBA)
LINUX_TYPE = "83"


def sector_size(device: str) -> int:
    # blockdev needs read access to the block node; lsblk reads sysfs and works
    # for unprivileged users, so try blockdev first and fall back to lsblk.
    if have("blockdev"):
        proc = run(["blockdev", "--getss", device], capture=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip().isdigit():
            return int(proc.stdout.strip())
    proc = run(["lsblk", "-dno", "LOG-SEC", device], capture=True, check=False)
    if proc.returncode == 0 and proc.stdout.strip().isdigit():
        return int(proc.stdout.strip())
    return 512


def device_size(device: str) -> int | None:
    if have("blockdev"):
        proc = run(["blockdev", "--getsize64", device], capture=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip().isdigit():
            return int(proc.stdout.strip())
    proc = run(["lsblk", "-b", "-dno", "SIZE", device], capture=True, check=False)
    if proc.returncode == 0 and proc.stdout.strip().isdigit():
        return int(proc.stdout.strip())
    return None


def _sectors(mib: int, ss: int) -> int:
    return math.ceil(mib * MiB / ss)


@dataclass
class Layout:
    device: str
    total_bytes: int
    sector_size: int
    fat_mib: int
    rootfs_mib: int = 0  # 0 => use all remaining space

    # Filled in by __post_init__.
    align_sectors: int = 0
    fat_sectors: int = 0
    start1: int = 0
    start2: int = 0
    rootfs_sectors: int = 0

    def __post_init__(self) -> None:
        ss = self.sector_size
        total_sectors = self.total_bytes // ss
        self.align_sectors = math.ceil(ALIGN_BYTES / ss)
        self.start1 = self.align_sectors
        self.fat_sectors = _sectors(self.fat_mib, ss)
        self.start2 = self.start1 + self.fat_sectors
        if self.rootfs_mib:
            self.rootfs_sectors = _sectors(self.rootfs_mib, ss)
        else:
            self.rootfs_sectors = total_sectors - self.start2
        self._validate(total_sectors)

    def _validate(self, total_sectors: int) -> None:
        ss = self.sector_size
        if self.total_bytes <= 0:
            raise PMError("Device reports a size of 0 bytes.")
        if self.fat_mib < 64:
            raise PMError("FAT32 partition must be at least 64 MiB.")
        if self.fat_sectors <= 0:
            raise PMError("FAT32 partition size is invalid.")
        if self.rootfs_sectors <= 0:
            raise PMError("Root filesystem partition size is invalid.")
        if self.start2 + self.rootfs_sectors > total_sectors:
            need = (self.start2 + self.rootfs_sectors) * ss
            raise PMError(
                "Not enough space on the card: need "
                f"{need / MiB:.0f} MiB but the device has {self.total_bytes / MiB:.0f} MiB."
            )
        rootfs_mib = self.rootfs_sectors * ss // MiB
        if rootfs_mib < 700:
            raise PMError(
                f"Root filesystem would be only {rootfs_mib} MiB. "
                "Use a card of 2 GB or more, or shrink --fat-size."
            )
        # FAT32 needs at least 65525 clusters; a 64 MiB floor is safely above it.
        if self.fat_sectors * ss < 64 * MiB:
            raise PMError("FAT32 partition is too small.")

    @property
    def total_sectors(self) -> int:
        return self.total_bytes // self.sector_size

    @property
    def fat_bytes(self) -> int:
        return self.fat_sectors * self.sector_size

    @property
    def rootfs_bytes(self) -> int:
        return self.rootfs_sectors * self.sector_size

    @property
    def unallocated_bytes(self) -> int:
        return max(0, self.total_bytes - (self.start2 + self.rootfs_sectors) * self.sector_size)

    def sfdisk_script(self) -> str:
        return (
            "label: dos\n"
            f"start={self.start1}, size={self.fat_sectors}, type={FAT_TYPE}\n"
            f"start={self.start2}, size={self.rootfs_sectors}, type={LINUX_TYPE}\n"
        )

    def summary(self) -> str:
        lines = [
            f"Device       {self.device}  ({self.total_bytes / MiB:.0f} MiB, {self.sector_size} B sectors)",
            f"Partition 1  FAT32  3DS-SD   {self.fat_mib} MiB  (starts at {self.start1})",
            f"Partition 2  ext4   void     {self.rootfs_sectors * self.sector_size / MiB:.0f} MiB  (starts at {self.start2})",
        ]
        if self.unallocated_bytes:
            lines.append(f"Unallocated  {self.unallocated_bytes / MiB:.0f} MiB")
        return "\n".join(lines)


def make_layout(device: str, fat_mib: int, rootfs_mib: int = 0) -> Layout:
    size = device_size(device)
    if size is None:
        raise PMError(f"Could not read the size of {device}; is it a block device?")
    return Layout(
        device=device,
        total_bytes=size,
        sector_size=sector_size(device),
        fat_mib=fat_mib,
        rootfs_mib=rootfs_mib,
    )
