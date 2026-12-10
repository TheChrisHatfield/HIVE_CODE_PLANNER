# Copyright (c) Kyutai, all rights reserved.
# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.

"""When a reference generation may start (Hive spec R43, 2026-11-20).

- Rule A: a RAG token seen while the user is the active speaker does not start a reference.
- Rule B: a hand-back from the user to the model starts one reference with the user's text.
"""


def rag_token_starts_reference(active_speaker: str) -> bool:
    """True only while the model is the active speaker (Rule A)."""
    return active_speaker == "model"


def user_turn_ended(prev_speaker: str, new_speaker: str) -> bool:
    """True only for the user-to-model hand-back (Rule B)."""
    return prev_speaker == "user" and new_speaker == "model"
