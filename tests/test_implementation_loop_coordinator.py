"""Tests for Python implementation-loop coordinator gates."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hive_planner.implementation_loop import (
    GIT_IDENTITY,
    PACK_1,
    PACK_4,
    RETROSPECTIVE_HEADER,
    CoordinatorError,
    LoopState,
    _append_retrospective,
    _ensure_proposal_stub,
    _open_or_reuse_pull_request,
    _retrospective_due,
    _check_off_task,
    _dirty_paths,
    _dirty_scope_preflight,
    _is_documentation_dirty,
    _is_repo_root_agents_md,
    _is_start_blocking_dirty,
    _last_outcome,
    _plan_file_targets,
    _push_enabled,
    _gh,
    _git as loop_git,
    _run_named_command,
    coordinator_accept,
    coordinator_check,
    coordinator_commit,
    codespec_progress_text,
    codespec_role_for,
    codespec_step_states,
    coordinator_handoff,
    coordinator_start,
    diagnose_checker_blocker,
    install_implementation_loop,
    parse_result_entries,
    render_cursor_command,
    render_role_coordinator,
)


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(GIT_IDENTITY)
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
        check=check,
    )


@pytest.fixture()
def loop_root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / ".hive").mkdir()
    (root / ".hive" / "project.json").write_text(json.dumps({"project_name": "proj"}), encoding="utf-8")
    (root / "docs" / "specs" / "feature-x").mkdir(parents=True)
    (root / "docs" / "delta" / "20_micro").mkdir(parents=True)
    (root / "docs" / "delta" / "20_micro" / "feature-x.md").write_text("# micro\n", encoding="utf-8")
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, SPEC_CREATION_TASKS_TAIL

    (root / "docs" / "specs" / "feature-x" / "spec.md").write_text(
        "# spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8"
    )
    (root / "docs" / "specs" / "feature-x" / "plan.md").write_text("# plan\n", encoding="utf-8")
    (root / "docs" / "specs" / "feature-x" / "tasks.md").write_text(
        "# tasks\n\n## Slice\n\n- [ ] T001 do the thing\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (root / "AGENTS.md").write_text("# AGENTS\n\n## Active feature\n\n**feature-x**\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "proj"\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )
    _git(root, "init")
    _git(root, "checkout", "-b", "feature-x")
    (root / "README.md").write_text("ok\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "init")
    return root


def _install_ready(root: Path, pack: str = PACK_4) -> None:
    install_implementation_loop(root, pack)
    commands_path = root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    gate = 'py -3.11 -c "raise SystemExit(0)"'
    commands["build"] = gate
    commands["test:quick"] = gate
    commands["test:full"] = gate
    commands["push"] = False
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "install loop")


def _write_result(root: Path, task: str, role: str, outcome: str, question: str = "") -> None:
    path = root / ".hive/implementation-loop/result.md"
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    existing += f"\n- task: {task}\n  role: {role}\n  outcome: {outcome}\n  evidence: test\n"
    if question:
        existing += f"  question: {question}\n"
    path.write_text(existing, encoding="utf-8")


def _pass_roles_to_reviewer(root: Path, task: str = "T001") -> None:
    coordinator_handoff(root, "coder")
    _write_result(root, task, "coder", "pass")
    coordinator_accept(root, "coder")
    coordinator_handoff(root, "checker")
    _write_result(root, task, "checker", "pass")
    coordinator_accept(root, "checker")
    coordinator_handoff(root, "reviewer")


def test_handoff_and_accept_normalize_role_case(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    handed = coordinator_handoff(loop_root, "Coder")
    assert handed.ok is True
    assert handed.role == "coder"
    _write_result(loop_root, "T001", "coder", "pass")
    accepted = coordinator_accept(loop_root, "CODER")
    assert accepted.ok is True
    assert accepted.role == "coder"


def test_loop_and_config_share_feature_id_grammar() -> None:
    from hive_planner.config import validate_feature_id
    from hive_planner.implementation_loop import _validate_feature_id

    for value in ("feature-x", "Feature Name_v2+@#", "bad_feature"):
        assert _validate_feature_id(value) == validate_feature_id(value)
    for value in ("../secret", "bad/feature", "feature:name"):
        with pytest.raises(CoordinatorError):
            _validate_feature_id(value)
        with pytest.raises(ValueError):
            validate_feature_id(value)


def test_start_rejects_invalid_feature_id(loop_root: Path) -> None:
    _install_ready(loop_root)
    with pytest.raises(CoordinatorError, match="invalid feature id"):
        coordinator_start(loop_root, "../secret")


def test_start_auto_allows_unrelated_dirty_after_preflight(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_ready(loop_root)
    (loop_root / "scratch.py").write_text("dirt\n", encoding="utf-8")
    sleeps: list[float] = []
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)
    started = coordinator_start(loop_root, "feature-x")
    assert started.dirty_confidence == 0.85
    assert started.dirty_confidence_tier == "medium"
    assert started.dirty_auto_start is True
    assert started.unrelated_dirty == ["scratch.py"]
    assert any("preflight passed" in reason for reason in started.dirty_confidence_reasons)
    assert sleeps == [9, 9, 9]


def test_start_blocks_unrelated_dirty_after_failed_preflight(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "scratch.py").write_text("dirt\n", encoding="utf-8")
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    fail_gate = "cmd /c exit 3" if sys.platform == "win32" else "/bin/sh -c 'exit 3'"
    commands["build"] = fail_gate
    commands["test:quick"] = fail_gate
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    with pytest.raises(CoordinatorError, match="low-confidence dirty") as exc:
        coordinator_start(loop_root, "feature-x")
    assert exc.value.fields["dirty_confidence"] == 0.25
    assert exc.value.fields["dirty_confidence_tier"] == "low"
    assert exc.value.fields["dirty_auto_start"] is False
    assert any("preflight failed" in reason for reason in exc.value.fields["dirty_confidence_reasons"])


def test_start_auto_allows_documentation_only_dirty(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "notes.md").write_text("documentation\n", encoding="utf-8")

    started = coordinator_start(loop_root, "feature-x")

    assert started.ok is True
    assert started.dirty_confidence == 0.85
    assert started.dirty_confidence_tier == "medium"
    assert started.dirty_auto_start is True
    assert started.unrelated_dirty == ["notes.md"]


def test_plan_file_targets_splits_multiple_backtick_paths(loop_root: Path) -> None:
    plan = loop_root / "docs" / "specs" / "feature-x" / "plan.md"
    plan.write_text(
        "# plan\n\n## File targets\n\n"
        "| File | Change |\n|------|--------|\n"
        "| `src/one.py`, `src/two.py`, and `.cursor/hooks.json` | runtime |\n",
        encoding="utf-8",
    )

    assert _plan_file_targets(loop_root, "feature-x") == [
        "src/one.py",
        "src/two.py",
        ".cursor/hooks.json",
    ]


def test_plan_file_targets_accepts_annotated_heading(loop_root: Path) -> None:
    plan = loop_root / "docs" / "specs" / "feature-x" / "plan.md"
    plan.write_text(
        "# plan\n\n## File targets (working copy unless noted)\n\n"
        "| File | Change |\n|------|--------|\n"
        "| `code-improvements/personaplex-migrate/moshi/moshi/server.py` | serve |\n",
        encoding="utf-8",
    )

    assert _plan_file_targets(loop_root, "feature-x") == [
        "code-improvements/personaplex-migrate/moshi/moshi/server.py",
    ]


def test_start_blocks_overlap_when_plan_heading_is_annotated(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs/specs/feature-x/plan.md").write_text(
        "# plan\n\n## File targets (working copy unless noted)\n\n"
        "| File | Change |\n|------|--------|\n| `src/shared.py` | both |\n",
        encoding="utf-8",
    )
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    before = (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8")
    _ready_feature(
        loop_root,
        "feature-y",
        "# plan\n\n## File targets (working copy unless noted)\n\n"
        "| File | Change |\n|------|--------|\n| src/shared.py | same |\n",
    )
    with pytest.raises(CoordinatorError, match="declared file overlap") as exc:
        coordinator_start(loop_root, "feature-y", allow_dirty=True, force_feature=True)
    assert exc.value.fields.get("overlap") == ["src/shared.py"]
    assert (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8") == before


def test_start_auto_allows_unrelated_agent_configuration_after_preflight(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_ready(loop_root)
    (loop_root / ".cursor" / "commands").mkdir(parents=True, exist_ok=True)
    (loop_root / ".cursor" / "commands" / "changed.md").write_text(
        "agent instructions\n", encoding="utf-8"
    )
    sleeps: list[float] = []
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    started = coordinator_start(loop_root, "feature-x")

    assert started.dirty_confidence_tier == "medium"
    assert started.dirty_auto_start is True
    assert ".cursor/commands/changed.md" in started.unrelated_dirty
    assert sleeps == [9, 9, 9]


def test_start_still_blocks_secret_dirty_path(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / ".env").write_text("TOKEN=redacted\n", encoding="utf-8")

    with pytest.raises(CoordinatorError, match="low-confidence dirty") as exc:
        coordinator_start(loop_root, "feature-x")

    assert exc.value.fields["dirty_confidence_tier"] == "low"
    assert ".env" in exc.value.fields["unrelated_dirty"]


def test_start_still_blocks_destructive_configuration_dirty_path(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "production.yml").write_text("delete: false\n", encoding="utf-8")

    with pytest.raises(CoordinatorError, match="low-confidence dirty"):
        coordinator_start(loop_root, "feature-x")


@pytest.mark.parametrize(
    "path",
    [
        "secrets.md",
        "tokens.txt",
        ".env.md",
        ".env.local",
        "config/.env.production",
        "secrets.json",
        "config/auth.yaml",
        "auth.json",
        "password.txt",
        "oauth_client.json",
        "api_key.json",
        "api_keys.json",
        "api-keys.yaml",
        "access_keys.txt",
        "apikeys.json",
        "private_keys.md",
        "id_rsa",
        "id_ed25519.pub",
    ],
)
def test_secret_named_paths_are_start_blocking(path: str) -> None:
    assert _is_start_blocking_dirty(path) is True


def test_start_blocking_allows_benign_keys_doc() -> None:
    assert not _is_start_blocking_dirty("docs/keys.md")


def test_start_blocks_secret_named_doc_before_documentation_shortcut(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "secrets.md").write_text("notes\n", encoding="utf-8")

    with pytest.raises(CoordinatorError, match="low-confidence dirty") as exc:
        coordinator_start(loop_root, "feature-x")

    assert exc.value.fields["dirty_confidence_tier"] == "low"
    assert exc.value.fields["dirty_auto_start"] is False
    assert "secrets.md" in exc.value.fields["unrelated_dirty"]


def test_dirty_scope_preflight_failure_stops_cascade_without_pause(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda root, key, **kwargs: (calls.append(key), subprocess.CompletedProcess([key], 1, "", "boom"))[1],
    )
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    ok, reasons = _dirty_scope_preflight(loop_root)

    assert ok is False
    assert calls == ["build"]
    assert sleeps == []
    assert reasons[0] == "loop 1/4 failed"
    assert "build preflight failed" in reasons


def test_dirty_scope_preflight_runs_four_loops_with_nine_second_pauses(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda root, key, **kwargs: (calls.append(key), subprocess.CompletedProcess([key], 0, "", ""))[1],
    )
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    ok, reasons = _dirty_scope_preflight(loop_root)

    assert ok is True
    assert calls == ["build"] * 4
    assert sleeps == [9, 9, 9]
    assert [r for r in reasons if r.startswith("loop ")] == [
        "loop 1/4 build preflight passed",
        "loop 2/4 build preflight passed",
        "loop 3/4 build preflight passed",
        "loop 4/4 build preflight passed",
    ]


def test_dirty_scope_preflight_fails_closed_when_a_later_loop_fails(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    outcomes = iter([0, 0, 1])

    def fake_run(root: Path, key: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(key)
        return subprocess.CompletedProcess([key], next(outcomes), "", "flaky")

    monkeypatch.setattr("hive_planner.implementation_loop._run_named_command", fake_run)
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    ok, reasons = _dirty_scope_preflight(loop_root)

    assert ok is False
    assert len(calls) == 3
    assert sleeps == [9, 9]
    assert "loop 3/4 failed" in reasons


def test_dirty_scope_preflight_unresolved_command_does_not_cascade(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda root, key, **kwargs: (
            calls.append(key),
            subprocess.CompletedProcess([key], 127, "", f"commands.json missing {key}"),
        )[1],
    )
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    ok, reasons = _dirty_scope_preflight(loop_root)

    assert ok is False
    assert calls == ["build", "test:quick"]
    assert sleeps == []
    assert "unresolved preflight command; no cascade retry" in reasons


def test_dirty_scope_preflight_does_not_retry_missing_command(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    sleeps: list[float] = []
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda root, key, **kwargs: (calls.append(key), subprocess.CompletedProcess([key], 127, "", "commands.json missing build"))[1]
        if key == "build"
        else (calls.append(key), subprocess.CompletedProcess([key], 1, "", "quick failed"))[1],
    )
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)

    ok, _ = _dirty_scope_preflight(loop_root)

    assert ok is False
    assert calls == ["build", "test:quick"]
    assert sleeps == []


def test_root_agents_md_is_documentation_class_not_start_blocking() -> None:
    assert _is_documentation_dirty("AGENTS.md")
    assert _is_documentation_dirty("./AGENTS.md")
    assert not _is_start_blocking_dirty("AGENTS.md")
    assert not _is_start_blocking_dirty("./AGENTS.md")


def test_documentation_dirty_treats_mdc_as_safe() -> None:
    assert _is_documentation_dirty(".cursor/rules/foo.mdc")
    assert _is_documentation_dirty("notes.md")


def test_dirty_scope_preflight_prefers_build_over_quick(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_ready(loop_root)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["build"] = "py -3.11 -c \"raise SystemExit(0)\""
    commands["test:quick"] = "cmd /c exit 3" if sys.platform == "win32" else "/bin/sh -c 'exit 3'"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    sleeps: list[float] = []
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", sleeps.append)
    ok, reasons = _dirty_scope_preflight(loop_root)
    assert ok is True
    assert sleeps == [9, 9, 9]
    assert "loop 1/4 build preflight passed" in reasons
    assert not any("test:quick" in r for r in reasons)


def test_start_auto_approves_dirty_root_agents_without_allow_dirty(loop_root: Path) -> None:
    _install_ready(loop_root)
    agents = loop_root / "AGENTS.md"
    agents.write_text(agents.read_text(encoding="utf-8") + "\nchange\n", encoding="utf-8")

    started = coordinator_start(loop_root, "feature-x")

    assert started.ok is True
    assert started.dirty_confidence_tier == "medium"
    assert started.dirty_auto_start is True
    assert "AGENTS.md" in started.unrelated_dirty


def test_start_blocks_infrastructure_markdown_when_preflight_fails(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / ".cursor" / "rules").mkdir(parents=True, exist_ok=True)
    (loop_root / ".cursor" / "rules" / "changed.mdc").write_text("rule\n", encoding="utf-8")
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    fail_gate = "cmd /c exit 3" if sys.platform == "win32" else "/bin/sh -c 'exit 3'"
    commands["build"] = fail_gate
    commands["test:quick"] = fail_gate
    commands_path.write_text(json.dumps(commands), encoding="utf-8")

    with pytest.raises(CoordinatorError, match="low-confidence dirty") as exc:
        coordinator_start(loop_root, "feature-x")

    assert exc.value.fields["dirty_confidence_tier"] == "low"
    assert exc.value.fields["dirty_auto_start"] is False
    assert ".cursor/rules/changed.mdc" in exc.value.fields["unrelated_dirty"]


def test_start_allows_dirty_declared_feature_target(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs/specs/feature-x/plan.md").write_text(
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n"
        "| `src/ok.py` | implement |\n",
        encoding="utf-8",
    )
    (loop_root / "src").mkdir()
    (loop_root / "src/ok.py").write_text("already edited\n", encoding="utf-8")

    started = coordinator_start(loop_root, "feature-x")

    assert started.ok is True
    state = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    assert "src/ok.py" in state["baseline_dirty"]
    assert "src/ok.py" in started.related_dirty
    assert "src/ok.py" in started.feature_scope
    assert started.unrelated_dirty == []


def test_start_allow_dirty_and_handoff_cap(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_ready(loop_root)
    (loop_root / "scratch.py").write_text("dirt\n", encoding="utf-8")
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", lambda _seconds: None)
    started = coordinator_start(loop_root, "feature-x", allow_dirty=True)
    assert started.ok is True
    assert started.task == "T001"
    coordinator_handoff(loop_root, "coder")
    state_path = loop_root / ".hive/implementation-loop/state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["round_trips"] = 10
    state_path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(CoordinatorError, match="round_trips"):
        coordinator_handoff(loop_root, "coder")
    again = coordinator_handoff(loop_root, "coder", continue_after_cap=True)
    assert again.round_trips == 11


def _ready_feature(root: Path, feature: str, plan: str, task: str = "T001 other work") -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, SPEC_CREATION_TASKS_TAIL

    spec = root / "docs" / "specs" / feature
    spec.mkdir(parents=True, exist_ok=True)
    (spec / "spec.md").write_text("# spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
    (spec / "plan.md").write_text(plan, encoding="utf-8")
    (spec / "tasks.md").write_text(
        f"# tasks\n\n## Slice\n\n- [ ] {task}\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (root / "docs" / "delta" / "20_micro" / f"{feature}.md").write_text("# micro\n", encoding="utf-8")
    (root / "AGENTS.md").write_text(f"# AGENTS\n\n## Active feature\n\n**{feature}**\n", encoding="utf-8")


def test_start_blocks_declared_file_overlap(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs/specs/feature-x/plan.md").write_text(
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| `src/shared.py` | both |\n",
        encoding="utf-8",
    )
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    before = (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8")
    _ready_feature(
        loop_root,
        "feature-y",
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| src/shared.py | same |\n| `.hive/skip.json` | ignored |\n",
    )
    with pytest.raises(CoordinatorError, match="declared file overlap") as exc:
        coordinator_start(loop_root, "feature-y", allow_dirty=True, force_feature=True)
    assert exc.value.fields.get("overlap") == ["src/shared.py"]
    assert "dirty" not in exc.value.fields
    assert (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8") == before

    started = coordinator_start(
        loop_root,
        "feature-y",
        allow_dirty=True,
        force_feature=True,
        allow_overlap=True,
    )
    assert started.ok is True
    assert started.feature == "feature-y"


def test_start_complete_feature_still_needs_force_when_another_is_running(loop_root: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    before = (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8")
    _ready_feature(loop_root, "feature-y", "# plan\n")
    (loop_root / "docs/specs/feature-y/tasks.md").write_text(
        "# tasks\n\n- [x] T001 done\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    with pytest.raises(CoordinatorError, match="loop is running") as exc:
        coordinator_start(loop_root, "feature-y", allow_dirty=True)
    assert "feature-x" in str(exc.value)
    assert (loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8") == before
    started = coordinator_start(loop_root, "feature-y", allow_dirty=True, force_feature=True)
    assert started.ok is True
    assert started.blocked_reason == "complete"
    assert started.feature == "feature-y"


def test_start_blocks_overlap_when_plan_is_utf16_le_without_bom(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs/specs/feature-x/plan.md").write_text(
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| `src/shared.py` | both |\n",
        encoding="utf-8",
    )
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    _ready_feature(
        loop_root,
        "feature-y",
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| src/shared.py | same |\n",
    )
    plan = loop_root / "docs/specs/feature-y/plan.md"
    plan.write_bytes(plan.read_bytes().decode("utf-8").encode("utf-16-le"))
    with pytest.raises(CoordinatorError, match="declared file overlap"):
        coordinator_start(loop_root, "feature-y", allow_dirty=True, force_feature=True)


def test_start_overlap_directory_prefix_and_hive_ignored(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "docs/specs/feature-x/plan.md").write_text(
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| `src/pkg/` | tree |\n| `.hive/state.json` | skip |\n",
        encoding="utf-8",
    )
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    _ready_feature(
        loop_root,
        "feature-y",
        "# plan\n\n## File targets\n\n| File | Change |\n|------|--------|\n| `Src/Pkg/Mod.py` | child |\n| `.hive/state.json` | skip |\n",
    )
    if sys.platform == "win32":
        with pytest.raises(CoordinatorError, match="declared file overlap") as exc:
            coordinator_start(loop_root, "feature-y", force_feature=True, allow_dirty=True)
        assert exc.value.fields.get("overlap") == ["Src/Pkg/Mod.py"]
    else:
        started = coordinator_start(loop_root, "feature-y", force_feature=True, allow_dirty=True)
        assert started.ok is True


def test_start_force_feature_resets_result_when_task_id_matches(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    spec = loop_root / "docs" / "specs" / "feature-y"
    spec.mkdir(parents=True)
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, SPEC_CREATION_TASKS_TAIL

    (spec / "spec.md").write_text("# spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
    (spec / "plan.md").write_text("# plan\n", encoding="utf-8")
    (spec / "tasks.md").write_text(
        "# tasks\n\n## Slice\n\n- [ ] T001 other work\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (loop_root / "AGENTS.md").write_text("# AGENTS\n\n## Active feature\n\n**feature-y**\n", encoding="utf-8")
    (loop_root / "docs" / "delta" / "20_micro" / "feature-y.md").write_text("# micro\n", encoding="utf-8")
    started = coordinator_start(loop_root, "feature-y", allow_dirty=True, force_feature=True)
    assert started.ok is True
    assert started.round_trips == 0
    result = (loop_root / ".hive/implementation-loop/result.md").read_text(encoding="utf-8")
    assert "outcome: pass" not in result
    assert "feature-y" in result or "T001" in result
    state = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    assert state["feature"] == "feature-y"
    assert state["round_trips"] == 0


def test_handoff_refuses_when_current_task_already_checked(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    tasks.write_text("# tasks\n\n## Slice\n\n- [x] T001 do the thing\n- [ ] T002 later\n", encoding="utf-8")
    with pytest.raises(CoordinatorError, match="not an open checkbox") as exc:
        coordinator_handoff(loop_root, "coder")
    assert exc.value.fields.get("task") == "T001"


def test_commit_refuses_when_current_task_already_checked(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    tasks.write_text("# tasks\n\n## Slice\n\n- [x] T001 do the thing\n- [ ] T002 later\n", encoding="utf-8")
    with pytest.raises(CoordinatorError, match="not an open checkbox"):
        coordinator_commit(loop_root)
    assert "- [ ] T002 later" in tasks.read_text(encoding="utf-8")


def test_is_repo_root_agents_md_ignores_nested_copies() -> None:
    assert _is_repo_root_agents_md("AGENTS.md") is True
    assert _is_repo_root_agents_md("./AGENTS.md") is True
    assert _is_repo_root_agents_md(".cursor/plugins/hive-continual-learning/AGENTS.md") is False
    assert _is_repo_root_agents_md("docs/AGENTS.md") is False
    assert _is_repo_root_agents_md("AGENTS.md.bak") is False


def test_commit_does_not_block_on_dirty_root_agents_md(loop_root: Path) -> None:
    _install_ready(loop_root)
    agents = loop_root / "AGENTS.md"
    agents.write_text(agents.read_text(encoding="utf-8") + "\n- extra\n", encoding="utf-8")
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    # Pre-existing AGENTS.md dirt is baseline: it stays unstaged, not committed.
    assert "AGENTS.md" in _dirty_paths(loop_root)


def test_commit_allows_nested_plugin_agents_md(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    nested = loop_root / ".cursor" / "plugins" / "hive-continual-learning" / "AGENTS.md"
    nested.parent.mkdir(parents=True)
    nested.write_text("# plugin notes\n", encoding="utf-8")
    report = coordinator_commit(loop_root)
    assert report.ok is True


def test_commit_checks_off_current_task_not_first_open(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    tasks.write_text(
        "# tasks\n\n## Slice\n\n- [ ] T001 do the thing\n- [ ] T002 later\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    tasks.write_text(
        "# tasks\n\n## Slice\n\n- [ ] T000 inserted first\n- [ ] T001 do the thing\n- [ ] T002 later\n"
        + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    text = tasks.read_text(encoding="utf-8")
    assert "- [ ] T000 inserted first" in text
    assert "- [x] T001 do the thing" in text
    assert "- [ ] T002 later" in text


def test_commit_keeps_crlf_tasks_file_line_endings(loop_root: Path) -> None:
    """Check-off must write tasks.md back with the line endings it read.

    Text-mode write_text on Windows turned each saved CRLF into CR CR LF, one more CR per
    commit. Reading in text mode hides that (CR CR LF reads as two newlines), so compare bytes.
    """
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    body = "# tasks\n\n## Slice\n\n- [ ] T001 do the thing\n- [ ] T002 later\n" + SPEC_CREATION_TASKS_TAIL
    tasks.write_bytes(body.replace("\n", "\r\n").encode("utf-8"))
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    data = tasks.read_bytes()
    assert b"\r\r" not in data
    assert data.count(b"\r\n") == data.count(b"\n")
    assert b"- [x] T001 do the thing\r\n" in data
    assert b"- [ ] T002 later\r\n" in data


def test_commit_ignores_unresolved_assumption_inside_a_fence(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    tasks.write_text(
        "# tasks\n\n## Slice\n\n```\n- [ ] T001 assumption: unresolved\n```\n\n"
        "- [ ] T001 do the thing\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    text = tasks.read_text(encoding="utf-8")
    assert "- [ ] T001 assumption: unresolved" in text
    assert "- [x] T001 do the thing" in text


def test_commit_still_blocks_a_real_unresolved_assumption(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    tasks.write_text(
        "# tasks\n\n## Slice\n\n```\n- [ ] T001 do the thing\n```\n\n"
        "- [ ] T001 do the thing assumption: unresolved\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    with pytest.raises(CoordinatorError, match="unresolved assumption"):
        coordinator_commit(loop_root)
    assert "- [ ] T001 do the thing assumption: unresolved" in tasks.read_text(encoding="utf-8")


def test_commit_succeeds_without_reviewer_pass(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    report = coordinator_commit(loop_root)
    assert report.ok is True


def test_commit_skips_pytest_cache(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    cache = loop_root / ".pytest_cache" / "v"
    cache.mkdir(parents=True)
    (cache / "cache").write_text("x\n", encoding="utf-8")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    show = _git(loop_root, "show", "--name-only", "--pretty=format:", "HEAD")
    names = {line.replace("\\", "/") for line in show.stdout.splitlines() if line.strip()}
    assert not any(".pytest_cache" in name for name in names)
    assert "src/ok.py" in names


def test_commit_skips_dirty_paths_from_start(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / "notes.txt").write_text("leftover\n", encoding="utf-8")
    coordinator_start(loop_root, "feature-x", allow_dirty=True)
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    show = _git(loop_root, "show", "--name-only", "--pretty=format:", "HEAD")
    names = {line.replace("\\", "/") for line in show.stdout.splitlines() if line.strip()}
    assert "notes.txt" not in names
    assert "src/ok.py" in names
    assert (loop_root / "notes.txt").is_file()


def test_commit_checks_off_task_and_leaves_hive_unstaged(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    assert report.commit
    tasks = (loop_root / "docs/specs/feature-x/tasks.md").read_text(encoding="utf-8")
    assert "- [x] T001 do the thing" in tasks
    show = _git(loop_root, "show", "--name-only", "--pretty=format:", "HEAD")
    names = {line.replace("\\", "/") for line in show.stdout.splitlines() if line.strip()}
    assert not any(name.startswith(".hive/") for name in names)
    assert "docs/specs/feature-x/tasks.md" in names
    assert "src/ok.py" in names


def test_4pack_accept_does_not_reject_coordinator_for_pack(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    with pytest.raises(CoordinatorError, match="missing result"):
        coordinator_accept(loop_root, "coordinator")


def test_1pack_handoff_allows_any_role_name(loop_root: Path) -> None:
    _install_ready(loop_root, PACK_1)
    coordinator_start(loop_root, "feature-x")
    handed = coordinator_handoff(loop_root, "coder")
    assert handed.ok is True
    assert handed.role == "coder"


def test_codespec_steps_follow_the_pack_and_mark_a_stop(loop_root: Path) -> None:
    idle = codespec_step_states(PACK_1)
    assert [step["state"] for step in idle] == ["waiting", "waiting", "waiting"]
    assert "Coordinator implements" in codespec_progress_text(None, PACK_1)
    assert "Coordinator commits" in codespec_progress_text(None, PACK_4)

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    running = codespec_progress_text(loop_root, PACK_1)
    assert running.startswith("Four-pack steps")
    assert "1. Coder — now" in running
    assert codespec_role_for(loop_root, PACK_1, "handoff") == "coder"

    _write_result(loop_root, "T001", "coder", "pass")
    _write_result(loop_root, "T001", "checker", "fail")
    stopped = codespec_progress_text(loop_root, PACK_4)
    assert "1. Coder — now" in stopped
    assert "2. Check — stopped" in stopped
    assert codespec_role_for(loop_root, PACK_4, "handoff") == "coder"


def test_checker_fail_with_question_rehands_the_checker(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    _write_result(loop_root, "T001", "coder", "pass")
    _write_result(loop_root, "T001", "checker", "fail", question="Which layout?")
    progress = codespec_progress_text(loop_root, PACK_4)
    assert "2. Check — stopped" in progress
    assert "1. Coder — now" not in progress
    role = codespec_role_for(loop_root, PACK_4, "handoff")
    assert role == "checker"
    handed = coordinator_handoff(loop_root, role)
    assert handed.ok is True
    assert handed.role == "checker"


def test_1pack_steps_name_the_coordinator_pass(loop_root: Path) -> None:
    _install_ready(loop_root, PACK_1)
    coordinator_start(loop_root, "feature-x")
    one = codespec_progress_text(loop_root, PACK_4)
    assert one.startswith("One-pack steps")
    assert "1. Coordinator implements — now" in one
    assert "2. Check runs tests — waiting" in one
    assert codespec_role_for(loop_root, PACK_4, "handoff") == "coordinator"


def test_1pack_commit_does_not_require_coder_result(loop_root: Path) -> None:
    _install_ready(loop_root, PACK_1)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coordinator")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True
    assert "- [x] T001 do the thing" in (
        loop_root / "docs/specs/feature-x/tasks.md"
    ).read_text(encoding="utf-8")


def test_fifth_completed_feature_writes_proposal_stub(tmp_path: Path) -> None:
    loop = tmp_path / ".hive" / "implementation-loop"
    loop.mkdir(parents=True)
    lines = [RETROSPECTIVE_HEADER]
    for i in range(1, 5):
        lines.append(f"2026-01-0{i} | completed={i} | feat-{i}\n")
    (loop / "retrospective.log").write_text("".join(lines), encoding="utf-8")
    completed = _append_retrospective(tmp_path, "feat-5")
    assert completed == 5
    assert _retrospective_due(completed, 0) is True
    assert _retrospective_due(6, 0) is True
    assert _retrospective_due(10, 5) is True
    assert _retrospective_due(6, 5) is False
    assert _retrospective_due(5, 5) is False
    _ensure_proposal_stub(tmp_path)
    text = (tmp_path / "docs/proposals/implementation-loop-candidates.md").read_text(encoding="utf-8")
    assert "# operational" in text
    assert "# behavioral" in text


def test_open_or_reuse_pull_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fake_gh(_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, stdout="https://github.com/org/repo/pull/9\n", stderr="")

    monkeypatch.setattr("hive_planner.implementation_loop._gh", fake_gh)
    state = LoopState()
    url = _open_or_reuse_pull_request(tmp_path, state, "feature-x")
    assert url == "https://github.com/org/repo/pull/9"
    state.pr_url = url
    assert _open_or_reuse_pull_request(tmp_path, state, "feature-x") == url


def test_open_or_reuse_pull_request_reads_url_from_stderr(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_gh(_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args, 0, stdout="Opening...\n", stderr="https://github.com/org/repo/pull/11\n"
        )

    monkeypatch.setattr("hive_planner.implementation_loop._gh", fake_gh)
    assert _open_or_reuse_pull_request(tmp_path, LoopState(), "feature-x") == (
        "https://github.com/org/repo/pull/11"
    )


def test_check_off_preserves_indent() -> None:
    text = "# tasks\n\n## Slice\n\n  - [ ] T001 do the thing\n"
    checked = _check_off_task(text, "T001", "T001 do the thing")
    assert "  - [x] T001 do the thing" in checked


def test_loop_state_round_trips_survives_bad_json_values() -> None:
    assert LoopState.from_dict({"round_trips": ""}).round_trips == 0
    assert LoopState.from_dict({"round_trips": None}).round_trips == 0
    assert LoopState.from_dict({"round_trips": "7"}).round_trips == 7
    assert LoopState.from_dict({"round_trips": "nope"}).round_trips == 0
    assert LoopState.from_dict({"round_trips": -3}).round_trips == 0


def test_push_enabled_accepts_json_and_string_true() -> None:
    assert _push_enabled({"push": True}) is True
    assert _push_enabled({"push": "true"}) is True
    assert _push_enabled({"push": "True"}) is True
    assert _push_enabled({"push": False}) is False
    assert _push_enabled({"push": "false"}) is False
    assert _push_enabled({}) is False


def test_result_entries_normalize_role_and_outcome() -> None:
    entries = parse_result_entries(
        "- task: T001\n  role: Reviewer\n  outcome: PASS\n"
    )
    assert _last_outcome(entries, "T001", "reviewer") == "pass"


def test_task_id_is_not_a_prefix_of_a_longer_id() -> None:
    entries = parse_result_entries(
        "- task: T0010\n  role: reviewer\n  outcome: pass\n"
    )
    assert _last_outcome(entries, "T001", "reviewer") is None
    assert _last_outcome(entries, "T0010", "reviewer") == "pass"
    text = "# tasks\n\n- [ ] T0010 longer\n- [ ] T001 short\n"
    checked = _check_off_task(text, "T001", "T001 short")
    assert "- [x] T001 short" in checked
    assert "- [ ] T0010 longer" in checked


def test_commit_refuses_trunk_branch(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    monkeypatch.setattr(mod, "_current_branch", lambda root: "main")
    monkeypatch.setattr(mod, "_resolve_trunk", lambda root: "main")
    with pytest.raises(CoordinatorError, match="trunk"):
        coordinator_commit(loop_root)


def test_handoff_describes_current_task_not_first_open(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    tasks.write_text(
        "# tasks\n\n## Slice\n\n- [ ] T001 do the thing\n- [ ] T002 later\n" + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    tasks.write_text(
        "# tasks\n\n## Slice\n\n- [ ] T000 inserted first\n- [ ] T001 do the thing\n- [ ] T002 later\n"
        + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    coordinator_handoff(loop_root, "coder")
    text = (loop_root / ".hive/implementation-loop/handoff.md").read_text(encoding="utf-8")
    assert "task: T001" in text
    assert "T001 do the thing" in text
    assert "T000" not in text


def test_reviewer_fail_does_not_block_commit(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "fail")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is True


def test_commit_refuses_reviewer_pass_before_new_checker(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "fail")
    coordinator_accept(loop_root, "reviewer")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    with pytest.raises(CoordinatorError, match="checker pass after the last coder"):
        coordinator_commit(loop_root)


def test_checker_fail_returns_to_coder(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "fail")
    accepted = coordinator_accept(loop_root, "checker")
    assert accepted.next_role == "coder"
    with pytest.raises(CoordinatorError, match="checker fail returns to coder"):
        coordinator_handoff(loop_root, "checker")
    with pytest.raises(CoordinatorError, match="checker fail returns to coder"):
        coordinator_handoff(loop_root, "reviewer")
    again = coordinator_handoff(loop_root, "coder")
    assert again.ok is True
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    checker = coordinator_handoff(loop_root, "checker")
    assert checker.ok is True


def test_reviewer_fail_with_question_rehands_reviewer(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "fail", question="Need a spec decision")
    accepted = coordinator_accept(loop_root, "reviewer")
    assert accepted.next_role == "reviewer"
    handed = coordinator_handoff(loop_root, "reviewer")
    assert handed.ok is True


def test_handoff_requires_loop_branch(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    monkeypatch.setattr(mod, "_current_branch", lambda _root: "other-branch")
    with pytest.raises(CoordinatorError, match="loop branch"):
        coordinator_handoff(loop_root, "coder")


def test_commit_restores_tasks_when_git_commit_fails(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    real_git = mod._git

    def fake_git(root: Path, *args: str, extra_env: dict[str, str] | None = None):
        if args and args[0] == "commit":
            return subprocess.CompletedProcess(["git", *args], 1, stdout="", stderr="boom")
        return real_git(root, *args, extra_env=extra_env)

    monkeypatch.setattr(mod, "_git", fake_git)
    with pytest.raises(CoordinatorError, match="boom"):
        coordinator_commit(loop_root)
    tasks = (loop_root / "docs/specs/feature-x/tasks.md").read_text(encoding="utf-8")
    assert "- [ ] T001 do the thing" in tasks


def test_commit_refuses_corrupt_commands_before_committing(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    head_before = _git(loop_root, "rev-parse", "HEAD").stdout.strip()
    (loop_root / ".hive/implementation-loop/commands.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(CoordinatorError, match="commands.json is not valid JSON"):
        coordinator_commit(loop_root)
    assert _git(loop_root, "rev-parse", "HEAD").stdout.strip() == head_before
    assert "- [ ] T001 do the thing" in tasks.read_text(encoding="utf-8")
    state = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    assert state["status"] == "running"
    assert state["current_task"] == "T001"


def test_test_full_failure_does_not_advance_task(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hive_planner.implementation_loop as mod

    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    tasks.write_text(
        "# tasks\n\n## Slice A\n\n- [ ] T001 do the thing\n\n## Slice B\n\n- [ ] T002 later\n"
        + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    _install_ready(loop_root)

    def fail_full(_root: Path, key: str) -> subprocess.CompletedProcess[str]:
        if key == "test:full":
            return subprocess.CompletedProcess(["test:full"], 1, stdout="", stderr="test:full failed")
        return subprocess.CompletedProcess([key], 0, stdout="", stderr="")

    monkeypatch.setattr(mod, "_run_named_command", fail_full)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is False
    assert "test:full" in report.blocked_reason
    state = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    assert state["status"] == "blocked"
    assert state["current_task"] == "T001"
    text = tasks.read_text(encoding="utf-8")
    assert "- [x] T001 do the thing" in text
    assert "- [ ] T002 later" in text
    log = (loop_root / ".hive/implementation-loop/retrospective.log").read_text(encoding="utf-8")
    assert "feature-x" not in log
    with pytest.raises(CoordinatorError, match="loop is blocked"):
        coordinator_start(loop_root, "feature-x")
    resumed = coordinator_start(loop_root, "feature-x", force_feature=True)
    assert resumed.ok is True
    assert resumed.task == "T002"


def test_commit_refuses_detached_head(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    monkeypatch.setattr(mod, "_current_branch", lambda _root: "HEAD")
    with pytest.raises(CoordinatorError, match="no current git branch"):
        coordinator_commit(loop_root)


def test_checker_needs_sign_off_does_not_block_coder(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "needs-sign-off")
    coordinator_accept(loop_root, "checker")
    handed = coordinator_handoff(loop_root, "coder")
    assert handed.ok is True


def test_missing_test_full_binary_blocks_without_crash(loop_root: Path) -> None:
    tasks = loop_root / "docs/specs/feature-x/tasks.md"
    from hive_planner.spec_drift import SPEC_CREATION_TASKS_TAIL

    tasks.write_text(
        "# tasks\n\n## Slice A\n\n- [ ] T001 do the thing\n\n## Slice B\n\n- [ ] T002 later\n"
        + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    _install_ready(loop_root)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["test:full"] = "hive-missing-test-full-binary"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _pass_roles_to_reviewer(loop_root)
    _write_result(loop_root, "T001", "reviewer", "pass")
    coordinator_accept(loop_root, "reviewer")
    report = coordinator_commit(loop_root)
    assert report.ok is False
    assert "not found" in report.blocked_reason
    state = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    assert state["status"] == "blocked"
    assert state["current_task"] == "T001"


def test_run_named_command_preserves_windows_exe_path(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("Windows command splitting")
    import hive_planner.implementation_loop as mod

    _install_ready(loop_root)
    captured: dict[str, object] = {}

    def fake_run(args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["args"] = list(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["test:full"] = r"C:\Python311\python.exe -m pytest"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    proc = _run_named_command(loop_root, "test:full")
    assert proc.returncode == 0
    assert captured["args"] == [r"C:\Python311\python.exe", "-m", "pytest"]


def test_run_named_command_decodes_utf8_stdout(loop_root: Path) -> None:
    _install_ready(loop_root)
    script = loop_root / "emit_utf8.py"
    script.write_text(
        "import sys\nsys.stdout.buffer.write(b'\\xe2\\x9c\\x93\\n')\n",
        encoding="utf-8",
    )
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["test:full"] = f"{sys.executable} emit_utf8.py"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    proc = _run_named_command(loop_root, "test:full")
    assert proc.returncode == 0
    assert "\u2713" in (proc.stdout or "")


def test_run_named_command_unbalanced_quotes_do_not_raise(loop_root: Path) -> None:
    _install_ready(loop_root)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["test:full"] = 'echo "unterminated'
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    proc = _run_named_command(loop_root, "test:full")
    assert proc.returncode == 127
    assert proc.stderr


def test_run_named_command_reports_corrupt_commands_json(loop_root: Path) -> None:
    _install_ready(loop_root)
    (loop_root / ".hive/implementation-loop/commands.json").write_text("{not json", encoding="utf-8")
    proc = _run_named_command(loop_root, "build")
    assert proc.returncode == 127
    assert "not valid JSON" in proc.stderr
    assert "missing build" not in proc.stderr


def test_git_decodes_utf8_output(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    captured: dict[str, object] = {}

    def fake_run(*_args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(["git"], 0, stdout="ok", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    proc = loop_git(loop_root, "status")
    assert proc.returncode == 0
    assert captured.get("encoding") == "utf-8"
    assert captured.get("errors") == "replace"


def test_gh_decodes_utf8_output(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    captured: dict[str, object] = {}

    def fake_run(*_args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured.update(kwargs)
        return subprocess.CompletedProcess(["gh"], 0, stdout="https://example/pr/1", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    proc = _gh(loop_root, "pr", "view")
    assert proc.returncode == 0
    assert captured.get("encoding") == "utf-8"
    assert captured.get("errors") == "replace"


def test_missing_gh_leaves_pr_url_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hive_planner.implementation_loop as mod

    def fake_run(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    state = LoopState(feature="feature-x")
    assert _open_or_reuse_pull_request(tmp_path, state, "feature-x") == ""


def test_needs_sign_off_does_not_block_commit_or_coder(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    (loop_root / "src").mkdir()
    (loop_root / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    coordinator_handoff(loop_root, "checker")
    _write_result(loop_root, "T001", "checker", "pass")
    coordinator_accept(loop_root, "checker")
    coordinator_handoff(loop_root, "reviewer")
    _write_result(loop_root, "T001", "reviewer", "needs-sign-off")
    accepted = coordinator_accept(loop_root, "reviewer")
    assert accepted.blocked_reason == "needs-sign-off"
    report = coordinator_commit(loop_root)
    assert report.ok is True


def test_check_requires_coder_pass(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    with pytest.raises(CoordinatorError, match="last coder"):
        coordinator_check(loop_root)


def test_check_appends_pass_without_incrementing_round_trips(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    before = json.loads((loop_root / ".hive/implementation-loop/state.json").read_text(encoding="utf-8"))
    report = coordinator_check(loop_root)
    assert report.ok is True
    assert report.role == "checker"
    assert report.blocked_reason == ""
    assert report.round_trips == before["round_trips"]
    text = (loop_root / ".hive/implementation-loop/result.md").read_text(encoding="utf-8")
    assert "role: checker" in text
    assert "outcome: pass" in text
    accepted = coordinator_accept(loop_root, "checker")
    assert accepted.ok is True


def test_check_appends_fail_when_build_exits_nonzero(loop_root: Path) -> None:
    _install_ready(loop_root)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["build"] = "hive-missing-check-build"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    report = coordinator_check(loop_root)
    assert report.ok is False
    assert report.blocked_reason == "fail"
    assert report.next_role == "coder"
    entries = parse_result_entries(
        (loop_root / ".hive/implementation-loop/result.md").read_text(encoding="utf-8")
    )
    assert _last_outcome(entries, "T001", "checker") == "fail"


def test_checker_diagnoses_repairable_blocker_and_handoff_carries_it(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_ready(loop_root)
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", lambda _seconds: None)
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda _root, key: subprocess.CompletedProcess(
            [key], 1, stdout="", stderr="TypeError: got an unexpected keyword argument"
        ),
    )
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")

    report = coordinator_check(loop_root)
    assert report.ok is False
    assert report.blocker["class"] == "interface-mismatch"
    assert report.blocker["repairable"] is True
    blocker_path = loop_root / ".hive/implementation-loop/blocker.json"
    assert json.loads(blocker_path.read_text(encoding="utf-8"))["attempt"] == 1

    coordinator_accept(loop_root, "checker")
    handoff = coordinator_handoff(loop_root, "coder")
    assert handoff.ok is True
    handoff_text = (loop_root / ".hive/implementation-loop/handoff.md").read_text(encoding="utf-8")
    assert "blocker_class: interface-mismatch" in handoff_text
    assert "blocker_pause_seconds: 9" in handoff_text


def test_checker_diagnosis_fails_closed_for_unknown_errors() -> None:
    diagnosis = diagnose_checker_blocker("AssertionError: product behavior differs")
    assert diagnosis["repairable"] is False
    assert diagnosis["class"] == "unrecognized-checker-failure"


def test_blocker_evidence_redacts_credentials() -> None:
    from hive_planner.implementation_loop import _redact_blocker_evidence

    safe = _redact_blocker_evidence("Authorization: Bearer abc123 token=xyz password: secret")
    assert "abc123" not in safe
    assert "xyz" not in safe
    assert "secret" not in safe
    assert "<redacted>" in safe


def test_one_pack_repair_returns_to_coordinator(loop_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_ready(loop_root, PACK_1)
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", lambda _seconds: None)
    monkeypatch.setattr(
        "hive_planner.implementation_loop._run_named_command",
        lambda _root, key: subprocess.CompletedProcess(
            [key], 1, stdout="", stderr="TypeError: got an unexpected keyword argument"
        ),
    )
    coordinator_start(loop_root, "feature-x")
    report = coordinator_check(loop_root)
    assert report.ok is False
    assert report.next_role == "coordinator"
    coordinator_accept(loop_root, "checker")
    handoff = coordinator_handoff(loop_root, "coordinator")
    assert handoff.ok is True
    assert "blocker_class: interface-mismatch" in (
        loop_root / ".hive/implementation-loop/handoff.md"
    ).read_text(encoding="utf-8")


def test_stale_blocker_is_not_attached_to_new_task(loop_root: Path) -> None:
    _install_ready(loop_root, PACK_1)
    coordinator_start(loop_root, "feature-x")
    blocker_path = loop_root / ".hive/implementation-loop/blocker.json"
    blocker_path.write_text(
        json.dumps({"feature": "other", "task": "T999", "repairable": True}),
        encoding="utf-8",
    )
    handoff = coordinator_handoff(loop_root, "coordinator")
    assert handoff.ok is True
    assert "blocker_class:" not in (
        loop_root / ".hive/implementation-loop/handoff.md"
    ).read_text(encoding="utf-8")


def test_malformed_blocker_pause_is_bounded(
    loop_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_ready(loop_root, PACK_1)
    pauses: list[int] = []
    monkeypatch.setattr("hive_planner.implementation_loop.time.sleep", pauses.append)
    coordinator_start(loop_root, "feature-x")
    (loop_root / ".hive/implementation-loop/blocker.json").write_text(
        json.dumps(
            {
                "feature": "feature-x",
                "task": "T001",
                "repairable": True,
                "attempt": 1,
                "max_attempts": 4,
                "pause_seconds": 10**100,
            }
        ),
        encoding="utf-8",
    )
    coordinator_handoff(loop_root, "coordinator")
    assert pauses == [9]


def test_check_appends_fail_when_build_command_missing(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["build"] = ""
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    report = coordinator_check(loop_root)
    assert report.ok is False
    assert report.blocked_reason == "fail"
    assert report.next_role == "coder"
    text = (loop_root / ".hive/implementation-loop/result.md").read_text(encoding="utf-8")
    assert "commands.json missing build" in text
    assert _last_outcome(parse_result_entries(text), "T001", "checker") == "fail"


def test_cli_handoff_rejects_unknown_role_and_keeps_coder(loop_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from hive_planner.cli import main

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    state_path = loop_root / ".hive/implementation-loop/state.json"
    before = json.loads(state_path.read_text(encoding="utf-8"))["round_trips"]
    code = main(
        ["--root", str(loop_root), "implementation-loop", "handoff", "--role", "banana"]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["role"] == "banana"
    assert json.loads(state_path.read_text(encoding="utf-8"))["round_trips"] == before
    assert not (loop_root / ".hive/implementation-loop/handoff.md").is_file()
    code = main(
        ["--root", str(loop_root), "implementation-loop", "handoff", "--role", "Coder"]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["role"] == "coder"
    assert json.loads(state_path.read_text(encoding="utf-8"))["round_trips"] == before + 1


def test_mcp_handoff_rejects_unknown_role_and_keeps_coder(loop_root: Path) -> None:
    from hive_planner.mcp_server import call_tool

    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    state_path = loop_root / ".hive/implementation-loop/state.json"
    before = json.loads(state_path.read_text(encoding="utf-8"))["round_trips"]
    payload = call_tool(
        "hive_implementation_loop_handoff",
        {"root": str(loop_root), "role": "banana"},
    )
    assert payload["ok"] is False
    assert payload["role"] == "banana"
    assert json.loads(state_path.read_text(encoding="utf-8"))["round_trips"] == before
    assert not (loop_root / ".hive/implementation-loop/handoff.md").is_file()
    payload = call_tool(
        "hive_implementation_loop_handoff",
        {"root": str(loop_root), "role": "Coder"},
    )
    assert payload["ok"] is True
    assert payload["role"] == "coder"
    assert json.loads(state_path.read_text(encoding="utf-8"))["round_trips"] == before + 1


def test_cli_check_exits_2_when_checker_fails(loop_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from hive_planner.cli import main

    _install_ready(loop_root)
    commands_path = loop_root / ".hive/implementation-loop/commands.json"
    commands = json.loads(commands_path.read_text(encoding="utf-8"))
    commands["build"] = "hive-missing-check-build"
    commands_path.write_text(json.dumps(commands), encoding="utf-8")
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    _write_result(loop_root, "T001", "coder", "pass")
    coordinator_accept(loop_root, "coder")
    code = main(["--root", str(loop_root), "implementation-loop", "check"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["blocked_reason"] == "fail"


def test_check_1pack_runs_without_coder_result(loop_root: Path) -> None:
    _install_ready(loop_root, PACK_1)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coordinator")
    report = coordinator_check(loop_root)
    assert report.ok is True
    assert report.role == "checker"


def test_cli_start_subcommand_is_wired(loop_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from hive_planner.cli import main

    code = main(
        ["--root", str(loop_root), "implementation-loop", "start", "--feature", "feature-x"]
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert "state.json" in payload["blocked_reason"] or payload.get("action") == "start"


def test_installed_text_calls_python_gates() -> None:
    command = render_cursor_command(PACK_4)
    coordinator = render_role_coordinator(PACK_4)
    assert "implementation-loop start --feature" in command
    assert "implementation-loop start --feature" in coordinator
    assert "implementation-loop check" in command
    assert "implementation-loop check" in coordinator
    assert "implementation-loop commit" in coordinator
    assert "Do not `git commit`" in command or "Do not `git commit`" in coordinator
    assert "bug hunt" in command.lower()
    assert "then checker" in coordinator
    assert "Review and sign-off are not loop gates" in coordinator


def test_utf16_result_still_shows_the_coder_pass(loop_root: Path) -> None:
    _install_ready(loop_root)
    coordinator_start(loop_root, "feature-x")
    coordinator_handoff(loop_root, "coder")
    result = loop_root / ".hive" / "implementation-loop" / "result.md"
    result.write_text(
        "\n- task: T001\n  role: coder\n  outcome: pass\n  evidence: test\n",
        encoding="utf-16",
    )

    checked = coordinator_check(loop_root)

    assert checked.ok is True
    text = result.read_text(encoding="utf-8")
    assert "role: coder" in text
    assert "outcome: pass" in text
    assert "role: checker" in text
