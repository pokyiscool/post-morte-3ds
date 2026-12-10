"""Mount partitions, extract the images, and write files as root."""

from __future__ import annotations

import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .util import PMError, make_temp_dir, run_sudo


@contextmanager
def mounted(device: str, *, dry_run: bool = False) -> Iterator[Path]:
    mountpoint = make_temp_dir("pm3ds-mnt-")
    run_sudo(["mount", device, str(mountpoint)], dry_run=dry_run)
    try:
        yield mountpoint
    finally:
        if not dry_run:
            for attempt in range(4):
                proc = run_sudo(["umount", str(mountpoint)], check=False, capture=True)
                if proc.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                run_sudo(["umount", "-l", str(mountpoint)], check=False)
        shutil.rmtree(mountpoint, ignore_errors=True)


def extract_sd_files(tarball: Path, mountpoint: Path, *, dry_run: bool = False) -> None:
    # FAT32 cannot store UNIX ownership. Without --no-same-owner tar tries to
    # chown every entry to the archive's uid/gid and exits non-zero even though
    # the files were extracted, which used to abort the install.
    run_sudo(
        ["tar", "-xzf", str(tarball), "--no-same-owner", "-C", str(mountpoint)],
        dry_run=dry_run,
    )


def extract_rootfs(tarball: Path, mountpoint: Path, *, dry_run: bool = False) -> None:
    # No -P: strip any leading slashes so nothing can escape the mountpoint.
    run_sudo(
        [
            "tar",
            "-x",
            "--acls",
            "--xattrs",
            "--same-owner",
            "--same-permissions",
            "--numeric-owner",
            "--sparse",
            "-f",
            str(tarball),
            "-C",
            str(mountpoint),
        ],
        dry_run=dry_run,
    )


def extract_modules(tarball: Path, mountpoint: Path, *, dry_run: bool = False) -> None:
    run_sudo(["tar", "-xf", str(tarball), "-C", str(mountpoint)], dry_run=dry_run)


def ensure_dir(mountpoint: Path, relative: str, *, mode: int = 0o755, dry_run: bool = False) -> None:
    target = mountpoint / relative.lstrip("/")
    if os.path.lexists(target):
        # Already present, or a runtime symlink like /var/service whose target
        # only exists on a live system. Do not fail in that case.
        return
    run_sudo(["mkdir", "-p", "-m", oct(mode)[2:], str(target)], dry_run=dry_run)


def install_file(
    mountpoint: Path,
    relative: str,
    source: Path,
    *,
    mode: int = 0o644,
    dry_run: bool = False,
) -> None:
    target = mountpoint / relative.lstrip("/")
    # No -o/-g: the process runs as root, and chown is not supported on FAT32.
    run_sudo(
        ["install", "-D", "-m", oct(mode)[2:], str(source), str(target)],
        dry_run=dry_run,
    )


def write_file(
    mountpoint: Path,
    relative: str,
    content: str,
    *,
    mode: int = 0o644,
    dry_run: bool = False,
) -> None:
    staging = make_temp_dir("pm3ds-file-")
    scratch = staging / "payload"
    scratch.write_text(content, encoding="utf-8")
    os.chmod(scratch, mode)
    try:
        install_file(mountpoint, relative, scratch, mode=mode, dry_run=dry_run)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def read_file(mountpoint: Path, relative: str, *, dry_run: bool = False) -> str:
    if dry_run:
        print(f"  [dry-run] read {mountpoint / relative.lstrip('/')}")
        return ""
    proc = run_sudo(["cat", str(mountpoint / relative.lstrip("/"))], capture=True, check=False)
    if proc.returncode != 0:
        return ""
    return proc.stdout


def exists(mountpoint: Path, relative: str) -> bool:
    return (mountpoint / relative.lstrip("/")).exists()


def symlink(mountpoint: Path, target: str, relative: str, *, dry_run: bool = False) -> None:
    link = mountpoint / relative.lstrip("/")
    run_sudo(["ln", "-sfn", target, str(link)], dry_run=dry_run)


def sync(*, dry_run: bool = False) -> None:
    run_sudo(["sync"], dry_run=dry_run)


def require_payload(mountpoint: Path, relative: str) -> Path:
    path = mountpoint / relative.lstrip("/")
    if not path.exists():
        raise PMError(
            f"The 3DS-Linux SD files do not contain {relative}. "
            "The upstream archive layout may have changed; check https://3dslinux.org."
        )
    return path
