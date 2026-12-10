"""hive-pager R111: the pager read as text-message conversations (src/hive_planner/pager_chat.py)."""

from __future__ import annotations

import datetime as dt
import time
import tkinter as tk
from pathlib import Path

import pytest

from hive_planner import pager
from hive_planner import pager_chat as chat
from hive_planner import pager_clusters as clusters
from hive_planner.launcher import messages_window as mw


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.main]\ndisplay = "Main"\n[slots.dev]\n[slots.qa]\n', encoding="utf-8")
    clusters.create(tmp_path, "core", members=["main", "dev", "qa"])
    return tmp_path


def test_a_group_page_is_one_message_in_the_cluster_chat(repo: Path):
    out = clusters.page_cluster(repo, "core", "main", "standup in 5")
    assert len(out["records"]) == 2  # dev and qa each hold a copy
    convo = chat.conversation(repo, "cluster:core")
    assert [m["body"] for m in convo["messages"]] == ["standup in 5"]
    msg = convo["messages"][0]
    assert msg["to"] == ["dev", "qa"] and msg["sender"] == "Main" and not msg["mine"]
    assert convo["subtitle"] == "dev, Main, qa" and convo["target"] == "core" and convo["readonly"] is None


def test_replies_on_a_cluster_thread_join_the_group_chat(repo: Path):
    rec = clusters.page_cluster(repo, "core", "main", "who takes the bug?")["records"][0]
    pager.page(repo, "main", rec["to"], "me", reply_to=rec["id"])
    bodies = [m["body"] for m in chat.conversation(repo, "cluster:core")["messages"]]
    assert bodies == ["who takes the bug?", "me"]
    assert not any(c["key"].startswith("dm:") for c in chat.conversations(repo))


def test_direct_pages_make_a_read_only_chat_between_two_agents(repo: Path):
    pager.page(repo, "dev", "qa", "ready for review")
    conv = next(c for c in chat.conversations(repo) if c["key"] == "dm:dev|qa")
    assert conv["title"] == "dev & qa" and conv["readonly"] and conv["preview"] == "ready for review"
    with pytest.raises(pager.PagerError, match="read it, not write"):
        chat.send(repo, "dm:dev|qa", "hi")


def test_the_operator_is_you_and_receipts_follow_the_cursor(repo: Path):
    sent = chat.send(repo, "new:dev", "please run the tests")
    rec = sent["records"][0]
    assert rec["trust"] == "human" and rec["from"] == pager.OPERATOR_SLOT
    convo = chat.conversation(repo, "dm:dev|operator")
    msg = convo["messages"][-1]
    assert msg["mine"] and msg["sender"] == "You" and msg["show_receipt"] and msg["receipt"] == "Delivered"
    assert convo["title"] == "dev" and convo["target"] == "dev"
    pager.wait(repo, "dev", 1)  # dev takes it: its cursor passes the page
    assert chat.conversation(repo, "dm:dev|operator")["messages"][-1]["receipt"] == "Read"


def test_sending_answers_the_newest_page_to_the_operator(repo: Path):
    asked = pager.page(repo, pager.OPERATOR_SLOT, "dev", "may I push?")
    conv = next(c for c in chat.conversations(repo) if c["key"] == "dm:dev|operator")
    assert conv["waiting"] == 1
    back = chat.send(repo, "dm:dev|operator", "yes")["records"][0]
    assert back["reply_to"] == asked["id"] and back["thread"] == asked["thread"]


def test_sending_into_a_cluster_chat_keeps_its_thread(repo: Path):
    first = clusters.page_cluster(repo, "core", "main", "plan?")["records"][0]
    out = chat.send(repo, "cluster:core", "go with plan B")
    assert {r["to"] for r in out["records"]} == {"main", "dev", "qa"}
    assert all(r["thread"] == first["thread"] for r in out["records"])
    assert [m["body"] for m in chat.conversation(repo, "cluster:core")["messages"]] == ["plan?", "go with plan B"]


def test_answering_in_a_chat_settles_its_waiting_pages_only(repo: Path):
    """Review B1: a reply clears that chat's waiting count (the pages are acked), and only that chat's."""
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "q1")
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "q2")
    pager.page(repo, pager.OPERATOR_SLOT, "qa", "elsewhere")
    chat.send(repo, "dm:dev|operator", "yes to both")
    waiting = {c["key"]: c["waiting"] for c in chat.conversations(repo)}
    assert waiting["dm:dev|operator"] == 0 and waiting["dm:operator|qa"] == 1
    states = {r["body"]: r["status"] for r in pager.read_slot(pager.slot_mailbox(repo, "operator"))[0]}
    assert states == {"q1": "acked", "q2": "acked", "elsewhere": "pending"}
    sent = chat.send(repo, "cluster:core", "status?")["records"][0]
    pager.page(repo, pager.OPERATOR_SLOT, sent["to"], "fine", reply_to=sent["id"])
    assert {c["key"]: c["waiting"] for c in chat.conversations(repo)}["cluster:core"] == 1
    chat.send(repo, "cluster:core", "thanks")
    assert {c["key"]: c["waiting"] for c in chat.conversations(repo)}["cluster:core"] == 0


