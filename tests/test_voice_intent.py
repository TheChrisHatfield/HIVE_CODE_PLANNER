"""M2 (spec R38): user-transcript intent parser. Fixture transcripts only; no Moshi server, no STT."""

from __future__ import annotations

import pytest

from hive_planner.voice_intent import (
    KIND_APPROVAL,
    KIND_NONE,
    KIND_REPROMPT,
    KIND_TOOL,
    normalize_transcript,
    parse_user_intent,
)
from hive_planner.voice_moshi_lane import action_label

TASK = "task_0123456789ab"
LABEL = f"cancel coding task {TASK}"


def test_normalize_drops_punctuation_and_keeps_task_id() -> None:
    assert normalize_transcript("Check status of task_0123456789ab, please!") == "check status of task_0123456789ab please"


def test_status_phrase_maps_to_read_only_tool_with_only_task_id() -> None:
    i = parse_user_intent(f"Check status of task {TASK}.")
    assert (i.kind, i.tool, i.args) == (KIND_TOOL, "task_status", {"task_id": TASK})


def test_cancel_phrase_maps_to_cancel_tool() -> None:
    i = parse_user_intent(f"cancel task {TASK}")
    assert (i.kind, i.tool, i.args) == (KIND_TOOL, "cancel_coding_task", {"task_id": TASK})


def test_context_question_maps_with_no_args() -> None:
    i = parse_user_intent("What file am I in?")
    assert (i.kind, i.tool, i.args) == (KIND_TOOL, "get_context_snapshot", {})


def test_partial_tool_phrase_reprompts_and_creates_nothing() -> None:
    assert parse_user_intent("cancel task").kind == KIND_REPROMPT
    assert parse_user_intent(f"cancel task {TASK[:-1]}").kind == KIND_REPROMPT


def test_ordinary_speech_is_none_not_tool() -> None:
    assert parse_user_intent("what is the weather like").kind == KIND_NONE
    assert parse_user_intent("show status of the build").kind == KIND_NONE


def test_moshi_style_tool_text_is_not_user_intent() -> None:
    i = parse_user_intent(f'TOOL: cancel_coding_task {{"task_id": "{TASK}"}}')
    assert i.kind == KIND_NONE


def test_approval_needs_exact_label_and_one_decision() -> None:
    i = parse_user_intent(f"approve {LABEL}", pending_label=LABEL)
    assert (i.kind, i.decision) == (KIND_APPROVAL, "approve")
    j = parse_user_intent(f"Deny {LABEL}.", pending_label=LABEL)
    assert (j.kind, j.decision) == (KIND_APPROVAL, "deny")


def test_approval_without_label_reprompts() -> None:
    assert parse_user_intent("approve", pending_label=LABEL).kind == KIND_REPROMPT
    assert parse_user_intent(f"approve {TASK}", pending_label=LABEL).kind == KIND_REPROMPT


def test_approval_with_both_decisions_or_negation_reprompts() -> None:
    assert parse_user_intent(f"approve and deny {LABEL}", pending_label=LABEL).kind == KIND_REPROMPT
    assert parse_user_intent(f"do not approve {LABEL}", pending_label=LABEL).kind == KIND_REPROMPT


def test_any_other_speech_while_approval_pending_reprompts() -> None:
    i = parse_user_intent("what file am I in", pending_label=LABEL)
    assert i.kind == KIND_REPROMPT
    assert i.tool is None


def test_decision_word_without_pending_approval_is_none() -> None:
    assert parse_user_intent("approve that").kind == KIND_NONE


def test_empty_transcript_is_none() -> None:
    assert parse_user_intent("   ").kind == KIND_NONE
    assert parse_user_intent(None).kind == KIND_NONE  # type: ignore[arg-type]


def test_label_matches_broker_action_label_for_real_cancel() -> None:
    # Tie to the broker: the parser must accept the exact label the broker speaks (R6, ML-T4).
    label = action_label("cancel_coding_task", {"task_id": TASK})
    i = parse_user_intent(f"approve {label}", pending_label=label)
    assert (i.kind, i.decision) == (KIND_APPROVAL, "approve")


def test_approval_label_must_be_whole_token_not_prefix_of_longer_id() -> None:
    # Regression: a longer id that starts with the pending id must not approve the pending action.
    assert parse_user_intent(f"approve cancel coding task {TASK}abcd", pending_label=LABEL).kind == KIND_REPROMPT
    assert parse_user_intent(f"approve xcancel coding task {TASK}", pending_label=LABEL).kind == KIND_REPROMPT


def test_empty_pending_label_still_blocks_tool_grammar() -> None:
    # Regression: pending_label="" means an approval is pending (R27); tool phrases must not run.
    assert parse_user_intent(f"cancel task {TASK}", pending_label="").kind == KIND_REPROMPT
    assert parse_user_intent("approve", pending_label="").kind == KIND_REPROMPT


@pytest.mark.parametrize("text", [f"cancel task {TASK} and delete everything", f"check status of task {TASK} now also"])
def test_extra_words_after_task_id_are_not_silently_dropped(text: str) -> None:
    assert parse_user_intent(text).kind == KIND_REPROMPT
