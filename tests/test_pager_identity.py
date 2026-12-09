"""hive-pager R102 (agent ids), R103 (self-join policy, auto join, tools) and R104 (prune)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hive_planner import mcp_server, pager
from hive_planner import pager_onboard as onboard
from hive_planner import pager_prune

REPO = Path(__file__).resolve().parents[1]
DAY = 86400


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


def _config(root: Path, text: str = "") -> Path:
    (root / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return root


# --- R102: ids ---

def test_an_agent_id_is_stable_short_and_hides_the_session():
    ident = pager.agent_id("7db3c14d-5186-4af4-aca0-0d6302dd8f71")
    assert ident == pager.agent_id("7db3c14d-5186-4af4-aca0-0d6302dd8f71")
    assert ident.startswith("ag-") and len(ident) == 11 and "7db3c14d" not in ident
    assert pager.agent_id("other") != ident


def test_a_bound_slot_can_be_paged_by_its_agent_id(tmp_path: Path):
    root = _config(tmp_path, '[slots.qa]\nsession = "s-qa"\n[slots.lead]\n')
    rec = pager.page(root, pager.agent_id("s-qa"), "lead", "by id")
    assert rec["to"] == "qa"


def test_join_with_no_name_uses_the_agent_id(tmp_path: Path):
    root = _config(tmp_path)
    result = onboard.join(root, None, "s1")
    assert result["slot"] == result["id"] == pager.agent_id("s1")


def test_an_id_that_is_another_slots_name_is_refused(tmp_path: Path):
    ident = pager.agent_id("s1")
    with pytest.raises(pager.PagerError, match="already used"):
        pager.parse_config({"slots": {"qa": {"session": "s1"}, ident: {}}})


def test_whoami_and_roster(tmp_path: Path):
    root = _config(tmp_path, "[slots.lead]\n")
    onboard.join(root, "qa", "s1")
    pager.page(root, "qa", "lead", "hi")
    me = onboard.whoami(root, "s1")
    assert me["id"] == pager.agent_id("s1") and me["slot"] == "qa" and me["listener"] is False
    assert onboard.whoami(root, "nobody")["slot"] is None
    rows = {r["slot"]: r for r in onboard.roster(root)}
    assert rows["qa"]["id"] == pager.agent_id("s1") and rows["qa"]["unread"] == 1 and rows["qa"]["bound"]
    assert rows["lead"]["id"] is None and not rows["lead"]["bound"]
    assert "session" not in rows["qa"]  # the id names the chat; session ids stay out of the roster


# --- R103: policy and auto join ---

def test_self_join_off_refuses_join(tmp_path: Path):
    root = _config(tmp_path, '[onboard]\nself_join = "off"\n')
    with pytest.raises(pager.PagerError, match="self-join is off"):
        onboard.join(root, "qa", "s1")


@pytest.mark.parametrize("text, match", [
    ('[onboard]\nself_join = "always"\n', "self_join must be"),
    ("[onboard]\nprune_idle_days = 14\n", "unknown onboard key"),  # moved to [prune] idle_days (R105)
    ("[prune]\nidle_days = 0\n", "prune.idle_days must be a positive"),
    ('[prune]\nauto = "sometimes"\n', "prune.auto must be"),
    ("[prune]\ncolour = 1\n", "unknown prune key")])
def test_bad_onboard_and_prune_settings_are_refused(tmp_path: Path, text: str, match: str):
    with pytest.raises(pager.PagerError, match=match):
        pager.load_config(_config(tmp_path, text))


def test_auto_join_only_in_auto_mode_and_only_for_a_new_unbound_chat(tmp_path: Path):
    root = _config(tmp_path)
    assert onboard.auto_join(root, "s1") is None  # default mode is `request`
    _config(root, '[onboard]\nself_join = "auto"\n')
    assert onboard.auto_join(root, "s1", "resume") is None  # a resumed chat keeps what it had
    joined = onboard.auto_join(root, "s1", "startup")
    assert joined["slot"] == pager.agent_id("s1")
    assert onboard.auto_join(root, "s1", "startup") is None  # already bound


def test_the_session_hook_auto_joins_a_new_chat(tmp_path: Path):
    root = _config(tmp_path, '[onboard]\nself_join = "auto"\n')
    env = {**os.environ, "HIVE_PAGER_ROOT": str(root)}
    env.pop("CLAUDE_ENV_FILE", None)
    stdin = json.dumps({"session_id": "new-chat", "source": "startup"})
    done = subprocess.run([sys.executable, str(REPO / "scripts" / "pager_session_hook.py"), "session-start", "auto"],
                          input=stdin, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout == ""
    assert pager.load_config(root)["slots"][pager.agent_id("new-chat")]["session"] == "new-chat"


def test_mcp_join_whoami_roster_and_leave(tmp_path: Path):
    root = _config(tmp_path)
    (root / "pyproject.toml").write_text('[project]\nname = "scratch"\n', encoding="utf-8")
    base = {"root": str(root), "session": "s-mcp"}
    joined = mcp_server._tool_pager_join({**base, "slot": "qa"})
    assert joined["ok"] and joined["slot"] == "qa" and "runtime brief for slot qa" in joined["brief"]
    assert mcp_server._tool_pager_whoami(base)["slot"] == "qa"
    assert [r["slot"] for r in mcp_server._tool_pager_roster({"root": str(root)})["slots"]] == ["qa"]
    assert mcp_server._tool_pager_leave(base)["left"] == ["qa"]
    refused = mcp_server._tool_pager_join({"root": str(root), "slot": "qa"})  # no session anywhere
    assert refused["ok"] is False and "no session id" in refused["error"]
    assert {"pager_join", "pager_leave", "pager_whoami", "pager_roster", "pager_prune"} <= set(
        mcp_server.list_tool_names())


# --- R104: prune ---

def _age(root: Path, slot: str, days: float) -> None:
    """Make every file of the slot look `days` old."""
    old = time.time() - days * DAY
    for path in pager_prune._slot_files(root, slot):
        os.utime(path, (old, old))


@pytest.fixture
def world(tmp_path: Path):
    """A project, a fake ~/.claude: sessions (running chats) and projects (transcripts)."""
    (tmp_path / "proj").mkdir()
    root = _config(tmp_path / "proj")
    sessions = tmp_path / "sessions"
    projects = tmp_path / "projects" / "p1"
    sessions.mkdir()
    projects.mkdir(parents=True)
    return root, sessions, projects


def _kw(world) -> dict:
    root, sessions, projects = world
    return {"sessions_dir": sessions, "projects_dir": projects.parent}


def _transcript(world, session: str) -> None:
    (world[2] / f"{session}.jsonl").write_text("{}\n", encoding="utf-8")


def _running(world, session: str) -> None:
    (world[1] / "123.json").write_text(json.dumps({"sessionId": session, "pid": os.getpid()}), encoding="utf-8")


def test_nothing_to_prune_in_a_fresh_project(world):
    root = world[0]
    onboard.join(root, "qa", "s1")
    _transcript(world, "s1")
    steps = pager_prune.plan(root, **_kw(world))
    assert steps["unbind"] == steps["retire"] == steps["orphans"] == [] and steps["claims"] == 0
    assert "nothing to prune" in pager_prune.plan_text(steps)


def test_a_gone_chat_is_unbound_and_a_named_slot_keeps_its_table(world):
    root = world[0]
    onboard.join(root, "qa", "gone")
    steps = pager_prune.plan(root, **_kw(world))
    assert [r["slot"] for r in steps["unbind"]] == ["qa"] and "no transcript" in steps["unbind"][0]["reason"]
    pager_prune.apply(root, **_kw(world))
    config = pager.load_config(root)
    assert "qa" in config["slots"] and config["slots"]["qa"]["session"] is None


def test_a_running_chat_is_never_pruned(world):
    root = world[0]
    onboard.join(root, "qa", "live")
    _running(world, "live")
    _age(root, "qa", 400)
    assert pager_prune.plan(root, **_kw(world))["unbind"] == []


def test_an_idle_closed_chat_is_unbound_only_after_the_idle_limit(world):
    root = world[0]
    onboard.join(root, "qa", "s1")
    _transcript(world, "s1")
    pager.ensure_store(root)
    (pager._state_file(root, "qa", "cursor")).write_text("0", encoding="utf-8")
    _age(root, "qa", 3)
    assert pager_prune.plan(root, **_kw(world))["unbind"] == []
    _age(root, "qa", 30)
    assert [r["slot"] for r in pager_prune.plan(root, **_kw(world))["unbind"]] == ["qa"]
    assert pager_prune.plan(root, idle_days=60, **_kw(world))["unbind"] == []


def test_an_idle_agent_id_slot_is_retired_and_its_mail_kept(world):
    root = world[0]
    _config(root, "[slots.lead]\n")
    slot = onboard.join(root, None, "gone")["slot"]
    rec = pager.page(root, slot, "lead", "old mail")
    pager.wait(root, slot, 1)
    pager.ack(root, slot, rec["seq"])
    _age(root, slot, 30)
    steps = pager_prune.plan(root, **_kw(world))
    assert [r["slot"] for r in steps["retire"]] == [slot]
    result = pager_prune.apply(root, **_kw(world))
    assert result["retired"] == [slot] and slot not in pager.load_config(root)["slots"]
    retired = list((pager.store_paths(root)["store"] / "retired").glob(f"{slot}-*.jsonl"))
    assert len(retired) == 1 and "old mail" in retired[0].read_text(encoding="utf-8")
    assert not list(pager.store_paths(root)["slots"].glob(f"{slot}.*"))
    assert (root / pager.CONFIG_NAME).read_text(encoding="utf-8") == "[slots.lead]\n"


def test_an_agent_id_slot_with_open_pages_is_not_retired(world):
    root = world[0]
    _config(root, "[slots.lead]\n")
    slot = onboard.join(root, None, "gone")["slot"]
    pager.page(root, slot, "lead", "still open")
    _age(root, slot, 30)
    steps = pager_prune.plan(root, **_kw(world))
    assert steps["retire"] == [] and [r["slot"] for r in steps["unbind"]] == [slot]


def test_a_duplicate_binding_keeps_the_sorted_first_slot(world):
    root = world[0]
    _config(root, '[slots.bbb]\nsession = "s1"\n[slots.aaa]\nsession = "s1"\n')
    _running(world, "s1")
    steps = pager_prune.plan(root, **_kw(world))
    assert steps["duplicates"] == [{"slot": "bbb", "kept": "aaa"}]
    pager_prune.apply(root, **_kw(world))
    slots = pager.load_config(root)["slots"]
    assert slots["aaa"]["session"] == "s1" and slots["bbb"]["session"] is None


def test_orphan_files_are_cleared_and_orphan_mail_is_kept(world):
    root = world[0]
    store = pager.ensure_store(root)
    _config(root, "[slots.ghost]\n[slots.lead]\n")
    _closed_page(root, "ghost", "closed mail")  # a removed slot whose pages are all closed
    _config(root, "[slots.lead]\n")
    for path in store["slots"].glob("ghost.*"):
        if path.suffix not in (".jsonl", ".cursor"):
            path.unlink()  # keep the test's file list to the mailbox and cursor
    (store["store"] / "listen-ghost.beat").write_text("{}", encoding="utf-8")
    (store["slots"] / "_config.lock").write_text("", encoding="utf-8")
    steps = pager_prune.plan(root, **_kw(world))
    assert steps["orphans"] == ["listen-ghost.beat", "slots/ghost.cursor", "slots/ghost.jsonl"]
    pager_prune.apply(root, **_kw(world))
    assert not (store["slots"] / "ghost.cursor").exists() and not (store["store"] / "listen-ghost.beat").exists()
    assert (store["slots"] / "_config.lock").exists()
    assert list((store["store"] / "retired").glob("ghost-*.jsonl"))


def test_the_plan_changes_nothing_and_the_cli_shows_it(world, capsys):
    root = world[0]
    onboard.join(root, "qa", "gone")
    before = (root / pager.CONFIG_NAME).read_bytes()
    assert pager.main(["--root", str(root), "prune"]) == 0
    assert "prune plan" in capsys.readouterr().out
    assert (root / pager.CONFIG_NAME).read_bytes() == before
    assert pager.main(["--root", str(root), "prune", "--idle-days", "0"]) == 1


def test_an_orphan_mailbox_with_open_pages_stays(world):
    """R54: a removed slot's open pages stay visible until they close."""
    root = world[0]
    _config(root, "[slots.gone]\n[slots.lead]\n")
    pager.page(root, "gone", "lead", "still open")
    _config(root, "[slots.lead]\n")
    steps = pager_prune.plan(root, **_kw(world))
    assert not any(rel.startswith("slots/gone.") for rel in steps["orphans"])