def test_a_member_filter_leaves_out_another_nests_agent_of_the_same_name(repo: Path):
    """Review B2."""
    convo = {"messages": [
        {"from": "dev", "from_nest": None, "mine": False, "body": "local"},
        {"from": "dev", "from_nest": "voice", "mine": False, "body": "remote"},
    ]}
    assert [m["body"] for m in chat.only_member(convo, "dev")["messages"]] == ["local"]


@pytest.mark.parametrize("target, words", [("operator", "pager's own slot"), ("archive", "pager's own slot"),
                                           ("nobody", "no agent or cluster")])
def test_a_new_chat_with_a_reserved_or_unknown_name_is_refused_cleanly(repo: Path, target, words):
    """Review B3: refused with a PagerError (shown in the window), never a crash."""
    with pytest.raises(pager.PagerError, match=words):
        chat.send(repo, f"new:{target}", "x")


def test_compacted_pages_stay_in_the_chat(repo: Path):
    """Review B5: prune moves old closed pages to history/; Messages still shows them, in order."""
    from hive_planner import pager_prune

    old = pager.page(repo, "qa", "dev", "last month")
    pager.wait(repo, "qa", 1)
    pager.ack(repo, "qa", old["seq"])
    pager.page(repo, "qa", "dev", "today")  # the newest record always stays in the mailbox
    moved = pager_prune._compact(repo, "qa", pager._now() + dt.timedelta(days=30), pager._now())
    assert moved >= 1 and list((pager.store_paths(repo)["store"] / "history").glob("qa-*.jsonl"))
    bodies = [m["body"] for m in chat.conversation(repo, "dm:dev|qa")["messages"]]
    assert bodies == ["last month", "today"]


def test_writing_after_a_thread_closed_starts_a_new_thread(repo: Path):
    """Review B10: a closed thread never locks a chat."""
    first = chat.send(repo, "cluster:core", "first")["records"][0]
    pager.close_thread(repo, first["thread"])
    again = chat.send(repo, "cluster:core", "after close")["records"]
    assert again and again[0]["thread"] != first["thread"]
    asked = pager.page(repo, pager.OPERATOR_SLOT, "dev", "q")
    pager.close_thread(repo, asked["thread"])
    back = chat.send(repo, "dm:dev|operator", "still here")["records"][0]
    assert back["thread"] != asked["thread"] and back["reply_to"] is None
    bodies = [m["body"] for m in chat.conversation(repo, "cluster:core")["messages"]]
    assert bodies == ["first", "after close"]  # one chat, whatever threads it spans


def test_a_long_chat_never_hits_the_hop_limit_for_the_person(repo: Path):
    """Review B11: the hop limit stops agent loops, not a person texting a cluster for a while."""
    limit = pager.load_config(repo)["timing"]["hop_limit"]
    threads = set()
    for i in range(limit + 5):
        out = chat.send(repo, "cluster:core", f"message {i}")
        threads.add(out["records"][0]["thread"])
    assert len(threads) >= 2  # moved on to a fresh thread instead of being refused
    assert not [m for m in chat.messages(repo) if m["conv"] == "alerts"]  # and nothing escalated
    assert len(chat.conversation(repo, "cluster:core")["messages"]) == limit + 5


def test_a_new_chat_by_alias_is_the_agents_own_chat(tmp_path: Path):
    (tmp_path / pager.CONFIG_NAME).write_text('[slots.dev]\naliases = ["builder"]\n', encoding="utf-8")
    assert chat.send(tmp_path, "new:builder", "hi")["conv"] == "dm:dev|operator"


def test_empty_clusters_are_listed_and_blank_messages_refused(repo: Path):
    clusters.create(repo, "ops")
    keys = [c["key"] for c in chat.conversations(repo)]
    assert "cluster:ops" in keys and "cluster:core" in keys
    with pytest.raises(pager.PagerError, match="type a message"):
        chat.send(repo, "cluster:ops", "   ")


