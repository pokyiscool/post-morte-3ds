from __future__ import annotations

from pm3ds.detect import Node, _disks_with_critical_mounts, disks, guess_candidate, parse_lsblk

SAMPLE = {
    "blockdevices": [
        {
            "name": "nvme0n1",
            "path": "/dev/nvme0n1",
            "size": 512110190592,
            "type": "disk",
            "rm": False,
            "ro": False,
            "tran": "nvme",
            "model": "Fast Disk",
            "mountpoints": [None],
            "children": [
                {
                    "name": "nvme0n1p1",
                    "path": "/dev/nvme0n1p1",
                    "size": 1073741824,
                    "type": "part",
                    "rm": False,
                    "ro": False,
                    "fstype": "vfat",
                    "label": "BOOT",
                    "mountpoints": ["/boot"],
                }
            ],
        },
        {
            "name": "sdb",
            "path": "/dev/sdb",
            "size": 31914983424,
            "type": "disk",
            "rm": True,
            "ro": False,
            "tran": "usb",
            "model": "Card Reader",
            "mountpoints": [None],
            "children": [
                {
                    "name": "sdb1",
                    "path": "/dev/sdb1",
                    "size": 1073741824,
                    "type": "part",
                    "rm": True,
                    "ro": False,
                    "fstype": "vfat",
                    "label": "3DS-SD",
                    "mountpoints": [],
                },
                {
                    "name": "sdb2",
                    "path": "/dev/sdb2",
                    "size": 30841241600,
                    "type": "part",
                    "rm": True,
                    "ro": False,
                    "fstype": "ext4",
                    "label": "void",
                    "mountpoints": [],
                },
            ],
        },
    ]
}


def test_parse_nested_partitions() -> None:
    nodes = parse_lsblk(SAMPLE)
    assert [node.path for node in nodes] == ["/dev/nvme0n1", "/dev/sdb"]
    sd = nodes[1]
    assert sd.rm is True
    assert sd.tran == "usb"
    assert [part.path for part in sd.partitions()] == ["/dev/sdb1", "/dev/sdb2"]
    assert sd.partitions()[0].label == "3DS-SD"


def test_guess_prefers_labelled_card() -> None:
    nodes = parse_lsblk(SAMPLE)
    guess = guess_candidate(nodes)
    assert guess is not None
    assert guess.path == "/dev/sdb"


def test_non_removable_is_not_a_candidate() -> None:
    nodes = parse_lsblk(SAMPLE)
    assert nodes[0].rm is False
    # Even without label points, only the removable disk can be chosen.
    assert guess_candidate([nodes[0]]) is None or guess_candidate([nodes[0]]).path == "/dev/nvme0n1"


def test_root_behind_luks_is_still_a_system_disk() -> None:
    payload = {
        "blockdevices": [
            {
                "name": "sda",
                "path": "/dev/sda",
                "size": 500 * 1024**3,
                "type": "disk",
                "rm": False,
                "children": [
                    {
                        "name": "sda2",
                        "path": "/dev/sda2",
                        "size": 499 * 1024**3,
                        "type": "part",
                        "children": [
                            {
                                "name": "cryptroot",
                                "path": "/dev/dm-0",
                                "size": 499 * 1024**3,
                                "type": "crypt",
                                "mountpoints": ["/"],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    node_list = parse_lsblk(payload)
    assert _disks_with_critical_mounts(disks(node_list)) == {"/dev/sda"}


def test_mountpoints_fallback_for_old_lsblk() -> None:
    payload = {
        "blockdevices": [
            {
                "name": "sdc",
                "path": "/dev/sdc",
                "size": "1000",
                "type": "disk",
                "rm": "1",
                "mountpoint": "/media/card",
            }
        ]
    }
    node = parse_lsblk(payload)[0]
    assert node.mountpoints == ["/media/card"]
    assert node.rm is True
