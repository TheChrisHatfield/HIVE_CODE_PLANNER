"""CodeSpec runs unattended: commands, file names, task lists and result notes it must get right."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hive_planner import implementation_loop as loop


def _commands(root: Path, **commands: str) -> None:
    folder = root / ".hive" / "implementation-loop"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "commands.json").write_text(json.dumps(commands), encoding="utf-8")


def _python(code: str) -> str:
    return f'"{sys.executable}" -c "{code}"'


def test_a_failing_command_with_quotes_fails(tmp_path: Path) -> None:
    _commands(tmp_path, build=_python("raise SystemExit(7)"))
    assert loop._run_named_command(tmp_path, "build").returncode == 7


def test_a_command_that_asks_for_input_does_not_hang(tmp_path: Path) -> None:
    _commands(tmp_path, build=_python("input()"))
    assert loop._run_named_command(tmp_path, "build", timeout_seconds=60).returncode == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Windows quoting")
def test_windows_paths_keep_their_backslashes() -> None:
    assert loop._split_command('"C:\\Program Files\\x.exe" -q') == ["C:\\Program Files\\x.exe", "-q"]
    assert loop._split_command("py run.py C:\\tmp\\") == ["py", "run.py", "C:\\tmp\\"]
    with pytest.raises(ValueError):
        loop._split_command('x "unclosed')


def test_non_ascii_and_spaced_file_names_are_read_as_written(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in ("café.py", "a b.py"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert sorted(loop._dirty_paths(tmp_path)) == ["a b.py", "café.py"]


def test_key_files_are_never_committed(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in (".env", ".env.local", ".env.example", "credentials.json", "id_rsa", "app.py"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert sorted(loop._paths_for_commit(tmp_path, "f", [])) == [".env.example", "app.py"]


def test_a_commented_out_task_is_skipped_and_left_unticked() -> None:
    text = "## A\n\n<!--\n- [ ] T999 switched off\n-->\n- [ ] T001 real\n"
    task_id, _heading, body = loop._first_open_task(text)
    assert task_id == "T001"
    done = loop._check_off_task(text, task_id, body)
    assert "- [x] T001 real" in done and "- [ ] T999 switched off" in done


@pytest.mark.parametrize("written", ["pass", "Pass", "**pass**", "`pass`", "pass."])
def test_a_decorated_outcome_still_counts(written: str) -> None:
    entries = loop.parse_result_entries(f"- task: T1\n  role: checker\n  outcome: {written}\n")
    assert entries[0]["outcome"] == "pass"


@pytest.mark.parametrize("written", ["passed", "not pass"])
def test_a_different_word_is_not_a_pass(written: str) -> None:
    entries = loop.parse_result_entries(f"- task: T1\n  role: checker\n  outcome: {written}\n")
    assert entries[0]["outcome"] != "pass"


@pytest.mark.parametrize(
    "tasks",
    [
        "## A\n\n```\n- [x] T001 example\n```\n- [ ] T001 real\n",
        "## A\n\n- [x] T001 old\n\n## B\n\n- [ ] T001 new\n",
    ],
)
def test_an_open_task_is_never_mistaken_for_a_committed_one(tasks: str) -> None:
    assert loop._done_task_heading(tasks, "T001") is None


def test_blank_state_values_stay_blank() -> None:
    state = loop.LoopState.from_dict({"feature": None, "status": None, "pr_url": None})
    assert (state.feature, state.status, state.pr_url) == ("", "idle", "")


def test_a_missing_wiring_audit_is_the_agents_to_fix() -> None:
    found = loop.diagnose_checker_blocker("wiring-audit fail: Missing wiring audit attestation at x")
    assert found["class"] == "wiring-audit-needed" and found["repairable"] is True


def test_recovery_commits_only_what_it_regenerated(tmp_path: Path) -> None:
    git = lambda *a: subprocess.run(  # noqa: E731
        ["git", "-c", "user.email=a@b", "-c", "user.name=t", *a], cwd=tmp_path, check=True, capture_output=True, text=True
    )
    git("init", "-q")
    for name in ("generated.md", "mine.py"):
        (tmp_path / name).write_text("one", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    (tmp_path / "generated.md").write_text("two", encoding="utf-8")
    (tmp_path / "mine.py").write_text("two", encoding="utf-8")
    git("add", "mine.py")  # the user's own staged work
    loop._commit_regenerated(tmp_path, "f", ["generated.md"])
    assert git("show", "--name-only", "--format=", "HEAD").stdout.split() == ["generated.md"]
    assert "mine.py" in git("status", "--porcelain").stdout


def test_the_time_limit_holds_when_the_command_leaves_a_process_running(tmp_path: Path) -> None:
    (tmp_path / "leaves_one.py").write_text(
        "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])",
        encoding="utf-8",
    )
    _commands(tmp_path, build=f'"{sys.executable}" leaves_one.py')
    started = time.monotonic()

    result = loop._run_named_command(tmp_path, "build", timeout_seconds=3)

    assert result.returncode == 124
    assert time.monotonic() - started < 20
