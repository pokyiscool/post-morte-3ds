"""Fetch the official 3DS-Linux images, with resume support and a local cache."""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .util import PMError, have, human_bytes, run

BASE_URL = os.environ.get("PM3DS_MIRROR", "https://3dslinux.org/files").rstrip("/")
# The official site is sometimes unreachable; the project's GitHub LFS mirror
# carries byte-identical copies of the same archives.
LFS_BASE = os.environ.get(
    "PM3DS_LFS_MIRROR",
    "https://media.githubusercontent.com/media/Peugeot205GTI/3ds-linux-web/main/files",
).rstrip("/")

ROOTFS = "rootfs.tar.gz"
SD_FILES = "sd_files.tar.gz"
MODULES = "modules.tar"
WIFI_GM9 = "wifi_fw.gm9"
WIFI_EXTRACTOR = "extract_wifi.py"
BOOT_FIRM = "boot.firm"

LUMA3DS_VERSION = "v13.5"
LUMA3DS_ZIP = f"Luma3DS{LUMA3DS_VERSION}.zip"
LUMA3DS_URL = (
    f"https://github.com/LumaTeam/Luma3DS/releases/download/{LUMA3DS_VERSION}/{LUMA3DS_ZIP}"
)

ALL_FILES = (ROOTFS, SD_FILES, MODULES, WIFI_GM9, WIFI_EXTRACTOR)

# Small helper scripts ship with the installer instead of being downloaded:
# the upstream site only publishes rootfs.tar.gz and sd_files.tar.gz.
DATA_DIR = Path(__file__).with_name("data")

# Fixed boot artifacts that ship with the installer. The upstream sd_files
# archive still contains the old kernel, whose loader downclocked the New 3DS
# to 268 MHz, and the old loader. Overlaying these keeps a fresh install on the
# known-good 7.2.0 kernel (uncached DMA bounce buffers + KTR clock fix) and the
# 804 MHz loader.
BOOT_DIR = DATA_DIR / "boot"
BOOT_ASSETS = (
    ("zImage", "linux/zImage"),
    ("nintendo3ds_ctr.dtb", "linux/nintendo3ds_ctr.dtb"),
    ("nintendo3ds_ktr.dtb", "linux/nintendo3ds_ktr.dtb"),
    ("y_firm_linux_loader.firm", "luma/payloads/y_firm_linux_loader.firm"),
)
FIXED_MODULES = DATA_DIR / "modules-7.2.0.tar.gz"


def bundled(name: str) -> Path:
    """Return a helper script that ships inside the package (or a cache path)."""
    packaged = DATA_DIR / name
    if packaged.exists():
        return packaged
    return cache_dir() / name


@dataclass
class Images:
    rootfs: Path
    sd_files: Path
    modules: Path
    wifi_gm9: Path
    wifi_extractor: Path
    luma: Path


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    target = Path(base) / "post-morte-3ds" / "images"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _download(url: str, dest: Path) -> Path:
    part = dest.with_name(dest.name + ".part")
    if have("curl"):
        cmd = ["curl", "-fL", "--retry", "3", "--retry-delay", "2", "--connect-timeout", "20"]
        if part.exists() and part.stat().st_size > 0:
            cmd += ["-C", "-"]
        cmd += ["-o", str(part), url]
        run(cmd)
    else:
        resumed = part.stat().st_size if part.exists() else 0
        request = urllib.request.Request(url)
        if resumed:
            request.add_header("Range", f"bytes={resumed}-")
        try:
            with urllib.request.urlopen(request, timeout=60) as response, open(part, "ab" if resumed else "wb") as handle:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    handle.write(chunk)
        except urllib.error.URLError as exc:
            raise PMError(f"Download failed for {url}: {exc}") from exc
    if not part.exists() or part.stat().st_size == 0:
        raise PMError(f"Download produced an empty file: {url}")
    part.replace(dest)
    return dest


def _urls_for(name: str) -> list[str]:
    if name == LUMA3DS_ZIP:
        return [LUMA3DS_URL]
    urls = [f"{BASE_URL}/{name}"]
    if LFS_BASE not in urls:
        urls.append(f"{LFS_BASE}/{name}")
    return urls


def ensure_file(name: str, *, force: bool = False, dry_run: bool = False) -> Path:
    dest = cache_dir() / name
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return dest
    if dry_run:
        return dest
    errors: list[str] = []
    for url in _urls_for(name):
        print(f"  Downloading {url}")
        try:
            result = _download(url, dest)
        except PMError as exc:
            errors.append(str(exc))
            # Never resume a different mirror over a stale .part file.
            dest.with_name(dest.name + ".part").unlink(missing_ok=True)
            continue
        print(f"  Got {name} ({human_bytes(result.stat().st_size)})")
        return result
    raise PMError("Could not download " + name + ":\n  " + "\n  ".join(errors))


