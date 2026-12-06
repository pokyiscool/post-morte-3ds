"""Terminal prompts. Every prompt works in non-interactive mode via defaults."""

from __future__ import annotations

import sys
from typing import Sequence

from .util import PMError, UserAbort

_IS_TTY = sys.stdout.isatty()
BOLD = "\033[1m" if _IS_TTY else ""
DIM = "\033[2m" if _IS_TTY else ""
MAGENTA = "\033[1;35m" if _IS_TTY else ""
CYAN = "\033[1;36m" if _IS_TTY else ""
YELLOW = "\033[1;33m" if _IS_TTY else ""
RED = "\033[1;31m" if _IS_TTY else ""
GREEN = "\033[1;32m" if _IS_TTY else ""
RESET = "\033[0m" if _IS_TTY else ""


def banner() -> None:
    print(f"""{MAGENTA}
  ___  ___  ___  _____   __  __  ___  ___ _____ ___
 | _ \\/ _ \\/ __||_   _| |  \\/  |/ _ \\| _ \\_   _| __|
 |  _/ (_) \\__ \\  | |   | |\\/| | (_) |   / | | | _|
 |_|  \\___/|___/  |_|   |_|  |_|\\___/|_|_\\ |_| |___|
{RESET}{DIM}        post-morte-3ds :: Linux for the Nintendo 3DS{RESET}
""")


def header(text: str) -> None:
    print(f"\n{BOLD}{CYAN}== {text} =={RESET}")


def step(index: int, total: int, text: str) -> None:
    print(f"\n{BOLD}[{index}/{total}]{RESET} {text}")


def info(text: str) -> None:
    print(f"  {text}")


def ok(text: str) -> None:
    print(f"  {GREEN}✓{RESET} {text}")


def warn(text: str) -> None:
    print(f"  {YELLOW}!{RESET} {text}")


def error(text: str) -> None:
    print(f"  {RED}✗{RESET} {text}", file=sys.stderr)


def detail(label: str, value: object) -> None:
    print(f"  {DIM}{label:<16}{RESET}{value}")


class Prompter:
    """Questionnaire driver.

    In non-interactive mode every method returns its default (or raises when the
    answer is required), which makes ``--yes`` and scripted installs possible.
    """

    def __init__(self, interactive: bool | None = None) -> None:
        if interactive is None:
            interactive = sys.stdin.isatty() and sys.stdout.isatty()
        self.interactive = bool(interactive)

    def _need(self, what: str) -> None:
        if not self.interactive:
            raise PMError(
                f"Missing required value for {what!r}; pass the matching command-line flag."
            )

    def ask(self, prompt: str, default: str | None = None, *, allow_empty: bool = False) -> str:
        if not self.interactive:
            if default is not None:
                return default
            self._need(prompt)
        suffix = f" [{default}]" if default not in (None, "") else ""
        while True:
            try:
                answer = input(f"{BOLD}?{RESET} {prompt}{suffix}: ").strip()
            except EOFError:
                if default is not None:
                    return default
                raise PMError(
                    "No interactive input available; pass the matching flag or use --yes."
                )
            if not answer:
                if default is not None:
                    return default
                if allow_empty:
                    return ""
            elif answer or allow_empty:
                return answer
            print("  Please enter a value.")

    def choice(
        self,
        prompt: str,
        choices: Sequence[str],
        default: str,
        *,
        labels: Sequence[str] | None = None,
    ) -> str:
        if default not in choices:
            raise ValueError("default must be one of choices")
        if not self.interactive:
            return default
        print(f"\n{BOLD}?{RESET} {prompt}")
        for idx, choice in enumerate(choices, start=1):
            label = labels[idx - 1] if labels else choice
            marker = f" {DIM}(default){RESET}" if choice == default else ""
            print(f"   {CYAN}{idx}{RESET}) {label}{marker}")
        while True:
            try:
                raw = input(f"   choose 1-{len(choices)} [{choices.index(default) + 1}]: ").strip()
            except EOFError:
                return default
            if not raw:
                return default
            if raw.isdigit() and 1 <= int(raw) <= len(choices):
                return choices[int(raw) - 1]
            if raw in choices:
                return raw
            print("   Invalid choice.")

    def yes_no(self, prompt: str, default: bool = True) -> bool:
        if not self.interactive:
            return default
        hint = "Y/n" if default else "y/N"
        while True:
            try:
                raw = input(f"{BOLD}?{RESET} {prompt} [{hint}]: ").strip().lower()
            except EOFError:
                return default
            if not raw:
                return default
            if raw in ("y", "yes"):
                return True
            if raw in ("n", "no"):
                return False
            print("  Please answer y or n.")

    def integer(self, prompt: str, default: int, minimum: int, maximum: int | None = None) -> int:
        if not self.interactive:
            return default
        while True:
            raw = self.ask(prompt, str(default))
            try:
                value = int(raw)
            except ValueError:
                print("  Please enter a whole number.")
                continue
            if value < minimum or (maximum is not None and value > maximum):
                bound = f"{minimum}..{maximum}" if maximum is not None else f">= {minimum}"
                print(f"  Value must be {bound}.")
                continue
            return value

    def confirm_destructive(self, device: str, *, assume_yes: bool = False) -> None:
        """Require the operator to type the exact device path before erasing it."""
        if assume_yes and not self.interactive:
            return
        warn(f"ALL DATA on {device} will be permanently erased.")
        typed = self.ask(
            f"Type the full device path to confirm ({device})",
            default=device if assume_yes else None,
        )
        if typed != device:
            raise UserAbort("Confirmation did not match; nothing was changed.")
