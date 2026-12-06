"""Install Void ARMv6 packages without qemu.

The 3DS root filesystem is ARMv6 and most PCs cannot execute ARM binaries, so
``xbps-install`` cannot run inside a plain chroot. Void ``.xbps`` packages are
just tar archives, though: this module resolves the dependency closure from the
official ``armv6l`` repository and unpacks it straight into the mounted rootfs.
That is what lets the desktop profile work out of the box, with no qemu and no
network access on the 3DS itself.

Xbps bookkeeping is recreated too: each package's ``props.plist`` becomes its
pkgdb entry, ``files.plist`` is copied to ``/var/db/xbps``, and alternatives
(``/usr/bin/lua`` and friends) get their symlinks created. That keeps a future
``xbps-install``/``xbps-remove`` on the console consistent.
"""

from __future__ import annotations

import hashlib
import os
import plistlib
import posixpath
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

# ``.xbps`` archives carry these two metadata members next to the payload.
_META_MEMBERS = ("./props.plist", "./files.plist")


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


def _read_text(mountpoint: Path, relative: str, *, use_sudo: bool) -> str:
    if use_sudo:
        return rootfs.read_file(mountpoint, relative)
    try:
        return (mountpoint / relative.lstrip("/")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _write_text(
    mountpoint: Path, relative: str, content: str, *, mode: int = 0o644, use_sudo: bool
) -> None:
    if use_sudo:
        rootfs.write_file(mountpoint, relative, content, mode=mode)
        return
    target = mountpoint / relative.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    os.chmod(target, mode)


def _symlink(mountpoint: Path, target: str, relative: str, *, use_sudo: bool) -> None:
    if use_sudo:
        rootfs.symlink(mountpoint, target, relative)
        return
    link = mountpoint / relative.lstrip("/")
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        link.unlink()
    os.symlink(target, link)


def _installed(mountpoint: Path, *, use_sudo: bool) -> dict[str, dict]:
    raw = _read_text(mountpoint, "var/db/xbps/pkgdb-0.38.plist", use_sudo=use_sudo)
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


def _read_metadata(archive: Path) -> tuple[dict, bytes]:
    """Read props.plist and files.plist from a .xbps archive.

    Python's tarfile cannot read zstd archives before 3.14, so use the system
    tar to pull just these two members into a temporary directory.
    """
    work = make_temp_dir("pm3ds-xbps-meta-")
    try:
        proc = run(
            ["tar", "--zstd", "-xf", str(archive), "-C", str(work), *_META_MEMBERS],
            check=False,
            capture=True,
        )
        if proc.returncode != 0:
            alt = tuple(member.lstrip("./") for member in _META_MEMBERS)
            proc = run(
                ["tar", "--zstd", "-xf", str(archive), "-C", str(work), *alt],
                check=False,
                capture=True,
            )
        props_path = work / "props.plist"
        if proc.returncode != 0 or not props_path.exists():
            raise PMError(f"{archive.name} has no readable props.plist.")
        files_path = work / "files.plist"
        props = plistlib.loads(props_path.read_bytes())
        files = files_path.read_bytes() if files_path.exists() else b""
        if not isinstance(props, dict) or not props.get("pkgname"):
            raise PMError(f"{archive.name} has invalid package metadata.")
        return props, files
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _install_alternatives(
    mountpoint: Path,
    pkgname: str,
    groups: dict,
    registry: dict,
    *,
    use_sudo: bool,
) -> None:
    """Mimic xbps' alternatives handling (usually only lua54 needs it)."""
    for group, entries in groups.items():
        current = registry.get(group)
        if isinstance(current, list) and current:
            continue  # another package already owns this group
        registry[group] = [pkgname]
        for entry in entries or []:
            link, separator, target = str(entry).partition(":")
            if not separator:
                continue
            if link.startswith("/"):
                link_rel = link.lstrip("/")
            else:
                link_rel = posixpath.join(posixpath.dirname(target.lstrip("/")), link)
            if target.startswith("/"):
                relative = posixpath.relpath(target.lstrip("/"), posixpath.dirname(link_rel) or ".")
            else:
                relative = target
            _symlink(mountpoint, relative, link_rel, use_sudo=use_sudo)


def _update_pkgdb(
    mountpoint: Path,
    records: list[tuple[dict, bytes, dict]],
    *,
    use_sudo: bool,
) -> None:
    raw = _read_text(mountpoint, "var/db/xbps/pkgdb-0.38.plist", use_sudo=use_sudo)
    try:
        data = plistlib.loads(raw.encode("utf-8")) if raw else {}
    except Exception:  # noqa: BLE001
        data = {}
    if not isinstance(data, dict):
        data = {}
    alternatives = data.setdefault("_XBPS_ALTERNATIVES_", {})
    if not isinstance(alternatives, dict):
        alternatives = {}
        data["_XBPS_ALTERNATIVES_"] = alternatives
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    for props, files, meta in records:
        name = str(props["pkgname"])
        entry = dict(props)
        entry.pop("pkgname", None)
        entry.pop("version", None)
        entry["repository"] = REPO_URL
        entry["install-date"] = stamp
        entry["automatic-install"] = False
        entry["state"] = "installed"
        if meta.get("filename-sha256"):
            entry["filename-sha256"] = meta["filename-sha256"]
        if meta.get("filename-size"):
            entry["filename-size"] = meta["filename-size"]
        if files:
            _write_text(
                mountpoint,
                f"var/db/xbps/.{name}-files.plist",
                files.decode("utf-8"),
                mode=0o644,
                use_sudo=use_sudo,
            )
            entry["metafile-sha256"] = hashlib.sha256(files).hexdigest()
        groups = props.get("alternatives")
        if isinstance(groups, dict) and groups:
            _install_alternatives(mountpoint, name, groups, alternatives, use_sudo=use_sudo)
        data[name] = entry
    payload = plistlib.dumps(data, fmt=plistlib.FMT_XML)
    _write_text(
        mountpoint,
        "var/db/xbps/pkgdb-0.38.plist",
        payload.decode("utf-8"),
        mode=0o644,
        use_sudo=use_sudo,
    )


def install_into(
    mountpoint: Path,
    packages: list[str],
    *,
    index: dict[str, dict] | None = None,
    use_sudo: bool = True,
) -> list[str]:
    """Unpack ``packages`` and dependencies into an already mounted rootfs.

    This is the device-independent core, which also makes it testable against
    an extracted rootfs without root privileges.
    """
    if not packages:
        return []
    index = index if index is not None else _load_index()
    installed = _installed(mountpoint, use_sudo=use_sudo)
    order, missing = resolve(index, installed, packages)
    if missing:
        print("  Unresolved virtual dependencies (ignored): " + ", ".join(missing))
    if not order:
        print("  Everything requested is already installed.")
        return []

    total = sum(index[name].get("filename-size", 0) for name in order)
    print(f"  Installing {len(order)} packages ({total / 1024 / 1024:.1f} MiB download)")
    extract = run_sudo if use_sudo else run
    failed: list[str] = []
    records: list[tuple[dict, bytes, dict]] = []
    for name in order:
        meta = index[name]
        pkgver = meta.get("pkgver") or name
        archive = cache_dir() / f"{pkgver}.armv6l.xbps"
        try:
            _fetch(f"{REPO_URL}/{archive.name}", archive)
            _verify(archive, meta)
            props, files = _read_metadata(archive)
            extract(
                [
                    "tar",
                    "--zstd",
                    "--xattrs",
                    "--acls",
                    "-xpf",
                    str(archive),
                    "-C",
                    str(mountpoint),
                    "--exclude=./props.plist",
                    "--exclude=./files.plist",
                ],
                check=True,
            )
        except PMError as exc:
            print(f"  ! {name}: {exc}")
            failed.append(name)
            continue
        records.append((props, files, meta))
        if len(records) % 10 == 0:
            print(f"    {len(records)}/{len(order)} packages...")

    _update_pkgdb(mountpoint, records, use_sudo=use_sudo)
    return failed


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
    if dry_run:
        print(f"  [dry-run] resolve {' '.join(packages)} against {REPODATA_URL}")
        return []
    ensure_sudo()
    index = _load_index()
    with rootfs.mounted(rootfs_device) as mountpoint:
        failed = install_into(mountpoint, packages, index=index, use_sudo=True)
        rootfs.sync()
        return failed
