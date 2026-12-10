"""Wake claims (spec pager_system R97, SC-016, TL81): one wake per page across every path."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hive_planner import pager, pager_claims
from hive_planner.pager_listen import listen


def _root(tmp_path: Path) -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.w5]\nsession = "s1"\n[slots.b9]\n', encoding="utf-8")
    return tmp_path


def _events(root: Path, name: str) -> list[dict]:
    log = pager.store_paths(root)["pager_log"]
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [e for e in map(json.loads, lines) if e["event"] == name]


def _open_rec(root: Path, page_id: str) -> dict:
    return pager.latest_states(pager.read_slot(pager.slot_mailbox(root, "w5"))[0])[page_id]


def test_first_claim_wins_and_the_next_path_is_skipped(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert pager_claims.claim(root, "w5", rec, "W4")["won"] is True
    lost = pager_claims.claim(root, "w5", rec, "W1")
    assert lost["won"] is False and lost["winner"] == "W4"
    assert [(e["id"], e["path"]) for e in _events(root, "wake")] == [(rec["id"], "W4")]
    assert [(e["path"], e["winner"]) for e in _events(root, "wake_skipped")] == [("W1", "W4")]


def test_a_repage_gets_a_new_claim(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert pager_claims.claim(root, "w5", rec, "W4")["won"] is True
    assert pager_claims.claim(root, "w5", {**rec, "repage_count": 1}, "W4")["won"] is True
    assert sorted(p.name for p in pager_claims.claims_dir(root).iterdir()) == [f"{rec['id']}.0", f"{rec['id']}.1"]


def test_unknown_path_and_unsafe_id_are_refused(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    with pytest.raises(pager.PagerError, match="unknown wake path"):
        pager_claims.claim(root, "w5", rec, "W9")
    with pytest.raises(pager.PagerError, match="cannot be claimed"):
        pager_claims.claim(root, "w5", {**rec, "id": "../x"}, "W4")
    assert not (pager.store_paths(root)["store"] / "x").exists()


def test_cli_claim_exits_zero_won_or_lost_and_refuses_unknown_pages(tmp_path, capsys):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    base = ["--root", str(root), "--json", "claim-wake", "w5"]
    assert pager.main([*base, rec["id"], "--path", "W5"]) == pager.EXIT_OK
    assert pager.main([*base, rec["id"], "--path", "W4"]) == pager.EXIT_OK
    assert pager.main([*base, "000000000000", "--path", "W4"]) == pager.EXIT_REFUSED
    out = capsys.readouterr().out
    assert '"won": true' in out and '"winner": "W5"' in out


def test_closed_page_is_nothing_to_do(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    pager.wait(root, "w5", timeout=0)  # a page is taken before it can be acked (R53)
    pager.ack(root, "w5", rec["seq"])
    result = pager_claims.claim_wake(root, "w5", rec["id"], "W4")
    assert result["won"] is False and result["reason"] == "closed"
    assert not pager_claims.claims_dir(root).exists()


def test_racing_processes_get_exactly_one_win(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    argv = [sys.executable, "-m", "hive_planner.pager", "--root", str(root), "--json", "claim-wake", "w5", rec["id"]]
    procs = [subprocess.Popen([*argv, "--path", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for path in ("W1", "W4", "W5", "W6")]
    results = [(*p.communicate(timeout=60), p.returncode) for p in procs]
    assert all(code == 0 for _out, _err, code in results), results
    assert sum('"won": true' in out for out, _err, _code in results) == 1, results
    assert len(_events(root, "wake")) == 1 and len(_events(root, "wake_skipped")) == 3


def test_log_lines_survive_concurrent_writers(tmp_path):
    """R87, R97: wake and wake_skipped lines come from racing processes, so no line may be lost or torn.
    Unlocked appends lost about 12% of lines and tore about 2% with 8 writers on Windows."""
    child = ("import sys; from pathlib import Path; from hive_planner import pager\n"
             "for i in range(100): pager._log(Path(sys.argv[1]), 'stress', tag=sys.argv[2], i=i)\n")
    procs = [subprocess.Popen([sys.executable, "-c", child, str(tmp_path), str(k)]) for k in range(6)]
    assert all(p.wait(timeout=120) == 0 for p in procs)
    lines = pager.store_paths(tmp_path)["pager_log"].read_text(encoding="utf-8").splitlines()
    events = [json.loads(line) for line in lines]  # a torn line fails here
    assert len(events) == 600
    assert {(e["tag"], e["i"]) for e in events} == {(str(k), i) for k in range(6) for i in range(100)}


def test_watch_then_listener_wakes_once(tmp_path):
    """SC-016 offline: W1 announces the page, so the W4 listener does not wake the chat again."""
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    lines: list[str] = []
    pager.watch(root, "w5", 0, emit=lines.append)
    assert lines == [f"PAGE w5 seq={rec['seq']} id={rec['id']} from=b9"]
    out = io.StringIO()
    assert listen(root, "w5", "s1", seconds=0.3, out=out, poll=0.05) == 0
    assert out.getvalue() == ""
    assert [e["path"] for e in _events(root, "wake")] == ["W1"]


def test_listener_then_watch_wakes_once(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    out = io.StringIO()
    assert listen(root, "w5", "s1", seconds=2, out=out, poll=0.05) == 2
    assert rec["id"] in out.getvalue()
    lines: list[str] = []
    pager.watch(root, "w5", 0, emit=lines.append)
    assert lines == []
    assert [e["path"] for e in _events(root, "wake")] == ["W4"]


def _watch_beat(root: Path, age_s: float) -> None:
    import datetime as dt

    pager.ensure_store(root)
    when = pager._now() - dt.timedelta(seconds=age_s)
    pager._write_small(pager._state_file(root, "w5", "heartbeat"), pager._iso(when))


def test_killed_watch_beat_does_not_leave_the_chat_uncovered(tmp_path):
    """R98, D45: a watch killed by the Monitor timeout leaves a fresh-looking beat and prints nothing more.
    The listener must keep listening and wake the chat for the next page."""
    root = _root(tmp_path)
    _watch_beat(root, age_s=1)  # fresh, but no watch is running
    rec = pager.page(root, "w5", "b9", "after the watch died")
    out = io.StringIO()
    assert listen(root, "w5", "s1", seconds=2, out=out, poll=0.05) == 2
    assert rec["id"] in out.getvalue()
    assert [(e["path"], e["id"]) for e in _events(root, "wake")] == [("W4", rec["id"])]
    assert [e["reason"] for e in _events(root, "listen_note")] == ["reader_live"]


def test_live_reader_is_noted_once_and_does_not_end_the_listener(tmp_path):
    root = _root(tmp_path)
    _watch_beat(root, age_s=1)
    start = time.monotonic()
    assert listen(root, "w5", "s1", seconds=0.4, out=io.StringIO(), poll=0.05) == 0
    assert time.monotonic() - start >= 0.35  # ran to its deadline, did not exit early
    assert len(_events(root, "listen_note")) == 1
    assert [e["reason"] for e in _events(root, "listen_end")] == ["deadline"]  # not ended by the reader


def test_stale_watch_beat_is_not_noted(tmp_path):
    root = _root(tmp_path)
    _watch_beat(root, age_s=pager.HEARTBEAT_STALE_S + 30)
    assert listen(root, "w5", "s1", seconds=0.2, out=io.StringIO(), poll=0.05) == 0
    assert not _events(root, "listen_note")


_STOP_HOOK = Path(__file__).resolve().parents[1] / "scripts" / "pager_stop_hook.py"


def _stop_hook(root: Path, stdin: str = "{}") -> dict:
    env = {**__import__("os").environ, "HIVE_PAGER_ROOT": str(root), "HIVE_PAGER_SLOT": "w5"}
    done = subprocess.run([sys.executable, str(_STOP_HOOK)], input=stdin, env=env,
                          capture_output=True, text=True, check=True, timeout=60)
    return json.loads(done.stdout)


def test_continuation_then_listener_wakes_once(tmp_path):
    """R72, D46: W2 claims the unread page and continues the turn; the listener stays quiet for that page."""
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert _stop_hook(root)["decision"] == "block"
    out = io.StringIO()
    assert listen(root, "w5", "s1", seconds=0.3, out=out, poll=0.05) == 0
    assert out.getvalue() == ""
    assert [(e["path"], e["id"]) for e in _events(root, "wake")] == [("W2", rec["id"])]


def test_listener_then_continuation_wakes_once(tmp_path):
    """R72, D46: W4 woke the chat for the page, so W2 does not continue the turn for it again."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2
    assert _stop_hook(root) == {}
    assert [e["path"] for e in _events(root, "wake")] == ["W4"]


