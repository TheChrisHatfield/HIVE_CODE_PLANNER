"""Controls Execute: send a loop's start phrase to the entry picked in the Chat list.

Best first:
1. An open Claude Code chat: a page from the operator through hive-pager. The chat's Stop-hook listener
   wakes it, and a page with `trust=human` counts as the person's own instruction.
2. Another agent that joined this project's pager (any editor, through the CLI or MCP): the same page. It
   reads it when it next checks.
3. An editor's own chat, which nothing outside can write into: open a new one with the text, or copy it
   (ide_targets).
"""

from __future__ import annotations

import threading
from pathlib import Path

from hive_planner import pager, pager_listen, pager_onboard
from hive_planner.launcher import ide_targets
from hive_planner.launcher.cursor_chat_delivery import (
    PHRASE_COMMANDS,
    _busy_reason,
    _command_missing,
    _loop_in_progress,
)

TASK_PREFIX = "controls-execute:"
# "is this command already waiting?" and the write belong together: two blocks may send at once
_SEND_LOCK = threading.Lock()
SLOT_PREFIX = "pager:"  # a Chat list entry for an agent known only by its pager slot
WAKE_HINT = "Type anything in that chat to wake it. If nothing happens, close the chat and open it again."


def page_body(phrase: str, repo: Path) -> str:
    # the whole path: a chat opened in a subfolder is listed too, and a relative path would miss the file
    return (f"{phrase}\n\n"
            "Sent with the Execute button in HIVE Planner Controls. Start it now: read "
            f"{(repo.resolve() / PHRASE_COMMANDS[phrase]).as_posix()} and run one pass.")


def other_agents(repo: Path, sessions_dir: Path | None = None) -> dict[str, str]:
    """Chat list label -> target id for agents on this project's pager that are not Claude Code chats.

    A Claude Code chat leaves a log, so a slot whose session has one is either listed already (open) or
    closed, and is left out."""
    logs = (sessions_dir or pager._claude_sessions_dir()).parent / "projects"
    open_now = {c["session"] for c in pager_onboard.open_chats(repo, sessions_dir)}
    listed = {}
    for slot, body in sorted(pager.load_config(repo)["slots"].items()):
        session = body.get("session")
        if not session or slot in pager.RESERVED or session in open_now:
            continue
        if pager_onboard.SESSION_RE.match(session) and logs.is_dir() and any(logs.glob(f"*/{session}.jsonl")):
            continue
        listed[f"{slot} (other agent on the pager)"] = SLOT_PREFIX + slot
    return listed


class ClaudeChatTarget:
    """The adapter `execute_controls` calls. `name` is the picked entry: a Claude Code session id,
    "pager:<slot>", or an "ide:" target. `clipboard` is text the button should copy afterwards.

    `anyway` sends even though the loop is marked as running: the person said so, because a chat that was
    closed mid-run leaves that mark behind. `loop_running` tells the button that this is why it stopped."""

    def __init__(self, sessions_dir: Path | None = None, anyway: bool = False,
                 opener: ide_targets.Opener | None = None) -> None:
        self.sessions_dir = sessions_dir
        self.anyway = anyway
        self.opener = opener
        self.reason = ""
        self.loop_running = False
        self.clipboard = ""

    def _say(self, outcome: str, reason: str) -> str:
        self.reason = reason
        return outcome

    def deliver(self, name: str, repo: Path, phrase: str) -> str:
        session = (name or "").strip()
        if not session:
            return self._say("not_found", "Pick a chat in the Chat list first.")
        if _command_missing(repo, phrase):
            return self._say("refused", f"The {phrase} loop is not installed on this project. "
                                        "Pick Enable and press Run.")
        if not self.anyway and _loop_in_progress(repo, phrase):
            self.loop_running = True
            return self._say("already_generating", _busy_reason(repo, phrase))
        try:
            if session.startswith(ide_targets.PREFIX):
                self.clipboard = ide_targets.command_text(phrase, PHRASE_COMMANDS[phrase])
                return self._say(*ide_targets.send(session, repo, self.clipboard, self.opener))
            with _SEND_LOCK:
                if session.startswith(SLOT_PREFIX):
                    return self._send_to_agent(session[len(SLOT_PREFIX):], repo, phrase)
                return self._send(session, repo, phrase)
        except (pager.PagerError, OSError) as exc:
            return self._say("failed", str(exc))

    def _send(self, session: str, repo: Path, phrase: str) -> str:
        chat = next((c for c in pager_onboard.open_chats(repo, self.sessions_dir) if c["session"] == session), None)
        if chat is None:
            return self._say("not_found", "That chat is no longer open. Pick another one from the Chat list.")
        if not pager_onboard.hooks_installed(repo):
            return self._say("refused", "This project cannot wake a chat yet: the pager hooks are not installed.")
        slot = chat["slot"] or pager_onboard.join(repo, None, session, by_operator=True)["slot"]
        title = chat["title"] or chat["name"] or chat["id"]
        if self._still_waiting(repo, slot, TASK_PREFIX + phrase):
            return self._say("queued", f"\"{title}\" already has this command and has not read it yet. {WAKE_HINT}")
        listening = pager_listen.listener_live(repo, slot)  # read first: the page ends the listener's wait
        if self._page(repo, slot, phrase) != "pending":
            return self._say("queued", f"\"{title}\" has been woken too often just now. It gets this command "
                                       "as soon as the pager's wake limit allows.")
        if listening:
            return self._say("sent", f"\"{title}\" is waking up to run {phrase}.")
        if chat["busy"]:
            return self._say("queued", f"\"{title}\" is busy. It should get this when its current reply ends.")
        return self._say("queued", f"\"{title}\" is not listening yet. {WAKE_HINT}")

    def _send_to_agent(self, slot: str, repo: Path, phrase: str) -> str:
        if slot not in pager.load_config(repo)["slots"]:
            return self._say("not_found", "That agent is no longer on the pager. Pick another entry.")
        if self._still_waiting(repo, slot, TASK_PREFIX + phrase):
            return self._say("queued", f"{slot} already has this command and has not read it yet.")
        listening = pager_listen.listener_live(repo, slot) or pager_listen.reader_live(repo, slot)
        if self._page(repo, slot, phrase) == "pending" and listening:
            return self._say("sent", f"{slot} is waking up to run {phrase}.")
        return self._say("queued", f"{slot} has it in its pager inbox. It runs when that agent next checks its "
                                   "pages; ask it to check if nothing happens.")

    @staticmethod
    def _page(repo: Path, slot: str, phrase: str) -> str:
        """Store the command as the person's page. Returns its status: "queued" when the wake limit held it."""
        return pager.page(repo, slot, pager.OPERATOR_SLOT, page_body(phrase, repo), trust="human",
                          operator_confirm=True, task=TASK_PREFIX + phrase)["status"]

    @staticmethod
    def _still_waiting(repo: Path, slot: str, tag: str) -> bool:
        """True when this same command is in the chat's mailbox, unread: a second press must not stack it."""
        records, _ = pager.read_slot(pager.slot_mailbox(repo, slot))
        cursor = pager.read_cursor(repo, slot)
        return any(r.get("task") == tag and (r["status"] == "queued" or pager._unread(r, cursor))
                   for r in pager.latest_states(records).values())
