"""A blocked CodeSpec loop says why, and mechanical gaps do not block it."""

from __future__ import annotations

import subprocess
from pathlib import Path

from hive_planner import implementation_loop as loop


def _state_dir(root: Path) -> Path:
    folder = root / ".hive" / "implementation-loop"
    folder.mkdir(parents=True)
    return folder


def test_the_block_reason_survives_a_reload_and_is_dropped_when_unblocked(tmp_path: Path) -> None:
    _state_dir(tmp_path)
    state = loop.LoopState(feature="f", status="blocked", blocked_reason="git push failed")
    loop._save_state(tmp_path, state)
    assert loop._load_state(tmp_path).blocked_reason == "git push failed"
    state.status = "running"
    loop._save_state(tmp_path, state)
    assert loop._load_state(tmp_path).blocked_reason == ""


def test_a_blocked_loop_is_not_described_as_not_started() -> None:
    blocked = loop.LoopState(status="blocked", blocked_reason="git push failed.")
    assert "git push failed" in loop._not_running(blocked)
    assert "start first" in loop._not_running(loop.LoopState(status="idle"))


def test_a_block_saved_without_a_reason_still_says_what_to_run() -> None:
    assert "test:full" in loop._saved_block_reason({"status": "blocked"})
    assert loop._saved_block_reason({"status": "running"}) == ""


def test_the_summary_keeps_the_lines_that_name_the_failure() -> None:
    noise = "\n".join(["{", '  "ok": false', "}", "ok: agents-lint", "FAIL: impact-map-drift - +10 rows"])
    done = subprocess.CompletedProcess(["x"], 1, stdout=noise, stderr="")
    assert loop._failure_summary(done) == "FAIL: impact-map-drift - +10 rows"
    bare = subprocess.CompletedProcess(["x"], 1, stdout="", stderr="boom\n")
    assert loop._failure_summary(bare) == "boom"
    assert len(loop._failure_summary(subprocess.CompletedProcess(["x"], 1, "z" * 5000, ""))) == 600


def test_a_new_source_file_is_added_to_the_maps_before_the_section_check(tmp_path: Path) -> None:
    maps = tmp_path / "docs" / "change-impact"
    maps.mkdir(parents=True)
    (maps / "project-map.md").write_text("# Project Map\n", encoding="utf-8")
    (maps / "test-map.md").write_text("# Test Map\n", encoding="utf-8")
    module = tmp_path / "src" / "pkg" / "new_module.py"
    module.parent.mkdir(parents=True)
    module.write_text('"""New."""\n', encoding="utf-8")
    loop._refresh_generated_files(tmp_path, "no-such-feature")
    assert "new_module.py" in (maps / "project-map.md").read_text(encoding="utf-8")


def test_the_refresh_leaves_a_project_without_maps_alone(tmp_path: Path) -> None:
    loop._refresh_generated_files(tmp_path, "no-such-feature")
    assert not (tmp_path / "docs").exists()


def test_only_a_ticked_task_counts_as_committed() -> None:
    text = "## Slice A\n\n- [x] TL61 re-offer keeps the id\n- [ ] TL62 later\n"
    assert loop._done_task_heading(text, "TL61 re-offer keeps the id") == "Slice A"
    assert loop._done_task_heading("## B\n\n- [x] T001 add a module\n", "T001") == "B"  # id-style tasks
    assert loop._done_task_heading(text, "TL62 later") is None
    assert loop._done_task_heading(text, "") is None


def test_a_block_set_in_the_middle_of_a_task_is_left_to_the_human(tmp_path: Path) -> None:
    spec = tmp_path / "docs" / "specs" / "f"
    spec.mkdir(parents=True)
    (spec / "tasks.md").write_text("## S\n\n- [ ] T001 open\n", encoding="utf-8")
    _state_dir(tmp_path)
    state = loop.LoopState(feature="f", status="blocked", current_task="T001")
    assert loop._retest_block(tmp_path, state) is None


def test_blocker_evidence_hides_secrets_under_longer_names() -> None:
    from hive_planner.implementation_loop import _redact_blocker_evidence

    for line in (
        "OPENAI_API_KEY=sk-hunter2",
        "GITHUB_TOKEN=ghp_hunter2",
        "AWS_SECRET_ACCESS_KEY=hunter2",
        "DB_PASSWORD: hunter2",
        '"password": "hunter2"',
        "https://user:hunter2@host/repo",
    ):
        assert "hunter2" not in _redact_blocker_evidence(line), line
    for plain in ("https://host:8080/path", "the tokenizer failed on line 4"):
        assert _redact_blocker_evidence(plain) == plain