def test_continuation_claims_only_new_pages(tmp_path):
    """A page that arrives after W2 continued once is a new claim: W2 continues for it, not for the first."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "first")
    assert _stop_hook(root)["decision"] == "block"
    assert _stop_hook(root) == {}  # nothing new: the first page's claim is held
    pager.page(root, "w5", "b9", "second")
    blocked = _stop_hook(root)
    assert blocked["decision"] == "block" and blocked["reason"].startswith("1 unread page(s)")


def test_mod_wake_path_turns_the_listener_off_and_keeps_w2(tmp_path):
    """R96, TL80: a slot whose idle path is `mod` (W5) gets no W4 listener; W2 still continues a turn."""
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.w5]\nsession = "s1"\nwake_path = "mod"\n[slots.b9]\n', encoding="utf-8")
    rec = pager.page(tmp_path, "w5", "b9", "hello")
    out = io.StringIO()
    assert listen(tmp_path, "w5", "s1", seconds=0.3, out=out, poll=0.05) == 0
    assert out.getvalue() == "" and _events(tmp_path, "listen_start") == []
    assert _stop_hook(tmp_path)["decision"] == "block"
    assert [(e["path"], e["id"]) for e in _events(tmp_path, "wake")] == [("W2", rec["id"])]


def test_default_wake_path_is_the_listener(tmp_path):
    """R96, D42: with no `wake_path` key the slot's idle path is W4."""
    root = _root(tmp_path)
    assert pager.load_config(root)["slots"]["w5"]["wake_path"] == "listen"
    pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2