# --- R105: compaction, expiry, automatic prune ---

def _closed_page(root: Path, slot: str, body: str) -> dict:
    rec = pager.page(root, slot, "lead", body)
    pager.wait(root, slot, 1)
    pager.ack(root, slot, rec["seq"])
    return rec


def test_split_keeps_open_pinned_close_and_newest_records():
    t_old, t_new = "2026-01-01T00:00:00Z", "2026-12-08T00:00:00Z"
    recs = [
        {"seq": 1, "id": "a", "status": "pending", "ts_utc": t_old},
        {"seq": 2, "id": "a", "status": "acked", "ts_utc": t_old},          # old closed: dropped
        {"seq": 3, "id": "b", "status": "acked", "ts_utc": t_old},          # old closed but pinned
        {"seq": 4, "id": "c", "status": "pending", "ts_utc": t_old},        # open: kept
        {"seq": 5, "id": "d", "status": "cancelled", "kind": "close", "ts_utc": t_old},  # thread close
        {"seq": 6, "id": "e", "status": "acked", "ts_utc": t_new},          # closed recently: kept
        {"seq": 7, "id": "f", "status": "acked", "ts_utc": t_old},          # newest record: seq floor
    ]
    cutoff = pager._parse("2026-12-01T00:00:00Z")
    keep, drop = pager_prune.split_records(recs, cutoff, pinned={"b"})
    assert [r["seq"] for r in drop] == [1, 2]
    assert [r["seq"] for r in keep] == [3, 4, 5, 6, 7]


