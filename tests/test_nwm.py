from __future__ import annotations

import struct

from pm3ds import downloads, nwm


BASE = 0x00100000


def make_code() -> tuple[bytes, dict[str, bytes]]:
    code = bytearray(0x4000)
    blocks = {
        "stub_data": bytes(range(0x38)),
        "stub_code": bytes((i * 3) & 0xFF for i in range(0x316)),
        "database": bytes((i * 7) & 0xFF for i in range(0x1E8)),
        "main": bytes((i * 11) & 0xFF for i in range(0x0FD3)),
    }
    offsets = {
        "stub_data": 0x100,
        "stub_code": 0x200,
        "database": 0x600,
        "main": 0x900,
    }
    main4_off, main4_len = 0x2000, 0x400
    main5_off, main5_len = 0x3000, 0x200
    for name, offset in offsets.items():
        data = blocks[name]
        code[offset : offset + len(data)] = data
    code[main4_off : main4_off + main4_len] = b"\x44" * main4_len
    code[main5_off : main5_off + main5_len] = b"\x55" * main5_len

    pool = 0x40
    words = {
        0x00: nwm.MAIN_DST,
        0x04: nwm.POOL_MAGIC,
        0x08: BASE + offsets["main"] + len(blocks["main"]),
        0x0C: BASE + offsets["main"],
        0x10: BASE + main4_off + main4_len,
        0x14: BASE + main4_off,
        0x18: BASE + main5_off + main5_len,
        0x1C: BASE + main5_off,
        0x20: BASE + offsets["database"] + len(blocks["database"]),
        0x24: BASE + offsets["database"],
        0x28: nwm.DATABASE_DST,
        0x2C: BASE + offsets["stub_code"] + len(blocks["stub_code"]),
        0x30: BASE + offsets["stub_code"],
        0x34: nwm.STUB_CODE_DST,
        0x38: BASE + offsets["stub_data"] + len(blocks["stub_data"]),
        0x3C: BASE + offsets["stub_data"],
    }
    for delta, value in words.items():
        struct.pack_into("<I", code, pool + delta, value)
    return bytes(code), blocks


def test_extract_parts_from_newer_pool() -> None:
    code, blocks = make_code()
    parts, info = nwm.extract_parts(code)
    assert info["layout"] == "newer"
    assert info["text_base"] == BASE
    assert info["main_type"] == "type1"
    for name in ("stub_data", "stub_code", "database", "main"):
        assert parts[name] == blocks[name]


def test_pack_container_matches_driver_format() -> None:
    code, blocks = make_code()
    container, _ = nwm.build_container(code)
    assert container[:8] == b"AR6014FW"
    version, nparts = struct.unpack_from("<II", container, 8)
    assert version == nwm.CONTAINER_VERSION
    assert nparts == 5

    descriptors = []
    for index in range(nparts):
        descriptors.append(struct.unpack_from("<III", container, 16 + index * 12))
    assert [(method, addr) for method, addr, _ in descriptors] == [
        (nwm.UPLOAD_WRITE, nwm.MAIN_DST),
        (nwm.UPLOAD_WRITE, nwm.STUB_CODE_DST),
        (nwm.UPLOAD_WRITE, nwm.DATABASE_DST),
        (nwm.UPLOAD_EXEC, nwm.STUB_EXEC_DST),
        (nwm.UPLOAD_LZ, nwm.MAIN_DST),
    ]
    assert [length for _, _, length in descriptors] == [
        len(blocks["stub_data"]),
        len(blocks["stub_code"]),
        len(blocks["database"]),
        0,
        len(blocks["main"]),
    ]

    body = container[16 + nparts * 12 :]
    expected = b"".join(
        [blocks["stub_data"], blocks["stub_code"], blocks["database"], blocks["main"]]
    )
    assert body == expected
    assert nwm.is_container(container)


def test_container_is_detected_without_repacking() -> None:
    container = b"AR6014FW" + b"\0" * 8
    assert nwm.is_container(container)
    assert not nwm.is_container(b"not firmware")


def test_bundled_gm9_script_exists_and_uses_extrcode() -> None:
    script = downloads.bundled(downloads.WIFI_GM9)
    assert script.exists()
    text = script.read_text()
    assert "extrcode" in text
    assert "00040130/00002d02" in text
    assert "wifi_fw.code" in text