def test_subagent_or_teammate_stop_starts_no_wake(tmp_path):
    """R93: a Stop with agent_id fired inside a subagent or teammate; neither W4 nor W2 acts on it."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "for the main agent")
    start = time.monotonic()
    assert listen(root, "w5", "s1", seconds=5, out=io.StringIO(), poll=0.05, agent_id="a-123") == 0
    assert time.monotonic() - start < 2  # returned at once, did not listen
    assert _stop_hook(root, '{"agent_id": "a-123", "session_id": "s1"}') == {}
    assert not _events(root, "wake") and not _events(root, "listen_start")
    assert not pager_claims.claims_dir(root).exists()


def test_prompt_id_joins_listener_and_continuation_to_the_turn(tmp_path):
    """R93, R87: prompt_id from the Stop input goes on listen_start and on each path's wake line."""
    root = _root(tmp_path)
    first = pager.page(root, "w5", "b9", "one")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05, prompt_id="p-1",
                  input_keys=("session_id", "prompt_id", "stop_hook_active")) == 2
    start = _events(root, "listen_start")
    assert [(e["prompt_id"], e["keys"]) for e in start] == [("p-1", ["prompt_id", "session_id", "stop_hook_active"])]
    second = pager.page(root, "w5", "b9", "two")
    assert _stop_hook(root, '{"prompt_id": "p-2"}')["decision"] == "block"
    assert [(e["path"], e["id"], e["prompt_id"]) for e in _events(root, "wake")] == [
        ("W4", first["id"], "p-1"), ("W2", second["id"], "p-2")]


def test_daemon_prunes_claims_of_closed_pages_only(tmp_path):
    root = _root(tmp_path)
    done = pager.page(root, "w5", "b9", "done")
    still = pager.page(root, "w5", "b9", "still open")
    for rec in (done, still):
        assert pager_claims.claim(root, "w5", rec, "W4")["won"] is True
    pager.wait(root, "w5", timeout=0)
    pager.ack(root, "w5", done["seq"])
    assert _open_rec(root, still["id"])["status"] in pager.OPEN_STATES
    pager.serve_once(root)  # both claims are younger than the grace period: nothing goes yet
    assert len(list(pager_claims.claims_dir(root).iterdir())) == 2
    old = time.time() - pager_claims.PRUNE_GRACE_S - 5
    for entry in pager_claims.claims_dir(root).iterdir():
        __import__("os").utime(entry, (old, old))
    pager.serve_once(root)
    assert sorted(p.name for p in pager_claims.claims_dir(root).iterdir()) == [f"{still['id']}.0"]
    assert [e["count"] for e in _events(root, "claims_pruned")] == [1]


def test_prune_keeps_a_young_claim_of_a_page_it_has_not_seen(tmp_path):
    """A page sent after prune read the mailboxes is not in its open ids; its fresh claim must survive."""
    root = _root(tmp_path)
    folder = pager_claims.claims_dir(root)
    folder.mkdir(parents=True)
    (folder / "abc123.0").write_text("{}", encoding="utf-8")  # no such page in any mailbox (yet)
    assert pager_claims.prune(root) == 0 and (folder / "abc123.0").exists()
    assert pager_claims.prune(root, grace_s=-1) == 1


# --- TL72: trace events (R87, R65, R70) ---

def _ends(root: Path) -> list[str]:
    return [e["reason"] for e in _events(root, "listen_end")]


def test_each_listener_exit_writes_one_listen_end_with_its_reason(tmp_path):
    root = _root(tmp_path)
    assert listen(root, "w5", "other", seconds=0.1, out=io.StringIO()) == 0
    assert listen(root, "w5", "s1", seconds=0.1, out=io.StringIO(), agent_id="a1") == 0
    assert listen(root, "w5", "s1", seconds=0.15, out=io.StringIO(), poll=0.05) == 0
    assert _ends(root) == ["unbound", "subagent", "deadline"]
    beat = pager.store_paths(root)["store"] / "listen-w5.beat"
    beat.write_text(json.dumps({"pid": -1, "at": time.time()}), encoding="utf-8")
    assert listen(root, "w5", "s1", seconds=0.1, out=io.StringIO()) == 0
    beat.unlink()
    pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05, prompt_id="p1") == 2
    assert _ends(root)[3:] == ["other_listener", "woke"]
    assert _events(root, "listen_end")[-1]["prompt_id"] == "p1"


def test_mod_path_listener_writes_its_listen_end(tmp_path):
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.w5]\nsession = "s1"\nwake_path = "mod"\n', encoding="utf-8")
    assert listen(tmp_path, "w5", "s1", seconds=0.1, out=io.StringIO()) == 0
    assert _ends(tmp_path) == ["mod_path"]


