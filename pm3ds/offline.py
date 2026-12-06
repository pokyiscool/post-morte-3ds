"""Install Void ARMv6 packages without qemu.

The 3DS root filesystem is ARMv6 and most PCs cannot execute ARM binaries, so
``xbps-install`` cannot run inside a plain chroot. Void ``.xbps`` packages are
just tar archives, though: this module resolves the dependency closure from the
official ``armv6l`` repository and unpacks it straight into the mounted rootfs.
That is what lets the desktop profile work out of the box, with no qemu and no
network access on the 3DS itself.
"""

from __future__ import annotations

import hashlib
import plistlib
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import downloads, rootfs
from .util import PMError, ensure_sudo, make_temp_dir, run, run_sudo

REPO_URL = "https://repo-default.voidlinux.org/current"
REPODATA = "armv6l-repodata"
REPODATA_URL = f"{REPO_URL}/{REPODATA}"

REPO_CACHE = "xbps"

# Dependency strings such as ``libsharpyuv-1.6.0_3`` are exact-version
# dependencies; strip the trailing version to get the package name.
_EXACT_NAME = re.compile(r"^(.+)-\d[\w.]*_\d+$")


def cache_dir() -> Path:
    target = downloads.cache_dir() / REPO_CACHE
    target.mkdir(parents=True, exist_ok=True)
    return target


def _fetch(url: str, dest: Path, *, dry_run: bool = False) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if dry_run:
        return dest
    print(f"  Downloading {url}")
    return downloads._download(url, dest)


def _load_index(*, dry_run: bool = False) -> dict[str, dict]:
    archive = cache_dir() / REPODATA
    _fetch(REPODATA_URL, archive, dry_run=dry_run)
    if dry_run:
        return {}
    work = make_temp_dir("pm3ds-repodata-")
    try:
        proc = run(["tar", "--zstd", "-xf", str(archive), "-C", str(work)], check=False, capture=True)
        if proc.returncode != 0:
            if not shutil.which("zstd"):
                raise PMError("Cannot unpack the Void package index (install zstd or a newer tar).")
            run(["sh", "-c", f"zstd -dc {str(archive)!r} | tar -xf - -C {str(work)!r}"])
        index_path = work / "index.plist"
        if not index_path.exists():
            raise PMError("The Void package index did not contain index.plist.")
        with open(index_path, "rb") as handle:
            return plistlib.load(handle)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _installed(index_root: Path) -> dict[str, dict]:
    raw = rootfs.read_file(index_root, "var/db/xbps/pkgdb-0.38.plist")
    if not raw:
        return {}
    try:
        data = plistlib.loads(raw.encode("utf-8"))
    except Exception:  # noqa: BLE001 - a broken pkgdb should not abort the install
        return {}
    return {key: value for key, value in data.items() if isinstance(value, dict)}


def _providers(index: dict[str, dict]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for name, meta in index.items():
        for provided in meta.get("provides") or []:
            mapping.setdefault(str(provided), name)
    return mapping


def _provider(dep: str, index: dict[str, dict], provided: dict[str, str]) -> str | None:
    name = re.split(r"[<>=]", dep, maxsplit=1)[0]
    if name in index:
        return name
    if dep in provided:
        return provided[dep]
    if name.startswith(("cmd:", "so:", "pc:", "virtual:")):
        for provided_name, provider in provided.items():
            if provided_name == dep or provided_name.startswith(dep + "-"):
                return provider
        return None
    # Virtual names such as libGL are advertised as "libGL-7.11_1".
    for provided_name, provider in provided.items():
        if provided_name.startswith(name + "-"):
            return provider
    match = _EXACT_NAME.match(name)
    if match and match.group(1) in index:
        return match.group(1)
    return None


def resolve(
    index: dict[str, dict], installed: dict[str, dict], roots: list[str]
) -> tuple[list[str], list[str]]:
    """Return (packages in dependency order, unresolved dependencies)."""
    provided = _providers(index)
    seen: set[str] = set()
    order: list[str] = []
    missing: list[str] = []

    def visit(dep: str) -> None:
        target = _provider(dep, index, provided)
        if target is None:
            missing.append(re.split(r"[<>=]", dep, maxsplit=1)[0])
            return
        if target in seen:
            return
        seen.add(target)
        if target not in installed:
            for child in index[target].get("run_depends") or []:
                visit(child)
        if target not in installed:
            order.append(target)

    for root in roots:
        visit(root)
    return order, sorted(set(missing))


def _verify(path: Path, meta: dict) -> None:
    expected = meta.get("filename-sha256")
    if not expected:
        return
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        path.unlink(missing_ok=True)
        raise PMError(f"Checksum mismatch for {path.name}; deleted the download and stopped.")


def _update_pkgdb(mountpoint: Path, index: dict[str, dict], names: list[str], *, dry_run: bool) -> None:
    raw = rootfs.read_file(mountpoint, "var/db/xbps/pkgdb-0.38.plist")
    try:
        data = plistlib.loads(raw.encode("utf-8")) if raw else {}
    except Exception:  # noqa: BLE001
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("_XBPS_ALTERNATIVES_", {})
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for name in names:
        entry = dict(index[name])
        entry["install-date"] = stamp
        entry["automatic-install"] = False
        entry["repository"] = REPO_URL
        data[name] = entry
    payload = plistlib.dumps(data, fmt=plistlib.FMT_XML)
    rootfs.write_file(
        mountpoint,
        "var/db/xbps/pkgdb-0.38.plist",
        payload.decode("utf-8"),
        mode=0o644,
        dry_run=dry_run,
    )


def install_packages(
    rootfs_device: str,
    packages: list[str],
    *,
    update: bool = False,
    dry_run: bool = False,
) -> list[str]:
    """Unpack ``packages`` and their dependencies into an ext4 rootfs.

    Returns the names of packages that could not be installed. ``update`` is
    accepted for API symmetry with the qemu path; this method always uses the
    current repository metadata.
    """
    del update
    if not packages:
        return []
    if not dry_run:
        ensure_sudo()

    index = _load_index(dry_run=dry_run)
    if dry_run:
        print(f"  [dry-run] resolve {' '.join(packages)} against {REPODATA_URL}")
        return []

    with rootfs.mounted(rootfs_device, dry_run=dry_run) as mountpoint:
        installed = _installed(mountpoint)
        order, missing = resolve(index, installed, packages)
        if missing:
            print("  Unresolved virtual dependencies (ignored): " + ", ".join(missing))
        if not order:
            print("  Everything requested is already installed.")
            return []

        total = sum(index[name].get("filename-size", 0) for name in order)
        print(f"  Installing {len(order)} packages ({total / 1024 / 1024:.1f} MiB download)")
        failed: list[str] = []
        done: list[str] = []
        for name in order:
            meta = index[name]
            pkgver = meta.get("pkgver") or name
            archive = cache_dir() / f"{pkgver}.armv6l.xbps"
            try:
                _fetch(f"{REPO_URL}/{archive.name}", archive)
                _verify(archive, meta)
                run_sudo(
                    [
                        "tar",
                        "--zstd",
                        "--xattrs",
                        "--acls",
                        "-xpf",
                        str(archive),
                        "-C",
                        str(mountpoint),
                    ],
                    check=True,
                )
            except PMError as exc:
                print(f"  ! {name}: {exc}")
                failed.append(name)
                continue
            done.append(name)
            if len(done) % 10 == 0:
                print(f"    {len(done)}/{len(order)} packages...")

        _update_pkgdb(mountpoint, index, done, dry_run=dry_run)
        rootfs.sync(dry_run=dry_run)
        return failed
