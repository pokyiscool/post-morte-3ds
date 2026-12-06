"""WiFi firmware: stage the GodMode9 script and import the extracted blob."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import nwm, rootfs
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


def _run_external(
    wifi_app: Path, extractor: Path, workdir: Path
) -> Path:
    """Fallback to an upstream extractor script if the user supplied one."""
    script = workdir / "extract_wifi.py"
    shutil.copy2(extractor, script)
    app_path = str(wifi_app.resolve())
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
            "Check the path to the firmware dump."
        )
    return blob


def build_blob(
    wifi_app: Path, extractor: Path | None, workdir: Path
) -> tuple[Path, dict]:
    """Return the AR6014 container path plus a short description of the input."""
    data = wifi_app.read_bytes()
    if nwm.is_container(data):
        return wifi_app, {"kind": "AR6014FW container"}
    try:
        container, info = nwm.build_container(data)
    except PMError:
        if extractor is not None and extractor.exists():
            return _run_external(wifi_app, extractor, workdir), {"kind": "upstream extractor"}
        raise
    blob = workdir / "fw-ar6014.bin"
    blob.write_bytes(container)
    info = dict(info, kind="NWM .code")
    return blob, info


def extract_and_install(
    rootfs_device: str,
    wifi_app: Path,
    extractor: Path | None = None,
    *,
    dry_run: bool = False,
) -> dict:
    """Build fw-ar6014.bin from the console dump, then place it in the rootfs."""
    if not dry_run and not wifi_app.exists():
        raise PMError(f"WiFi firmware dump not found: {wifi_app}")

    workdir = make_temp_dir("pm3ds-wifi-")
    info: dict = {}
    try:
        blob: Path | None = None
        if not dry_run:
            blob, info = build_blob(wifi_app, extractor, workdir)
        with rootfs.mounted(rootfs_device, dry_run=dry_run) as mountpoint:
            if dry_run:
                print(f"  [dry-run] install <blob> -> {rootfs_device}:{FIRMWARE_REL}")
            else:
                assert blob is not None
                rootfs.ensure_dir(mountpoint, FIRMWARE_REL.rsplit("/", 1)[0], dry_run=dry_run)
                rootfs.install_file(mountpoint, FIRMWARE_REL, blob, dry_run=dry_run)
                rootfs.sync(dry_run=dry_run)
        return info
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