def test_wake_line_names_the_page_seq(tmp_path):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2
    (wake,) = _events(root, "wake")
    assert (wake["id"], wake["seq"], wake["path"]) == (rec["id"], rec["seq"], "W4")


def test_wait_writes_one_take_per_call_that_returns_pages(tmp_path, monkeypatch):
    root = _root(tmp_path)
    monkeypatch.setenv("HIVE_PAGER_SESSION", "s1")
    a = pager.page(root, "w5", "b9", "one")
    b = pager.page(root, "w5", "b9", "two")
    taken = pager.wait(root, "w5", 1)
    assert pager.wait(root, "w5", 0.1) == []
    (take,) = _events(root, "take")
    assert take["ids"] == [a["id"], b["id"]] == [r["id"] for r in taken]
    assert (take["cursor_before"], take["cursor_after"], take["session"]) == (0, b["seq"], "s1")
    monkeypatch.delenv("HIVE_PAGER_SESSION")
    pager.page(root, "w5", "b9", "three")
    pager.wait(root, "w5", 1)
    assert "session" not in _events(root, "take")[-1]


_SESSION_HOOK = Path(__file__).resolve().parents[1] / "scripts" / "pager_session_hook.py"


def _session_hook(root: Path, mode: str, payload: dict, env_file: Path | None = None) -> str:
    env = {**__import__("os").environ, "HIVE_PAGER_ROOT": str(root)}
    env.pop("CLAUDE_ENV_FILE", None)
    if env_file is not None:
        env["CLAUDE_ENV_FILE"] = str(env_file)
    done = subprocess.run([sys.executable, str(_SESSION_HOOK), mode, "w5"], input=json.dumps(payload), env=env,
                          capture_output=True, text=True, check=True, timeout=60)
    return done.stdout


def test_session_start_exports_slot_and_session_for_the_bound_chat_only(tmp_path):
    root = _root(tmp_path)
    env_file = tmp_path / "env.sh"
    assert _session_hook(root, "session-start", {"session_id": "other"}, env_file) == ""
    assert not env_file.exists()
    assert _session_hook(root, "session-start", {"session_id": "s1"}, env_file) == ""
    assert env_file.read_text(encoding="utf-8") == "export HIVE_PAGER_SLOT=w5\nexport HIVE_PAGER_SESSION=s1\n"


def test_turn_hook_logs_turn_start_with_prompt_id_and_prints_nothing(tmp_path):
    root = _root(tmp_path)
    assert _session_hook(root, "turn", {"session_id": "other", "prompt_id": "p0"}) == ""
    assert _session_hook(root, "turn", {"session_id": "s1", "prompt_id": "p1", "agent_id": "a1"}) == ""
    assert _session_hook(root, "turn", {"session_id": "s1", "prompt_id": "p2"}) == ""
    assert [(e["session"], e["prompt_id"]) for e in _events(root, "turn_start")] == [("s1", "p2")]


# --- TL73: page trace query (R88) ---

def _stages(result: dict) -> list[str]:
    return [e["event"] for e in result["events"]]


def test_page_trace_names_turn_start_missing_after_a_listener_wake(tmp_path):
    from hive_planner import pager_diag
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2
    result = pager_diag.page_trace(root, rec["id"])
    assert _stages(result) == ["page", "wake"] and result["missing"] == "turn_start"


def test_page_trace_follows_a_page_to_its_ack(tmp_path):
    from hive_planner import pager_diag
    root = _root(tmp_path)
    other = pager.page(root, "b9", "w5", "not this one")
    rec = pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2
    _session_hook(root, "turn", {"session_id": "s1", "prompt_id": "p9"})
    (taken,) = pager.wait(root, "w5", 1)
    pager.ack(root, "w5", taken["seq"])
    result = pager_diag.page_trace(root, rec["id"])
    assert _stages(result) == ["page", "wake", "turn_start", "take", "ack"] and result["missing"] is None
    assert result["events"][2]["prompt_id"] == "p9"
    assert pager_diag.page_trace(root, other["id"])["missing"] == "wake"


def test_page_trace_does_not_expect_a_new_turn_after_a_continuation(tmp_path):
    """W2 continues the turn that is ending, so no `turn_start` is expected after it."""
    from hive_planner import pager_diag
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert _stop_hook(root)["decision"] == "block"
    assert pager_diag.page_trace(root, rec["id"])["missing"] == "take"


def test_diag_page_cli_and_unknown_page(tmp_path, capsys):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    assert pager.main(["--root", str(root), "diag", "--page", rec["id"]]) == 0
    assert json.loads(capsys.readouterr().out)["missing"] == "wake"
    from hive_planner import pager_diag
    assert pager_diag.page_trace(root, "nope") == {"page": "nope", "events": [], "missing": "page"}


# --- TL74: routing chain (R86, R76, R77, R25) ---

