from __future__ import annotations

from pathlib import Path

import pytest

from hive_planner.agents_memory import AgentsMemoryError, propose_agents_memory
from hive_planner.ci_handoff import run_ci_check
from hive_planner.config import RepoPaths
from hive_planner.spec_drift import (
    ACTIVE_FEATURE_SECTION_RE,
    BOOTSTRAP_DEFAULT_FEATURE,
    check_memory_spec_drift,
    check_spec_handoff,
    classify_bullet,
    parse_active_feature,
    parse_active_features,
    repair_agents_active_feature,
    spec_creation_gaps,
)


def _minimal_agents(feature: str = "feature-x") -> str:
    return f"""# AGENTS.md

## Repository root

`root`

## Planning Rosetta Stone

- hook `planning.rosetta`

## Startup read order

1. rosetta

## Delta model

- Holistic / Macro / Micro

## Active feature

**{feature}**

## Durable Workspace Facts

- Run `py -3.11 -m hive_planner ci-check` before handoff.
"""


def _write_full_handoff(paths: RepoPaths, feature: str, spec_body: str = "# Spec\n") -> None:
    from hive_planner.rosetta_nav import (
        delta_micro_navigation_block,
        inject_after_header,
        plan_navigation_block,
        spec_navigation_block,
        tasks_navigation_block,
    )

    spec_dir = paths.root / "docs" / "specs" / feature
    spec_dir.mkdir(parents=True, exist_ok=True)
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, SPEC_CREATION_TASKS_TAIL

    (spec_dir / "spec.md").write_text(
        inject_after_header(spec_body, spec_navigation_block(feature)) + SPEC_CREATION_SPEC_TAIL,
        encoding="utf-8",
    )
    (spec_dir / "plan.md").write_text(
        inject_after_header(f"# Plan\n\n", plan_navigation_block(feature)),
        encoding="utf-8",
    )
    (spec_dir / "tasks.md").write_text(
        inject_after_header(f"# Tasks\n\n", tasks_navigation_block(feature)) + SPEC_CREATION_TASKS_TAIL,
        encoding="utf-8",
    )
    micro = paths.root / "docs" / "delta" / "20_micro"
    micro.mkdir(parents=True, exist_ok=True)
    (micro / f"{feature}.md").write_text(
        inject_after_header(f"# Micro\n\n", delta_micro_navigation_block(feature)),
        encoding="utf-8",
    )


def test_classify_operational_bullet() -> None:
    result = classify_bullet("Run `py -3.11 -m hive_planner ci-check` before handoff.")
    assert result.kind == "operational"


def test_classify_behavioral_bullet() -> None:
    result = classify_bullet("API must return 404 when the feature flag is disabled.")
    assert result.kind == "behavioral"


def test_classify_respects_tags() -> None:
    assert classify_bullet("Anything # operational").kind == "operational"
    assert classify_bullet("Anything # behavioral").kind == "behavioral"


def test_classify_mixed_signals_without_tag_is_ambiguous() -> None:
    result = classify_bullet("Run ci-check before handoff; API must return 404 when disabled.")
    assert result.kind == "ambiguous"


def test_classify_strong_behavioral_beats_weak_operational() -> None:
    result = classify_bullet(
        "Run ci-check; API must validate payloads and returns 404 when schema version mismatches."
    )
    assert result.kind == "behavioral"


def test_classify_ignores_tag_words_in_prose() -> None:
    result = classify_bullet("See planning.rosetta docs; not a # behavioral tag in prose here")
    assert result.kind == "operational"


