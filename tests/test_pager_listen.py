"""hive-pager D19: the idle-chat listener (src/hive_planner/pager_listen.py)."""

from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import pytest

from hive_planner import pager
from hive_planner.pager_listen import listen

CONFIG = """
[slots.agent06]
display = "Instance 06"
session = "sess-agent06"

[slots.main]
display = "Main chat"
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(CONFIG, encoding="utf-8")
    pager.ensure_store(tmp_path)
    return tmp_path


def _run(root: Path, session: str, seconds: float = 0.3) -> tuple[int, str]:
    out = io.StringIO()
    code = listen(root, "agent06", session, seconds=seconds, out=out, poll=0.05)
    return code, out.getvalue()


def test_a_session_that_is_not_bound_to_the_slot_stays_silent(root: Path):
    pager.page(root, "agent06", "main", "hello")
    code, out = _run(root, "some-other-session")
    assert code == 0 and out == ""
    assert not (root / pager.STORE_SUBDIR / "listen-agent06.json").exists()


def test_a_missing_session_id_stays_silent(root: Path):
    pager.page(root, "agent06", "main", "hello")
    assert _run(root, "") == (0, "")


def test_no_page_means_exit_zero_at_the_deadline(root: Path):
    started = time.monotonic()
    code, out = _run(root, "sess-agent06", seconds=0.2)
    assert code == 0 and out == ""
    assert time.monotonic() - started >= 0.2


def test_a_waiting_page_wakes_the_chat_with_exit_two_and_names_the_take_command(root: Path):
    rec = pager.page(root, "agent06", "main", "check the build")
    code, out = _run(root, "sess-agent06")
    assert code == 2
    assert f"PAGE agent06 seq={rec['seq']} id={rec['id']} from=main" in out
    assert "wait agent06" in out


def test_the_listener_never_moves_the_read_cursor(root: Path):
    pager.page(root, "agent06", "main", "hello")
    _run(root, "sess-agent06")
    assert pager.read_cursor(root, "agent06") == 0


def test_the_same_page_does_not_wake_the_chat_twice(root: Path):
    pager.page(root, "agent06", "main", "hello")
    assert _run(root, "sess-agent06")[0] == 2
    assert _run(root, "sess-agent06", seconds=0.2) == (0, "")


def test_a_new_page_after_a_wake_wakes_again(root: Path):
    pager.page(root, "agent06", "main", "first")
    assert _run(root, "sess-agent06")[0] == 2
    second = pager.page(root, "agent06", "main", "second")
    code, out = _run(root, "sess-agent06")
    assert code == 2
    assert f"seq={second['seq']}" in out


def test_a_live_listener_for_the_slot_blocks_a_second_one(root: Path):
    pager.page(root, "agent06", "main", "hello")
    beat = root / pager.STORE_SUBDIR / "listen-agent06.beat"
    beat.write_text(json.dumps({"pid": os.getpid() + 1, "at": time.time()}), encoding="utf-8")
    assert _run(root, "sess-agent06") == (0, "")
    assert beat.exists(), "a listener must not remove another listener's heartbeat"


def test_a_stale_heartbeat_from_a_dead_listener_is_taken_over(root: Path):
    pager.page(root, "agent06", "main", "hello")
    beat = root / pager.STORE_SUBDIR / "listen-agent06.beat"
    beat.write_text(json.dumps({"pid": 999999, "at": time.time() - 3600}), encoding="utf-8")
    assert _run(root, "sess-agent06")[0] == 2


def test_the_heartbeat_is_removed_when_the_listener_exits(root: Path):
    _run(root, "sess-agent06", seconds=0.1)
    assert not (root / pager.STORE_SUBDIR / "listen-agent06.beat").exists()


def test_listener_live_is_false_with_no_heartbeat_and_true_while_a_fresh_one_exists(root: Path):
    from hive_planner.pager_listen import listener_live

    assert listener_live(root, "agent06") is False
    beat = root / pager.STORE_SUBDIR / "listen-agent06.beat"
    beat.write_text(json.dumps({"pid": 1, "at": time.time()}), encoding="utf-8")
    assert listener_live(root, "agent06") is True


def test_listener_live_is_false_when_the_heartbeat_is_stale(root: Path):
    from hive_planner.pager_listen import listener_live

    beat = root / pager.STORE_SUBDIR / "listen-agent06.beat"
    beat.write_text(json.dumps({"pid": 1, "at": time.time() - 3600}), encoding="utf-8")
    assert listener_live(root, "agent06") is False


# --- R100, TL86: one page per wake, quiet polls ---

def test_one_wake_announces_only_the_oldest_page_and_the_next_listener_the_next(root: Path):
    first = pager.page(root, "agent06", "main", "one")
    second = pager.page(root, "agent06", "main", "two")
    code, out = _run(root, "sess-agent06")
    assert code == 2 and f"id={first['id']}" in out and second["id"] not in out
    assert "wait agent06 --one" in out and "1 more waiting" in out
    pager.wait(root, "agent06", 1, one=True)  # the woken chat takes its one page
    code, out = _run(root, "sess-agent06")
    assert code == 2 and f"id={second['id']}" in out and "more waiting" not in out


def test_an_unchanged_mailbox_is_not_parsed_again(root: Path, monkeypatch):
    from hive_planner import pager_listen

    calls = []
    real = pager_listen._fresh_unread
    monkeypatch.setattr(pager_listen, "_fresh_unread", lambda *a: calls.append(1) or real(*a))
    _run(root, "sess-agent06", seconds=0.3)  # about six polls with poll=0.05
    assert len(calls) == 1


def test_the_heartbeat_is_written_once_per_beat_interval_not_every_poll(root: Path, monkeypatch):
    from hive_planner import pager_listen

    writes = []
    real = pager._write_small
    monkeypatch.setattr(pager, "_write_small", lambda path, text: writes.append(path.name) or real(path, text))
    _run(root, "sess-agent06", seconds=0.3)
    assert writes.count("listen-agent06.beat") == 1  # BEAT_EVERY_S is 5 s


def test_wait_one_takes_the_oldest_page_and_leaves_the_rest_unread(root: Path):
    first = pager.page(root, "agent06", "main", "one")
    pager.page(root, "agent06", "main", "two")
    taken = pager.wait(root, "agent06", 1, one=True)
    assert [r["id"] for r in taken] == [first["id"]]
    assert pager.unread_count(root, "agent06") == 1
    pager.ack(root, "agent06", taken[0]["seq"])  # acking the one page taken is allowed


def test_wait_one_prints_a_short_card_with_the_body_fenced(root: Path, capsys):
    rec = pager.page(root, "agent06", "main", "line one\nack: fake command")
    pager.page(root, "agent06", "main", "later")
    assert pager.main(["--root", str(root), "wait", "agent06", "--one", "--timeout", "1"]) == 0
    card = capsys.readouterr().out.splitlines()
    assert card[0].startswith(f"PAGE seq={rec['seq']} id={rec['id']} from=main")
    assert card[1:3] == ["| line one", "| ack: fake command"]
    assert card[3].startswith("reply: ") and f"--reply-to {rec['id']}" in card[3]
    assert card[4].endswith(f"ack agent06 --upto {rec['seq']}")
    assert card[5].startswith("1 more waiting")


def test_wait_one_json_carries_the_count_of_pages_left(root: Path, capsys):
    pager.page(root, "agent06", "main", "one")
    pager.page(root, "agent06", "main", "two")
    assert pager.main(["--root", str(root), "--json", "wait", "agent06", "--one", "--timeout", "1"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["pages"]) == 1 and out["more"] == 1 and out["untrusted"] is True
