"""Desktop notices that do not enter an IDE chat."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from hive_planner.runtime_paths import APP_DISPLAY_NAME, is_frozen

NOTICE_TITLE = APP_DISPLAY_NAME
MEMORY_CHECK_BODY = "Automated: continual learning is updating this repo's memory."


# The popup is a glance: a few facts, each cut to about two lines.
_SAVED_SHOWN = 3
_SAVED_CHARS = 90
_SAVED_SECONDS = 20


def memory_saved_body(facts: list[str]) -> str:
    """Short list of the facts just saved, for the popup."""
    from hive_planner.agents_memory import _substantive_candidate_text as without_tag

    lines = ["Saved to this repo's memory (AGENTS.md):", ""]
    for fact in facts[:_SAVED_SHOWN]:
        text = without_tag(fact).replace("`", "")
        # A hidden character (a null above all) would stop the popup from opening.
        text = " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())
        if len(text) > _SAVED_CHARS:
            cut = text[:_SAVED_CHARS]
            # Back up to a whole word, unless that would drop most of the line (a long path or URL).
            space = cut.rfind(" ")
            if space >= _SAVED_CHARS - 20:
                cut = cut[:space]
            text = cut.rstrip(" ,;:.") + "\u2026"
        lines.append(f"\u2022 {text}")
    more = len(facts) - _SAVED_SHOWN
    if more > 0:
        lines.append(f"+ {more} more")
    return "\n".join(lines)


def notify_memory_saved(root: Path, facts: list[str]) -> bool:
    """Tell the user which facts were just saved. ``HIVE_MEMORY_POPUP=0`` turns this off.

    Never raises: the facts are already saved, so a popup problem must not fail the save.
    """
    if not facts or os.environ.get("HIVE_MEMORY_POPUP") == "0":
        return False
    try:
        folder = Path(root).resolve()
        heading = f"{folder.name}  \u00b7  {folder.parent}" if folder.name else str(folder)
        return notify(NOTICE_TITLE, memory_saved_body(facts), seconds=_SAVED_SECONDS, repo=heading)
    except Exception:
        return False


def notifier_script() -> Path:
    return (
        Path(__file__).resolve().parent
        / "vendor_templates"
        / "continual-learning"
        / "hooks"
        / "hive_notify.py"
    )


# The packaged exe is not a Python interpreter: it cannot be handed a script to run.
FROZEN_NOTICE_FLAG = "--hive-notify"


# A real window stays in its event loop. A crash exits inside this window.
_NOTICE_SETTLE_S = 0.6


def _stayed_open(proc: subprocess.Popen[bytes]) -> bool:
    """True only while the notice process is still running.

    A real window lasts at least a second. Exiting inside the settle window
    means the window never stayed up, including an exit code of 0.
    """
    try:
        proc.wait(timeout=_NOTICE_SETTLE_S)
    except subprocess.TimeoutExpired:
        return True
    return False


def failure_message() -> str:
    if notifier_script().is_file():
        return "Error: Hive notice exited before it stayed open."
    return "Error: Hive notify script is missing."


def notify(
    title: str,
    body: str,
    *,
    seconds: int = 12,
    repo: str | None = None,
    script: Path | None = None,
) -> bool:
    """Show a popup. True only while the notice process is still running."""
    path = script if script is not None else notifier_script()
    if not path.is_file():
        return False
    cmd = [
        sys.executable,
        FROZEN_NOTICE_FLAG if is_frozen() else str(path),
        "--title",
        title,
        "--body",
        body,
        "--seconds",
        str(max(1, seconds)),
    ]
    if repo:
        cmd.extend(["--repo", repo])
    env = os.environ.copy()
    dry = env.get("HIVE_NOTIFY_DRY_RUN") == "1"
    try:
        if dry:
            completed = subprocess.run(cmd, check=False, env=env, capture_output=True, text=True)
            return completed.returncode == 0
        kwargs: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
            "env": env,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.CREATE_NO_WINDOW
            )
        else:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **kwargs)
    except OSError:
        return False
    return _stayed_open(proc)


def run_notifier(argv: list[str]) -> int:
    """Show the popup inside this process (what the packaged exe does for ``--hive-notify``)."""
    import runpy

    return runpy.run_path(str(notifier_script()))["main"](argv)


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="hive_planner.notify")
    parser.add_argument("--title", default=NOTICE_TITLE)
    parser.add_argument("--body", required=True)
    parser.add_argument("--repo", default="")
    parser.add_argument("--seconds", type=int, default=12)
    args = parser.parse_args(argv)
    ok = notify(args.title, args.body, seconds=args.seconds, repo=args.repo or None)
    if not ok:
        sys.stderr.write(failure_message() + "\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
