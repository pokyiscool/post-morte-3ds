from __future__ import annotations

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
