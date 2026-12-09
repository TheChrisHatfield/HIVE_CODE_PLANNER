"""User-speech intent parser (M2, spec R38). Pure and deterministic; no model call, no I/O.

Input is the FINAL user transcript from the pinned STT adapter. It is never Moshi `0x02` text
(R36 superseded bullet, R38). Output is exactly one of:

- ``approval``: exact pending label plus one explicit ``approve`` or ``deny`` (R6, R27).
- ``tool``: a fixed-grammar phrase mapped to one R18 tool name and validated args (R23).
- ``reprompt``: ambiguous or partial match, or any non-matching speech while an approval is pending.
  Creates nothing.
- ``none``: not tool intent; the caller keeps the existing path.

The parser does not execute anything. The broker (``voice_moshi_lane.MoshiToolBroker``) and the
R6 approval flow still own execution. Question answers (R6) are not parsed here yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from hive_planner.voice_moshi_lane import ToolLaneError, validate_args
from hive_planner.voice_task import NEGATION_RE

KIND_APPROVAL = "approval"
KIND_TOOL = "tool"
KIND_REPROMPT = "reprompt"
KIND_NONE = "none"

_TASK_ID = r"(?P<task_id>[a-z]{1,16}_[0-9a-f]{12})"
_APPROVE = re.compile(r"\bapprove\b")
_DENY = re.compile(r"\bdeny\b")
_NORMALIZE_DROP = re.compile(r"[^a-z0-9_ ]+")

# (tool, head pattern, declared arg names). Heads that name "task" are the only partial triggers,
# so ordinary speech such as "show status of the build" falls through to `none`.
_TOOL_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("task_status", r"(?:check|show) (?:the )?status (?:of |for )?task", ("task_id",)),
    ("show_diff", r"show (?:the )?diff (?:of |for )?task", ("task_id",)),
    ("cancel_coding_task", r"cancel (?:the )?(?:coding )?task", ("task_id",)),
    ("get_context_snapshot", r"(?:what|which) file (?:am i in|is open)", ()),
)


@dataclass
class VoiceIntent:
    kind: str
    tool: str | None = None
    args: dict[str, Any] = field(default_factory=dict)
    decision: str | None = None  # "approve" or "deny" when kind is approval
    reason: str = ""


def normalize_transcript(text: str) -> str:
    """Lowercase, drop punctuation (keep underscores for task ids), collapse spaces."""
    if not isinstance(text, str):
        return ""
    cleaned = _NORMALIZE_DROP.sub(" ", text.lower().replace("'", ""))
    return " ".join(cleaned.split())


def parse_user_intent(transcript: str, *, pending_label: str | None = None) -> VoiceIntent:
    """Map one final user transcript to one intent. ``pending_label`` is the broker's pending label, if any."""
    text = normalize_transcript(transcript)
    if not text:
        return VoiceIntent(KIND_NONE, reason="empty")
    if pending_label is not None:  # "" still means an approval is pending (R27); it just never matches
        return _parse_approval(text, pending_label)
    if _APPROVE.search(text) or _DENY.search(text):
        return VoiceIntent(KIND_NONE, reason="no_pending_approval")
    return _parse_tool(text)


def _parse_approval(text: str, pending_label: str) -> VoiceIntent:
    """R6: with a pending request, only an exact label plus one decision word counts. Anything else re-prompts."""
    label = normalize_transcript(pending_label)
    # Whole-token match: the label must not sit inside a longer word or id (e.g. task_...abcd).
    bounded = re.compile(rf"(?<![a-z0-9_]){re.escape(label)}(?![a-z0-9_])") if label else None
    found = bounded.search(text) if bounded is not None else None
    if found is None:
        return VoiceIntent(KIND_REPROMPT, reason="label_missing")
    decision = text[: found.start()] + " " + text[found.end():]
    says_yes = _APPROVE.search(decision) is not None
    says_no = _DENY.search(decision) is not None
    if NEGATION_RE.search(decision) is not None or says_yes == says_no:
        return VoiceIntent(KIND_REPROMPT, reason="decision_unclear")
    return VoiceIntent(KIND_APPROVAL, decision="approve" if says_yes else "deny", reason="label_and_decision")


def _parse_tool(text: str) -> VoiceIntent:
    for tool, head, arg_names in _TOOL_RULES:
        if arg_names:
            full = re.fullmatch(rf"{head} {_TASK_ID}", text)
        else:
            full = re.fullmatch(head, text)
        if full is None:
            if re.match(head, text) is not None:
                return VoiceIntent(KIND_REPROMPT, reason=f"partial_{tool}")
            continue
        raw_args = {name: full.group(name) for name in arg_names}
        try:
            args = validate_args(tool, raw_args)
        except ToolLaneError as exc:
            return VoiceIntent(KIND_REPROMPT, reason=str(exc))
        return VoiceIntent(KIND_TOOL, tool=tool, args=args, reason="phrase_grammar")
    return VoiceIntent(KIND_NONE, reason="no_phrase_match")
