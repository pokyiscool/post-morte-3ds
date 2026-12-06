"""Shared helpers: subprocess execution, sudo, sizes, temp dirs."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, Sequence

MiB = 1024 * 1024
GiB = 1024 * MiB

# The harness pre-creates /tmp/opencode; fall back to the system temp dir.
_TMP_ROOT = "/tmp/opencode" if os.path.isdir("/tmp/opencode") else None


class PMError(Exception):
    """A recoverable, user-facing error."""


class UserAbort(PMError):
    """The user declined an action."""


def eprint(*args: object, **kwargs: object) -> None:
    print(*args, file=sys.stderr, **kwargs)


def have(command: str) -> bool:
    return shutil.which(command) is not None


def human_bytes(num: int) -> str:
    value = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} TiB"


def parse_size(text: str) -> int:
    """Parse '1024', '1024M', '2G' into MiB."""
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([MmGg]?)\s*", text or "")
    if not match:
        raise PMError(f"Not a size: {text!r}")
    number = float(match.group(1))
    suffix = match.group(2).lower()
    if suffix == "g":
        return int(number * 1024)
    if suffix == "m" or suffix == "":
        return int(number)
    raise PMError(f"Not a size: {text!r}")


def quote(cmd: Sequence[object]) -> str:
    return " ".join(shlex.quote(str(part)) for part in cmd)


def run(
    cmd: Sequence[object],
    *,
    check: bool = True,
    capture: bool = False,
    input: str | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    dry_run: bool = False,
    sudo: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a command. With ``dry_run`` only print it and pretend it succeeded."""
    argv = [str(part) for part in cmd]
    if sudo and os.geteuid() != 0:
        argv = ["sudo", *argv]

    if dry_run:
        print(f"  [dry-run] {quote(argv)}", flush=True)
        return subprocess.CompletedProcess(argv, 0, "", "")

    try:
        if capture:
            proc = subprocess.run(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                input=input,
                cwd=cwd,
                env=env,
            )
        else:
            proc = subprocess.run(argv, text=True, input=input, cwd=cwd, env=env)
    except FileNotFoundError as exc:
        raise PMError(f"Command not found: {argv[0]}") from exc
    except KeyboardInterrupt as exc:
        raise UserAbort("Interrupted.") from exc

    if check and proc.returncode != 0:
        detail = ""
        if capture and proc.stderr:
            detail = "\n" + proc.stderr.strip()
        raise PMError(f"Command failed ({proc.returncode}): {quote(argv)}{detail}")
    return proc


def run_sudo(cmd: Sequence[object], **kwargs: object) -> subprocess.CompletedProcess[str]:
    return run(cmd, sudo=True, **kwargs)  # type: ignore[arg-type]


def ensure_sudo() -> None:
    """Validate sudo credentials once so later captured calls cannot hang on a prompt."""
    if os.geteuid() == 0:
        return
    if not have("sudo"):
        raise PMError("This tool needs root privileges but sudo is not installed.")
    eprint("Administrator access is required; you may be asked for your password.")
    proc = subprocess.run(["sudo", "-v"])
    if proc.returncode != 0:
        raise PMError("Could not obtain sudo privileges.")


def make_temp_dir(prefix: str = "pm3ds-") -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix, dir=_TMP_ROOT))


def wait_for_path(path: str | os.PathLike[str], timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if os.path.exists(path):
            return True
        time.sleep(0.2)
    return os.path.exists(path)


def read_text(path: str | os.PathLike[str]) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def write_text(path: str | os.PathLike[str], text: str, mode: int = 0o644) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    os.chmod(target, mode)


def first_line(text: str) -> str:
    return (text or "").strip().splitlines()[0] if (text or "").strip() else ""