def ensure_luma(*, force: bool = False, dry_run: bool = False) -> Path:
    """Download Luma3DS and extract boot.firm from the release zip.

    The SD files archive only contains the Linux payload, not Luma3DS itself.
    Because the installer repartitions and formats the FAT partition, it has to
    put a boot.firm back or the console will not start the Y payload.
    """
    boot = cache_dir() / BOOT_FIRM
    if boot.exists() and boot.stat().st_size > 0 and not force:
        return boot
    archive = ensure_file(LUMA3DS_ZIP, force=force, dry_run=dry_run)
    if dry_run:
        return boot
    import zipfile

    try:
        with zipfile.ZipFile(archive) as bundle:
            member = next(
                (name for name in bundle.namelist() if name.split("/")[-1] == BOOT_FIRM),
                None,
            )
            if member is None:
                raise PMError(f"{archive.name} does not contain {BOOT_FIRM}.")
            boot.write_bytes(bundle.read(member))
    except zipfile.BadZipFile as exc:
        archive.unlink(missing_ok=True)
        raise PMError(f"Luma3DS download is not a valid zip: {exc}") from exc
    print(f"  Got Luma3DS {LUMA3DS_VERSION} boot.firm")
    return boot


def resolve_images(
    *,
    image_dir: str | None = None,
    no_download: bool = False,
    force: bool = False,
    dry_run: bool = False,
    need_modules: bool = False,
    need_gm9: bool = False,
    need_extractor: bool = False,
) -> Images:
    # need_gm9 / need_extractor are accepted for backwards compatibility, but
    # those helpers now ship with the package rather than on the mirror.
    required = [ROOTFS, SD_FILES]
    wanted = required + ([MODULES] if need_modules else [])

    if image_dir:
        base = Path(image_dir).expanduser().resolve()
        missing = [name for name in required if not (base / name).exists()]
        if need_modules and not (base / MODULES).exists():
            missing.append(MODULES)
        if missing and not dry_run:
            raise PMError(
                f"{base} is missing: {', '.join(missing)}. "
                "Download them from https://3dslinux.org/downloads"
            )
        luma = base / BOOT_FIRM
        if not luma.exists() and not dry_run:
            if no_download:
                raise PMError(
                    f"{base} has no {BOOT_FIRM} and --no-download was given. "
                    f"Place Luma3DS's boot.firm there or drop --no-download."
                )
            luma = ensure_luma(dry_run=dry_run)
        gm9 = base / WIFI_GM9
        extractor = base / WIFI_EXTRACTOR
        return Images(
            rootfs=base / ROOTFS,
            sd_files=base / SD_FILES,
            modules=base / MODULES,
            wifi_gm9=gm9 if gm9.exists() else bundled(WIFI_GM9),
            wifi_extractor=extractor if extractor.exists() else bundled(WIFI_EXTRACTOR),
            luma=luma,
        )

    paths: dict[str, Path] = {}
    for name in ALL_FILES:
        cached = cache_dir() / name
        required_now = name in wanted
        if cached.exists() and cached.stat().st_size > 0:
            paths[name] = cached
            continue
        if not required_now:
            paths[name] = cached
            continue
        if no_download:
            raise PMError(
                f"{cached} is not cached and --no-download was given. "
                "Run once with network access or pass --image-dir."
            )
        if dry_run:
            paths[name] = cached
            continue
        paths[name] = ensure_file(name, force=force, dry_run=dry_run)

    boot = cache_dir() / BOOT_FIRM
    if dry_run:
        pass
    elif no_download and not boot.exists():
        raise PMError(
            f"{boot} is not cached and --no-download was given. "
            "Run once with network access or pass --image-dir with boot.firm."
        )
    else:
        boot = ensure_luma(force=force, dry_run=dry_run)

    helper_gm9 = paths.get(WIFI_GM9, bundled(WIFI_GM9))
    helper_extractor = paths.get(WIFI_EXTRACTOR, bundled(WIFI_EXTRACTOR))
    return Images(
        rootfs=paths[ROOTFS],
        sd_files=paths[SD_FILES],
        modules=paths[MODULES],
        wifi_gm9=helper_gm9 if helper_gm9.exists() else bundled(WIFI_GM9),
        wifi_extractor=(
            helper_extractor if helper_extractor.exists() else bundled(WIFI_EXTRACTOR)
        ),
        luma=boot,
    )