def test_routing_chain_from_sender_to_aliased_slot_and_back(tmp_path, monkeypatch):
    """One page from `a` to `b` by alias: resolve, mailbox seq, bound listener wakes, others stay quiet, reply returns."""
    monkeypatch.delenv("HIVE_PAGER_SLOT", raising=False)
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.a]\nsession = "sa"\n[slots.b]\naliases = ["bee"]\nsession = "sb"\n', encoding="utf-8")
    root = tmp_path
    assert pager.resolve_slot(pager.load_config(root), "bee") == "b"
    before, _ = pager.read_slot(pager.slot_mailbox(root, "b"))
    rec = pager.page(root, "bee", "a", "please look")
    assert rec["to"] == "b" and rec["seq"] == max((r["seq"] for r in before), default=0) + 1
    assert listen(root, "b", "sa", seconds=0.1, out=io.StringIO()) == 0  # another chat's session id
    out = io.StringIO()
    assert listen(root, "bee", "sb", seconds=2, out=out, poll=0.05) == 2
    assert f"id={rec['id']}" in out.getvalue()
    (taken,) = pager.wait(root, "b", 1)
    reply = pager.page(root, "a", "b", "done", reply_to=taken["id"])
    (got,) = pager.wait(root, "a", 1)
    assert (got["id"], got["reply_to"], got["kind"], got["from"]) == (reply["id"], rec["id"], "reply", "b")


# --- TL78: session list reader (R92, D41) ---

_AGENTS_FIXTURE = json.dumps([
    {"cwd": "D:/x", "kind": "interactive", "name": "agent06", "pid": 11, "sessionId": "s1",
     "startedAt": "2026-12-09T00:00:00Z", "status": "idle", "transcript": "never kept"},
    {"cwd": "D:/y", "kind": "background", "name": "other", "pid": 12, "sessionId": "s2", "status": "busy"},
])


def test_agents_rows_keep_documented_keys_only():
    from hive_planner import pager_sessions
    rows = pager_sessions.parse_agents(_AGENTS_FIXTURE)
    assert [r["sessionId"] for r in rows] == ["s1", "s2"] and "transcript" not in rows[0]
    assert pager_sessions.parse_agents("not json") is None and pager_sessions.parse_agents("{}") is None


def test_session_status_from_agents_and_registry_fallback(tmp_path):
    from hive_planner import pager_sessions
    listing = pager_sessions.list_sessions(run=lambda: _AGENTS_FIXTURE)
    assert pager_sessions.session_status("s1", listing) == {"status": "idle", "source": "agents"}
    assert pager_sessions.session_status("gone", listing)["status"] == "not_listed"
    reg = tmp_path / "sessions"
    reg.mkdir()
    (reg / "11.json").write_text(json.dumps({"sessionId": "s1", "pid": 11, "status": "busy"}), encoding="utf-8")
    fallback = pager_sessions.list_sessions(run=lambda: None, sessions_dir=reg)
    assert pager_sessions.session_status("s1", fallback) == {"status": "busy", "source": "registry"}


def test_status_shows_the_bound_session_state(tmp_path, monkeypatch):
    from hive_planner import pager_sessions
    root = _root(tmp_path)
    calls = []
    monkeypatch.setattr(pager_sessions, "_run_agents", lambda: calls.append(1) or _AGENTS_FIXTURE)
    rows = {r["slot"]: r for r in pager.status(root)["slots"]}
    assert rows["w5"]["session"] == {"status": "idle", "source": "agents"}
    assert "session" not in rows["b9"] and calls == [1]  # one listing per call


# --- TL85: W6 send helper (R95) ---

