"""hive-pager T1: config loader, store layout, and slot resolution (spec agents-cm-pager)."""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

import pytest

from hive_planner import pager

CONFIG = """
[timing]
ack_within_s = 120
repage_every_s = 180
escalate_after = 3

[slots.b9]
aliases = ["stableprojectorz-b9"]
display = "B9 (StableProjectorz)"

[slots.w5]
aliases = ["wave5"]

[slots.v9]
display = "V9 review"
"""


def _write(root: Path, text: str) -> Path:
    (root / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return root


def test_defaults_table_is_the_single_source():
    assert pager.DEFAULTS["ack_within_s"] == 120
    assert pager.DEFAULTS["repage_every_s"] == 180
    assert pager.DEFAULTS["escalate_after"] == 3
    assert pager.DEFAULTS["hop_limit"] == 20
    assert pager.DEFAULTS["depth_limit"] == 50
    assert pager.DEFAULTS["body_cap_bytes"] == 8192


def test_missing_config_gives_defaults_and_operator_only(tmp_path):
    config = pager.load_config(tmp_path)
    assert config["timing"] == pager.DEFAULTS
    assert list(config["slots"]) == [pager.OPERATOR_SLOT, pager.ARCHIVE_SLOT]


def test_loader_reads_timing_and_slots(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert config["timing"]["repage_every_s"] == 180
    assert config["timing"]["hop_limit"] == 20  # untouched keys keep the default
    assert config["slots"]["b9"]["display"] == "B9 (StableProjectorz)"


def test_alias_resolves_to_canonical_slot(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert pager.resolve_slot(config, "wave5") == "w5"
    assert pager.resolve_slot(config, "stableprojectorz-b9") == "b9"
    assert pager.resolve_slot(config, "w5") == "w5"


def test_operator_slot_resolves_and_cannot_be_configured(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert pager.resolve_slot(config, "operator") == "operator"
    with pytest.raises(pager.PagerError, match="reserved"):
        pager.parse_config({"slots": {"operator": {}}})


def test_unknown_slot_is_refused(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    with pytest.raises(pager.PagerError, match="unknown slot 'nobody'"):
        pager.resolve_slot(config, "nobody")


@pytest.mark.parametrize(
    "text, message",
    [
        ('[slots.a]\naliases=["x"]\n[slots.b]\naliases=["x"]\n', "already used by slot 'a'"),
        ('[timing]\nack_within_s = "soon"\n', "must be a positive integer"),
        ("[timing]\nack_within_s = 0\n", "must be a positive integer"),
        ("[timing]\nnot_a_key = 1\n", "unknown timing key"),
        ('[slots."Bad Name"]\n', "must match"),
        ("[slots.a]\naliases = 5\n", "list of strings"),
    ],
)
def test_invalid_config_is_refused(tmp_path, text, message):
    with pytest.raises(pager.PagerError, match=message):
        pager.load_config(_write(tmp_path, text))


def test_broken_toml_is_refused(tmp_path):
    with pytest.raises(pager.PagerError, match="cannot read"):
        pager.load_config(_write(tmp_path, "[slots.a\n"))


def test_store_layout_is_under_dot_hive_pager(tmp_path):
    paths = pager.store_paths(tmp_path)
    assert paths["slots"] == tmp_path / ".hive" / "pager" / "slots"
    assert paths["pager_log"] == tmp_path / ".hive" / "pager" / "pager.log"
    assert paths["archive"] == tmp_path / ".hive" / "pager" / "archive" / "AGENTS_CM.md"


def test_ensure_store_creates_directories_only(tmp_path):
    paths = pager.ensure_store(tmp_path)
    assert paths["slots"].is_dir()
    assert paths["archive"].parent.is_dir()
    assert not paths["pager_log"].exists()  # the log is written by later tasks


def test_cli_resolve_json_and_refusal_exit_codes(tmp_path, capsys):
    _write(tmp_path, CONFIG)
    assert pager.main(["--root", str(tmp_path), "--json", "resolve", "wave5"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "slot": "w5"}
    assert pager.main(["--root", str(tmp_path), "--json", "resolve", "nobody"]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


# --- T2: locked, fsynced append; torn-line detection (R2, R3) -----------------

PAGE = {"from": "b9", "to": "w5", "kind": "page", "status": "queued", "thread": None,
        "reply_to": None, "after": None, "ack_by": None, "repage_count": 0, "trust": "agent",
        "task": None, "body": "hello"}


def test_append_assigns_seq_per_slot_and_full_record_shape(tmp_path):
    first = pager.append_record(tmp_path, "w5", dict(PAGE))
    second = pager.append_record(tmp_path, "w5", dict(PAGE, body="again"))
    other = pager.append_record(tmp_path, "b9", dict(PAGE))
    assert (first["seq"], second["seq"], other["seq"]) == (1, 2, 1)
    assert first["v"] == 1 and first["id"] != second["id"]
    for key in ("ts_utc", "from", "to", "kind", "status", "body", "ack_by", "repage_count"):
        assert key in first
    records, valid = pager.read_slot(pager.slot_mailbox(tmp_path, "w5"))
    assert [r["body"] for r in records] == ["hello", "again"]
    assert valid == pager.slot_mailbox(tmp_path, "w5").stat().st_size


def test_identical_bodies_get_distinct_ids(tmp_path):
    a = pager.append_record(tmp_path, "w5", dict(PAGE))
    b = pager.append_record(tmp_path, "w5", dict(PAGE))
    assert a["body"] == b["body"] and a["id"] != b["id"]


def test_torn_tail_is_skipped_and_next_write_repairs_it(tmp_path):
    pager.append_record(tmp_path, "w5", dict(PAGE))
    mailbox = pager.slot_mailbox(tmp_path, "w5")
    with open(mailbox, "ab") as fh:
        fh.write(b'{"v":1,"seq":2,"bo')  # process died mid-write
    records, valid = pager.read_slot(mailbox)
    assert len(records) == 1 and valid < mailbox.stat().st_size  # torn tail reported, not returned
    nxt = pager.append_record(tmp_path, "w5", dict(PAGE, body="after crash"))
    assert nxt["seq"] == 2
    records, valid = pager.read_slot(mailbox)
    assert [r["body"] for r in records] == ["hello", "after crash"]
    assert valid == mailbox.stat().st_size


def test_corrupt_middle_line_refuses_writes_to_that_slot_only(tmp_path):
    pager.append_record(tmp_path, "w5", dict(PAGE))
    mailbox = pager.slot_mailbox(tmp_path, "w5")
    with open(mailbox, "ab") as fh:
        fh.write(b"not json at all\n")
    pager.append_record(tmp_path, "b9", dict(PAGE))  # another slot still works
    before = mailbox.read_bytes()
    with pytest.raises(pager.PagerError, match="corrupt record on line 2"):
        pager.append_record(tmp_path, "w5", dict(PAGE))
    assert mailbox.read_bytes() == before


@pytest.mark.parametrize("fields", [{"kind": "shout"}, {"status": "lost"}, {}])
def test_refused_fields_write_nothing(tmp_path, fields):
    bad = dict(PAGE, **fields)
    if not fields:
        bad.pop("kind")
    with pytest.raises(pager.PagerError):
        pager.append_record(tmp_path, "w5", bad)
    assert not pager.slot_mailbox(tmp_path, "w5").exists()


def test_held_lock_is_refused_after_bounded_wait(tmp_path, monkeypatch):
    pager.ensure_store(tmp_path)
    monkeypatch.setattr(pager, "LOCK_WAIT_S", 0.2)
    held = os.open(pager.store_paths(tmp_path)["slots"] / "w5.lock", os.O_RDWR | os.O_CREAT)
    pager._acquire(held, "w5")  # another writer holds it
    try:
        start = time.monotonic()
        with pytest.raises(pager.PagerError, match="locked by another writer"):
            pager.append_record(tmp_path, "w5", dict(PAGE))
        assert time.monotonic() - start < 3
    finally:
        pager._unlock(held)
        os.close(held)
    assert not pager.slot_mailbox(tmp_path, "w5").exists()


def test_failed_fsync_leaves_no_partial_record(tmp_path, monkeypatch):
    pager.append_record(tmp_path, "w5", dict(PAGE))
    mailbox = pager.slot_mailbox(tmp_path, "w5")
    before = mailbox.read_bytes()

    def disk_full(_fd):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pager.os, "fsync", disk_full)
    with pytest.raises(pager.PagerError, match="write refused"):
        pager.append_record(tmp_path, "w5", dict(PAGE, body="lost"))
    assert mailbox.read_bytes() == before
    monkeypatch.undo()
    assert pager.append_record(tmp_path, "w5", dict(PAGE))["seq"] == 2  # lock was released


# --- T3: page, wait, read, ack, status, notify flag (R4, R5, R22, R37, R53) ---------


def _root(tmp_path: Path) -> Path:
    return _write(tmp_path, CONFIG)


def test_page_writes_pending_record_with_deadline_and_notify_flag(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "wave5", "b9", "please review")
    assert rec["to"] == "w5" and rec["from"] == "b9" and rec["status"] == "pending"
    assert rec["ack_by"] and rec["kind"] == "page"
    assert pager._state_file(root, "w5", "notify").read_text(encoding="utf-8") == str(rec["seq"])


def test_page_refuses_unknown_sender_and_oversize_body(tmp_path):
    root = _root(tmp_path)
    with pytest.raises(pager.PagerError, match="unknown slot 'ghost'"):
        pager.page(root, "w5", "ghost", "x")
    with pytest.raises(pager.PagerError, match="cap is 8192"):
        pager.page(root, "w5", "b9", "x" * 8193)
    assert not pager.slot_mailbox(root, "w5").exists()


def test_wait_returns_pages_in_order_and_advances_cursor(tmp_path):
    root = _root(tmp_path)
    for body in ("one", "two", "three"):
        pager.page(root, "w5", "b9", body)
    got = pager.wait(root, "w5", timeout=0)
    assert [r["body"] for r in got] == ["one", "two", "three"]
    assert pager.read_cursor(root, "w5") == 3
    assert pager.wait(root, "w5", timeout=0) == []


def test_read_does_not_move_cursor(tmp_path):
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "hi")
    assert len(pager.read_open(root, "w5")) == 1
    assert len(pager.read_open(root, "w5")) == 1
    assert pager.read_cursor(root, "w5") == 0


def test_ack_refused_until_read_then_accepted_and_idempotent(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hi")
    with pytest.raises(pager.PagerError, match="not yet read"):
        pager.ack(root, "w5", rec["seq"])
    pager.wait(root, "w5", timeout=0)
    acked = pager.ack(root, "w5", rec["seq"])
    assert [a["status"] for a in acked] == ["acked"] and acked[0]["id"] == rec["id"]
    assert pager.read_open(root, "w5") == []
    assert pager.ack(root, "w5", rec["seq"]) == []


def test_ack_upto_leaves_later_pages_open(tmp_path):
    root = _root(tmp_path)
    for body in ("one", "two", "three"):
        pager.page(root, "w5", "b9", body)
    pager.wait(root, "w5", timeout=0)
    pager.ack(root, "w5", 2)
    assert [r["body"] for r in pager.read_open(root, "w5")] == ["three"]
    row = pager.status(root, "w5")["slots"][0]
    assert (row["slot"], row["cursor"], row["unread"], row["open"]) == ("w5", 3, 0, 1)


def test_operator_slot_receives_pages(tmp_path):
    root = _root(tmp_path)
    assert pager.page(root, "operator", "b9", "escalation")["to"] == "operator"


def test_cli_wait_timeout_is_exit_3_and_refusal_is_exit_1(tmp_path):
    root = _root(tmp_path)
    assert pager.main(["--root", str(root), "wait", "w5", "--timeout", "0"]) == 3
    assert pager.main(["--root", str(root), "page", "w5", "--from", "ghost", "--body", "x"]) == 1


def test_cli_page_wait_ack_round_trip(tmp_path, capsys):
    root = _root(tmp_path)
    assert pager.main(["--root", str(root), "--json", "page", "w5", "--from", "b9", "--body", "ping one"]) == 0
    assert json.loads(capsys.readouterr().out)["record"]["status"] == "pending"
    assert pager.main(["--root", str(root), "--json", "wait", "w5", "--timeout", "1"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["pages"][0]["body"] == "ping one"
    assert pager.main(["--root", str(root), "--json", "ack", "w5", "--upto", str(got["pages"][0]["seq"])]) == 0
    assert json.loads(capsys.readouterr().out)["acked"][0]["status"] == "acked"


def test_watch_announces_new_pages_once_each(tmp_path):
    import threading

    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "before the watch")  # existing page: not announced
    lines: list[str] = []
    worker = threading.Thread(target=lambda: pager.watch(root, "w5", 2.0, emit=lines.append))
    worker.start()
    time.sleep(0.5)
    pager.page(root, "w5", "b9", "first new")
    pager.page(root, "w5", "b9", "second new")
    worker.join()
    assert [ln.split()[2] for ln in lines] == ["seq=2", "seq=3"]
    assert all(ln.startswith("PAGE w5 ") for ln in lines)
    assert pager.read_cursor(root, "w5") == 0  # watching never advances the cursor


# --- queues, threads, limits, daemon, archive (T5-T24) -----------------------------


def _cfg(root: Path, timing: dict | None = None, slots=("w5", "b9")) -> Path:
    lines = ["[timing]"] + [f"{k} = {v}" for k, v in (timing or {}).items()]
    for name in slots:
        lines += [f"[slots.{name}]"]
    (root / pager.CONFIG_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return root


def _states(root: Path, slot: str) -> dict:
    return pager.latest_states(pager.read_slot(pager.slot_mailbox(root, slot))[0])


def test_dependent_page_is_queued_then_promoted_on_ack(tmp_path):
    root = _cfg(tmp_path)
    first = pager.page(root, "w5", "b9", "step one")
    second = pager.page(root, "w5", "b9", "step two", after=first["id"])
    assert second["status"] == "queued" and second["ack_by"] is None
    pager.wait(root, "w5", timeout=0)  # reads step one (cursor moves to 1)
    pager.ack(root, "w5", first["seq"])
    promoted = _states(root, "w5")[second["id"]]
    assert promoted["status"] == "pending" and promoted["ack_by"] is not None


def test_queued_page_refuses_ack(tmp_path):
    root = _cfg(tmp_path)
    first = pager.page(root, "w5", "b9", "one")
    pager.page(root, "w5", "b9", "two", after=first["id"])
    with pytest.raises(pager.PagerError, match="not yet read or blocked"):
        pager.ack(root, "w5", 2)


def test_cancel_blocks_dependents_and_release_unblocks_after_ack(tmp_path):
    root = _cfg(tmp_path)
    dep_id = pager.page(root, "w5", "b9", "base")["id"]
    child = pager.page(root, "w5", "b9", "child", after=dep_id)
    result = pager.cancel(root, dep_id)
    assert result["blocked"] == [child["id"]]
    assert _states(root, "w5")[child["id"]]["status"] == "blocked"
    with pytest.raises(pager.PagerError, match="blocked"):
        pager.ack(root, "w5", child["seq"])  # R53: blocked pages cannot be acked
    later = pager.page(root, "w5", "b9", "fresh")
    assert [r["body"] for r in pager.wait(root, "w5", timeout=0)] == ["fresh"]
    # R53: an ack through  is refused while the blocked child sits before it
    with pytest.raises(pager.PagerError, match="blocked"):
        pager.ack(root, "w5", later["seq"])
    # release: the dependency was cancelled, not acked, so the child goes back to queued and waits
    assert pager.release(root, child["id"])["status"] == "queued"


def test_retarget_moves_queued_page_and_keeps_trust(tmp_path):
    root = _cfg(tmp_path, slots=("w5", "b9", "t1"))
    base = pager.page(root, "w5", "b9", "base")
    child = pager.page(root, "w5", "b9", "moved", after=base["id"], trust="human", operator_confirm=True)
    pager.retarget(root, child["id"], "t1")
    moved = _states(root, "t1")[child["id"]]
    assert moved["to"] == "t1" and moved["trust"] == "human"


def test_reply_joins_thread_and_wait_reply_leaves_cursor(tmp_path):
    root = _cfg(tmp_path)
    question = pager.page(root, "w5", "b9", "question?")
    assert question["thread"] == question["id"]
    reply = pager.page(root, "b9", "w5", "answer", reply_to=question["id"])
    assert reply["kind"] == "reply" and reply["thread"] == question["id"]
    got = pager.wait_reply(root, "b9", question["id"], timeout=0)
    assert [r["body"] for r in got] == ["answer"]
    assert pager.read_cursor(root, "b9") == 0


def test_hop_limit_refuses_and_escalates_to_operator(tmp_path):
    root = _cfg(tmp_path, timing={"hop_limit": 2})
    first = pager.page(root, "w5", "b9", "1")
    pager.page(root, "b9", "w5", "2", reply_to=first["id"])
    with pytest.raises(pager.PagerError, match="hop limit"):
        pager.page(root, "w5", "b9", "3", reply_to=first["id"])
    escalations = [r for r in _states(root, "operator").values() if r["kind"] == "escalation"]
    assert escalations and "hop limit" in escalations[0]["body"]


def test_closed_thread_refuses_pages(tmp_path):
    root = _cfg(tmp_path)
    first = pager.page(root, "w5", "b9", "1")
    pager.close_thread(root, first["thread"])
    with pytest.raises(pager.PagerError, match="is closed"):
        pager.page(root, "b9", "w5", "late", reply_to=first["id"])


def test_depth_limit_refuses_and_writes_nothing(tmp_path):
    root = _cfg(tmp_path, timing={"depth_limit": 2})
    pager.page(root, "w5", "b9", "a")
    pager.page(root, "w5", "b9", "b")
    size = pager.slot_mailbox(root, "w5").stat().st_size
    with pytest.raises(pager.PagerError, match="depth limit"):
        pager.page(root, "w5", "b9", "c")
    assert pager.slot_mailbox(root, "w5").stat().st_size == size


def test_rate_limit_defers_then_promotes_when_window_reopens(tmp_path):
    root = _cfg(tmp_path, timing={"wake_rate": 2})
    pager.page(root, "w5", "b9", "a")
    pager.page(root, "w5", "b9", "b")
    third = pager.page(root, "w5", "b9", "c")
    assert third["status"] == "queued"
    later = pager._now() + dt.timedelta(seconds=pager.RATE_WINDOW_S + 5)
    report = pager.serve_once(root, now=later)
    assert report["promoted"] == 1
    assert _states(root, "w5")[third["id"]]["status"] == "pending"


def test_trust_human_needs_operator_confirm_and_ping_has_no_body(tmp_path):
    root = _cfg(tmp_path)
    with pytest.raises(pager.PagerError, match="operator-confirm"):
        pager.page(root, "w5", "b9", "x", trust="human")
    with pytest.raises(pager.PagerError, match="trust must be"):
        pager.page(root, "w5", "b9", "x", trust="root")
    ping = pager.page(root, "w5", "b9", "ignored body", kind="ping")
    assert ping["kind"] == "ping" and ping["body"] == ""


def test_operator_slot_never_wakes_or_repages(tmp_path):
    root = _cfg(tmp_path, timing={"ack_within_s": 1, "repage_every_s": 1, "escalate_after": 1})
    op = pager.page(root, "operator", "b9", "report")
    pager.serve_once(root, now=pager._now() + dt.timedelta(hours=5))
    assert _states(root, "operator")[op["id"]]["status"] == "pending"
    assert not (pager.store_paths(root)["slots"] / "operator.notify").exists()


def test_unacked_page_repages_then_escalates_on_schedule(tmp_path):
    root = _cfg(tmp_path, timing={"ack_within_s": 1, "repage_every_s": 1, "escalate_after": 2})
    page_rec = pager.page(root, "w5", "b9", "please ack")
    base = pager._now()
    for step in range(1, 4):
        pager.serve_once(root, now=base + dt.timedelta(seconds=10 * step))
    final = _states(root, "w5")[page_rec["id"]]
    assert final["status"] == "escalated" and final["repage_count"] == 2
    assert any("unacked" in r["body"] for r in _states(root, "operator").values())
    log = (pager.store_paths(root)["pager_log"]).read_text(encoding="utf-8")
    assert '"event": "repage"' in log and '"event": "escalation"' in log


def test_crash_after_read_is_reoffered_by_daemon(tmp_path):
    root = _cfg(tmp_path, timing={"ack_within_s": 1, "repage_every_s": 1, "escalate_after": 3})
    page_rec = pager.page(root, "w5", "b9", "read then crash")
    assert pager.wait(root, "w5", timeout=0)[0]["id"] == page_rec["id"]  # agent read it, then died
    pager.serve_once(root, now=pager._now() + dt.timedelta(seconds=10))
    assert [r["id"] for r in pager.read_open(root, "w5")] == [page_rec["id"]]
    assert _states(root, "w5")[page_rec["id"]]["status"] == "overdue"


def test_removed_slot_pages_become_blocked(tmp_path):
    root = _cfg(tmp_path)
    page_rec = pager.page(root, "b9", "w5", "to a slot about to vanish")
    _cfg(root, slots=("w5",))  # b9 removed from config
    report = pager.serve_once(root)
    assert report["blocked"] == 1
    assert _states(root, "b9")[page_rec["id"]]["status"] == "blocked"


def test_invalid_config_keeps_daemon_idle(tmp_path):
    root = _cfg(tmp_path)
    pager.page(root, "w5", "b9", "x")
    (root / pager.CONFIG_NAME).write_text("[timing]\nack_within_s = \"soon\"\n", encoding="utf-8")
    report = pager.serve_once(root, now=pager._now() + dt.timedelta(hours=1))
    assert report["config"] == "invalid"


def test_second_daemon_refused_while_lock_held(tmp_path, monkeypatch):
    root = _cfg(tmp_path)
    monkeypatch.setattr(pager, "LOCK_WAIT_S", 0.1)
    paths = pager.ensure_store(root)
    fd = os.open(paths["store"] / "daemon.lock", os.O_RDWR | os.O_CREAT)
    pager._acquire(fd, "daemon")
    try:
        with pytest.raises(pager.PagerError, match="another daemon"):
            pager.serve(root, interval=0, max_cycles=1)
    finally:
        pager._unlock(fd)
        os.close(fd)


def test_status_reports_offline_until_watcher_heartbeats(tmp_path):
    root = _cfg(tmp_path)
    assert pager.status(root, "w5")["slots"][0]["offline"] is True
    pager.watch(root, "w5", timeout=0.1, emit=lambda _line: None)
    assert pager.status(root, "w5")["slots"][0]["offline"] is False


def test_cancel_and_retarget_are_recorded_in_pager_log(tmp_path):
    root = _cfg(tmp_path)
    rec = pager.page(root, "w5", "b9", "x")
    pager.cancel(root, rec["id"])
    log = pager.store_paths(root)["pager_log"].read_text(encoding="utf-8")
    assert '"event": "page"' in log and '"event": "cancel"' in log


def test_archive_and_import_round_trip(tmp_path):
    root = _cfg(tmp_path)
    pager.page(root, "w5", "b9", "archived body")
    out = pager.archive(root)
    text = pager.store_paths(root)["archive"].read_text(encoding="utf-8")
    assert out["records"] == 1 and "archived body" in text
    legacy = tmp_path / "AGENTS_CM.md"
    legacy.write_text("TO:w5 | FROM:b9 | review | please look\nfree-form note\n", encoding="utf-8")
    result = pager.import_legacy(root, legacy)
    assert result == {"parsed": 1, "unparsed": 1}
    kinds = {r["kind"] for r in _states(root, "archive").values()}
    assert kinds == {"legacy"}


def test_env_binding_refuses_unset_and_foreign_slots(tmp_path, monkeypatch, capsys):
    root = _cfg(tmp_path)
    monkeypatch.delenv("HIVE_PAGER_SLOT", raising=False)
    assert pager.main(["--root", str(root), "read"]) == 1
    assert "HIVE_PAGER_SLOT" in capsys.readouterr().err
    monkeypatch.setenv("HIVE_PAGER_SLOT", "w5")
    assert pager.main(["--root", str(root), "read"]) == 0
    assert pager.main(["--root", str(root), "ack", "b9", "--upto", "1"]) == 1
    assert pager.main(["--root", str(root), "read", "operator"]) == 1


def test_ten_concurrent_senders_get_distinct_contiguous_seq(tmp_path):
    import threading

    root = _cfg(tmp_path)
    errors: list[Exception] = []

    def sender(i: int) -> None:
        try:
            for j in range(5):
                pager.append_record(root, "w5", {**PAGE, "body": f"{i}-{j}"})
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=sender, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    seqs = sorted(r["seq"] for r in pager.read_slot(pager.slot_mailbox(root, "w5"))[0])
    assert seqs == list(range(1, 51))


def test_wait_latency_for_a_new_page_is_under_one_second(tmp_path):
    import threading

    root = _cfg(tmp_path)
    timer = threading.Timer(0.3, lambda: pager.page(root, "w5", "b9", "ping me"))
    timer.start()
    start = time.monotonic()
    got = pager.wait(root, "w5", timeout=5)
    elapsed = time.monotonic() - start
    timer.join()
    assert got and elapsed < 1.0


# --- T15: port of agents-cm-pager-roundtrip.ps1 (ping-pong, no false wake, concurrent N=3) ---

ROUNDTRIP_CONFIG = {"timing": {"ack_within_s": 120}}


def _roundtrip_root(tmp_path: Path) -> Path:
    text = ("[slots.b9]\n[slots.cursor]\naliases = [\"cursor-grok-4.6\"]\n"
            "[slots.t9]\naliases = [\"Tern_T9\"]\n[slots.t1]\n[slots.w5]\n")
    (tmp_path / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return tmp_path


def test_roundtrip_ping_pong_no_false_wake_and_concurrent_delivery(tmp_path):
    import threading

    root = _roundtrip_root(tmp_path)
    assert pager.resolve_slot(pager.load_config(root), "Tern_T9") == "t9"
    seen: dict[str, list[str]] = {"b9": [], "cursor": [], "t9": []}
    watchers = []
    for slot in seen:
        t = threading.Thread(target=pager.watch, args=(root, slot, 3.0),
                             kwargs={"emit": seen[slot].append})
        t.start()
        watchers.append(t)
    time.sleep(0.6)

    pager.page(root, "b9", "cursor", "ping")                         # cursor -> b9
    time.sleep(0.8)
    assert any("from=cursor" in line for line in seen["b9"])          # b9 woke
    assert not seen["cursor"] and not seen["t9"]                       # no false wake

    pager.page(root, "cursor", "b9", "pong", reply_to=pager.read_open(root, "b9")[0]["id"])  # b9 -> cursor
    time.sleep(0.8)
    assert any("from=b9" in line for line in seen["cursor"])          # cursor woke on the reply

    for target, body in (("t9", "c-t9"), ("b9", "c-b9"), ("cursor", "c-cu")):
        pager.page(root, target, "cursor" if target != "cursor" else "b9", body)
    time.sleep(0.8)
    for t in watchers:
        t.join()
    assert len(seen["t9"]) == 1 and len(seen["b9"]) == 2 and len(seen["cursor"]) == 2


def test_restart_resumes_from_cursor_and_mailbox(tmp_path):
    # A2: state lives in files, so a new process (new function calls) resumes where the last one stopped
    root = _cfg(tmp_path)
    for body in ("one", "two"):
        pager.page(root, "w5", "b9", body)
    assert [r["body"] for r in pager.wait(root, "w5", timeout=0)] == ["one", "two"]
    pager.page(root, "w5", "b9", "three")  # sent while the agent was down
    assert [r["body"] for r in pager.wait(root, "w5", timeout=0)] == ["three"]


def test_cli_and_python_return_the_same_status(tmp_path, capsys):
    # TX7: every command has a Python function and a --json form that agree
    root = _cfg(tmp_path)
    pager.page(root, "w5", "b9", "x")
    assert pager.main(["--root", str(root), "--json", "status", "w5"]) == 0
    cli = json.loads(capsys.readouterr().out)
    assert cli["ok"] is True and cli["slots"] == pager.status(root, "w5")["slots"]


def test_stop_hook_script_blocks_turn_only_when_pages_wait(tmp_path):
    # R42 / T21: the runtime adapter is a real process; it blocks the turn only when this slot has unread pages
    import subprocess
    import sys as _sys

    root = _cfg(tmp_path)
    script = Path(__file__).resolve().parents[1] / "scripts" / "pager_stop_hook.py"
    env = {**os.environ, "HIVE_PAGER_ROOT": str(root), "HIVE_PAGER_SLOT": "w5"}
    empty = subprocess.run([_sys.executable, str(script)], env=env, capture_output=True, text=True, check=True)
    assert json.loads(empty.stdout) == {}
    pager.page(root, "w5", "b9", "wake up")
    blocked = subprocess.run([_sys.executable, str(script)], env=env, capture_output=True, text=True, check=True)
    decision = json.loads(blocked.stdout)
    assert decision["decision"] == "block" and "wait w5" in decision["reason"]
    unset = subprocess.run([_sys.executable, str(script)], env={**env, "HIVE_PAGER_SLOT": ""},
                           capture_output=True, text=True, check=True)
    assert json.loads(unset.stdout) == {}


def test_repaged_and_escalated_unread_pages_still_wake_the_agent(tmp_path):
    # Regression: a page re-paged or escalated before the agent ever waited is still unread
    root = _cfg(tmp_path, timing={"ack_within_s": 1, "repage_every_s": 1, "escalate_after": 1})
    rec = pager.page(root, "w5", "b9", "never read")
    pager.serve_once(root, now=pager._now() + dt.timedelta(seconds=10))   # repage
    pager.serve_once(root, now=pager._now() + dt.timedelta(seconds=30))   # escalate
    assert _states(root, "w5")[rec["id"]]["status"] == "escalated"
    assert pager.status(root, "w5")["slots"][0]["unread"] == 1
    got = pager.wait(root, "w5", timeout=0)
    assert [r["id"] for r in got] == [rec["id"]]


def test_stop_hook_does_not_loop_when_agent_ignores_pages(tmp_path):
    import subprocess
    import sys as _sys

    root = _cfg(tmp_path)
    pager.page(root, "w5", "b9", "ignored")
    script = Path(__file__).resolve().parents[1] / "scripts" / "pager_stop_hook.py"
    env = {**os.environ, "HIVE_PAGER_ROOT": str(root), "HIVE_PAGER_SLOT": "w5"}
    once = subprocess.run([_sys.executable, str(script)], input='{"stop_hook_active": false}', env=env,
                          capture_output=True, text=True, check=True)
    assert json.loads(once.stdout)["decision"] == "block"
    again = subprocess.run([_sys.executable, str(script)], input='{"stop_hook_active": true}', env=env,
                           capture_output=True, text=True, check=True)
    assert json.loads(again.stdout) == {}


def test_stop_hook_reply_shapes_per_runtime(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("pager_stop_hook", Path(__file__).resolve().parents[1] / "scripts" / "pager_stop_hook.py")
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    assert json.loads(hook._reply("claude", "wait")) == {"decision": "block", "reason": "wait"}
    assert json.loads(hook._reply("codex", "wait")) == {"decision": "block", "reason": "wait"}
    assert json.loads(hook._reply("cursor", "wait")) == {"followup_message": "wait"}
    assert json.loads(hook._reply("gemini", "wait")) == {"decision": "deny", "reason": "wait"}
    assert json.loads(hook._reply("gemini", None)) == {}
