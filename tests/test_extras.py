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


def test_xinitrc_starts_the_desktop_session() -> None:
    script = extras.XINITRC_TEMPLATE.format(layout="us", variant="")
    assert "exec /usr/local/bin/pm3ds-session" in script
    assert "XKB_DEFAULT_LAYOUT=\"us\"" in script


def test_keyboard_wrapper_toggles_the_panel() -> None:
    assert "pm3ds-keyboard-panel" in extras.KEYBOARD_WRAPPER
    assert "--toggle" in extras.KEYBOARD_WRAPPER


def _unqualified(xml: str) -> ET.Element:
    import re

    return ET.fromstring(re.sub(r'\s+xmlns(?:\:[A-Za-z0-9]+)?="[^"]*"', "", xml))


def test_openbox_config_is_well_formed() -> None:
    root = _unqualified(extras.OPENBOX_RC)
    assert root.tag == "openbox_config"
    names = {node.get("key") for node in root.findall(".//keybind")}
    # Start/Super open the launcher; Select/Super+K toggles the panel.
    assert "W-d" in names
    assert "W-k" in names
    apps = {node.get("class") for node in root.findall(".//application")}
    assert "pm3ds-keyboard-panel" in apps


def test_openbox_menu_is_well_formed() -> None:
    root = _unqualified(extras.OPENBOX_MENU)
    assert root.tag == "openbox_menu"
    assert root.find(".//menu[@id='root-menu']") is not None
    labels = {item.get("label") for item in root.findall(".//item")}
    assert "Terminal" in labels
    assert "Power off" in labels


def test_tint2_panel_has_launcher_and_status() -> None:
    assert "panel_items = LTECB" in extras.TINT2RC
    assert "pm3ds-launcher.desktop" in extras.TINT2RC
    assert "pm3ds-statusline" in extras.TINT2RC
    assert "battery_hide" in extras.TINT2RC


def test_rofi_theme_uses_dark_palette() -> None:
    assert "rgba(11, 16, 32" in extras.ROFI_THEME
    assert "DejaVu Sans Mono" in extras.ROFI_THEME


def test_session_launches_openbox_and_panel() -> None:
    assert "exec openbox" in extras.SESSION_SCRIPT
    assert "pm3ds-keyboard-panel" in extras.SESSION_SCRIPT
    assert "tint2" in extras.SESSION_SCRIPT
    assert "xcompmgr" in extras.SESSION_SCRIPT


def test_download_urls_include_github_fallback() -> None:
    from pm3ds import downloads

    urls = downloads._urls_for(downloads.ROOTFS)
    assert urls[0].startswith(downloads.BASE_URL)
    assert any(url.startswith(downloads.LFS_BASE) for url in urls)
    assert downloads._urls_for(downloads.LUMA3DS_ZIP) == [downloads.LUMA3DS_URL]


def test_motd_mentions_helpers() -> None:
    assert "pm3ds-status" in extras.MOTD
    assert "pm3ds-provision" in extras.MOTD
    assert "pm3ds-home" in extras.MOTD
    assert "hold Y" in extras.MOTD


def test_desktop_user_is_wired_into_the_installer() -> None:
    assert extras.USER_NAME == "3ds"
    assert "/usr/local/bin/pm3ds-xapp" in extras.HOME_LAUNCHER
    assert "startx" in extras.USER_BASH_PROFILE
    assert "PM3DS_NO_X" in extras.USER_BASH_PROFILE
    assert "/dev/tty1" in extras.USER_BASH_PROFILE
    getty = extras.GETTY_CONF.format(user=extras.USER_NAME)
    assert "--autologin 3ds" in getty
    assert "tty1" in getty
    assert "--autologin root" not in getty


def test_home_launcher_draws_clean_tiles() -> None:
    """Regression: a bad rect() argument order once scribbled 0x0002."""
    import collections
    import importlib.machinery
    import importlib.util

    data = extras.DATA_DIR / "pm3ds-home"
    loader = importlib.machinery.SourceFileLoader("pm3ds_home_test", str(data))
    spec = importlib.util.spec_from_loader("pm3ds_home_test", loader)
    assert spec is not None
    home = importlib.util.module_from_spec(spec)
    loader.exec_module(home)

    try:
        font_path = home.find_font()
    except SystemExit:
        pytest.skip("no Linux console font installed")
    font = home.Font(font_path)
    canvas = home.Canvas()
    home.draw_menu(canvas, font, 0)

    words = collections.Counter(
        canvas.buf[i] | (canvas.buf[i + 1] << 8)
        for i in range(0, len(canvas.buf), 2)
    )
    assert words.get(0x0002, 0) == 0, "framebuffer contains corrupted 0x0002 pixels"

    # The real 3DS top LCD is 240x400 portrait, so the logical screen is
    # 400x240. Everything must stay inside it.
    assert (home.LW, home.LH) == (400, 240)
    assert (home.FBW, home.FBH, home.STRIDE) == (240, 400, 480)
    assert home.COLS == 4 and home.ROWS == 3
    for i in range(len(home.TILES)):
        row, col = divmod(i, home.COLS)
        x = home.GX + col * (home.TW + home.GAP)
        y = home.GY + row * (home.TH + home.GAP)
        assert 0 <= x and x + home.TW <= home.LW
        assert 0 <= y and y + home.TH <= home.LH

    def pixel(x: int, y: int) -> int:
        off = x * canvas.stride + (canvas.fbw - 1 - y) * 2
        return canvas.buf[off] | (canvas.buf[off + 1] << 8)

    # 4x3 grid: tile 0 is selected, its neighbour is not.
    assert pixel(15, 50) == home.SEL
    assert pixel(110, 50) == home.TILE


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
    assert "openbox" in desktop
    assert "tint2" in desktop
    assert "rofi" in desktop
    assert "xcompmgr" in desktop
    assert "feh" in desktop
    assert "xterm" in desktop
    assert "gtk+3" in desktop
    # The custom GTK panel replaces these; they are not in the ARMv6 repo.
    assert "onboard" not in desktop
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
