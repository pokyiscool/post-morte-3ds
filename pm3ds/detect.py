"""Discover block devices and pick the 3DS microSD card."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from .util import PMError, human_bytes, run

LSBLK_COLUMNS = "NAME,PATH,SIZE,TYPE,RM,RO,TRAN,MODEL,FSTYPE,LABEL,MOUNTPOINTS"
_FALLBACK_COLUMNS = "NAME,PATH,SIZE,TYPE,RM,RO,TRAN,MODEL,FSTYPE,LABEL,MOUNTPOINT"


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "y")


@dataclass
class Node:
    name: str
    path: str
    size: int
    type: str
    rm: bool = False
    ro: bool = False
    tran: str | None = None
    model: str | None = None
    fstype: str | None = None
    label: str | None = None
    mountpoints: list[str] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)

    @property
    def is_disk(self) -> bool:
        return self.type == "disk"

    @property
    def is_partition(self) -> bool:
        return self.type == "part"

    @property
    def mounted(self) -> bool:
        return bool(self.mountpoints)

    def walk(self) -> Iterable["Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def partitions(self) -> list["Node"]:
        return [child for child in self.children if child.is_partition]

    def __str__(self) -> str:
        return self.path


def parse_lsblk(payload: dict[str, Any]) -> list[Node]:
    """Pure parser, kept separate so it can be unit tested without lsblk."""

    def parse(raw: dict[str, Any]) -> Node:
        mountpoints = raw.get("mountpoints")
        if mountpoints is None:
            single = raw.get("mountpoint")
            mountpoints = [single] if single else []
        return Node(
            name=str(raw.get("name") or ""),
            path=str(raw.get("path") or f"/dev/{raw.get('name', '')}"),
            size=int(raw.get("size") or 0),
            type=str(raw.get("type") or ""),
            rm=_as_bool(raw.get("rm")),
            ro=_as_bool(raw.get("ro")),
            tran=(str(raw["tran"]).strip() or None) if raw.get("tran") else None,
            model=(str(raw["model"]).strip() or None) if raw.get("model") else None,
            fstype=(str(raw["fstype"]).strip() or None) if raw.get("fstype") else None,
            label=(str(raw["label"]).strip() or None) if raw.get("label") else None,
            mountpoints=[str(mp) for mp in mountpoints if mp],
            children=[parse(child) for child in raw.get("children") or []],
        )

    return [parse(raw) for raw in payload.get("blockdevices") or []]


def load_devices() -> list[Node]:
    columns = LSBLK_COLUMNS
    proc = run(
        ["lsblk", "-J", "-b", "-o", columns],
        capture=True,
        check=False,
    )
    if proc.returncode != 0:
        columns = _FALLBACK_COLUMNS
        proc = run(["lsblk", "-J", "-b", "-o", columns], capture=True)
    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise PMError(f"Could not parse lsblk output: {exc}") from exc
    return parse_lsblk(payload)


def all_nodes(nodes: Sequence[Node]) -> list[Node]:
    return [node for root in nodes for node in root.walk()]


def disks(nodes: Sequence[Node]) -> list[Node]:
    return [root for root in nodes if root.is_disk]


def _source_to_disk(source: str, disk_list: Sequence[Node]) -> str | None:
    source = source.split("[", 1)[0].strip()
    if not source.startswith("/dev/"):
        return None
    for disk in disk_list:
        if source == disk.path:
            return disk.path
        if source.startswith(disk.path):
            tail = source[len(disk.path) :]
            if tail and (tail[0].isdigit() or tail[0] == "p"):
                return disk.path
    return None


CRITICAL_MOUNTS = ("/", "/boot", "/boot/efi", "/home", "/var", "/tmp", "/usr")


def _disks_with_critical_mounts(disk_list: Sequence[Node]) -> set[str]:
    """Catch root-on-LUKS/LVM, where findmnt reports a mapper device.

    The mounted filesystem may sit several levels below the disk (partition ->
    crypt -> lvm), so walk the whole tree instead of only direct partitions.
    """
    found: set[str] = set()
    for disk in disk_list:
        for node in disk.walk():
            if any(mount in CRITICAL_MOUNTS for mount in node.mountpoints):
                found.add(disk.path)
                break
    return found


def system_disk_paths(nodes: Sequence[Node] | None = None) -> set[str]:
    """Disks that back the running system; must never be touched."""
    node_list = nodes if nodes is not None else load_devices()
    disk_list = disks(node_list)
    sources: set[str] = set()

    for mount in CRITICAL_MOUNTS:
        proc = run(["findmnt", "-n", "-o", "SOURCE", "-T", mount], capture=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            sources.add(proc.stdout.strip().splitlines()[0])

    proc = run(["swapon", "--show=NAME", "--noheadings"], capture=True, check=False)
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            if line.strip():
                sources.add(line.strip())

    result = _disks_with_critical_mounts(disk_list)
    for source in sources:
        disk = _source_to_disk(source, disk_list)
        if disk:
            result.add(disk)
    return result


def is_system_disk(node: Node, nodes: Sequence[Node] | None = None) -> bool:
    return node.path in system_disk_paths(nodes)


def partition_path(device: str, index: int) -> str:
    """Return the kernel path for partition ``index`` of ``device``.

    ``/dev/sdb`` -> ``/dev/sdb1``, ``/dev/mmcblk0`` -> ``/dev/mmcblk0p1``,
    ``/dev/nvme0n1`` -> ``/dev/nvme0n1p1``.
    """
    base = os.path.basename(device.rstrip("/"))
    if re.search(r"\d$", base):
        return f"{device}p{index}"
    return f"{device}{index}"


def guess_candidate(nodes: Sequence[Node] | None = None) -> Node | None:
    """Pick the most likely 3DS SD card among removable, non-system disks."""
    node_list = nodes if nodes is not None else load_devices()
    system = system_disk_paths(node_list)
    removable = [d for d in disks(node_list) if d.rm and d.path not in system]

    def score(node: Node) -> int:
        points = 0
        parts = node.partitions()
        for part in parts:
            label = (part.label or "").upper()
            if label == "3DS-SD":
                points += 5
            if label == "VOID":
                points += 5
            if part.fstype == "vfat" and label in ("3DS-SD", "NINTENDO"):
                points += 2
            if part.fstype == "ext4":
                points += 2
        if any("Nintendo 3DS" in mp for p in parts for mp in p.mountpoints):
            points += 4
        if node.tran == "usb":
            points += 1
        return points

    if not removable:
        return None
    return max(removable, key=score)


def describe_device(node: Node) -> str:
    model = node.model or "unknown model"
    tran = node.tran or "unknown bus"
    return f"{node.path}  {human_bytes(node.size):>10}  {tran:<6}  {model}"


def render_table(nodes: Sequence[Node]) -> str:
    node_list = nodes
    system = system_disk_paths(node_list)
    lines: list[str] = []
    for disk in disks(node_list):
        flags: list[str] = []
        if disk.rm:
            flags.append("removable")
        if disk.path in system:
            flags.append("SYSTEM — do not use")
        if disk.ro:
            flags.append("read-only")
        flag_text = f"  [{', '.join(flags)}]" if flags else ""
        lines.append(f"{disk.path}  {human_bytes(disk.size):>10}  {disk.model or 'unknown model'}{flag_text}")
        for part in disk.partitions():
            fs = part.fstype or "?"
            label = f' label={part.label}' if part.label else ""
            mount = f" mounted={','.join(part.mountpoints)}" if part.mounted else ""
            lines.append(f"  └─ {part.path}  {human_bytes(part.size):>10}  {fs}{label}{mount}")
    return "\n".join(lines)
