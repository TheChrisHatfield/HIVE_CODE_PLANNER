"""Fallbacks for Controls Execute when the chat is not a Claude Code chat.

No editor below lets an outside program write into a chat that is already open (their docs, checked
2026-12-10; see docs/specs/controls-execute/ide-support.md). What each one does allow is opening a NEW chat
with the text, and the clipboard works everywhere. Adding an editor is one entry in IDES.

Target ids start with "ide:". A Claude Code session id never holds a colon.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import quote

PREFIX = "ide:"
COPY_ID = "ide:copy"
COPY_LABEL = "Copy the command (any other app)"
_FOCUS_WAIT_S = 2.0  # time for the project's window to come forward before the chat is opened in it


@dataclass(frozen=True)
class Ide:
    key: str
    name: str
    program: str  # on PATH when the editor is installed
    link: str | None  # URL that opens a new chat with {text}; None: the editor takes a command instead
    submits: bool  # True when the chat starts by itself; False when the person presses Enter

    @property
    def label(self) -> str:
        return f"New {self.name} chat" + ("" if self.submits else " (you press Enter)")


IDES = (
    # `code chat <prompt>`: code.visualstudio.com/docs/configure/command-line
    Ide("vscode", "VS Code", "code", None, True),
    # prefill only, "Deeplinks never trigger automatic execution": cursor.com/docs (deeplinks)
    Ide("cursor", "Cursor", "cursor", "cursor://anysphere.cursor-deeplink/prompt?text={text}", False),
    # prefill only, by design: zed's open_listener.rs and thread_view.rs
    Ide("zed", "Zed", "zed", "zed://agent?prompt={text}", False),
)


def _is_cursors(path: str) -> bool:
    """Cursor ships a `code` command too, inside a folder named cursor."""
    return "cursor" in path.lower().replace("\\", "/").split("/")


def find_program(name: str) -> str | None:
    """The full path of an installed program, from the absolute folders on PATH only.

    Not `shutil.which`: on Windows it looks in the current folder first, so a project holding its own
    `code.cmd` would be run by Execute. VS Code's `code` is also looked for past Cursor's, whichever comes
    first."""
    windows = sys.platform == "win32"
    endings = os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if windows else [""]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not os.path.isabs(folder) or (name == "code" and _is_cursors(folder)):
            continue
        for ending in endings:
            program = os.path.join(folder, name + ending)
            if os.path.isfile(program) and os.access(program, os.X_OK):
                return program
    return None


def installed(which: Callable[[str], str | None] = find_program) -> list[Ide]:
    found = []
    for ide in IDES:
        path = which(ide.program)
        if path and not (ide.key == "vscode" and _is_cursors(path)):
            found.append(ide)
    return found


def choices(which: Callable[[str], str | None] = find_program) -> dict[str, str]:
    """Chat list label -> target id, for the editors on this computer plus the clipboard."""
    listed = {ide.label: PREFIX + ide.key for ide in installed(which)}
    listed[COPY_LABEL] = COPY_ID
    return listed


def command_text(phrase: str, command_file: str) -> str:
    """One line, plain characters only: it travels through a Windows command line and through a URL."""
    return f"{phrase}: read {command_file} and run one pass"


def _open_link(url: str) -> None:
    if sys.platform == "win32":
        os.startfile(url)  # noqa: S606 - a fixed editor URL built here
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", url], check=True, timeout=30)


def clean_env(environ: dict[str, str]) -> dict[str, str]:
    """The environment for starting an editor. A HIVE Planner started from an editor's terminal carries that
    editor's private variables (its IPC pipe, its entry point), and another editor would read them as its own."""
    return {k: v for k, v in environ.items() if not k.upper().startswith(("VSCODE_", "ELECTRON_", "CURSOR_"))}


def _run(args: list[str], cwd: Path) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(args, cwd=cwd, check=True, timeout=30, creationflags=flags, env=clean_env(dict(os.environ)),
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Opener:
    """The calls that leave this program, together so a test can replace them."""

    which = staticmethod(find_program)
    run = staticmethod(_run)
    open_link = staticmethod(_open_link)
    sleep = staticmethod(time.sleep)


def send(target: str, repo: Path, text: str, opener: Opener | None = None) -> tuple[str, str]:
    """(outcome, what to tell the person). The caller puts `text` on the clipboard as well, so a chat that
    did not appear is still one paste from done."""
    opener = opener or Opener()
    if target == COPY_ID:
        return "copied", "The command is copied. Paste it into your chat and press Enter."
    ide = next((i for i in installed(opener.which) if PREFIX + i.key == target), None)
    if ide is None:
        return "not_found", "That editor is not installed on this computer. Pick another entry in the Chat list."
    try:
        if ide.link:
            opener.open_link(ide.link.format(text=quote(text, safe="")))
            return "opened", (f"{ide.name} should show a new chat with the command filled in. Press Enter there. "
                              "If it does not appear, paste: it is copied too.")
        if repo.drive.startswith("\\\\"):
            # a .cmd file cannot start in a network folder: Windows runs it in C:\Windows instead
            return "failed", f"{ide.name} cannot be started for a network folder. Open a chat there yourself."
        program = opener.which(ide.program)
        # the project's window first ("." keeps the folder path off the command line), then a chat in it
        opener.run([program, "."], repo)
        opener.sleep(_FOCUS_WAIT_S)
        opener.run([program, "chat", "--reuse-window", "--mode", "agent", text], repo)
    except (OSError, subprocess.SubprocessError) as exc:
        return "failed", f"Could not open {ide.name}: {exc}."
    return "opened", (f"A new {ide.name} chat was opened with the command. If it has not started, press Enter. "
                      "The command is copied too.")
