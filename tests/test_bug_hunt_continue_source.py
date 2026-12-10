from __future__ import annotations

import json
from pathlib import Path

from hive_planner.bug_hunt import render_continue_hook
from hive_planner.bug_hunt_continue import _queue_has_candidate, _read_state


def test_source_reads_utf16_le_continue_without_a_bom(tmp_path: Path) -> None:
    path = tmp_path / "continue.json"
    payload = {
        "active": True,
        "pause_seconds": 10,
        "ceiling": 50,
        "committed": 1,
        "consecutive_empty": 0,
    }
    path.write_bytes(json.dumps(payload).encode("utf-16-le"))

    loaded = _read_state(path)

    assert loaded is not None
    assert loaded["active"] is True
    assert loaded["committed"] == 1
    assert 'decode("utf-16-le")' in render_continue_hook()


def test_queue_has_candidate_reads_utf16_le_rank_pass(tmp_path: Path) -> None:
    rank = tmp_path / ".hive" / "bug-hunt" / "rank-pass.json"
    rank.parent.mkdir(parents=True)
    payload = {
        "opened": [],
        "queue": [
            {
                "file": "src/hive_planner/foo.py",
                "signals": {
                    "recent_fix_commits": 0,
                    "thin_test": 1.0,
                    "wiring_hop": 0,
                    "dead_setting": 0,
                    "reverted": 0,
                    "split_stores": 0,
                },
                "findings": 0,
            }
        ],
    }
    rank.write_bytes(json.dumps(payload).encode("utf-16-le"))
    assert _queue_has_candidate(tmp_path, "src/other.py") is True