def test_conversations_are_newest_first(repo: Path):
    pager.page(repo, "dev", "qa", "older")
    clusters.page_cluster(repo, "core", "main", "newer")
    keys = [c["key"] for c in chat.conversations(repo)]
    assert keys.index("cluster:core") < keys.index("dm:dev|qa")


def test_alerts_have_their_own_read_only_chat(repo: Path):
    pager._escalate(repo, "dev missed a page")
    convo = chat.conversation(repo, "alerts")
    assert convo["messages"][0]["system"] and convo["readonly"]


def test_signature_changes_with_a_new_page(repo: Path):
    before = chat.signature(repo)
    pager.page(repo, "dev", "qa", "x")
    assert chat.signature(repo) != before


# --- the window (launcher/messages_window.py) ----------------------------------------------------------------


def test_time_lines_read_like_a_phone():
    now = dt.datetime(2026, 12, 9, 18, 0).astimezone()
    assert mw.separator_text(now.replace(hour=15, minute=41), now) == "Today 3:41 PM"
    assert mw.separator_text(now - dt.timedelta(days=1), now).startswith("Yesterday ")
    assert mw.separator_text(now - dt.timedelta(days=3), now).startswith("Sunday ")
    assert mw.separator_text(now - dt.timedelta(days=30), now).startswith("Nov 9, 2026 at ")
    assert mw.list_time(now - dt.timedelta(days=30), now) == "11/9/26"
    assert mw.initials("dev & qa") == "DQ" and mw.initials("Planner") == "PL"


def test_runs_group_one_senders_messages_and_break_after_fifteen_minutes():
    t0 = dt.datetime(2026, 12, 9, 12, 0, tzinfo=dt.timezone.utc)
    rows = [{"from": "a", "ts": (t0 + dt.timedelta(minutes=m)).isoformat()} for m in (0, 1, 30)]
    rows.insert(2, {"from": "b", "ts": (t0 + dt.timedelta(minutes=2)).isoformat()})
    marks = mw.layout_runs(rows)
    assert [m["time_line"] for m in marks] == [True, False, False, True]
    assert [(m["first"], m["last"]) for m in marks] == [(True, False), (False, True), (True, True), (True, True)]


@pytest.fixture(scope="module")
def tk_root():
    from hive_planner.launcher import theme
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no Tk: {exc}")
    root.withdraw()
    theme.apply_ttk_style(root)
    yield root
    root.destroy()


def _bubbles(canvas: tk.Canvas, colour: str) -> int:
    return sum(1 for i in canvas.find_all() if canvas.type(i) == "polygon" and canvas.itemcget(i, "fill") == colour
               and canvas.itemcget(i, "smooth") not in ("0", "", "false"))


def test_the_window_lists_chats_draws_bubbles_and_sends(tk_root, repo: Path):
    clusters.page_cluster(repo, "core", "main", "status?")
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "may I push?")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("900x600")
        win.win.update()
        assert {c["key"] for c in win.convs} >= {"cluster:core", "dm:dev|operator"}
        win.select("cluster:core")
        win.win.update()
        assert _bubbles(win.chat_canvas, mw.THEIRS) >= 1 and _bubbles(win.chat_canvas, mw.MINE) == 0
        win._draft.set("all good, ship it")
        win.on_send()
        win.win.update()
        assert win.chat["messages"][-1]["body"] == "all good, ship it" and win._draft.get() == ""
        assert _bubbles(win.chat_canvas, mw.MINE) >= 1
        texts = [win.chat_canvas.itemcget(i, "text") for i in win.chat_canvas.find_all()
                 if win.chat_canvas.type(i) == "text"]
        assert "Delivered" in texts and "Today " in " ".join(texts)
        win.select("dm:dev|operator")
        win._draft.set("yes")
        win.on_send()
        assert pager.load_config(repo) and win.chat["messages"][-1]["reply_to"]
    finally:
        win.win.destroy()


def test_a_read_only_chat_hides_the_compose_bar(tk_root, repo: Path):
    pager.page(repo, "dev", "qa", "between us")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select("dm:dev|qa")
        win.win.update()
        assert not win.pill.winfo_ismapped() and "read it" in win.readonly_label.cget("text")
    finally:
        win.win.destroy()


