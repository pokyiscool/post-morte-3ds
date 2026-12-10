from __future__ import annotations

from argparse import Namespace
from pathlib import Path

from pm3ds import rootfs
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


def test_sd_files_extraction_does_not_restore_fat_ownership(monkeypatch) -> None:
    calls: list[list[object]] = []

    def fake_run_sudo(cmd, **_kwargs):
        calls.append(list(cmd))

    monkeypatch.setattr(rootfs, "run_sudo", fake_run_sudo)
    rootfs.extract_sd_files(Path("sd_files.tar.gz"), Path("/mnt/card"))
    assert len(calls) == 1
    assert "--no-same-owner" in calls[0]
    assert calls[0][0] == "tar"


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
    assert opts.wm == "openbox"