def test_page_json_returns_notify_name_for_a_bound_listed_target(tmp_path, monkeypatch, capsys):
    from hive_planner import pager_sessions
    monkeypatch.delenv("HIVE_PAGER_SLOT", raising=False)
    root = _root(tmp_path)
    monkeypatch.setattr(pager_sessions, "_run_agents", lambda: _AGENTS_FIXTURE)
    assert pager.main(["--root", str(root), "--json", "page", "w5", "--from", "b9", "--body", "hi"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["notify_name"] == "agent06"
    assert "notify_name" not in _open_rec(root, out["record"]["id"])  # never stored
    assert pager.main(["--root", str(root), "--json", "page", "b9", "--from", "w5", "--body", "hi"]) == 0
    assert "notify_name" not in json.loads(capsys.readouterr().out)  # b9 is not bound


def test_notify_name_comes_from_either_listing_source(tmp_path):
    from hive_planner import pager_sessions
    root = _root(tmp_path)
    reg = pager_sessions.list_sessions(run=lambda: None, sessions_dir=tmp_path / "none")
    assert pager_sessions.notify_name(root, "w5", reg) is None
    unlisted = pager_sessions.list_sessions(run=lambda: "[]")
    assert pager_sessions.notify_name(root, "w5", unlisted) is None
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "11.json").write_text(json.dumps({"sessionId": "s1", "pid": 11, "name": "INSTANCE_06"}),
                                      encoding="utf-8")
    named = pager_sessions.list_sessions(run=lambda: None, sessions_dir=sessions)
    assert pager_sessions.notify_name(root, "w5", named) == "INSTANCE_06"  # registry rows carry the name live


def _listing_s1():
    from hive_planner import pager_sessions
    return pager_sessions.list_sessions(run=lambda: _AGENTS_FIXTURE)


def test_peer_notice_claims_w6_when_no_listener_covers_the_chat(tmp_path):
    """R95, R96: an idle bound chat with no listener gets a W6 notice; the claim keeps a later listener quiet."""
    from hive_planner import pager_sessions
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    notice = pager_sessions.peer_notice(root, rec, _listing_s1())
    assert notice["to"] == "agent06" and notice["page_id"] == rec["id"]
    assert f"Page {rec['id']} from b9" in notice["message"] and "wait w5" in notice["message"]
    assert "hello" not in notice["message"]  # ids only, never the body (R40)
    assert [e["path"] for e in _events(root, "wake")] == ["W6"]
    assert listen(root, "w5", "s1", seconds=0.3, out=io.StringIO(), poll=0.05) == 0  # W4 stays quiet for it
    assert pager_sessions.peer_notice(root, rec, _listing_s1()) is None  # one notice per page


def test_peer_notice_is_not_needed_while_a_listener_is_live(tmp_path):
    from hive_planner import pager_sessions
    root = _root(tmp_path)
    beat = pager.store_paths(root)["store"] / "listen-w5.beat"
    beat.parent.mkdir(parents=True, exist_ok=True)
    beat.write_text(json.dumps({"pid": -1, "at": time.time()}), encoding="utf-8")
    rec = pager.page(root, "w5", "b9", "hello")
    assert pager_sessions.peer_notice(root, rec, _listing_s1()) is None
    assert not _events(root, "wake")  # no claim taken: W4 wakes the chat


def test_page_cli_peer_notice_flag(tmp_path, monkeypatch, capsys):
    from hive_planner import pager_sessions
    monkeypatch.delenv("HIVE_PAGER_SLOT", raising=False)
    root = _root(tmp_path)
    monkeypatch.setattr(pager_sessions, "_run_agents", lambda: _AGENTS_FIXTURE)
    assert pager.main(["--root", str(root), "--json", "page", "w5", "--from", "b9", "--body", "x"]) == 0
    assert "peer_notice" not in json.loads(capsys.readouterr().out)  # opt-in only: no claim without the flag
    assert pager.main(["--root", str(root), "--json", "page", "w5", "--from", "b9", "--body", "y",
                       "--peer-notice"]) == 0
    assert json.loads(capsys.readouterr().out)["peer_notice"]["to"] == "agent06"


# --- TL69: wake text under the output cap (R79, R68) ---

def test_wake_text_with_many_pages_stays_short_and_leads_with_the_take_command(tmp_path):
    """R100 replaced the 20-line list: one PAGE line (the oldest) and a count of the rest."""
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[timing]\nwake_rate = 1000\ndaily_wake_budget = 1000\ndepth_limit = 500\n[slots.w5]\nsession = "s1"\n[slots.b9]\n',
        encoding="utf-8")
    for i in range(200):
        pager.page(tmp_path, "w5", "b9", f"p{i}")
    out = io.StringIO()
    assert listen(tmp_path, "w5", "s1", seconds=10, out=out, poll=0.05) == 2
    text = out.getvalue()
    lines = text.splitlines()
    assert len(text) < 500
    assert lines[0].startswith("Take it with:") and lines[0].endswith("wait w5 --one")
    assert sum(line.startswith("PAGE w5 ") for line in lines) == 1
    assert "id=" in lines[1] and "seq=1 " in lines[1]  # the oldest page
    assert lines[-1].startswith("199 more waiting")


def test_hooks_answer_quietly_when_the_claim_store_is_broken(tmp_path):
    """A store error (here `wakes` is a file, not a folder) gives {} from W2 and exit 0 from W4, no traceback."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "hello")
    folder = pager_claims.claims_dir(root)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.write_text("not a folder", encoding="utf-8")
    assert _stop_hook(root) == {}
    hook = Path(__file__).resolve().parents[1] / "scripts" / "pager_listen_hook.py"
    env = {**__import__("os").environ, "HIVE_PAGER_ROOT": str(root)}
    done = subprocess.run([sys.executable, str(hook), "w5", "1"], input='{"session_id": "s1"}', env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "Traceback" not in done.stderr
    assert _events(root, "listen_start")  # it ran against this store, not the repo's


def test_status_counts_a_live_listener_as_a_reader(tmp_path):
    """R64, TL40(b): a slot with a live W4 listener and no watch is not offline, and the diagnosis says so."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "hello")
    row = pager.status(root, "w5")["slots"][0]
    assert row["offline"] is True and row["listener"] is False
    beat = pager.store_paths(root)["store"] / "listen-w5.beat"
    beat.write_text(json.dumps({"pid": -1, "at": time.time()}), encoding="utf-8")
    row = pager.status(root, "w5")["slots"][0]
    assert row["offline"] is False and row["listener"] is True
    assert "idle listener (W4) is live" in row["diagnosis"]