def test_touch_mode_scrolls_by_drag_and_sizes_for_a_finger(tk_root, repo: Path):
    """R112: the Messages popup follows the launcher's touch mode."""
    from hive_planner.launcher import theme

    for i in range(30):
        pager.page(repo, pager.OPERATOR_SLOT, "dev", f"line {i}")
    theme.set_touch_mode(tk_root, True)
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("700x420")
        win.select("dm:dev|operator")
        win.win.update()
        assert int(win.pill.cget("height")) == 52
        send = win.pill.find_withtag("send")[0]
        x1, _, x2, _ = win.pill.coords(send)
        assert x2 - x1 >= 42  # a finger-sized send button
        win.chat_canvas.event_generate("<Enter>")
        assert theme._target_for_widget(win.chat_canvas) is win.chat_canvas  # drag to scroll reaches the chat
        win.list_canvas.event_generate("<Enter>")
        assert theme._target_for_widget(win.list_canvas) is win.list_canvas
        picked = win.current
        theme._drag_scroll.dragging = True  # a finger drag ends over another row: nothing is picked
        win._on_list_click(type("E", (), {"y": 80})())
        assert win.current == picked
    finally:
        theme._drag_scroll.reset()
        theme.set_touch_mode(tk_root, False)
        win.win.destroy()


def test_only_member_narrows_a_cluster_chat_and_dm_key_names_the_private_chat(repo: Path):
    first = clusters.page_cluster(repo, "core", "main", "who is free?")["records"]
    dev_copy = next(r for r in first if r["to"] == "dev")
    pager.page(repo, "main", "dev", "I am", reply_to=dev_copy["id"])
    chat.send(repo, "cluster:core", "thanks all")
    convo = chat.conversation(repo, "cluster:core")
    narrowed = chat.only_member(convo, "dev")
    assert [m["body"] for m in narrowed["messages"]] == ["I am", "thanks all"]
    assert narrowed["messages"][-1]["show_receipt"] and len(convo["messages"]) == 3  # the chat itself is kept
    assert chat.dm_key("dev") == "dm:dev|operator" and chat.dm_key("qa") == "dm:operator|qa"


def _tap_tag(canvas: tk.Canvas, tag: str, handler) -> None:
    """Run a release handler as if the finger lifted over the first item carrying `tag`."""
    item = canvas.find_withtag(tag)[0]
    canvas.gettags = lambda which, _i=item, _c=canvas: tk.Canvas.gettags(_c, _i)
    try:
        handler()
    finally:
        del canvas.gettags


def test_member_chips_filter_and_open_a_private_chat(tk_root, repo: Path):
    """R113: one member of a cluster, on its own."""
    first = clusters.page_cluster(repo, "core", "main", "who is free?")["records"]
    pager.page(repo, "main", "dev", "I am", reply_to=next(r for r in first if r["to"] == "dev")["id"])
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("900x600")
        win.select("cluster:core")
        win.win.update()
        labels = [win.chips.itemcget(i, "text") for i in win.chips.find_all() if win.chips.type(i) == "text"]
        assert labels == ["All", "dev", "Main", "qa"]  # display names, as in the header
        _tap_tag(win.chips, "chip:dev", win._on_chip)
        assert win.member == "dev"
        bubbles = [win.chat_canvas.itemcget(i, "text") for i in win.chat_canvas.find_all()
                   if win.chat_canvas.type(i) == "text" and win.chat_canvas.itemcget(i, "width") not in ("0", "")]
        assert "I am" in bubbles and "who is free?" not in bubbles
        win.win.update()
        assert "Showing dev only" in win.readonly_label.cget("text") and win.pill.winfo_ismapped()
        win.win.update()
        _tap_tag(win.chips, "chip-private", win._on_chip)
        assert win.current == chat.dm_key("dev") and win.chat["target"] == "dev" and win.member is None
        assert not win.chips.winfo_ismapped()  # no chips in a private chat
        win._draft.set("just you")
        win.on_send()
        assert win.current == "dm:dev|operator"
        win.select("cluster:core")
        win.win.update()
        _tap_tag(win.chat_canvas, "slot:dev", win._on_member_tap)  # tap dev's avatar in the group chat
        assert win.current == "dm:dev|operator" and win.chat["messages"][-1]["body"] == "just you"
    finally:
        win.win.destroy()


def test_switching_project_drops_the_last_projects_chat(tk_root, repo: Path, tmp_path: Path):
    """Review B4: the window follows the launcher's active project."""
    other = tmp_path / "other"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text("[slots.ops]\n", encoding="utf-8")
    clusters.create(other, "crew", members=["ops"])
    roots = [repo]
    win = mw.MessagesWindow(tk_root, lambda: roots[0])
    try:
        win.select("cluster:core")
        roots[0] = other
        win.reload()
        assert win.current == "cluster:crew" and win.chat["title"] == "crew"
    finally:
        win.win.destroy()


