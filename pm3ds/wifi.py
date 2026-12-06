"""WiFi firmware: stage the GodMode9 script and import the extracted blob."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import rootfs
from .util import PMError, make_temp_dir, run

FIRMWARE_REL = "usr/lib/firmware/ath6k/AR6014/hw1.0/fw-ar6014.bin"
GM9_REL = "gm9/scripts/wifi_fw.gm9"


def stage_gm9(fat_device: str, gm9_script: Path, *, dry_run: bool = False) -> None:
    with rootfs.mounted(fat_device, dry_run=dry_run) as mountpoint:
        rootfs.ensure_dir(mountpoint, "gm9/scripts", dry_run=dry_run)
        rootfs.install_file(mountpoint, GM9_REL, gm9_script, dry_run=dry_run)
        rootfs.sync(dry_run=dry_run)


def _find_blob(search_roots: list[Path]) -> Path | None:
    for root in search_roots:
        if not root.exists():
            continue
        for candidate in root.rglob("fw-ar6014.bin"):
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
    return None


def extract_and_install(
    rootfs_device: str,
    wifi_app: Path,
    extractor: Path,
    *,
    dry_run: bool = False,
) -> None:
    """Run the upstream extractor, then place fw-ar6014.bin into the rootfs."""
    if not dry_run:
        if not wifi_app.exists():
            raise PMError(f"WiFi firmware dump not found: {wifi_app}")
        if not extractor.exists():
            raise PMError(
                f"Extractor script not found: {extractor}. "
                "Download it from https://3dslinux.org/files/extract_wifi.py"
            )

    workdir = make_temp_dir("pm3ds-wifi-")
    blob: Path | None = None
    try:
        if not dry_run:
            script = workdir / "extract_wifi.py"
            shutil.copy2(extractor, script)
            app_path = str(wifi_app.resolve())
            # The upstream script reads either argv[1] or an interactive prompt;
            # supply both so either interface works.
            proc = run(
                ["python3", str(script), app_path],
                cwd=workdir,
                input=app_path + "\n",
                check=False,
                capture=True,
            )
            if proc.returncode != 0:
                raise PMError(
                    "The WiFi extractor failed.\n" + (proc.stderr or proc.stdout or "").strip()
                )
            blob = _find_blob([workdir, wifi_app.parent])
            if blob is None:
                raise PMError(
                    "The extractor ran but did not produce fw-ar6014.bin. "
                    "Check the path to wifi_fw.app."
                )
        with rootfs.mounted(rootfs_device, dry_run=dry_run) as mountpoint:
            if dry_run:
                print(f"  [dry-run] install <blob> -> {rootfs_device}:{FIRMWARE_REL}")
            else:
                assert blob is not None
                rootfs.ensure_dir(mountpoint, FIRMWARE_REL.rsplit("/", 1)[0], dry_run=dry_run)
                rootfs.install_file(mountpoint, FIRMWARE_REL, blob, dry_run=dry_run)
                rootfs.sync(dry_run=dry_run)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
