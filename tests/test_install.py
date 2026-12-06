from __future__ import annotations

from argparse import Namespace

from pm3ds.detect import Node
from pm3ds.install import _ask_options
from pm3ds.ui import Prompter
from pm3ds.util import MiB


def make_args(**overrides: object) -> Namespace:
    values = dict(
        device="/dev/sdb",
        model="old",
        fat_size=512,
        rootfs_size=4096,
        hostname="pm3ds",
        timezone="UTC",
        keymap="us",
        password="a",
        install_mode="minimal",
        wm=None,
        packages=None,
        customize=True,
        no_extras=False,
        modules=False,
        update=False,
        image_dir=None,
        no_download=False,
        wifi_app=None,
        force_unsafe=False,
        dry_run=True,
        yes=True,
    )
    values.update(overrides)
    return Namespace(**values)


def test_rootfs_size_flag_is_propagated() -> None:
    node = Node(name="sdb", path="/dev/sdb", size=8 * 1024 * MiB, type="disk", rm=True)
    opts = _ask_options(Prompter(interactive=False), make_args(), node)
    assert opts.rootfs_mib == 4096
    assert opts.fat_mib == 512


def test_non_interactive_defaults_are_usable() -> None:
    node = Node(name="sdb", path="/dev/sdb", size=8 * 1024 * MiB, type="disk", rm=True)
    args = make_args(
        model=None,
        fat_size=None,
        rootfs_size=0,
        install_mode=None,
        hostname=None,
        keymap=None,
        password=None,
    )
    opts = _ask_options(Prompter(interactive=False), args, node)
    assert opts.model == "new"
    assert opts.fat_mib == 1024
    assert opts.rootfs_mib == 0
    assert opts.hostname == "3ds"
    assert opts.keymap == "us"
    assert opts.password == "a"
    assert opts.install_mode == "desktop"
    assert opts.wm == "jwm"