def test_member_chips_are_finger_sized_in_touch_mode(tk_root, repo: Path):
    from hive_planner.launcher import theme

    theme.set_touch_mode(tk_root, True)
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select("cluster:core")
        win.win.update()
        chip = win.chips.find_withtag("chip:dev")[0]
        _, y1, _, y2 = win.chips.bbox(chip)
        assert y2 - y1 >= 44
        theme._drag_scroll.dragging = True
        _tap_tag(win.chips, "chip:dev", win._on_chip)
        assert win.member is None  # a drag that ends on a chip picks nothing
    finally:
        theme._drag_scroll.reset()
        theme.set_touch_mode(tk_root, False)
        win.win.destroy()


def test_new_message_to_an_agent_starts_a_chat(tk_root, repo: Path):
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win._new_target.set("qa")
        win._start_new()
        assert win.current == chat.dm_key("qa") and win.chat["target"] == "qa"
        win._draft.set("hello qa")
        win.on_send()
        assert win.current == "dm:operator|qa" and win.chat["messages"][-1]["body"] == "hello qa"
    finally:
        win.win.destroy()


def test_a_failed_read_is_tried_again_on_the_next_tick(tk_root, repo: Path, monkeypatch):
    """Review: the window keeps no signature from a read that failed, so it does not stay stuck on the error."""
    from hive_planner import pager_chat

    real = pager_chat.conversations
    calls = {"n": 0}

    def flaky(root, *args):
        calls["n"] += 1
        if calls["n"] == 1:
            raise pager.PagerError("config half written")
        return real(root, *args)

    monkeypatch.setattr(pager_chat, "conversations", flaky)
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        assert "half written" in win._error.get()
        win.reload()
        assert calls["n"] == 2 and win.convs and win._error.get() == ""
    finally:
        win.win.destroy()


def test_the_not_delivered_note_survives_the_send(tk_root, repo: Path, monkeypatch):
    """Review: select() clears old errors, so the note about this send is written after it, not wiped."""
    from hive_planner import pager_chat

    monkeypatch.setattr(pager_chat, "send", lambda root, key, text: {"conv": "cluster:core",
                                                                     "skipped": [{"slot": "qa"}]})
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select("cluster:core")
        win._draft.set("hello")
        win.on_send()
        assert win._error.get() == "Not delivered to: qa"
    finally:
        win.win.destroy()


def test_a_nest_chat_in_the_window_can_be_written_to(tk_root, tmp_path: Path):
    """R114: a linked, switched-on Nest's chat shows the compose bar, and New message offers its clusters."""
    from hive_planner import pager_nests as nests

    a, b = tmp_path / "planner", tmp_path / "voice"
    for root, name in ((a, "planner"), (b, "voice")):
        root.mkdir()
        (root / pager.CONFIG_NAME).write_text(f'[nest]\nname = "{name}"\nenabled = true\n[slots.main]\n',
                                              encoding="utf-8")
    clusters.create(b, "bots", members=["main"])
    nests.configure(b, gateway="bots")
    nests.link(a, "voice", b, both=True)
    win = mw.MessagesWindow(tk_root, lambda: a)
    try:
        assert "voice:bots" in win.new_combo.cget("values")
        win.select("nest:voice")
        win.win.update()
        assert win.pill.winfo_ismapped() and not win.readonly_label.winfo_ismapped()
        win._draft.set("hello voice")
        win.on_send()
        assert [m["body"] for m in win.chat["messages"]] == ["hello voice"] and win.chat["messages"][0]["mine"]
        # an answer from one of that repo's agents says who wrote it, as in a group chat
        nests.send(b, "planner:operator", "main", "hi back", reply_to=win.chat["messages"][0]["recipients"][0]["id"])
        win.reload(force=True)
        texts = [win.chat_canvas.itemcget(i, "text") for i in win.chat_canvas.find_all()
                 if win.chat_canvas.type(i) == "text"]
        assert "main@voice" in texts and "hi back" in texts
    finally:
        win.win.destroy()


def test_resizing_redraws_the_chat_once_and_only_for_a_new_width(tk_root, repo: Path, monkeypatch):
    """Review: a long chat takes hundreds of ms to lay out; a window drag must not redraw it per <Configure>,
    and a height-only change (no re-wrap) must not redraw it at all. A tap on a chat draws it once."""
    clusters.page_cluster(repo, "core", "main", "hello")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        draws = []
        real = mw.draw_chat
        monkeypatch.setattr(mw, "draw_chat", lambda *a, **k: draws.append(1) or real(*a, **k))
        win.select("cluster:core")
        assert len(draws) == 1  # one draw per tap, not two
        width = win._drawn_width

        class Event:
            def __init__(self, w, h):
                self.width, self.height = w, h

        draws.clear()
        win._on_chat_resize(Event(width, 900))  # taller only
        assert draws == []
        for w in range(width + 10, width + 60, 10):  # a drag: many widths in a row
            win._on_chat_resize(Event(w, 500))
        assert draws == []
        win.win.after(mw.RESIZE_SETTLE_MS + 80)
        win.win.update()
        assert len(draws) == 1
    finally:
        win.win.destroy()