def test_recovery_limit_does_not_start_another_pass(tmp_path: Path, monkeypatch) -> None:
    """A third recovery-empty must not send followup_message. Ceiling stops return {}."""
    import hive_planner.bug_hunt as ranker
    from hive_planner.bug_hunt_continue import apply_continue

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    (tmp_path / "src" / "b.py").write_text("def b():\n    return 1\n", encoding="utf-8")

    def fake_signals(_path, rel, **_kwargs):
        return (
            {
                "recent_fix_commits": 0.0,
                "thin_test": 1.0,
                "wiring_hop": 0.0,
                "dead_setting": 0.0,
                "reverted": 0.0,
                "split_stores": 0.0,
            },
            2,
            0,
            0,
            0,
        )

    monkeypatch.setattr(ranker, "_signals_for_file", fake_signals)
    state_dir = tmp_path / ".hive" / "bug-hunt"
    state_dir.mkdir(parents=True)
    (state_dir / "rank-pass.json").write_text(
        json.dumps(
            {
                "opened": ["src/other.py"],
                "queue": [
                    {
                        "file": "src/a.py",
                        "signals": {"thin_test": 1},
                        "findings": 0,
                        "score": 2,
                    },
                    {
                        "file": "src/b.py",
                        "signals": {"thin_test": 1},
                        "findings": 0,
                        "score": 1,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "recovery.json").write_text(
        json.dumps(
            {
                "phase": "recovery",
                "attempts": 2,
                "empty_streak": 2,
                "excluded_locations": ["src/other.py"],
                "excluded_folders": ["src"],
                "lenses_used": ["ui-event"],
                "coverage_by_folder": {"src": 1},
                "last_empty_confidence": 1.0,
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "continue.json").write_text(
        json.dumps(
            {
                "active": True,
                "pause_seconds": 0,
                "ceiling": 50,
                "committed": 0,
                "consecutive_empty": 4,
                "file": "src/a.py",
                "scenario": "empty",
                "outcome": "empty",
                "empty_confidence": 0.5,
                "recovery_lens": "configuration",
            }
        ),
        encoding="utf-8",
    )
    payload = apply_continue(tmp_path, sleep=lambda _seconds: None)
    assert payload == {}
    assert json.loads((state_dir / "continue.json").read_text(encoding="utf-8"))["active"] is False


def test_queue_has_candidate_counts_a_recent_change(tmp_path: Path) -> None:
    rank = tmp_path / ".hive" / "bug-hunt" / "rank-pass.json"
    rank.parent.mkdir(parents=True)
    row = {"file": "src/changed.py", "signals": {}, "findings": 0, "score": 1}
    rank.write_text(json.dumps({"opened": [], "queue": [row]}), encoding="utf-8")
    assert _queue_has_candidate(tmp_path, "src/other.py") is False
    rank.write_text(
        json.dumps({"opened": [], "queue": [{**row, "change": 0.5}]}), encoding="utf-8"
    )
    assert _queue_has_candidate(tmp_path, "src/other.py") is True
    assert _queue_has_candidate(tmp_path, "src/changed.py") is False
    rank.write_text(
        json.dumps({"opened": [], "queue": [{**row, "change": "soon"}]}), encoding="utf-8"
    )
    assert _queue_has_candidate(tmp_path, "src/other.py") is False


def test_focus_note_names_changed_lines_and_detector_hints() -> None:
    from hive_planner.bug_hunt_continue import _focus_note

    assert _focus_note({}) == ""
    assert _focus_note({"top_change": "bad", "top_hits": "bad", "top_settled": True}) == ""
    note = _focus_note(
        {
            "top_change": 1.0,
            "top_hits": [{"line": 5, "text": "bare except"}, {"line": True, "text": "x"}, "bad"],
            "top_settled": 2,
        }
    )
    assert "git diff HEAD" in note
    assert "line 5 (bare except)" in note
    assert "line True" not in note
    assert "not confirmed bugs" in note
    assert "found nothing in these same bytes" in note


def test_new_hunt_resets_counts_left_by_an_earlier_hunt(tmp_path: Path) -> None:
    from hive_planner.bug_hunt_continue import reset_hunt_counters

    path = tmp_path / ".hive" / "bug-hunt" / "continue.json"
    reset_hunt_counters(tmp_path)
    assert not path.exists()
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "active": True,
                "pause_seconds": 9,
                "ceiling": 60,
                "committed": 4,
                "consecutive_empty": 2,
                "empty_confidence": 0.86,
                "file": "src/old.py",
                "scenario": "nothing",
                "outcome": "empty",
                "resume_pid": 1,
            }
        ),
        encoding="utf-8",
    )
    reset_hunt_counters(tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "pause_seconds": 9,
        "ceiling": 60,
        "active": False,
        "committed": 0,
        "consecutive_empty": 0,
    }
    path.write_text("[1, 2]", encoding="utf-8")
    reset_hunt_counters(tmp_path)
    assert path.read_text(encoding="utf-8") == "[1, 2]"


def _hunt_files(root: Path, *, opened: list[str], queue_files: list[str]) -> Path:
    folder = root / ".hive" / "bug-hunt"
    folder.mkdir(parents=True, exist_ok=True)
    signals = {
        "recent_fix_commits": 0,
        "thin_test": 1.0,
        "wiring_hop": 0,
        "dead_setting": 0,
        "reverted": 0,
        "split_stores": 0,
    }
    queue = [
        {"file": name, "signals": signals, "score": 1.0, "findings": 0, "lines": 3}
        for name in queue_files
    ]
    (folder / "rank-pass.json").write_text(
        json.dumps({"opened": opened, "queue": queue}), encoding="utf-8"
    )
    for name in queue_files:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("def run(value):\n    return value\n", encoding="utf-8")
    return folder


def test_pass_that_wrote_active_false_early_still_keeps_its_row(tmp_path: Path) -> None:
    """The pass judged a stop the hook does not see. Its outcome row was dropped."""
    from hive_planner.bug_hunt_continue import _outcome_unsaved, apply_continue

    folder = _hunt_files(tmp_path, opened=[], queue_files=["src/a.py", "src/b.py"])
    state = {
        "active": False,
        "pause_seconds": 0,
        "ceiling": 50,
        "committed": 1,
        "consecutive_empty": 0,
        "file": "src/a.py",
        "scenario": "fixed the bound",
        "outcome": "committed",
    }
    (folder / "continue.json").write_text(json.dumps(state), encoding="utf-8")
    assert _outcome_unsaved(tmp_path, state) is True

    assert apply_continue(tmp_path, sleep=lambda _seconds: None) == {}

    rows_file = folder / "rank-rows.jsonl"
    rows = [json.loads(line) for line in rows_file.read_text(encoding="utf-8").splitlines()]
    assert [(row["file"], row["outcome"]) for row in rows] == [("src/a.py", "committed")]
    opened = json.loads((folder / "rank-pass.json").read_text(encoding="utf-8"))["opened"]
    assert opened == ["src/a.py"]
    # A later stop of an ordinary turn sees the same token and adds nothing.
    assert _outcome_unsaved(tmp_path, state) is False
    assert apply_continue(tmp_path, sleep=lambda _seconds: None) == {}
    assert len(rows_file.read_text(encoding="utf-8").splitlines()) == 1


def test_outcome_unsaved_needs_a_file_and_a_row_outcome(tmp_path: Path) -> None:
    from hive_planner.bug_hunt_continue import _outcome_unsaved

    assert _outcome_unsaved(tmp_path, {"file": "src/a.py", "outcome": "empty"}) is False
    _hunt_files(tmp_path, opened=["SRC/A.py"], queue_files=["src/b.py"])
    assert _outcome_unsaved(tmp_path, {"file": "src/b.py", "outcome": "empty"}) is True
    assert _outcome_unsaved(tmp_path, {"file": "./src\\b.py", "outcome": "Empty"}) is True
    assert _outcome_unsaved(tmp_path, {"file": "src/a.py", "outcome": "empty"}) is False
    assert _outcome_unsaved(tmp_path, {"file": "", "outcome": "empty"}) is False
    assert _outcome_unsaved(tmp_path, {"file": "src/b.py", "outcome": "stopped"}) is False
    assert _outcome_unsaved(tmp_path, {"file": "src/b.py"}) is False


def test_a_count_that_is_not_a_number_does_not_break_the_next_pass(tmp_path: Path) -> None:
    """int() on a count such as "two" raised and the chain ended without a message."""
    from hive_planner.bug_hunt_continue import apply_continue

    folder = _hunt_files(tmp_path, opened=[], queue_files=["src/a.py", "src/b.py"])
    state = {
        "active": True,
        "pause_seconds": 0,
        "ceiling": 50,
        "committed": 0,
        "consecutive_empty": "two",
        "file": "src/a.py",
        "scenario": "nothing wrong",
        "outcome": "empty",
        "empty_confidence": 0.9,
    }
    (folder / "continue.json").write_text(json.dumps(state), encoding="utf-8")
    payload = apply_continue(tmp_path, sleep=lambda _seconds: None)
    assert "src/b.py" in payload["followup_message"]


def test_hunt_request_during_the_pause_does_not_end_the_running_hunt(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """The reset dropped the waiting hook's token, so the hunt in progress never continued."""
    import io
    import os
    import time

    from hive_planner import bug_hunt_continue as hook

    folder = _hunt_files(tmp_path, opened=["src/a.py"], queue_files=["src/b.py"])
    (tmp_path / ".git").mkdir()
    waiting = {
        "active": False,
        "pause_seconds": 30,
        "ceiling": 50,
        "committed": 3,
        "consecutive_empty": 1,
        "file": "src/a.py",
        "scenario": "s",
        "outcome": "committed",
        "resume_pid": os.getpid(),
        "resume_deadline": time.time() + 600,
    }
    token = folder / "continue.json"
    token.write_text(json.dumps(waiting), encoding="utf-8")
    queue_before = (folder / "rank-pass.json").read_bytes()
    assert hook.hunt_waiting(tmp_path) is True

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"prompt": "run a bug hunt"})))
    assert hook.main() == 0
    assert json.loads(capsys.readouterr().out) == {}
    assert json.loads(token.read_text(encoding="utf-8")) == waiting
    assert (folder / "rank-pass.json").read_bytes() == queue_before

    # A token whose hook is gone, or whose wait ran out, is not a running hunt.
    token.write_text(json.dumps({**waiting, "resume_deadline": time.time() - 5}), encoding="utf-8")
    assert hook.hunt_waiting(tmp_path) is False
    token.write_text(json.dumps({**waiting, "resume_pid": True}), encoding="utf-8")
    assert hook.hunt_waiting(tmp_path) is False
    plain = {key: value for key, value in waiting.items() if not key.startswith("resume_")}
    token.write_text(json.dumps(plain), encoding="utf-8")
    assert hook.hunt_waiting(tmp_path) is False
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"prompt": "run a bug hunt"})))
    assert hook.main() == 0
    capsys.readouterr()
    fresh = json.loads(token.read_text(encoding="utf-8"))
    assert fresh["committed"] == 0 and fresh["consecutive_empty"] == 0
    assert json.loads((folder / "rank-pass.json").read_text(encoding="utf-8"))["opened"] == []