def test_spec_drift_missing_candidates_file(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    report = check_memory_spec_drift(paths, candidates_path=Path("missing.md"))
    assert not report.ok
    assert any("not found" in a for a in report.spec_actions)


def test_propose_accepts_operational_rejects_behavioral_mixed(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    candidates = paths.root / "candidates.md"
    candidates.write_text(
        "- Run ci-check before handoff.\n- API must return 404 when flag disabled.\n",
        encoding="utf-8",
    )
    out = propose_agents_memory(paths, candidates)
    proposal = out.read_text(encoding="utf-8")
    assert "Run ci-check" in proposal
    assert "Rejected candidates" in proposal
    assert "Spec Kit actions required" in proposal


def test_infer_repairable_active_feature_ignores_missing_rosetta_nav(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "\n".join(
            [
                "# AGENTS",
                "",
                "## Planning Rosetta Stone",
                "",
                "- hook `planning.rosetta`",
                "",
                "## Active feature",
                "",
                "**None** �?? pending.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    feature = "example-feature"
    spec_dir = paths.root / "docs" / "specs" / feature
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text("# Spec\n", encoding="utf-8")
    (spec_dir / "plan.md").write_text("# Plan\n", encoding="utf-8")
    (spec_dir / "tasks.md").write_text("# Tasks\n", encoding="utf-8")
    micro = paths.root / "docs" / "delta" / "20_micro"
    micro.mkdir(parents=True)
    (micro / f"{feature}.md").write_text("# Micro\n", encoding="utf-8")

    from hive_planner.spec_drift import infer_repairable_active_feature

    assert infer_repairable_active_feature(paths) == feature
    handoff = check_spec_handoff(paths, feature)
    assert handoff.ok is False


def test_check_spec_handoff_requires_full_trio(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    report = check_spec_handoff(paths)
    assert not report.ok
    assert any("plan.md" in m for m in report.missing)

    _write_full_handoff(paths, "my-feature")
    report = check_spec_handoff(paths)
    assert report.ok


def test_check_spec_handoff_requires_rosetta_navigation(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    spec_dir = paths.root / "docs" / "specs" / "my-feature"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text("# Spec\n", encoding="utf-8")
    (spec_dir / "plan.md").write_text("# Plan\n", encoding="utf-8")
    (spec_dir / "tasks.md").write_text("# Tasks\n", encoding="utf-8")
    micro = paths.root / "docs" / "delta" / "20_micro"
    micro.mkdir(parents=True)
    (micro / "my-feature.md").write_text("# Micro\n", encoding="utf-8")

    report = check_spec_handoff(paths)

    assert not report.ok
    assert any("Rosetta navigation" in item for item in report.missing)


def test_spec_drift_flags_behavioral_not_in_spec(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature", spec_body="# Spec\n\nOperational only.\n")

    agents_text = _minimal_agents("my-feature")
    agents_text = agents_text.replace(
        "- Run `py -3.11 -m hive_planner ci-check` before handoff.",
        "- API must return 404 when feature flag disabled.",
    )
    (paths.root / "AGENTS.md").write_text(agents_text, encoding="utf-8")

    report = check_memory_spec_drift(paths)
    assert not report.ok
    assert report.drift_items


def test_ci_check_includes_spec_drift_step(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    report = run_ci_check(paths, skip_pytest=True, check_map_drift=False, check_roadmap=False)
    names = [s.name for s in report.steps]
    assert "spec-drift" in names
    drift = next(s for s in report.steps if s.name == "spec-drift")
    assert drift.ok


def test_spec_drift_ignores_checkbox_lines_in_candidates(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    candidates = paths.root / "candidates.md"
    candidates.write_text(
        "- Run ci-check before handoff.\n- [ ] Traced caller end-to-end\n",
        encoding="utf-8",
    )
    report = check_memory_spec_drift(paths, candidates_path=candidates)
    assert report.ok
    assert any("Run ci-check before handoff." in b for b in report.operational)
    assert not any(b.startswith("[ ]") for b in report.operational + report.behavioral + report.ambiguous)


def test_propose_rejects_ambiguous_candidate(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    candidates = paths.root / "candidates.md"
    candidates.write_text("- Run ci-check before handoff; API must return 404 when disabled.\n", encoding="utf-8")
    with pytest.raises(AgentsMemoryError, match="All candidate"):
        propose_agents_memory(paths, candidates, auto_route=False)


def test_propose_rejects_behavioral_candidate(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    candidates = paths.root / "candidates.md"
    candidates.write_text("- API must validate manifest schema version.\n", encoding="utf-8")
    with pytest.raises(AgentsMemoryError, match="All candidate"):
        propose_agents_memory(paths, candidates)


def test_spec_drift_dedupes_agents_and_candidates(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature", spec_body="# Spec\n\nOperational only.\n")
    agents_text = _minimal_agents("my-feature").replace(
        "- Run `py -3.11 -m hive_planner ci-check` before handoff.",
        "- API must return 404 when feature flag disabled.",
    )
    (paths.root / "AGENTS.md").write_text(agents_text, encoding="utf-8")
    candidates = paths.root / "candidates.md"
    candidates.write_text("- API must return 404 when feature flag disabled.\n", encoding="utf-8")
    report = check_memory_spec_drift(paths, candidates_path=candidates)
    assert len(report.drift_items) == 1


def test_spec_drift_agents_facts_use_active_feature_spec(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("feat-a"), encoding="utf-8")
    _write_full_handoff(paths, "feat-a", spec_body="# Spec\n\nNo behavioral match here.\n")
    _write_full_handoff(paths, "feat-b", spec_body="# Spec\n\nAPI must return 404 when disabled.\n")
    agents_text = _minimal_agents("feat-a").replace(
        "- Run `py -3.11 -m hive_planner ci-check` before handoff.",
        "- API must return 404 when disabled.",
    )
    (paths.root / "AGENTS.md").write_text(agents_text, encoding="utf-8")
    report = check_memory_spec_drift(paths, feature="feat-b", include_agents_facts=True)
    assert not report.ok
    assert report.drift_items


def test_spec_drift_dedupes_report_lists(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("my-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature", spec_body="# Spec\n\nOperational only.\n")
    agents_text = _minimal_agents("my-feature").replace(
        "- Run `py -3.11 -m hive_planner ci-check` before handoff.",
        "- API must return 404 when feature flag disabled.",
    )
    (paths.root / "AGENTS.md").write_text(agents_text, encoding="utf-8")
    candidates = paths.root / "candidates.md"
    candidates.write_text("- API must return 404 when feature flag disabled.\n", encoding="utf-8")
    report = check_memory_spec_drift(paths, candidates_path=candidates)
    assert len(report.drift_items) == 1
    assert len(report.behavioral) == 1


def test_parse_active_feature(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("git-handoff-ci-v1"), encoding="utf-8")
    assert parse_active_feature(paths) == "git-handoff-ci-v1"


def test_listed_lanes_are_both_active(tmp_path: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, SPEC_CREATION_TASKS_TAIL

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **controls-execute** — lane\n"
        "- **implementation-loop** — lane\n",
        encoding="utf-8",
    )
    assert parse_active_feature(paths) == "controls-execute"
    assert parse_active_features(paths) == ["controls-execute", "implementation-loop"]
    for feature in ("controls-execute", "implementation-loop"):
        spec_dir = paths.root / "docs" / "specs" / feature
        spec_dir.mkdir(parents=True)
        (spec_dir / "spec.md").write_text("# Spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
        (spec_dir / "tasks.md").write_text("# Tasks\n" + SPEC_CREATION_TASKS_TAIL, encoding="utf-8")
    assert spec_creation_gaps(paths, "implementation-loop") == []
    assert spec_creation_gaps(paths, "other-feature") == [
        "AGENTS.md active feature is controls-execute, implementation-loop, not other-feature"
    ]
    repair = repair_agents_active_feature(paths, "implementation-loop")
    assert repair.repaired is False
    assert repair.detail == "already set"
    added = repair_agents_active_feature(paths, "other-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert added.repaired is True
    assert "**controls-execute**" in text
    assert "**implementation-loop**" in text
    assert "**other-feature**" in text


def test_add_agents_active_feature_preserves_single_existing_lane(tmp_path: Path) -> None:
    from hive_planner.spec_drift import add_agents_active_feature

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n- **current-feature** — current\n",
        encoding="utf-8",
    )

    result = add_agents_active_feature(paths, "new-feature")

    assert result.repaired is True
    assert parse_active_features(paths) == ["current-feature", "new-feature"]


def test_set_active_feature_promotes_selected_lane(tmp_path: Path) -> None:
    from hive_planner.spec_drift import set_active_feature

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **current-feature** — current\n"
        "- **new-feature** — added\n",
        encoding="utf-8",
    )

    result = set_active_feature(paths, "new-feature")

    assert result.repaired is True
    assert parse_active_features(paths) == ["new-feature", "current-feature"]


def test_repair_keeps_notes_and_comments_when_no_lane_is_listed(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\nSome note about the project.\n\n<!-- keep me -->\n",
        encoding="utf-8",
    )
    (paths.root / "docs" / "specs" / "new-lane").mkdir(parents=True)

    result = repair_agents_active_feature(paths, "new-lane")

    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert "Some note about the project." in text
    assert "<!-- keep me -->" in text
    assert parse_active_features(paths) == ["new-lane"]


def test_placeholder_only_section_is_still_replaced(tmp_path: Path) -> None:
    from hive_planner.spec_drift import _section_is_placeholder

    assert _section_is_placeholder("\n**None** — pending.\n")
    assert _section_is_placeholder("\n**tbd**\n")
    assert not _section_is_placeholder("\n**None** — end\n")
    assert not _section_is_placeholder("\nSome note.\n")
    assert not _section_is_placeholder("\n<!-- x -->\n")


def test_feature_combobox_selection_prefers_active_lane() -> None:
    from hive_planner.spec_drift import feature_combobox_selection

    assert feature_combobox_selection(["alpha", "beta"], "beta") == "beta"
    assert feature_combobox_selection(["alpha", "beta"], "missing") == "alpha"
    assert feature_combobox_selection([], None) == ""


def test_feature_picker_snapshot_reads_primary_from_disk(tmp_path: Path) -> None:
    from hive_planner.spec_drift import feature_picker_snapshot

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **primary** — one\n"
        "- **secondary** — two\n",
        encoding="utf-8",
    )
    (specs_root := paths.root / "docs" / "specs").mkdir(parents=True)
    (specs_root / "discovered").mkdir()

    choices, active = feature_picker_snapshot(paths)
    assert active == "primary"
    assert choices == ["primary", "secondary", "discovered"]


def test_set_active_feature_on_shared_line_keeps_other_lanes_in_order(tmp_path: Path) -> None:
    from hive_planner.spec_drift import set_active_feature

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **alpha** — a\n"
        "- **beta** **gamma** — shared\n",
        encoding="utf-8",
    )

    result = set_active_feature(paths, "gamma")

    assert result.repaired is True
    assert parse_active_features(paths) == ["gamma", "alpha", "beta"]


def test_set_active_feature_last_line_without_newline_is_not_glued(tmp_path: Path) -> None:
    from hive_planner.spec_drift import set_active_feature

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n- **alpha** — a\n- **beta** — b",
        encoding="utf-8",
    )

    result = set_active_feature(paths, "beta")

    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert "- **beta** — b- **alpha**" not in text
    assert parse_active_features(paths) == ["beta", "alpha"]


def test_find_candidate_features_finds_delta_briefs_and_nested_spec_folders(tmp_path: Path) -> None:
    from hive_planner.spec_drift import find_candidate_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **listed-lane** — x\n", encoding="utf-8")
    micro = paths.root / "docs" / "delta" / "20_micro"
    micro.mkdir(parents=True)
    (micro / "spatial-encoder-phase6.md").write_text("# brief\n", encoding="utf-8")
    (micro / "README.md").write_text("# readme\n", encoding="utf-8")
    flat = paths.root / "docs" / "specs" / "flat-feature"
    flat.mkdir(parents=True)
    (flat / "spec.md").write_text("# spec\n", encoding="utf-8")
    silo = paths.root / "docs" / "specs" / "_silo" / "cursor-diffcoder-bridge"
    silo.mkdir(parents=True)
    (silo / "spec.md").write_text("# spec\n", encoding="utf-8")
    notes_only = paths.root / "docs" / "specs" / "ctm-brain"
    notes_only.mkdir(parents=True)
    (notes_only / "acquisition-note.md").write_text("# note\n", encoding="utf-8")

    found = find_candidate_features(paths)

    names = [c.feature for c in found]
    assert names == ["cursor-diffcoder-bridge", "spatial-encoder-phase6"]
    by_name = {c.feature: c.source for c in found}
    assert by_name["spatial-encoder-phase6"] == "docs/delta/20_micro/spatial-encoder-phase6.md"
    assert by_name["cursor-diffcoder-bridge"] == "docs/specs/_silo/cursor-diffcoder-bridge"


def test_find_candidate_features_scans_whole_project_and_skips_noise(tmp_path: Path) -> None:
    from hive_planner.spec_drift import find_candidate_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **listed-lane** — x\n", encoding="utf-8")
    # Found: a feature folder outside docs/specs.
    tool = paths.root / "products" / "x-tool"
    tool.mkdir(parents=True)
    (tool / "plan.md").write_text("# plan\n", encoding="utf-8")
    # Found: a delta brief in a non-standard location.
    brief_dir = paths.root / "products" / "y-lab" / "delta" / "20_micro"
    brief_dir.mkdir(parents=True)
    (brief_dir / "y-lab-core.md").write_text("# brief\n", encoding="utf-8")
    # Session legend files are compression, not features.
    legend_dir = paths.root / "docs" / "session-rosetta" / "docs" / "delta" / "20_micro"
    legend_dir.mkdir(parents=True)
    (legend_dir / "ctm-brain.legend.md").write_text("# legend\n", encoding="utf-8")
    # Skipped: dependency, vendored, and generic-named folders.
    for skipped in (
        paths.root / "node_modules" / "dep-feature",
        paths.root / "vendor" / "spec-kit" / "upstream-feature",
        paths.root / "docs" / "spec",
    ):
        skipped.mkdir(parents=True)
        (skipped / "spec.md").write_text("# spec\n", encoding="utf-8")
    # A valid feature under src/ is found.
    src_module = paths.root / "src" / "src-module"
    src_module.mkdir(parents=True)
    (src_module / "spec.md").write_text("# spec\n", encoding="utf-8")

    found = {c.feature: c.source for c in find_candidate_features(paths)}

    assert found == {
        "x-tool": "products/x-tool",
        "y-lab-core": "products/y-lab/delta/20_micro/y-lab-core.md",
        "src-module": "src/src-module",
    }


def test_find_candidate_features_ignores_root_level_spec(tmp_path: Path) -> None:
    from hive_planner.spec_drift import find_candidate_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **x** — x\n", encoding="utf-8")
    (paths.root / "spec.md").write_text("# root spec\n", encoding="utf-8")

    assert find_candidate_features(paths) == []


def test_find_candidate_features_warns_when_file_cap_truncates(tmp_path: Path, monkeypatch) -> None:
    import hive_planner.spec_drift as spec_drift
    from hive_planner.spec_drift import find_candidate_features_report

    monkeypatch.setattr(spec_drift, "_FIND_MAX_FILES", 5)
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **x** — x\n", encoding="utf-8")
    for i in range(20):
        sub = paths.root / f"pkg{i:02d}"
        sub.mkdir()
        (sub / "f.py").write_text("x\n", encoding="utf-8")

    _candidates, warnings = find_candidate_features_report(paths)

    assert any("scan stopped" in w for w in warnings)


def test_find_candidate_features_warns_when_candidate_cap_shortens(tmp_path: Path, monkeypatch) -> None:
    import hive_planner.spec_drift as spec_drift
    from hive_planner.spec_drift import find_candidate_features_report

    monkeypatch.setattr(spec_drift, "_FIND_MAX_CANDIDATES", 2)
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **x** — x\n", encoding="utf-8")
    for name in ("alpha-one", "beta-two", "gamma-three"):
        feature = paths.root / "products" / name
        feature.mkdir(parents=True)
        (feature / "spec.md").write_text("# spec\n", encoding="utf-8")

    candidates, warnings = find_candidate_features_report(paths)

    assert len(candidates) == 2
    assert any("list shortened" in w for w in warnings)


def test_find_candidate_features_skips_listed_and_flat_ids(tmp_path: Path) -> None:
    from hive_planner.spec_drift import find_candidate_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **listed-lane** — x\n", encoding="utf-8")
    micro = paths.root / "docs" / "delta" / "20_micro"
    micro.mkdir(parents=True)
    (micro / "listed-lane.md").write_text("# brief\n", encoding="utf-8")

    assert find_candidate_features(paths) == []


def test_find_candidate_features_dedupes_listed_lane_by_case(tmp_path: Path) -> None:
    from hive_planner.spec_drift import find_candidate_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text("# AGENTS.md\n\n## Active feature\n\n- **Voice_Bot** — x\n", encoding="utf-8")
    (paths.root / "docs" / "specs" / "Voice_Bot").mkdir(parents=True)
    (paths.root / "docs" / "specs" / "Voice_Bot" / "spec.md").write_text("# spec\n", encoding="utf-8")
    stray = paths.root / "other" / "voice_bot"
    stray.mkdir(parents=True)
    (stray / "tasks.md").write_text("# tasks\n", encoding="utf-8")

    # Windows treats Voice_Bot and voice_bot as one lane, so no duplicate offer.
    assert find_candidate_features(paths) == []


def test_picker_scope_drops_candidates_when_project_changes() -> None:
    from hive_planner.spec_drift import FeaturePickerScope

    scope = FeaturePickerScope()
    scope.record("/proj/a", ["alpha-x"])
    scope.sync("/proj/a")
    assert scope.found == ["alpha-x"]

    scope.sync("/proj/b")
    assert scope.found == []
    assert not scope.owns("/proj/a")


def test_picker_scope_keeps_scan_made_after_project_switch() -> None:
    from hive_planner.spec_drift import FeaturePickerScope

    scope = FeaturePickerScope()
    scope.sync("/proj/a")
    # Find runs in project b, then the refresh that follows must not clear it.
    scope.record("/proj/b", ["beta-y"])
    scope.sync("/proj/b")
    assert scope.found == ["beta-y"]
    assert scope.owns("/proj/b")


def test_merge_feature_choices_appends_without_duplicates() -> None:
    from hive_planner.spec_drift import merge_feature_choices

    assert merge_feature_choices(["a", "b"], ["b", "c"]) == ["a", "b", "c"]
    assert merge_feature_choices([], []) == []


def test_list_project_features_includes_inactive_spec_folders(tmp_path: Path) -> None:
    from hive_planner.spec_drift import list_project_features

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n- **active-lane** — current\n",
        encoding="utf-8",
    )
    specs_root = paths.root / "docs" / "specs"
    for feature in ("zeta-feature", "alpha-feature", "bad_feature"):
        (specs_root / feature).mkdir(parents=True, exist_ok=True)

    assert list_project_features(paths) == [
        "active-lane",
        "alpha-feature",
        "bad_feature",
        "zeta-feature",
    ]


def test_fenced_ids_inside_the_active_section_are_not_lanes(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **controls-execute** — lane\n\n"
        "```markdown\n"
        "- **example-feature** — sample\n"
        "- **other-feature** — sample\n"
        "```\n",
        encoding="utf-8",
    )
    assert parse_active_features(paths) == ["controls-execute"]
    replaced = repair_agents_active_feature(paths, "kept-feature")
    assert replaced.repaired is True
    assert parse_active_feature(paths) == "kept-feature"
    assert "example-feature" not in parse_active_features(paths)


def test_commented_feature_id_is_not_a_lane(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **controls-execute** — lane\n"
        "<!-- - **implementation-loop** — retired -->\n"
        "<!--\n"
        "- **other-feature** — retired\n"
        "-->\n",
        encoding="utf-8",
    )
    assert parse_active_features(paths) == ["controls-execute"]


def test_appended_lane_stays_outside_an_unclosed_fence(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n"
        "- **controls-execute** — lane\n"
        "- **implementation-loop** — lane\n\n"
        "```markdown\n"
        "- **example-feature** — sample\n"
        "## Next\n",
        encoding="utf-8",
    )
    added = repair_agents_active_feature(paths, "other-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert added.repaired is True
    assert "other-feature" in parse_active_features(paths)
    assert "example-feature" not in parse_active_features(paths)
    assert text.index("**other-feature**") < text.index("```markdown")


def test_empty_active_feature_does_not_take_the_id_from_notes(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n## Active feature notes\n\n**old-feature**\n",
        encoding="utf-8",
    )
    assert parse_active_feature(paths) is None


def test_active_feature_allows_mixed_case_id(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature\n\n- **Feature Name_v2+@#** — lane\n",
        encoding="utf-8",
    )

    assert parse_active_features(paths) == ["Feature Name_v2+@#"]


def test_active_feature_continuation_heading_still_supplies_the_id(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature — current\n\n**my-feature**\n",
        encoding="utf-8",
    )
    assert parse_active_feature(paths) == "my-feature"


def test_parse_active_feature_rejects_placeholder_none(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("none"), encoding="utf-8")
    assert parse_active_feature(paths) is None


def test_repair_agents_active_feature_fixes_legacy_none(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("none"), encoding="utf-8")
    _write_full_handoff(paths, BOOTSTRAP_DEFAULT_FEATURE)
    result = repair_agents_active_feature(paths)
    assert result.repaired is True
    assert result.feature == BOOTSTRAP_DEFAULT_FEATURE
    assert parse_active_feature(paths) == BOOTSTRAP_DEFAULT_FEATURE


def test_repair_agents_active_feature_uses_unified_body(tmp_path: Path) -> None:
    from hive_planner.agent_handoff import apply_agent_handoff_mode, AGENT_HANDOFF_UNIFIED
    from hive_planner.project_profile import write_project_profile

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("none"), encoding="utf-8")
    _write_full_handoff(paths, BOOTSTRAP_DEFAULT_FEATURE)
    write_project_profile(paths.root, profile="minimal", project_name="demo", agent_handoff_mode=AGENT_HANDOFF_UNIFIED)
    result = repair_agents_active_feature(paths)
    assert result.repaired is True
    body = ACTIVE_FEATURE_SECTION_RE.search((paths.root / "AGENTS.md").read_text(encoding="utf-8")).group(2)
    assert "unified Spec Kit + Continual Learning" in body


def test_repair_agents_active_feature_skips_when_handoff_missing(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("none"), encoding="utf-8")
    result = repair_agents_active_feature(paths)
    assert result.repaired is False


def test_spec_create_refuses_without_required_sections(tmp_path: Path) -> None:
    from hive_planner.spec_drift import complete_spec_creation

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("other-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature", spec_body="# Spec\n")
    spec_path = paths.root / "docs" / "specs" / "my-feature" / "spec.md"
    spec_path.write_text("# Spec\n\n## Agent navigation\n\nplanning.rosetta\n", encoding="utf-8")
    before = (paths.root / "AGENTS.md").read_text(encoding="utf-8")

    report = complete_spec_creation(paths, "my-feature")

    assert report.ok is False
    assert any("User Scenarios" in item for item in report.missing)
    assert any("Assumptions" in item for item in report.missing)
    assert any("Success Criteria" in item for item in report.missing)
    assert (paths.root / "AGENTS.md").read_text(encoding="utf-8") == before


def test_spec_create_refuses_without_wiring_checklist(tmp_path: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, complete_spec_creation

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("other-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    tasks_path = paths.root / "docs" / "specs" / "my-feature" / "tasks.md"
    tasks_path.write_text("# Tasks\n\n- [ ] T001 only\n", encoding="utf-8")
    spec_path = paths.root / "docs" / "specs" / "my-feature" / "spec.md"
    spec_path.write_text(spec_path.read_text(encoding="utf-8") + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
    before = (paths.root / "AGENTS.md").read_text(encoding="utf-8")

    report = complete_spec_creation(paths, "my-feature")

    assert report.ok is False
    assert any("wiring audit" in item for item in report.missing)
    assert (paths.root / "AGENTS.md").read_text(encoding="utf-8") == before


def test_spec_create_sets_active_feature(tmp_path: Path) -> None:
    from hive_planner.spec_drift import complete_spec_creation, parse_active_feature

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("other-feature"), encoding="utf-8")
    _write_full_handoff(paths, "my-feature")

    report = complete_spec_creation(paths, "my-feature")

    assert report.ok is True
    assert report.missing == []
    assert parse_active_feature(paths) == "my-feature"


def test_spec_create_keeps_notes_in_active_section(tmp_path: Path) -> None:
    from hive_planner.spec_drift import complete_spec_creation, parse_active_feature

    paths = RepoPaths(root=tmp_path)
    base = _minimal_agents("other-feature")
    assert "**other-feature**" in base
    text = base.replace(
        "**other-feature**",
        "Keep this note.\n\n<!-- keep me -->\n**other-feature**",
        1,
    )
    (paths.root / "AGENTS.md").write_text(text, encoding="utf-8")
    _write_full_handoff(paths, "my-feature")

    report = complete_spec_creation(paths, "my-feature")

    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert report.ok is True
    assert "Keep this note." in text
    assert "<!-- keep me -->" in text
    assert parse_active_feature(paths) == "my-feature"


def test_spec_create_failure_restores_crlf_agents_bytes(tmp_path: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, complete_spec_creation

    paths = RepoPaths(root=tmp_path)
    before = _minimal_agents("other-feature").replace("\n", "\r\n").encode("utf-8")
    (paths.root / "AGENTS.md").write_bytes(before)
    _write_full_handoff(paths, "my-feature")
    spec_path = paths.root / "docs" / "specs" / "my-feature" / "spec.md"
    spec_path.write_text("# Spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")

    report = complete_spec_creation(paths, "my-feature")

    assert report.ok is False
    assert any("Rosetta" in item for item in report.missing)
    assert (paths.root / "AGENTS.md").read_bytes() == before
    assert parse_active_feature(paths) == "other-feature"


def test_spec_create_restores_agents_when_handoff_still_fails(tmp_path: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, complete_spec_creation

    paths = RepoPaths(root=tmp_path)
    before = _minimal_agents("other-feature")
    (paths.root / "AGENTS.md").write_text(before, encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    spec_path = paths.root / "docs" / "specs" / "my-feature" / "spec.md"
    spec_path.write_text("# Spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")

    report = complete_spec_creation(paths, "my-feature")

    assert report.ok is False
    assert any("Rosetta" in item for item in report.missing)
    assert (paths.root / "AGENTS.md").read_text(encoding="utf-8") == before
    assert parse_active_feature(paths) == "other-feature"


def test_repair_agents_active_feature_preserves_custom_body_for_same_feature(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    custom = (
        "# AGENTS.md\n\n"
        "## Active feature\n\n"
        "**my-feature** - implementing shipping flow with edge cases.\n"
    )
    (paths.root / "AGENTS.md").write_text(custom, encoding="utf-8")
    _write_full_handoff(paths, "my-feature")
    result = repair_agents_active_feature(paths, "my-feature")
    assert result.repaired is False
    assert "implementing shipping flow" in (paths.root / "AGENTS.md").read_text(encoding="utf-8")


def test_repair_does_not_write_the_feature_into_the_notes_section(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "## Active feature notes\n\n"
        "**old-feature** stay here\n\n"
        "## Active feature\n\n",
        encoding="utf-8",
    )
    result = repair_agents_active_feature(paths, "kept-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert parse_active_feature(paths) == "kept-feature"
    assert "**old-feature** stay here" in text
    assert "**kept-feature**" in text.split("## Active feature\n", 1)[1]


def test_repair_ignores_a_fenced_active_feature_example(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "## Guide\n\n"
        "```markdown\n"
        "## Active feature\n\n"
        "**none**\n"
        "```\n\n"
        "## Active feature\n\n"
        "**none**\n",
        encoding="utf-8",
    )
    result = repair_agents_active_feature(paths, "kept-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert parse_active_feature(paths) == "kept-feature"
    fenced = text.split("```markdown", 1)[1].split("```", 1)[0]
    assert "**kept-feature**" not in fenced
    assert "**none**" in fenced


def test_repair_keeps_an_example_that_contains_an_indented_fence_line(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        "```\n"
        "example\n"
        "    ```\n"
        "## Active feature\n\n"
        "**none**\n"
        "```\n\n"
        "## Active feature\n\n"
        "**none**\n",
        encoding="utf-8",
    )
    result = repair_agents_active_feature(paths, "kept-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert parse_active_feature(paths) == "kept-feature"
    example = text.split("```\n", 1)[1].split("\n```\n", 1)[0]
    assert "**kept-feature**" not in example
    assert "**none**" in example


def test_repair_updates_an_active_feature_continuation_heading(tmp_path: Path) -> None:
    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n## Active feature — current\n\n**none**\n",
        encoding="utf-8",
    )
    result = repair_agents_active_feature(paths, "kept-feature")
    text = (paths.root / "AGENTS.md").read_text(encoding="utf-8")
    assert result.repaired is True
    assert "## Active feature — current" in text
    assert parse_active_feature(paths) == "kept-feature"


def test_bootstrap_example_spec_passes_creation_gates(tmp_path: Path) -> None:
    from hive_planner.bootstrap import _example_spec, _example_tasks
    from hive_planner.spec_drift import spec_creation_gaps

    paths = RepoPaths(root=tmp_path)
    (paths.root / "AGENTS.md").write_text(_minimal_agents("example-feature"), encoding="utf-8")
    spec_dir = paths.root / "docs" / "specs" / "example-feature"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text(_example_spec(), encoding="utf-8")
    (spec_dir / "tasks.md").write_text(_example_tasks(), encoding="utf-8")

    assert spec_creation_gaps(paths, "example-feature") == []


def test_rosetta_repair_does_not_rewrite_an_undecodable_agents_file(tmp_path: Path) -> None:
    from hive_planner.spec_drift import repair_agents_rosetta_section

    agents = tmp_path / "AGENTS.md"
    original = b"# caf\xe9\n"
    agents.write_bytes(original)

    result = repair_agents_rosetta_section(RepoPaths(root=tmp_path))

    assert result.repaired is False
    assert "could not be read" in result.detail
    assert agents.read_bytes() == original


def test_rosetta_repair_reads_a_utf16_agents_file(tmp_path: Path) -> None:
    from hive_planner.spec_drift import repair_agents_rosetta_section

    agents = tmp_path / "AGENTS.md"
    agents.write_bytes("# AGENTS\n\n## Repository root\n\nkeep this heading\n".encode("utf-16"))

    result = repair_agents_rosetta_section(RepoPaths(root=tmp_path))

    text = agents.read_text(encoding="utf-8")
    assert result.repaired is True
    assert "keep this heading" in text
    assert "planning.rosetta" in text


def test_utf16_le_spec_without_bom_still_passes_creation_gates(tmp_path: Path) -> None:
    from hive_planner.spec_drift import (
        SPEC_CREATION_SPEC_TAIL,
        SPEC_CREATION_TASKS_TAIL,
        spec_creation_gaps,
    )

    paths = RepoPaths(root=tmp_path)
    spec_dir = paths.root / "docs" / "specs" / "feat"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_bytes(("# Spec\n" + SPEC_CREATION_SPEC_TAIL).encode("utf-16-le"))
    (spec_dir / "tasks.md").write_bytes(("# Tasks\n" + SPEC_CREATION_TASKS_TAIL).encode("utf-16-le"))

    assert spec_creation_gaps(paths, "feat", include_active=False) == []


def test_utf16_spec_and_tasks_still_pass_creation_gates(tmp_path: Path) -> None:
    from hive_planner.spec_drift import (
        SPEC_CREATION_SPEC_TAIL,
        SPEC_CREATION_TASKS_TAIL,
        spec_creation_gaps,
    )

    paths = RepoPaths(root=tmp_path)
    spec_dir = paths.root / "docs" / "specs" / "feat"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text("# Spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-16")
    (spec_dir / "tasks.md").write_text("# Tasks\n" + SPEC_CREATION_TASKS_TAIL, encoding="utf-16")

    assert spec_creation_gaps(paths, "feat", include_active=False) == []


def test_fenced_template_example_does_not_hide_filled_sections(tmp_path: Path) -> None:
    from hive_planner.spec_drift import (
        SPEC_CREATION_SPEC_TAIL,
        SPEC_CREATION_TASKS_TAIL,
        spec_creation_gaps,
    )

    paths = RepoPaths(root=tmp_path)
    spec_dir = paths.root / "docs" / "specs" / "feat"
    spec_dir.mkdir(parents=True)
    example = """# Spec

The template looks like this:

```markdown
## User Scenarios & Testing

### User Story 1 - [Brief Title] (Priority: P1)

## Assumptions

- [Assumption]

## Success Criteria

- **SC-001**: [Measurable metric]
```
"""
    (spec_dir / "spec.md").write_text(example + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
    (spec_dir / "tasks.md").write_text("# Tasks\n" + SPEC_CREATION_TASKS_TAIL, encoding="utf-8")
    assert spec_creation_gaps(paths, "feat", include_active=False) == []


def test_fenced_user_story_does_not_satisfy_the_creation_gate(tmp_path: Path) -> None:
    from hive_planner.spec_drift import spec_creation_gaps

    paths = RepoPaths(root=tmp_path)
    spec_dir = paths.root / "docs" / "specs" / "feat"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text(
        """# Spec

## User Scenarios & Testing

```markdown
### User Story 1 - Operator accepts the spec (Priority: P1)
```

### User Story 1 - [Brief Title] (Priority: P1)

## Assumptions

- The feature id matches the spec folder name.

## Success Criteria

- **SC-001**: spec-create exits 0 only when these sections are present.
""",
        encoding="utf-8",
    )
    gaps = spec_creation_gaps(paths, "feat", include_active=False)
    assert any("no filled user story" in item for item in gaps)


def test_prose_or_fenced_wiring_mention_does_not_satisfy_the_creation_gate(tmp_path: Path) -> None:
    from hive_planner.spec_drift import SPEC_CREATION_SPEC_TAIL, spec_creation_gaps

    paths = RepoPaths(root=tmp_path)
    spec_dir = paths.root / "docs" / "specs" / "feat"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text("# Spec\n" + SPEC_CREATION_SPEC_TAIL, encoding="utf-8")
    (spec_dir / "tasks.md").write_text(
        """# Tasks

Mention the Integration wiring audit in prose.

```markdown
## Integration wiring audit
- [ ] example box
```
""",
        encoding="utf-8",
    )
    gaps = spec_creation_gaps(paths, "feat", include_active=False)
    assert any("missing Integration wiring audit checklist" in item for item in gaps)