def test_a_run_never_joins_two_agents_who_share_a_slot_name_across_nests():
    """Review: main@voice and this repo's main are two agents; the second keeps its own name and avatar."""
    ts = "2026-12-09T10:00:00+00:00"
    rows = [{"from": "main", "from_nest": "voice", "mine": False, "ts": ts},
            {"from": "main", "from_nest": None, "mine": False, "ts": ts},
            {"from": "operator", "from_nest": "voice", "mine": False, "ts": ts},
            {"from": "operator", "from_nest": None, "mine": True, "ts": ts}]
    assert [mark["first"] for mark in mw.layout_runs(rows)] == [True, True, True, True]


def test_a_long_chat_draws_its_newest_page_and_shows_earlier_ones_on_a_tap(tk_root, repo: Path, monkeypatch):
    """Every message is several canvas items: a long chat draws one page, older ones wait behind a tap."""
    monkeypatch.setattr(mw, "CHAT_PAGE", 10)
    for i in range(25):
        pager.page(repo, pager.OPERATOR_SLOT, "dev", f"line {i}")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("800x500")
        win.select("dm:dev|operator")
        win.win.update()
        c = win.chat_canvas

        def earlier() -> str | None:
            found = c.find_withtag("earlier")
            return c.itemcget(found[0], "text") if found else None

        assert earlier() == "Show earlier messages (15)"
        texts = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        assert "line 24" in texts and "line 14" not in texts
        win._on_earlier()
        assert earlier() == "Show earlier messages (5)"
        win._on_earlier()
        assert earlier() is None
        win.select("dm:dev|operator")  # the same chat again keeps what was opened
        assert earlier() is None
    finally:
        win.win.destroy()


def test_a_retargeted_page_is_one_message_at_its_new_slot_not_undelivered(repo: Path):
    """retarget leaves a cancelled copy in the old mailbox under the same id: the chat counts the page once."""
    first = pager.page(repo, "dev", pager.OPERATOR_SLOT, "first")
    held = pager.page(repo, "dev", pager.OPERATOR_SLOT, "later", after=first["id"])
    pager.retarget(repo, held["id"], "qa")
    moved = [m for m in chat.messages(repo) if m["id"] == held["id"]]
    assert len(moved) == 1
    assert moved[0]["to"] == ["qa"] and moved[0]["receipt"] == "Queued"
    assert moved[0]["ts"] == held["ts_utc"]  # still shown when it was sent, not when it moved


def test_tapping_an_agent_who_left_says_so_and_keeps_the_chat(tk_root, repo: Path):
    """A cluster chat keeps a departed agent's messages; tapping its name must not open a broken new chat."""
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select("cluster:core")
        win.open_private("gone")
        assert win.current == "cluster:core" and "gone is no longer on the pager" in win._error.get()
        win.open_private("dev")
        assert win.current == chat.dm_key("dev")
    finally:
        win.win.destroy()


def test_a_long_member_list_grows_the_header_instead_of_spilling_over(tk_root, tmp_path: Path):
    """A big cluster's subtitle wraps; the header grows to hold every line and the title stays clear of it."""
    names = [f"agent{i:02d}" for i in range(40)]
    (tmp_path / pager.CONFIG_NAME).write_text("".join(f"[slots.{n}]\n" for n in names), encoding="utf-8")
    clusters.create(tmp_path, "big", members=names)
    win = mw.MessagesWindow(tk_root, lambda: tmp_path)
    try:
        win.win.geometry("700x500")
        win.select("cluster:big")
        win.win.update()
        h = win.header
        texts = [i for i in h.find_all() if h.type(i) == "text"]
        sub = next(i for i in texts if "agent00" in h.itemcget(i, "text"))
        title = next(i for i in texts if h.itemcget(i, "text") == "big")
        assert h.bbox(sub)[3] <= int(h.cget("height"))
        assert h.bbox(title)[3] <= h.bbox(sub)[1] + 2
        assert h.itemcget(sub, "text").startswith("agent00, ") and " and 32 more" in h.itemcget(sub, "text")
        # every member still has a chip; past three rows they scroll, so the chat keeps its room
        assert len(win.chips.find_withtag("chip")) == 2 * 41
        assert int(win.chips.cget("height")) < float(win.chips.cget("scrollregion").split()[3])
    finally:
        win.win.destroy()