def test_page_trace_line_carries_from_seq_and_thread(tmp_path):
    """R87: the `page` line names from, to, seq and thread."""
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    (line,) = _events(root, "page")
    assert (line["id"], line["from"], line["to"], line["seq"], line["thread"]) == (
        rec["id"], "b9", "w5", rec["seq"], rec["thread"])


def test_bound_session_cannot_watch_or_claim_another_slot(tmp_path, monkeypatch, capsys):
    """R56, R97: a W1 claim taken by another chat's watch would leave this slot's chat unwoken."""
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    monkeypatch.setenv("HIVE_PAGER_SLOT", "b9")
    assert pager.main(["--root", str(root), "watch", "w5", "--timeout", "0.1"]) == 1
    assert pager.main(["--root", str(root), "claim-wake", "w5", rec["id"], "--path", "W1"]) == 1
    assert "may not use slot 'w5'" in capsys.readouterr().err
    assert not pager_claims.claims_dir(root).exists() or not any(pager_claims.claims_dir(root).iterdir())
    monkeypatch.setenv("HIVE_PAGER_SLOT", "w5")
    assert pager.main(["--root", str(root), "claim-wake", "w5", rec["id"], "--path", "W1"]) == 0


def test_cli_refuses_a_missing_import_file_without_a_traceback(tmp_path, capsys):
    root = _root(tmp_path)
    assert pager.main(["--root", str(root), "--json", "import", str(tmp_path / "nope.md")]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False and "nope.md" in out["error"]


def test_analyze_reads_a_retargeted_page_from_its_new_slot(tmp_path):
    """The old slot's `cancelled` record of a retargeted page must not make its dependents look dead."""
    from hive_planner import pager_diag
    root = _root(tmp_path)
    parent = pager.page(root, "b9", "w5", "parent")
    child = pager.page(root, "w5", "b9", "child", after=parent["id"])
    pager.page(root, "b9", "w5", "grandchild", after=child["id"])
    pager.retarget(root, child["id"], "b9")  # old record in w5 (sorts after b9) is now cancelled
    checks = [f["check"] for f in pager_diag.analyze(root)["findings"]]
    assert "queued_behind_dead_dependency" not in checks


def test_wait_reply_returns_a_re_paged_reply(tmp_path):
    """A reply the daemon re-paged (overdue) is still the answer the sender waits for."""
    root = _root(tmp_path)
    ask = pager.page(root, "b9", "w5", "question")
    reply = pager.page(root, "w5", "b9", "answer", reply_to=ask["id"], ack_within=1)
    later = pager._parse(reply["ts_utc"]) + __import__("datetime").timedelta(seconds=5)
    assert pager.serve_once(root, now=later)["repaged"] >= 1
    assert _open_rec(root, reply["id"])["status"] == "overdue"
    (got,) = pager.wait_reply(root, "w5", ask["id"], 0.1)
    assert got["id"] == reply["id"]


def test_stop_hook_from_a_subfolder_finds_the_project_store(tmp_path):
    """The hook imports from its own checkout and walks up to hive-pager.toml, like the CLI."""
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "hello")
    sub = root / "deep" / "er"
    sub.mkdir(parents=True)
    env = {k: v for k, v in __import__("os").environ.items() if k != "HIVE_PAGER_ROOT"}
    env["HIVE_PAGER_SLOT"] = "w5"
    done = subprocess.run([sys.executable, str(_STOP_HOOK)], input="{}", env=env, cwd=str(sub),
                          capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(done.stdout)["decision"] == "block"


def test_a_garbled_heartbeat_reads_as_stale(tmp_path):
    root = _root(tmp_path)
    pager._state_file(root, "w5", "heartbeat").parent.mkdir(parents=True, exist_ok=True)
    pager._state_file(root, "w5", "heartbeat").write_text("2026-12-0", encoding="utf-8")
    assert pager.status(root, "w5")["slots"][0]["offline"] is True
    assert pager.serve_once(root)["repaged"] == 0


def test_daemon_survives_an_unexpected_error_in_a_cycle(tmp_path, monkeypatch):
    root = _root(tmp_path)
    monkeypatch.setattr(pager, "serve_once", lambda r: (_ for _ in ()).throw(ValueError("bad ack_by")))
    assert pager.serve(root, interval=0, max_cycles=2) == 2
    errors = _events(root, "daemon_error")
    assert len(errors) == 2 and errors[0]["error"] == "ValueError: bad ack_by"


def test_one_bad_record_skips_its_slot_only(tmp_path):
    root = _root(tmp_path)
    bad = pager.page(root, "b9", "w5", "bad")
    fields = {k: bad.get(k) for k in pager.PAGE_FIELDS}
    pager.append_record(root, "b9", {**fields, "id": bad["id"], "status": "pending", "ack_by": "not-a-time"})
    good = pager.page(root, "w5", "b9", "good", ack_within=1)
    report = pager.serve_once(root, now=pager._parse(good["ts_utc"]) + __import__("datetime").timedelta(seconds=5))
    assert report["repaged"] == 1  # w5 served although b9 holds a broken record
    assert [e["slot"] for e in _events(root, "daemon_error")] == ["b9"]
    assert pager.status(root, "b9")["slots"][0]["open"] >= 1  # the view still renders


def test_listener_tolerates_garbled_state_files(tmp_path):
    root = _root(tmp_path)
    store = pager.store_paths(root)["store"]
    store.mkdir(parents=True, exist_ok=True)
    (store / "listen-w5.beat").write_text('{"pid": 1, "at": "x"}', encoding="utf-8")
    (store / "listen-w5.json").write_text('{"woke_seq": "y"}', encoding="utf-8")
    pager.page(root, "w5", "b9", "hello")
    assert listen(root, "w5", "s1", seconds=2, out=io.StringIO(), poll=0.05) == 2


def test_ack_succeeds_when_promotion_after_it_fails(tmp_path, monkeypatch):
    root = _root(tmp_path)
    rec = pager.page(root, "w5", "b9", "hello")
    pager.wait(root, "w5", 1)
    monkeypatch.setattr(pager, "_promote_ready", lambda *a: (_ for _ in ()).throw(pager.LockBusy("busy")))
    assert [r["id"] for r in pager.ack(root, "w5", rec["seq"])] == [rec["id"]]
    assert _events(root, "promote_deferred")


def test_page_is_not_refused_when_the_audit_log_cannot_be_written(tmp_path, monkeypatch):
    """A page already in the mailbox must not be reported as refused (a retry would duplicate it)."""
    root = _root(tmp_path)
    monkeypatch.setattr(pager, "_append_log", lambda r, line: (_ for _ in ()).throw(PermissionError("held")))
    rec = pager.page(root, "w5", "b9", "hello")
    assert _open_rec(root, rec["id"])["status"] == "pending"


def test_archive_keeps_one_line_per_record(tmp_path):
    root = _root(tmp_path)
    pager.page(root, "w5", "b9", "line one\nline two")
    pager.archive(root)
    text = pager.store_paths(root)["archive"].read_text(encoding="utf-8")
    assert len(text.splitlines()) == 1 and r"line one\nline two" in text


def test_wake_prompt_uses_the_configured_wait_timeout(tmp_path):
    (tmp_path / pager.CONFIG_NAME).write_text('[timing]\nwait_timeout_s = 45\n[slots.w5]\n', encoding="utf-8")
    assert "wait w5 --one --timeout 45`" in pager._wake_prompt(tmp_path, "w5")  # R100: one page per take


def test_claim_wake_waits_for_a_queued_page(tmp_path):
    root = _root(tmp_path)
    parent = pager.page(root, "b9", "w5", "parent")
    child = pager.page(root, "w5", "b9", "child", after=parent["id"])
    out = pager_claims.claim_wake(root, "w5", child["id"], "W5")
    assert out["won"] is False and out["reason"] == "not_ready"
    assert not pager_claims.claims_dir(root).exists() or not any(pager_claims.claims_dir(root).iterdir())


def test_listener_hook_serves_the_slot_bound_to_its_session(tmp_path):
    """R75: one registered hook (named slot w5) serves a chat bound to another slot (b9) by session id."""
    from hive_planner.pager_listen import slot_for_session
    (tmp_path / pager.CONFIG_NAME).write_text(
        '[slots.w5]\nsession = "s1"\n[slots.b9]\nsession = "s2"\n', encoding="utf-8")
    assert slot_for_session(tmp_path, "w5", "s1") == "w5"
    assert slot_for_session(tmp_path, "w5", "s2") == "b9"
    assert slot_for_session(tmp_path, "w5", "nobody") == "w5"
    rec = pager.page(tmp_path, "b9", "w5", "to the other chat")
    hook = Path(__file__).resolve().parents[1] / "scripts" / "pager_listen_hook.py"
    env = {**__import__("os").environ, "HIVE_PAGER_ROOT": str(tmp_path)}
    done = subprocess.run([sys.executable, str(hook), "w5", "5"], input='{"session_id": "s2"}', env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and f"id={rec['id']}" in done.stderr and "wait b9" in done.stderr


def test_a_page_moved_to_another_slot_gets_one_wake_there(tmp_path):
    """A page keeps its id and repage count when it moves (retarget after its slot was removed): the claim its
    old slot won must not silence the new slot, and the new slot still gets exactly one wake."""
    root = _root(tmp_path)
    rec = _open_rec(root, pager.page(root, "w5", "b9", "hello")["id"])
    assert pager_claims.claim(root, "w5", rec, "W1")["won"]
    assert not pager_claims.claim(root, "w5", rec, "W4")["won"]  # the same slot: one wake
    assert pager_claims.claim(root, "b9", rec, "W4")["won"]      # moved: its new slot is woken once
    assert not pager_claims.claim(root, "b9", rec, "W1")["won"]
    assert pager_claims.prune(root, grace_s=0) == 0  # the page is open: neither claim goes
