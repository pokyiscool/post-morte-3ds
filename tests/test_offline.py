from __future__ import annotations

import hashlib
import os
import plistlib

from pm3ds import offline


def test_resolve_orders_dependencies_and_skips_installed() -> None:
    index = {
        "app": {
            "pkgver": "app-1.0_1",
            "run_depends": ["lib>=2.0_1", "xserver-abi-video-25_1", "libsharpyuv-1.6.0_3"],
        },
        "lib": {"pkgver": "lib-2.0_1", "run_depends": []},
        "xorg-server": {
            "pkgver": "xorg-server-21.1_1",
            "provides": ["xserver-abi-video-25_1"],
            "run_depends": ["lib>=2.0_1"],
        },
        "libsharpyuv": {"pkgver": "libsharpyuv-1.6.0_3", "run_depends": []},
    }
    installed = {"lib": {"pkgver": "lib-2.0_1"}}

    order, missing = offline.resolve(index, installed, ["app"])

    assert not missing
    assert "lib" not in order  # already in the rootfs
    assert order.index("xorg-server") < order.index("app")
    assert order.index("libsharpyuv") < order.index("app")


def test_resolve_reports_unknown_dependency() -> None:
    index = {"app": {"pkgver": "app-1.0_1", "run_depends": ["does-not-exist>=1"]}}
    order, missing = offline.resolve(index, {}, ["app"])
    assert order == ["app"]
    assert missing == ["does-not-exist"]


def test_resolve_versioned_virtual_provide() -> None:
    # Void advertises libGL as "libGL-7.11_1"; xorg-server depends on libGL>=7.11_1.
    index = {
        "libglvnd": {
            "pkgver": "libglvnd-1.7.0_1",
            "provides": ["libGL-7.11_1"],
            "run_depends": [],
        }
    }
    order, missing = offline.resolve(index, {}, ["libGL>=7.11_1"])
    assert order == ["libglvnd"]
    assert not missing


def test_update_pkgdb_writes_xbps_metadata(tmp_path) -> None:
    props = {
        "pkgname": "lua54",
        "pkgver": "lua54-5.4.9_1",
        "architecture": "armv6l",
        "version": "5.4.9_1",
        "run_depends": [],
        "alternatives": {"lua": ["lua:/usr/bin/lua5.4"]},
    }
    files = plistlib.dumps({"files": [], "links": [], "dirs": []}, fmt=plistlib.FMT_XML)
    meta = {"filename-sha256": "deadbeef", "filename-size": 1234}

    offline._update_pkgdb(tmp_path, [(props, files, meta)], use_sudo=False)

    db = plistlib.loads((tmp_path / "var/db/xbps/pkgdb-0.38.plist").read_bytes())
    entry = db["lua54"]
    assert entry["state"] == "installed"
    assert entry["pkgver"] == "lua54-5.4.9_1"
    assert "pkgname" not in entry and "version" not in entry
    assert entry["metafile-sha256"] == hashlib.sha256(files).hexdigest()
    assert (tmp_path / "var/db/xbps/.lua54-files.plist").read_bytes() == files
    assert db["_XBPS_ALTERNATIVES_"]["lua"] == ["lua54"]

    link = tmp_path / "usr/bin/lua"
    assert link.is_symlink()
    assert os.readlink(link) == "lua5.4"
