"""Turn the 3DS NWM sysmodule's .code into the AR6014 firmware container.

Nintendo's AR6014 Wi-Fi chip has no usable firmware in ROM: the host uploads
Nintendo's Xtensa firmware after every power-up.  The firmware lives inside
the NWM system module (title ``00040130-00002d02``) as a handful of small
datablocks referenced from the ARM11 literal pool.

GodMode9's ``extrcode`` can write that module's decompressed ``.code`` to the
SD card.  This module finds the datablocks (GBATEK "3DS Files: Module NWM")
and packs them into the ``AR6014FW`` container that the 3DS-Linux ath6kl
driver reads from ``/usr/lib/firmware/ath6k/AR6014/hw1.0/fw-ar6014.bin``.

The container layout is documented in the kernel driver::

    "AR6014FW", u32 version, u32 nparts,
    nparts * { u32 method, u32 addr, u32 len },
    <data blobs concatenated in part order; EXEC parts carry none>

Everything here runs on the PC.  No Nintendo code is included in this
project; the input file comes from the user's own console.
"""

from __future__ import annotations

import struct
from pathlib import Path

from .util import PMError

CONTAINER_MAGIC = b"AR6014FW"
CONTAINER_VERSION = 1

UPLOAD_WRITE = 0
UPLOAD_LZ = 1
UPLOAD_EXEC = 2

# Destinations from GBATEK "Addresses in ARM11 Pool".
MAIN_DST = 0x00524C00  # main firmware, and the stub data
STUB_CODE_DST = 0x00527000
DATABASE_DST = 0x0053FE18
STUB_EXEC_DST = 0x00927000

POOL_MAGIC = 0x000003ED
TEXT_BASES = (0x00100000, 0x00010000)
EXPECTED = {"stub_data": 0x38, "stub_code": 0x316, "database": 0x1E8}
MAIN_TYPES = ("type1", "type4", "type5")


def is_container(data: bytes) -> bool:
    return len(data) >= 16 and data[:8] == CONTAINER_MAGIC


# ---------------------------------------------------------------------------
# BLZ ("bottom LZ") decompression for a still-compressed ExeFS .code

def _blz_footer(data: bytes) -> tuple[int, int, int] | None:
    if len(data) < 8:
        return None
    packed, extra = struct.unpack_from("<II", data, len(data) - 8)
    bottom, top = packed >> 24, packed & 0xFFFFFF
    if 8 <= bottom <= 0x0B and bottom <= top <= len(data) and extra < 0x1000000:
        return bottom, top, extra
    return None


def blz_decompress(data: bytes) -> bytes:
    footer = _blz_footer(data)
    if footer is None:
        raise PMError("This is not a BLZ-compressed ExeFS .code (bad footer).")
    bottom, top, extra = footer
    out = bytearray(len(data) + extra)
    out[: len(data)] = data
    src = len(data) - bottom
    stop = len(data) - top
    dst = len(out)
    while src > stop:
        src -= 1
        flags = data[src]
        for _ in range(8):
            if src <= stop or dst <= 0:
                break
            if flags & 0x80:
                if src < 2:
                    raise PMError("BLZ stream is truncated.")
                src -= 2
                pair = data[src] | (data[src + 1] << 8)
                count = (pair >> 12) + 3
                back = (pair & 0x0FFF) + 2
                for _ in range(count):
                    if dst <= 0 or dst + back >= len(out):
                        raise PMError("BLZ back-reference is out of range.")
                    out[dst - 1] = out[dst + back]
                    dst -= 1
            else:
                src -= 1
                dst -= 1
                out[dst] = data[src]
            flags = (flags << 1) & 0xFF
    return bytes(out)


def decode_code(data: bytes) -> bytes:
    """Return decompressed ARM11 .code (accepts raw or BLZ-compressed input)."""
    return blz_decompress(data) if _blz_footer(data) else data


# ---------------------------------------------------------------------------
# Literal-pool search

def _u32(data: bytes, offset: int) -> int | None:
    if offset < 0 or offset + 4 > len(data):
        return None
    return struct.unpack_from("<I", data, offset)[0]


