"""Found by load testing: held pages must still arrive without a daemon, and a quick cross-Nest answer must not
be refused because the sender's outbox row is a moment behind."""

from __future__ import annotations

import datetime as dt
import io
import threading
import time
from pathlib import Path

import pytest

from hive_planner import pager, pager_listen, pager_nests
from hive_planner import pager_onboard as onboard


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("HIVE_PAGER_SLOT", "HIVE_PAGER_SESSION", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(key, raising=False)


def _project(path: Path, text: str = "") -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return path


def _held(tmp_path: Path, monkeypatch) -> Path:
    """Three pages to a chat allowed two wakes per window: the third is held. The first two are handled."""
    root = _project(tmp_path, "[timing]\nwake_rate = 2\n")
    onboard.join(root, "boss", "s-boss")
    onboard.join(root, "worker", "s-worker")
    sent = [pager.page(root, "worker", "boss", f"job {i}") for i in range(3)]
    assert [r["status"] for r in sent] == ["pending", "pending", "queued"]
    got = pager.wait(root, "worker", 0)
    pager.ack(root, "worker", max(r["seq"] for r in got))
    real = pager._now
    monkeypatch.setattr(pager, "_now", lambda: real() + dt.timedelta(minutes=30))  # the window has passed
    return root


def test_wait_delivers_a_held_page_once_its_window_reopens(tmp_path: Path, monkeypatch):
    root = _held(tmp_path, monkeypatch)
    assert [r["body"] for r in pager.wait(root, "worker", 0)] == ["job 2"]


def test_the_idle_listener_wakes_the_chat_for_a_held_page(tmp_path: Path, monkeypatch):
    root = _held(tmp_path, monkeypatch)
    out = io.StringIO()
    assert pager_listen.listen(root, "worker", "s-worker", seconds=3, out=out, poll=0.05) == 2
    assert "PAGE worker" in out.getvalue()


def test_a_held_page_stays_held_inside_the_window(tmp_path: Path):
    root = _project(tmp_path, "[timing]\nwake_rate = 1\n")
    onboard.join(root, "boss", "s-boss")
    onboard.join(root, "worker", "s-worker")
    pager.page(root, "worker", "boss", "first")
    pager.page(root, "worker", "boss", "second")
    assert [r["body"] for r in pager.wait(root, "worker", 0)] == ["first"]
    assert pager.wait(root, "worker", 0) == []


def test_an_answer_that_beats_the_senders_outbox_row_is_accepted(tmp_path: Path, monkeypatch):
    a, b = _project(tmp_path / "a"), _project(tmp_path / "b")
    for root, name, slot in ((a, "nest-a", "asker"), (b, "nest-b", "helper")):
        onboard.join(root, slot, f"s-{slot}")
        pager_nests.configure(root, name=name, enabled=True)
        (root / pager.CONFIG_NAME).write_text(
            (root / pager.CONFIG_NAME).read_text(encoding="utf-8") + f'\n[clusters.team]\nmembers = ["{slot}"]\n',
            encoding="utf-8")
    pager_nests.link(a, "nest-b", b, both=True)
    real = pager_nests._note_sent
    writing = threading.Event()

    def slow(root, rows):
        if Path(root) == a:
            writing.set()
            time.sleep(0.8)
        real(root, rows)

    monkeypatch.setattr(pager_nests, "_note_sent", slow)
    sender = threading.Thread(target=lambda: pager_nests.send(a, "nest-b:team", "asker", "question"))
    sender.start()
    assert writing.wait(10)  # delivered, the outbox row not yet written
    page = pager.read_open(b, "helper")[0]
    answer = pager_nests.send(b, "nest-a:asker", "helper", "answer", reply_to=page["id"])
    sender.join()
    assert answer["records"][0]["to"] == "asker"