def test_each_chat_keeps_its_own_draft(tk_root, repo: Path):
    """Text typed to one agent must never be waiting in another's compose box."""
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "from dev")
    pager.page(repo, pager.OPERATOR_SLOT, "qa", "from qa")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select(chat.dm_key("dev"))
        win._draft.set("for dev only")
        win.select(chat.dm_key("qa"))
        assert win._draft.get() == ""
        win._draft.set("for qa")
        win.select(chat.dm_key("dev"))
        assert win._draft.get() == "for dev only"
        win.select(chat.dm_key("qa"))
        assert win._draft.get() == "for qa"
    finally:
        win.win.destroy()


def test_a_send_after_the_project_changed_goes_nowhere(tk_root, repo: Path, tmp_path_factory):
    """The other project has a cluster of the same name: the words must not land there."""
    other = tmp_path_factory.mktemp("other")
    (other / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    clusters.create(other, "core", members=["dev"])
    active = [repo]
    win = mw.MessagesWindow(tk_root, lambda: active[0])
    try:
        win.select("cluster:core")
        win._draft.set("meant for the first project")
        active[0] = other
        win.on_send()
        assert chat.messages(other) == [] and chat.messages(repo) == []
        assert "nothing was sent" in win._error.get()
        active[0] = repo
        win.reload(force=True)
        win.select("cluster:core")
        assert win._draft.get() == "meant for the first project"  # kept for where it was typed
    finally:
        win.win.destroy()


def test_a_chat_opened_as_new_turns_read_only_when_the_agent_leaves(tk_root, repo: Path):
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select("new:dev")
        assert win.current == chat.dm_key("dev")
        (repo / pager.CONFIG_NAME).write_text("[slots.main]\n[slots.qa]\n", encoding="utf-8")
        win.reload(force=True)
        assert win.chat["readonly"] == "This agent is no longer on the pager."
    finally:
        win.win.destroy()


def test_the_window_recovers_when_the_project_comes_back(tk_root, repo: Path):
    """No mailbox changed while no project was linked: it must still be read again."""
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "hello")
    active = [repo]
    win = mw.MessagesWindow(tk_root, lambda: active[0])
    try:
        active[0] = None
        win.reload()
        assert win.convs == [] and win.chat_canvas.find_all() == ()
        active[0] = repo
        win.reload()
        assert win.chat is not None and win._error.get() == ""
    finally:
        win.win.destroy()


def test_new_messages_do_not_move_a_reader_who_scrolled_up(tk_root, repo: Path, monkeypatch):
    """The chat draws only its newest page: arrivals must not push the oldest drawn ones off the top."""
    monkeypatch.setattr(mw, "CHAT_PAGE", 3)
    for n in range(5):
        pager.page(repo, pager.OPERATOR_SLOT, "dev", f"message {n}")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.select(chat.dm_key("dev"))
        assert win.chat_limit == 3
        monkeypatch.setattr(win.chat_canvas, "yview", lambda *a: (0.0, 0.5))  # reading further up
        pager.page(repo, pager.OPERATOR_SLOT, "dev", "message 5")
        pager.page(repo, pager.OPERATOR_SLOT, "dev", "message 6")
        win.reload(force=True)
        assert win.chat_limit == 5
    finally:
        win.win.destroy()


def test_a_nest_named_like_a_local_agent_is_listed_apart(tk_root, repo: Path, tmp_path_factory):
    """A bare name means the local one, so the Nest needs its own entry or it cannot be picked."""
    from hive_planner import pager_nests

    other = tmp_path_factory.mktemp("peer")
    (other / pager.CONFIG_NAME).write_text('[nest]\nname = "dev"\n[slots.x]\n', encoding="utf-8")
    pager_nests.link(repo, "dev", other, both=True)
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        offered = list(win.new_combo.cget("values"))
        assert offered.count("dev") == 1 and "dev (Nest)" in offered
        win._new_target.set("dev (Nest)")
        win._start_new()
        assert win.chat["key"] == "nest:dev" and win.chat["kind"] == "nest"
        win._new_target.set("dev")
        win._start_new()
        assert win.chat["key"] == chat.dm_key("dev")
    finally:
        win.win.destroy()


