from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from pm3ds import extras
from pm3ds.customize import package_list
from pm3ds.util import PMError


def test_dvorak_maps_to_us_variant() -> None:
    assert extras._xkb("dvorak") == ("us", "dvorak")


def test_plain_layout_passes_through() -> None:
    assert extras._xkb("fr") == ("fr", None)


def test_keyboard_xml_is_well_formed() -> None:
    root = ET.fromstring(extras.KEYBOARD_XML)
    assert root.tag == "keyboard"
    keys = root.findall(".//key")
    assert len(keys) >= 40
    displays = {key.find("default").get("display") for key in keys}
    assert "q" in displays
    assert "Space" in displays
    assert "Shift" in displays
    assert "Bksp" in displays
    assert "Enter" in displays


def test_keyboard_uses_supported_matchbox_actions() -> None:
    root = ET.fromstring(extras.KEYBOARD_XML)
    actions = {node.get("action") for node in root.findall(".//default")}
    assert "backspace" in actions
    assert "return" in actions
    assert "modifier:shift" in actions


def test_keyboard_launcher_loads_custom_layout() -> None:
    assert "MB_KBD_CONFIG" in extras.KEYBOARD_LAUNCHER
    assert " -f " not in extras.KEYBOARD_LAUNCHER


def test_download_urls_include_github_fallback() -> None:
    from pm3ds import downloads

    urls = downloads._urls_for(downloads.ROOTFS)
    assert urls[0].startswith(downloads.BASE_URL)
    assert any(url.startswith(downloads.LFS_BASE) for url in urls)
    assert downloads._urls_for(downloads.LUMA3DS_ZIP) == [downloads.LUMA3DS_URL]


def test_motd_mentions_helpers() -> None:
    assert "pm3ds-status" in extras.MOTD
    assert "pm3ds-provision" in extras.MOTD
    assert "hold Y" in extras.MOTD


def test_wifi_wizard_reports_missing_driver_honestly() -> None:
    assert "ath6kl_sdio" in extras.WIFI_SCRIPT
    assert "HONEST RESULT" in extras.WIFI_SCRIPT
    assert "wifi_fw.code" in extras.WIFI_SCRIPT
    assert "cannot fix that" in extras.WIFI_SCRIPT


def test_package_sets_include_essentials() -> None:
    minimal = package_list("minimal")
    assert "nano" in minimal and "curl" in minimal
    desktop = package_list("desktop")
    assert "xorg-minimal" in desktop
    assert "xf86-video-fbdev" in desktop
    assert "jwm" in desktop
    assert "xterm" in desktop
    assert "onboard" in desktop  # X11 on-screen keyboard
    # These are not in the Void ARMv6 repository and must not be required.
    assert "matchbox-keyboard" not in desktop
    assert "xvkbd" not in desktop


def test_package_list_adds_extras_once() -> None:
    packages = package_list("minimal", "htop, neofetch nano")
    assert packages.count("htop") == 1
    assert packages.count("nano") == 1
    assert "neofetch" in packages


def test_invalid_package_name_is_rejected() -> None:
    with pytest.raises(PMError):
        package_list("minimal", "evil;rm -rf /")


def test_invalid_keymap_is_rejected() -> None:
    with pytest.raises(PMError):
        extras._xkb("us;rm -rf /")