def test_compaction_moves_old_closed_records_to_history_and_seqs_keep_rising(world):
    root = world[0]
    _config(root, "[slots.qa]\n[slots.lead]\n")
    old = [_closed_page(root, "qa", f"old {i}") for i in range(3)]
    live = pager.page(root, "qa", "lead", "open one")
    later = time.time() + 30 * DAY  # a month later, the old pages are past keep_closed_days
    steps = pager_prune.plan(root, now=later, scope="safe", **_kw(world))
    assert steps["compact"] == [{"slot": "qa", "drop": 6, "keep": 1}] and steps["unbind"] == []
    result = pager_prune.apply(root, now=later, scope="safe", **_kw(world))
    assert result["compacted"] == {"qa": 6}
    records, _ = pager.read_slot(pager.slot_mailbox(root, "qa"))
    assert [r["id"] for r in records] == [live["id"]]
    history = list((pager.store_paths(root)["store"] / "history").glob("qa-*.jsonl"))
    assert len(history) == 1 and all(r["id"] in history[0].read_text(encoding="utf-8") for r in old)
    nxt = pager.page(root, "qa", "lead", "after compaction")
    assert nxt["seq"] > live["seq"] and pager.unread_count(root, "qa") == 2  # no seq reuse, nothing lost


def test_old_history_and_retired_files_expire(world):
    root = world[0]
    store = pager.ensure_store(root)["store"]
    for folder in ("history", "retired"):
        (store / folder).mkdir()
        (store / folder / "x-2026-01.jsonl").write_text("{}\n", encoding="utf-8")
    later = time.time() + 120 * DAY
    assert pager_prune.plan(root, now=later, **_kw(world))["expired"] == ["history/x-2026-01.jsonl",
                                                                          "retired/x-2026-01.jsonl"]
    pager_prune.apply(root, now=later, **_kw(world))
    assert not list((store / "history").iterdir()) and not list((store / "retired").iterdir())


def test_auto_prune_is_safe_by_default_and_runs_once_per_interval(world):
    root = world[0]
    onboard.join(root, "qa", "gone")  # a stale binding: only `full` would remove it
    first = pager_prune.auto(root, **_kw(world))
    assert first is not None and first["scope"] == "safe" and first["unbound"] == []
    assert pager_prune.auto(root, **_kw(world)) is None  # inside every_hours
    assert pager_prune.auto(root, now=time.time() + 25 * 3600, **_kw(world)) is not None
    assert pager.load_config(root)["slots"]["qa"]["session"] == "gone"


def test_auto_prune_full_mode_unbinds_and_off_mode_does_nothing(world):
    root = world[0]
    _config(root, '[prune]\nauto = "full"\n')
    onboard.join(root, "qa", "gone")
    assert pager_prune.auto(root, **_kw(world))["unbound"] == ["qa"]
    _config(root, '[prune]\nauto = "off"\n')
    assert pager_prune.auto(root, now=time.time() + 30 * DAY, **_kw(world)) is None


def test_a_busy_prune_lock_skips_the_run(world):
    root = world[0]
    with pager._slot_lock(root, "_prune"):
        assert pager_prune.auto(root, **_kw(world)) is None
