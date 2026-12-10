"""The launcher's Remove and Delete cluster buttons say what happened and leave no dead pick behind."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from hive_planner import pager, pager_clusters, pager_onboard
from hive_planner.launcher import pager_panel


@pytest.fixture
def panel(tmp_path: Path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        app = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    app.withdraw()
    (tmp_path / pager.CONFIG_NAME).write_text("[slots.alice]\n[slots.carol]\n", encoding="utf-8")
    pager_clusters.create(tmp_path, "builders", members=["alice"])
    said: list[str] = []
    monkeypatch.setattr(pager_panel.messagebox, "showwarning", lambda title, text: said.append(text))
    monkeypatch.setattr(pager_panel.messagebox, "askyesno", lambda *a, **k: True)
    it = pager_panel.PagerPanel(lambda: tmp_path)
    it.snap = {"root": str(tmp_path)}
    monkeypatch.setattr(it, "refresh", lambda force=False: None)
    yield it, tmp_path, said
    app.destroy()


def test_remove_of_a_non_member_says_so(panel):
    it, root, said = panel
    it.pick.set("carol")
    it.into.set("builders")
    it.on_remove()
    assert len(said) == 1 and "not in cluster" in said[0]
    assert pager.load_config(root)["clusters"]["builders"]["members"] == ["alice"]


def test_remove_of_a_member_still_works(panel):
    it, root, said = panel
    it.pick.set("alice")
    it.into.set("builders")
    it.on_remove()
    assert said == [] and pager.load_config(root)["clusters"]["builders"]["members"] == []


def test_delete_clears_the_picked_cluster(panel):
    it, root, said = panel
    it.into.set("builders")
    it.on_delete()
    assert said == [] and "builders" not in pager.load_config(root)["clusters"]
    assert it.into.get() == ""


def _registry(tmp_path: Path, rows: list[tuple[str, str, Path]]) -> Path:
    base = tmp_path / "registry"
    base.mkdir()
    for n, (session, name, cwd) in enumerate(rows):
        cwd.mkdir(exist_ok=True)
        (base / f"{n}.json").write_text(
            json.dumps({"sessionId": session, "pid": os.getpid(), "cwd": str(cwd), "name": name}), encoding="utf-8")
    (base / "junk.json").write_text("{not json", encoding="utf-8")
    return base


def test_open_chats_lists_only_this_projects_chats(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    (root / pager.CONFIG_NAME).write_text('[slots.fixer]\nsession = "in-root"\n', encoding="utf-8")
    nested = root / "other-pager"
    nested.mkdir()
    (nested / pager.CONFIG_NAME).write_text("", encoding="utf-8")
    base = _registry(tmp_path, [("in-root", "a", root), ("in-sub", "b", root / "src"),
                                ("elsewhere", "c", tmp_path / "away"), ("own-pager", "d", nested)])
    chats = pager_onboard.open_chats(root, base)
    assert [(c["session"], c["slot"]) for c in chats] == [("in-root", "fixer"), ("in-sub", None)]


def test_join_and_leave_buttons_sign_the_picked_chat_up_and_off(panel, monkeypatch):
    it, root, said = panel
    (root / pager.CONFIG_NAME).write_text('[onboard]\nself_join = "off"\n', encoding="utf-8")
    monkeypatch.setattr(pager_panel.messagebox, "showinfo", lambda title, text: None)
    monkeypatch.setattr(pager_onboard, "hooks_installed", lambda root: True)
    chat = {"session": "chat-1", "name": "Fix it", "id": pager.agent_id("chat-1"), "slot": None}
    it._load_chats([chat])
    it.chat_pick.set(pager_panel.chat_label(chat))
    it.join_name.set("fixer")
    it.on_join()
    assert said == [] and pager.load_config(root)["slots"]["fixer"]["session"] == "chat-1"
    joined = {**chat, "slot": "fixer"}
    it._load_chats([joined])
    assert it.chat_pick.get() == pager_panel.chat_label(joined)  # the same chat stays picked
    it.on_leave()
    assert said == [] and not pager.load_config(root)["slots"]["fixer"].get("session")


def test_join_button_refuses_a_name_another_chat_holds(panel):
    it, root, said = panel
    pager_onboard.join(root, "fixer", "chat-1")
    chat = {"session": "chat-2", "name": "Other", "id": pager.agent_id("chat-2"), "slot": None}
    it._load_chats([chat])
    it.chat_pick.set(pager_panel.chat_label(chat))
    it.join_name.set("fixer")
    it.on_join()
    assert len(said) == 1 and "belongs to another chat" in said[0] and "--force" not in said[0]


def test_buttons_act_on_the_real_state_not_the_listed_one(panel):
    it, root, said = panel
    pager_onboard.join(root, "self-made", "chat-1")  # after the list was read, which still says "not joined"
    chat = {"session": "chat-1", "name": "Fix it", "id": pager.agent_id("chat-1"), "slot": None}
    it._load_chats([chat])
    it.chat_pick.set(pager_panel.chat_label(chat))
    it.on_join()
    assert len(said) == 1 and "already on the pager" in said[0] and "--force" not in said[0]
    said.clear()
    it.on_leave()
    assert said == [] and not pager.load_config(root)["slots"]["self-made"].get("session")
    it.on_leave()
    assert said == ["That chat is not on the pager."]


def test_hooks_are_not_installed_into_a_project_switched_to_during_the_question(panel, tmp_path: Path, monkeypatch):
    it, root, said = panel
    other = tmp_path / "other"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text("", encoding="utf-8")

    def switch(title, message):
        it.root_of = lambda: other
        it.snap = {"root": str(other)}
        return True

    monkeypatch.setattr(pager_panel.messagebox, "askyesno", switch)
    chat = {"session": "chat-9", "name": "x", "id": pager.agent_id("chat-9"), "slot": None}
    it._load_chats([chat])
    it.chat_pick.set(pager_panel.chat_label(chat))
    it.on_join()
    assert len(said) == 1 and "no hooks were installed" in said[0]
    assert not pager_onboard.hooks_installed(other) and not pager_onboard.hooks_installed(root)


def test_open_chats_when_only_a_parent_folder_has_a_pager(tmp_path: Path):
    (tmp_path / pager.CONFIG_NAME).write_text("", encoding="utf-8")
    root = tmp_path / "project"
    base = _registry(tmp_path, [("in-root", "a", root), ("in-sub", "b", tmp_path / "project" / "src")])
    assert [c["session"] for c in pager_onboard.open_chats(root, base)] == ["in-root", "in-sub"]