def test_a_chat_asked_for_right_after_a_project_switch_opens(tk_root, repo: Path, tmp_path_factory):
    other = tmp_path_factory.mktemp("switched")
    (other / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    clusters.create(other, "alpha", members=["dev"])
    clusters.create(other, "zulu", members=["dev"])
    active = [repo]
    win = mw.MessagesWindow(tk_root, lambda: active[0])
    try:
        active[0] = other
        win.select("cluster:zulu")  # before the timer has noticed the switch
        assert win.chat["key"] == "cluster:zulu"
    finally:
        win.win.destroy()


def test_a_message_still_queued_is_never_shown_as_read(repo: Path):
    """The cursor passes a queued page's number while the agent has not seen it."""
    first = pager.page(repo, "qa", pager.OPERATOR_SLOT, "first")
    held = pager.page(repo, "qa", pager.OPERATOR_SLOT, "after the first", after=first["id"])
    pager.page(repo, "qa", pager.OPERATOR_SLOT, "unrelated")
    taken = pager.wait(repo, "qa", 5)

    def receipt() -> str:
        return next(m["receipt"] for m in chat.messages(repo) if m["id"] == held["id"])

    assert receipt() == "Queued"
    pager.ack(repo, "qa", taken[0]["seq"])  # releases it
    assert receipt() == "Delivered"
    pager.wait(repo, "qa", 5)
    assert receipt() == "Read"


def test_a_short_window_keeps_the_compose_box_and_leaves_the_chat_room(tk_root, repo: Path):
    """Seen on screen: the box was cut off at the bottom, and a big cluster's chips left no chat."""
    names = [f"agent-number-{n}" for n in range(12)]
    (repo / pager.CONFIG_NAME).write_text("".join(f"[slots.{n}]\n" for n in names), encoding="utf-8")
    clusters.create(repo, "big", members=names)
    tk_root.deiconify()  # a popup of a hidden window is never laid out
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("640x420")
        win.select("cluster:big")
        _spin(tk_root)
        win.set_member(names[3])
        _spin(tk_root)
        assert win.pill.winfo_rooty() + win.pill.winfo_height() <= win.win.winfo_rooty() + win.win.winfo_height()
        assert win.chat_canvas.winfo_height() >= 100
    finally:
        win.win.destroy()
        tk_root.withdraw()


def test_a_long_name_in_the_list_stops_before_the_time(tk_root, repo: Path):
    clusters.create(repo, "a-cluster-with-a-very-long-name", members=["dev"])
    clusters.page_cluster(repo, "a-cluster-with-a-very-long-name", pager.OPERATOR_SLOT, "hello")
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        c = win.list_canvas
        texts = {c.itemcget(i, "text"): c.bbox(i) for i in c.find_all() if c.type(i) == "text"}
        title = next(box for text, box in texts.items() if text.startswith("a-cluster"))
        times = [box for text, box in texts.items() if text.endswith(("AM", "PM")) and box[1] < title[3]
                 and box[3] > title[1]]
        assert times and title[2] < times[0][0]
    finally:
        win.win.destroy()


def _spin(root, seconds: float = 0.8) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        root.update()
        time.sleep(0.02)


def test_a_short_chat_list_cannot_be_wheeled_out_of_place(tk_root, repo: Path):
    pager.page(repo, pager.OPERATOR_SLOT, "dev", "hello")
    tk_root.deiconify()
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        win.win.geometry("940x640")
        _spin(tk_root)
        win.list_canvas.yview_scroll(-5, "units")
        _spin(tk_root, 0.2)
        assert win.list_canvas.canvasy(0) == 0
    finally:
        win.win.destroy()
        tk_root.withdraw()


def test_one_failed_reload_does_not_stop_the_refresh_timer(tk_root, repo: Path, monkeypatch):
    booked = []
    win = mw.MessagesWindow(tk_root, lambda: repo)
    try:
        monkeypatch.setattr(win.win._root(), "after", lambda ms, action=None: booked.append(action))

        def broken():
            raise ValueError("a hand-edited record")

        monkeypatch.setattr(win, "reload", broken)
        with pytest.raises(ValueError):
            win._tick()
        assert booked == [win._tick]
    finally:
        monkeypatch.undo()
        win.win.destroy()


def test_an_empty_read_only_chat_does_not_invite_a_message(tk_root):
    canvas = tk.Canvas(tk_root)
    try:
        mw.draw_chat(canvas, {"kind": "nest", "messages": [], "readonly": "Nest communication is off."}, 400)
        assert [canvas.itemcget(i, "text") for i in canvas.find_all()] == ["No messages yet."]
    finally:
        canvas.destroy()
