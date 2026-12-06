from __future__ import annotations

import pytest

from pm3ds.layout import Layout
from pm3ds.detect import partition_path
from pm3ds.util import MiB, PMError


def make_layout(total_gib: int, fat_mib: int, rootfs_mib: int = 0, ss: int = 512) -> Layout:
    return Layout(
        device="/dev/sdz",
        total_bytes=total_gib * 1024 * MiB,
        sector_size=ss,
        fat_mib=fat_mib,
        rootfs_mib=rootfs_mib,
    )


def test_default_layout_uses_rest_of_card() -> None:
    layout = make_layout(8, 1024)
    assert layout.start1 == 2048
    assert layout.fat_sectors == 1024 * MiB // 512
    assert layout.start2 == 2048 + 1024 * MiB // 512
    total = 8 * 1024 * MiB // 512
    assert layout.start2 + layout.rootfs_sectors == total
    assert layout.unallocated_bytes == 0


def test_fixed_rootfs_leaves_unallocated_space() -> None:
    layout = make_layout(8, 1024, rootfs_mib=2048)
    assert layout.rootfs_bytes == 2048 * MiB
    assert layout.unallocated_bytes > 0


def test_sfdisk_script_shape() -> None:
    script = make_layout(4, 512).sfdisk_script()
    lines = [line for line in script.splitlines() if line]
    assert lines[0] == "label: dos"
    assert ", type=c" in lines[1]
    assert ", type=83" in lines[2]


def test_4096_sector_size_aligns_to_one_mib() -> None:
    layout = make_layout(4, 1024, ss=4096)
    assert layout.start1 == 256  # 1 MiB / 4096
    assert layout.start1 * 4096 == MiB


def test_rejects_card_that_is_too_small() -> None:
    with pytest.raises(PMError):
        make_layout(1, 1024)


def test_rejects_rootfs_below_minimum() -> None:
    # ~1.1 GiB card with a 1 GiB FAT leaves almost nothing.
    with pytest.raises(PMError):
        Layout(device="/dev/sdz", total_bytes=1200 * MiB, sector_size=512, fat_mib=1024)


def test_rejects_tiny_fat() -> None:
    with pytest.raises(PMError):
        make_layout(8, 32)


@pytest.mark.parametrize(
    "device,index,expected",
    [
        ("/dev/sdb", 1, "/dev/sdb1"),
        ("/dev/sdb", 2, "/dev/sdb2"),
        ("/dev/mmcblk0", 1, "/dev/mmcblk0p1"),
        ("/dev/nvme0n1", 2, "/dev/nvme0n1p2"),
        ("/dev/loop7", 1, "/dev/loop7p1"),
    ],
)
def test_partition_path(device: str, index: int, expected: str) -> None:
    assert partition_path(device, index) == expected