def _pools(code: bytes) -> list[dict]:
    pools: list[dict] = []
    limit = len(code) - 0x60
    for pos in range(0, max(0, limit), 4):
        if _u32(code, pos) != MAIN_DST:
            continue
        word = lambda delta: _u32(code, pos + delta)  # noqa: E731

        if word(4) == POOL_MAGIC and word(0x28) == DATABASE_DST and word(0x34) == STUB_CODE_DST:
            pools.append(
                {
                    "layout": "newer",
                    "main": {
                        "type1": (word(0x0C), word(0x08)),
                        "type4": (word(0x14), word(0x10)),
                        "type5": (word(0x1C), word(0x18)),
                    },
                    "database": (word(0x24), word(0x20)),
                    "stub_code": (word(0x30), word(0x2C)),
                    "stub_data": (word(0x3C), word(0x38)),
                }
            )
            continue

        if word(0x0C) == DATABASE_DST and word(0x18) == STUB_CODE_DST:
            entry = {
                "layout": "older",
                "main": {"type5": (word(0x08), word(0x04))},
                "database": (word(0x14), word(0x10)),
                "stub_code": (word(0x20), word(0x1C)),
                "stub_data": (word(0x28), word(0x24)),
            }
            if word(0x48) == POOL_MAGIC:
                entry["main"]["type1"] = (word(0x3C), word(0x38))
                entry["main"]["type4"] = (word(0x44), word(0x40))
                pools.append(entry)
                continue
            for other in range(0, max(0, len(code) - 0x20), 4):
                if _u32(code, other) != MAIN_DST or _u32(code, other + 0x1C) != POOL_MAGIC:
                    continue
                entry["main"]["type1"] = (_u32(code, other + 0x10), _u32(code, other + 0x0C))
                entry["main"]["type4"] = (_u32(code, other + 0x18), _u32(code, other + 0x14))
                break
            pools.append(entry)
    return pools


def _offsets(code: bytes, pool: dict, base: int) -> dict | None:
    """Convert one pool's virtual address ranges into file offsets."""
    resolved: dict = {}
    for key in ("stub_data", "stub_code", "database"):
        start, end = pool[key]
        if start is None or end is None or not (base <= start < end <= base + len(code)):
            return None
        resolved[key] = (start - base, end - base)
    main: dict[str, tuple[int, int]] = {}
    for name, (start, end) in pool["main"].items():
        if start is not None and end is not None and base <= start < end <= base + len(code):
            main[name] = (start - base, end - base)
    resolved["main"] = main
    return resolved


def extract_parts(code: bytes, main_type: str = "type1") -> tuple[dict[str, bytes], dict]:
    if main_type not in MAIN_TYPES:
        raise PMError(f"Unknown main firmware type {main_type!r}.")
    code = decode_code(code)
    for pool in _pools(code):
        for base in TEXT_BASES:
            offsets = _offsets(code, pool, base)
            if offsets is None:
                continue
            sizes = {name: offsets[name][1] - offsets[name][0] for name in EXPECTED}
            if sizes != EXPECTED:
                continue
            if main_type not in offsets["main"]:
                available = ", ".join(sorted(offsets["main"])) or "none"
                raise PMError(
                    f"This NWM .code has no {main_type} firmware (available: {available})."
                )
            parts = {
                name: code[offsets[name][0] : offsets[name][1]]
                for name in EXPECTED
            }
            start, end = offsets["main"][main_type]
            parts["main"] = code[start:end]
            return parts, {
                "layout": pool["layout"],
                "text_base": base,
                "main_type": main_type,
                "main_size": end - start,
            }
    raise PMError(
        "No NWM firmware pool was found. Pass the .code of the NWM system "
        "module (title 00040130-00002d02), extracted with GodMode9's extrcode."
    )


def pack_container(parts: dict[str, bytes]) -> bytes:
    order = [
        (UPLOAD_WRITE, MAIN_DST, parts["stub_data"]),
        (UPLOAD_WRITE, STUB_CODE_DST, parts["stub_code"]),
        (UPLOAD_WRITE, DATABASE_DST, parts["database"]),
        (UPLOAD_EXEC, STUB_EXEC_DST, b""),
        (UPLOAD_LZ, MAIN_DST, parts["main"]),
    ]
    header = CONTAINER_MAGIC + struct.pack("<II", CONTAINER_VERSION, len(order))
    descriptors = b"".join(struct.pack("<III", method, addr, len(blob)) for method, addr, blob in order)
    body = b"".join(blob for _, _, blob in order)
    return header + descriptors + body


def build_container(code: bytes, main_type: str = "type1") -> tuple[bytes, dict]:
    parts, info = extract_parts(code, main_type=main_type)
    return pack_container(parts), info


def read_wifi_source(path: Path) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise PMError(f"Could not read {path}: {exc}") from exc


def container_from_file(path: Path, main_type: str = "type1") -> tuple[bytes, dict]:
    data = read_wifi_source(path)
    if is_container(data):
        return data, {"source": "prebuilt container"}
    return build_container(data, main_type=main_type)
