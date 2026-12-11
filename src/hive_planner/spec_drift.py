from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from hive_planner.agents_memory import (
    EDITABLE_SECTION,
    _heading_continues,
    _match_section,
    _section_bullets,
    parse_sections,
)
from hive_planner.chunker import _closes_fence, _open_fence
from hive_planner.config import RepoPaths, validate_feature_id
from hive_planner.memory_routing import _TAG_BEHAVIORAL as TAG_BEHAVIORAL
from hive_planner.memory_routing import _TAG_OPERATIONAL as TAG_OPERATIONAL
from hive_planner.text_files import read_text_strict as _read_text, write_text_like


def _read_saved_text(path: Path) -> str:
    """Check-only read. An unreadable file stays on disk and counts as empty text."""
    try:
        return _read_text(path)
    except (OSError, UnicodeError):
        return ""


FEATURE_RE = re.compile(r"\*\*([A-Za-z0-9][A-Za-z0-9._+@#() -]*)\*\*")

PLACEHOLDER_FEATURES = frozenset({"none", "tbd", "placeholder"})

BOOTSTRAP_DEFAULT_FEATURE = "example-feature"

ACTIVE_FEATURE_SECTION_RE = re.compile(
    r"(^## Active feature(?:[ \t]*|[ \t]+[(—\-:][^\n]*)\r?\n)(.*?)(?=^## |\Z)",
    re.MULTILINE | re.DOTALL,
)


def _active_feature_section_match(text: str) -> re.Match[str] | None:
    """First Active feature heading outside a fenced code block.

    The bare regex also matches an example heading inside a ``` fence, which
    would rewrite the example and report the feature as set while the real
    section keeps its placeholder.
    """
    in_fence = ""
    pos = 0
    for line in text.splitlines(keepends=True):
        if in_fence:
            if _closes_fence(line, in_fence):
                in_fence = ""
            pos += len(line)
            continue
        opened = _open_fence(line)
        if opened:
            in_fence = opened
            pos += len(line)
            continue
        match = ACTIVE_FEATURE_SECTION_RE.match(text, pos)
        if match:
            return match
        pos += len(line)
    return None

BEHAVIORAL_PATTERNS = (
    re.compile(r"\bmust\b", re.IGNORECASE),
    re.compile(r"\bshould always\b", re.IGNORECASE),
    re.compile(r"\bacceptance\b", re.IGNORECASE),
    re.compile(r"\bAPI\b"),
    re.compile(r"\bbehavior\b", re.IGNORECASE),
    re.compile(r"\breturns?\b", re.IGNORECASE),
    re.compile(r"\b(?:must|shall|required to)\s+validate\b", re.IGNORECASE),
    re.compile(r"\bvalidates?\s+(?:all|each|request|payload|schema|input|token)\b", re.IGNORECASE),
    re.compile(r"\brequired to\b", re.IGNORECASE),
    re.compile(r"\bshall\b", re.IGNORECASE),
    re.compile(r"\brequirement\b", re.IGNORECASE),
    re.compile(r"\bwhen .+ then\b", re.IGNORECASE),
    re.compile(r"\bnon-negotiable\b", re.IGNORECASE),
)

OPERATIONAL_PATTERNS = (
    re.compile(r"hive_planner", re.IGNORECASE),
    re.compile(r"py -3\.11", re.IGNORECASE),
    re.compile(r"START_HERE", re.IGNORECASE),
    re.compile(r"planning\.rosetta", re.IGNORECASE),
    re.compile(r"\.cursor/rules", re.IGNORECASE),
    re.compile(r"read order", re.IGNORECASE),
    re.compile(r"repo root", re.IGNORECASE),
    re.compile(r"pytest", re.IGNORECASE),
    re.compile(r"ci-check", re.IGNORECASE),
    re.compile(r"roadmap-status", re.IGNORECASE),
    re.compile(r"docs/specs/", re.IGNORECASE),
    re.compile(r"docs/delta/", re.IGNORECASE),
    re.compile(r"\.hive/", re.IGNORECASE),
    re.compile(r"wiring-audit", re.IGNORECASE),
    re.compile(r"agents-propose", re.IGNORECASE),
    re.compile(r"before handoff", re.IGNORECASE),
)

CLASSIFICATION_MARGIN = 2
AMBIGUOUS_TAG_HINT = "append `# operational` or `# behavioral` tag"


@dataclass
class ClassifiedBullet:
    text: str
    kind: str
    reason: str


@dataclass
class SpecHandoffReport:
    feature: str | None
    ok: bool
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "feature": self.feature,
            "ok": self.ok,
            "missing": self.missing,
        }


@dataclass
class SpecDriftReport:
    ok: bool
    feature: str | None
    operational: list[str] = field(default_factory=list)
    behavioral: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    drift_items: list[str] = field(default_factory=list)
    spec_actions: list[str] = field(default_factory=list)
    handoff: SpecHandoffReport | None = None

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "feature": self.feature,
            "operational": self.operational,
            "behavioral": self.behavioral,
            "ambiguous": self.ambiguous,
            "drift_items": self.drift_items,
            "spec_actions": self.spec_actions,
            "handoff": self.handoff.to_dict() if self.handoff else None,
        }


def _line_outside_html_comment(line: str, in_comment: bool) -> tuple[str, bool]:
    """Return the visible part of a line and whether a comment continues."""
    if in_comment:
        end = line.find("-->")
        if end == -1:
            return "", True
        line = line[end + 3 :]
    visible: list[str] = []
    while line:
        start = line.find("<!--")
        if start == -1:
            visible.append(line)
            break
        visible.append(line[:start])
        end = line.find("-->", start + 4)
        if end == -1:
            return "".join(visible), True
        line = line[end + 3 :]
    return "".join(visible), False


def parse_features_from_active_body(active_body: str) -> list[str]:
    found: list[str] = []
    fence = ""
    in_comment = False
    for line in active_body.splitlines():
        if fence:
            if _closes_fence(line, fence):
                fence = ""
            continue
        visible, in_comment = _line_outside_html_comment(line, in_comment)
        if in_comment and not visible:
            continue
        opened = _open_fence(visible)
        if opened:
            fence = opened
            continue
        for feature in FEATURE_RE.findall(visible):
            if feature.lower() in PLACEHOLDER_FEATURES or feature in found:
                continue
            found.append(feature)
    return found


def _with_listed_lane(body: str, target: str) -> str:
    """Insert a lane bullet where a later read still sees it.

    A bullet placed after an unclosed fence stays inside that fence, so the
    repair reports success while the new id is ignored.
    """
    lines = body.splitlines(keepends=True)
    fence = ""
    fence_at: int | None = None
    for index, line in enumerate(lines):
        if fence:
            if _closes_fence(line, fence):
                fence = ""
                fence_at = None
            continue
        opened = _open_fence(line)
        if opened:
            fence = opened
            fence_at = index
    insert_at = fence_at if fence and fence_at is not None else len(lines)
    newline = "\r\n" if "\r\n" in body else "\n"
    bullet = f"- **{target}** — listed lane.{newline}"
    if insert_at > 0 and not lines[insert_at - 1].endswith(("\n", "\r")):
        lines[insert_at - 1] += newline
    lines.insert(insert_at, bullet)
    return "".join(lines)


def parse_feature_from_active_body(active_body: str) -> str | None:
    found = parse_features_from_active_body(active_body)
    return found[0] if found else None


def _active_feature_body(paths: RepoPaths) -> str:
    agents_path = paths.root / "AGENTS.md"
    if not agents_path.exists():
        return ""
    sections = parse_sections(_read_saved_text(agents_path))
    if "Active feature" in sections:
        return sections["Active feature"]
    for title, body in sections.items():
        if _heading_continues(title, "Active feature"):
            return body
    return ""


def parse_active_features(paths: RepoPaths) -> list[str]:
    return parse_features_from_active_body(_active_feature_body(paths))


def list_project_features(paths: RepoPaths) -> list[str]:
    """Return active lanes plus valid feature folders available in the project."""
    active = parse_active_features(paths)
    specs_root = paths.root / "docs" / "specs"
    try:
        discovered = {child.name for child in specs_root.iterdir() if child.is_dir()}
    except OSError:
        discovered = set()
    valid = set()
    for feature in discovered:
        try:
            validate_feature_id(feature)
        except ValueError:
            continue
        valid.add(feature)
    return active + sorted(valid.difference(active))


@dataclass(frozen=True)
class FeatureCandidate:
    feature: str
    source: str


_SPEC_ARTIFACTS = frozenset({"spec.md", "plan.md", "tasks.md"})
_FIND_MAX_DEPTH = 8
_FIND_MAX_FILES = 50_000
_FIND_MAX_CANDIDATES = 300
_FIND_SKIP_STEMS = frozenset({"readme"})
# Directories that are never feature sources: dependencies, build output, Hive
# internals, and vendored upstream trees.
_FIND_SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".cursor", ".hive",
    "artifacts", "releases", "dist", "build", "vendor", "external",
    # Session legends compress chats; their .legend.md files are not features.
    "session-rosetta",
})
# Folder names too generic to be a feature id even when they hold a spec file.
_FIND_GENERIC_FOLDERS = frozenset({
    "docs", "specs", "spec", "src", "tests", "test", "templates", "examples",
    "example", "cartridge", "context-library", "plans", "drafts", "_silo",
})


def find_candidate_features(paths: RepoPaths) -> list[FeatureCandidate]:
    """Candidates only. See find_candidate_features_report for scan warnings."""
    candidates, _warnings = find_candidate_features_report(paths)
    return candidates


def find_candidate_features_report(paths: RepoPaths) -> tuple[list[FeatureCandidate], list[str]]:
    """Feature lanes anywhere in the linked project, plus warnings when the scan was cut short.

    Feature lanes are not only docs/specs/<feature>/.

    Sources, found by one bounded walk of the project root:
    - any file under a ``20_micro`` folder (delta micro briefs), named by stem
    - any folder holding a spec.md, plan.md, or tasks.md, named by folder

    Skips dependency, build, Hive, and vendored directories, and generic folder
    names. Ids already offered by list_project_features are excluded. Each
    candidate records the project-relative source so the user can judge it.
    """
    known = {name.lower() for name in list_project_features(paths)}
    found: dict[str, FeatureCandidate] = {}
    found_keys: set[str] = set()
    root = paths.root
    visited = 0
    warnings: list[str] = []
    capped_candidates = False

    def consider(feature: str, source: Path) -> None:
        nonlocal capped_candidates
        # Case-insensitive: on Windows, Voice_Bot and voice_bot are one lane.
        key = feature.lower()
        if key in known or key in found_keys:
            return
        if len(found) >= _FIND_MAX_CANDIDATES:
            capped_candidates = True
            return
        if feature.lower() in _FIND_GENERIC_FOLDERS or feature.lower() in _FIND_SKIP_STEMS:
            return
        try:
            validate_feature_id(feature)
        except ValueError:
            return
        found_keys.add(key)
        found[feature] = FeatureCandidate(feature=feature, source=source.relative_to(root).as_posix())

    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        depth = len(current.relative_to(root).parts)
        dirnames[:] = sorted(
            d for d in dirnames
            if d.lower() not in _FIND_SKIP_DIRS and depth + 1 <= _FIND_MAX_DEPTH
        )
        visited += len(filenames)
        if visited > _FIND_MAX_FILES:
            warnings.append(
                f"scan stopped after {_FIND_MAX_FILES} files; features further down the tree may be missing"
            )
            break
        if "20_micro" in current.relative_to(root).parts:
            for name in sorted(filenames):
                lowered = name.lower()
                if lowered.endswith(".md") and not lowered.endswith(".legend.md"):
                    consider(Path(name).stem, current / name)
        # The project root holds the project, not a feature, even with a spec.md.
        if current != root and _SPEC_ARTIFACTS.intersection(filenames):
            consider(current.name, current)
    if capped_candidates:
        warnings.append(f"more than {_FIND_MAX_CANDIDATES} candidates; list shortened")
    return [found[name] for name in sorted(found)], warnings


class FeaturePickerScope:
    """Found candidates belong to the project root they were scanned from.

    The Features dialog keeps one of these so that switching projects drops the
    old project's candidates, and so a scan in the new project is not cleared
    by the refresh that follows it.
    """

    def __init__(self) -> None:
        self.root: str | None = None
        self.found: list[str] = []

    def sync(self, root: str | None) -> None:
        if root != self.root:
            self.found = []
            self.root = root

    def record(self, root: str, features: list[str]) -> None:
        self.sync(root)
        self.found = list(features)

    def owns(self, root: str | None) -> bool:
        return root is not None and root == self.root


def merge_feature_choices(choices: list[str], extra: list[str]) -> list[str]:
    """Append found features after the listed ones, without duplicates."""
    merged = list(choices)
    for feature in extra:
        if feature not in merged:
            merged.append(feature)
    return merged


def feature_picker_snapshot(paths: RepoPaths) -> tuple[list[str], str | None]:
    """Feature dialog choices and the primary active lane read from disk."""
    choices = list_project_features(paths)
    return choices, parse_active_feature(paths)


def feature_combobox_selection(choices: list[str], active: str | None) -> str:
    """Combobox value to show after reloading the feature list."""
    if active and active in choices:
        return active
    if choices:
        return choices[0]
    return ""


def parse_active_feature(paths: RepoPaths) -> str | None:
    found = parse_active_features(paths)
    return found[0] if found else None


@dataclass
class AgentsRepairResult:
    repaired: bool
    feature: str | None = None
    detail: str = ""


def bootstrap_active_feature_body(feature: str = BOOTSTRAP_DEFAULT_FEATURE, *, unified: bool = False) -> str:
    if unified:
        return (
            f"**{feature}** — unified Spec Kit + Continual Learning scaffold; "
            "replace when real work begins."
        )
    return f"**{feature}** — starter scaffold from bootstrap; replace when you begin real work."


def handoff_artifact_paths(paths: RepoPaths, feature: str) -> dict[str, Path]:
    return {
        f"docs/specs/{feature}/spec.md": paths.root / "docs" / "specs" / feature / "spec.md",
        f"docs/specs/{feature}/plan.md": paths.root / "docs" / "specs" / feature / "plan.md",
        f"docs/specs/{feature}/tasks.md": paths.root / "docs" / "specs" / feature / "tasks.md",
        f"docs/delta/20_micro/{feature}.md": paths.root / "docs" / "delta" / "20_micro" / f"{feature}.md",
    }


def handoff_artifacts_present(paths: RepoPaths, feature: str) -> bool:
    try:
        validate_feature_id(feature)
    except ValueError:
        return False
    return all(path.is_file() for path in handoff_artifact_paths(paths, feature).values())


def infer_repairable_active_feature(paths: RepoPaths) -> str | None:
    from hive_planner.project_profile import resolve_project_integrations

    if not resolve_project_integrations(paths.root).spec_kit_enabled:
        return None
    if parse_active_feature(paths):
        return None
    if handoff_artifacts_present(paths, BOOTSTRAP_DEFAULT_FEATURE):
        return BOOTSTRAP_DEFAULT_FEATURE
    return None


def _section_is_placeholder(body: str) -> bool:
    """True when the section holds only blank lines or bold placeholder lines.

    An HTML comment or any plain text counts as user content.
    """
    if "<!--" in body:
        return False
    for line in body.splitlines():
        if not line.strip():
            continue
        names = FEATURE_RE.findall(line)
        if not names or any(name.lower() not in PLACEHOLDER_FEATURES for name in names):
            return False
        rest = FEATURE_RE.sub("", line)
        if not re.fullmatch(r"[\s—\-.:]*(pending\.?)?[\s—\-.:]*", rest, flags=re.IGNORECASE):
            return False
    return True


def repair_agents_active_feature(
    paths: RepoPaths,
    feature: str | None = None,
) -> AgentsRepairResult:
    listed = parse_active_features(paths)
    if feature:
        # Any listed lane is already active. Do not replace the section and drop the others.
        if feature in listed:
            return AgentsRepairResult(False, feature=feature, detail="already set")
        target = feature
    else:
        target = infer_repairable_active_feature(paths)
        if not target:
            return AgentsRepairResult(False, detail="no repair needed")
    agents_path = paths.root / "AGENTS.md"
    if not agents_path.is_file():
        return AgentsRepairResult(False, detail="AGENTS.md missing")
    try:
        text = _read_text(agents_path)
    except (OSError, UnicodeError):
        return AgentsRepairResult(False, detail="AGENTS.md could not be read")
    match = _active_feature_section_match(text)
    if not match:
        return AgentsRepairResult(False, detail="Active feature section not found")
    from hive_planner.agent_handoff import AGENT_HANDOFF_UNIFIED, resolve_agent_handoff_mode

    unified = resolve_agent_handoff_mode(paths.root) == AGENT_HANDOFF_UNIFIED
    # Keep user content (notes, comments). Only an empty or placeholder-only
    # section gets the bootstrap body; overwriting other text loses user data.
    if len(listed) > 1 or (not listed and not _section_is_placeholder(match.group(2))):
        updated = text[: match.start(2)] + _with_listed_lane(match.group(2), target) + text[match.end(2) :]
        try:
            write_text_like(agents_path, updated, agents_path.read_bytes())
        except OSError as exc:
            return AgentsRepairResult(False, feature=target, detail=str(exc))
        return AgentsRepairResult(True, feature=target, detail=f"added Active feature lane {target}")
    new_body = bootstrap_active_feature_body(target, unified=unified)
    if match.group(2).strip() == new_body:
        return AgentsRepairResult(False, feature=target, detail="already correct")
    updated = text[: match.start(2)] + f"\n{new_body}\n" + text[match.end(2) :]
    try:
        write_text_like(agents_path, updated, agents_path.read_bytes())
    except OSError as exc:
        return AgentsRepairResult(False, feature=target, detail=str(exc))
    return AgentsRepairResult(True, feature=target, detail=f"set Active feature to {target}")


def set_active_feature(paths: RepoPaths, feature: str) -> AgentsRepairResult:
    """Make a listed or discovered feature the first active lane.

    ``repair_agents_active_feature`` intentionally treats an already-listed
    lane as active so handoff repair does not reorder a project's lanes. The
    launcher feature picker needs the distinct operation of changing which
    lane is primary.
    """
    validate_feature_id(feature)
    listed = parse_active_features(paths)
    if listed and listed[0] == feature:
        return AgentsRepairResult(False, feature=feature, detail="already active")
    if not listed:
        return repair_agents_active_feature(paths, feature)

    agents_path = paths.root / "AGENTS.md"
    if not agents_path.is_file():
        return AgentsRepairResult(False, feature=feature, detail="AGENTS.md missing")
    try:
        text = _read_text(agents_path)
    except (OSError, UnicodeError):
        return AgentsRepairResult(False, feature=feature, detail="AGENTS.md could not be read")
    match = _active_feature_section_match(text)
    if not match:
        return AgentsRepairResult(False, feature=feature, detail="Active feature section not found")

    body = match.group(2)
    lines = body.splitlines(keepends=True)
    fence = ""
    in_comment = False
    first_lane: int | None = None
    selected_lane: int | None = None
    selected_width = 0
    for index, line in enumerate(lines):
        if fence:
            if _closes_fence(line, fence):
                fence = ""
            continue
        visible, in_comment = _line_outside_html_comment(line, in_comment)
        if in_comment and not visible:
            continue
        opened = _open_fence(visible)
        if opened:
            fence = opened
            continue
        features = FEATURE_RE.findall(visible)
        if not features:
            continue
        if first_lane is None:
            first_lane = index
        if feature in features:
            selected_lane = index
            selected_width = len(features)

    newline = "\r\n" if "\r\n" in body else "\n"
    # Moving a line that holds several lanes would reorder the others too.
    # Only a line with the selected lane alone is moved; otherwise add a fresh
    # bullet first. parse_features keeps the first occurrence, so the order holds.
    if selected_lane is not None and selected_width == 1:
        selected_line = lines.pop(selected_lane)
        # The last line may lack a newline; without one it would merge with the next line.
        if not selected_line.endswith(("\n", "\r")):
            selected_line += newline
        insert_at = first_lane if first_lane is not None else 0
        if selected_lane < insert_at:
            insert_at -= 1
        lines.insert(insert_at, selected_line)
    else:
        insert_at = first_lane if first_lane is not None else len(lines)
        bullet = f"- **{feature}** — selected lane.{newline}"
        if insert_at > 0 and not lines[insert_at - 1].endswith(("\n", "\r")):
            lines[insert_at - 1] += newline
        lines.insert(insert_at, bullet)

    updated = text[: match.start(2)] + "".join(lines) + text[match.end(2) :]
    try:
        write_text_like(agents_path, updated, agents_path.read_bytes())
    except OSError as exc:
        return AgentsRepairResult(False, feature=feature, detail=str(exc))
    return AgentsRepairResult(True, feature=feature, detail=f"set Active feature to {feature}")


def add_agents_active_feature(paths: RepoPaths, feature: str) -> AgentsRepairResult:
    """Add a feature lane without replacing the project's current active lane."""
    validate_feature_id(feature)
    listed = parse_active_features(paths)
    if feature in listed:
        return AgentsRepairResult(False, feature=feature, detail="already set")
    if not listed:
        return repair_agents_active_feature(paths, feature)
    agents_path = paths.root / "AGENTS.md"
    if not agents_path.is_file():
        return AgentsRepairResult(False, feature=feature, detail="AGENTS.md missing")
    try:
        text = _read_text(agents_path)
    except (OSError, UnicodeError):
        return AgentsRepairResult(False, feature=feature, detail="AGENTS.md could not be read")
    match = _active_feature_section_match(text)
    if not match:
        return AgentsRepairResult(False, feature=feature, detail="Active feature section not found")
    updated = text[: match.start(2)] + _with_listed_lane(match.group(2), feature) + text[match.end(2) :]
    try:
        write_text_like(agents_path, updated, agents_path.read_bytes())
    except OSError as exc:
        return AgentsRepairResult(False, feature=feature, detail=str(exc))
    return AgentsRepairResult(True, feature=feature, detail=f"added Active feature lane {feature}")


def repair_agents_rosetta_section(paths: RepoPaths) -> AgentsRepairResult:
    from hive_planner.rosetta_nav import agents_missing_rosetta_section, inject_agents_rosetta_section

    agents_path = paths.root / "AGENTS.md"
    if not agents_path.is_file():
        return AgentsRepairResult(False, detail="AGENTS.md missing")
    try:
        text = _read_text(agents_path)
    except (OSError, UnicodeError):
        return AgentsRepairResult(False, detail="AGENTS.md could not be read")
    if not agents_missing_rosetta_section(text):
        return AgentsRepairResult(False, detail="Rosetta section already present")
    updated = inject_agents_rosetta_section(text)
    if updated == text:
        return AgentsRepairResult(False, detail="no Rosetta section change")
    try:
        write_text_like(agents_path, updated, agents_path.read_bytes())
    except OSError as exc:
        return AgentsRepairResult(False, detail=str(exc))
    return AgentsRepairResult(True, detail="added Planning Rosetta Stone section to AGENTS.md")


def repair_handoff_rosetta_navigation(paths: RepoPaths) -> dict:
    """Patch AGENTS + handoff files with Rosetta navigation when artifacts already exist."""
    from hive_planner.rosetta_nav import DEPLOY_HANDOFF_NAV_LAYERS, ensure_handoff_rosetta_navigation

    details: list[str] = []
    agents = repair_agents_rosetta_section(paths)
    if agents.repaired:
        details.append(agents.detail)
    feature = parse_active_feature(paths)
    if not feature and handoff_artifacts_present(paths, BOOTSTRAP_DEFAULT_FEATURE):
        feature = BOOTSTRAP_DEFAULT_FEATURE
    patched: list[str] = []
    if feature and handoff_artifacts_present(paths, feature):
        patched = ensure_handoff_rosetta_navigation(
            paths,
            feature,
            promoted_layers=set(DEPLOY_HANDOFF_NAV_LAYERS),
        )
        if patched:
            details.append(f"patched navigation in {len(patched)} handoff file(s)")
    if not details and not patched:
        return {}
    return {"detail": "; ".join(details), "patched": patched}


def _normalize_for_match(text: str) -> str:
    cleaned = re.sub(r"^[-*]\s+", "", text.strip())
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def classify_bullet(text: str) -> ClassifiedBullet:
    stripped = text.strip()
    if TAG_BEHAVIORAL.search(stripped):
        return ClassifiedBullet(stripped, "behavioral", "tagged # behavioral")
    if TAG_OPERATIONAL.search(stripped):
        return ClassifiedBullet(stripped, "operational", "tagged # operational")

    operational_hits = sum(1 for p in OPERATIONAL_PATTERNS if p.search(stripped))
    behavioral_hits = sum(1 for p in BEHAVIORAL_PATTERNS if p.search(stripped))

    if behavioral_hits and operational_hits == 0:
        return ClassifiedBullet(stripped, "behavioral", "behavioral keyword match")
    if operational_hits and behavioral_hits == 0:
        return ClassifiedBullet(stripped, "operational", "operational keyword match")
    if behavioral_hits and operational_hits:
        margin = behavioral_hits - operational_hits
        mixed = f"mixed signals ({behavioral_hits} behavioral, {operational_hits} operational)"
        if abs(margin) >= CLASSIFICATION_MARGIN:
            kind = "behavioral" if margin > 0 else "operational"
            return ClassifiedBullet(stripped, kind, mixed)
        return ClassifiedBullet(stripped, "ambiguous", f"{mixed} — {AMBIGUOUS_TAG_HINT}")
    return ClassifiedBullet(stripped, "operational", "default operational")


_USER_SCENARIOS_HEADING = re.compile(r"(?im)^#{1,6}\s+user scenarios\b")
_ASSUMPTIONS_HEADING = re.compile(r"(?im)^#{1,6}\s+assumptions\b")
_SUCCESS_HEADING = re.compile(r"(?im)^#{1,6}\s+success criteria\b")

# Filled sections that satisfy the spec-template.md creation gate. Tests use these tails.
SPEC_CREATION_SPEC_TAIL = """
## User Scenarios & Testing

### User Story 1 - Operator accepts the spec (Priority: P1)

The operator finishes the spec and the create gate accepts it.

**Acceptance Scenarios**:

1. **Given** a spec with this scenario, **When** spec-create runs, **Then** the command can set the active feature.

## Success Criteria

- **SC-001**: spec-create exits 0 only when these sections and the wiring-audit checklist are present.

## Assumptions

- The feature id matches the spec folder name.
"""

SPEC_CREATION_TASKS_TAIL = """
## After each implementation task — Integration wiring audit (required)

- [ ] Traced caller → handler → core (no layer break)
- [ ] No false success when a sub-step failed or was skipped
- [ ] Integration-level validation evidence attached
- [ ] See `.cursor/rules/integration-wiring-audit.mdc`
"""


def _tasks_have_wiring_audit_heading(tasks_text: str) -> bool:
    """True when a real heading names the wiring-audit checklist.

    A prose mention, or the same heading inside a code fence, does not count.
    """
    heading = re.compile(r"^## .*Integration wiring audit.*$", re.IGNORECASE)
    for _pos, line in _unfenced_lines(tasks_text):
        if heading.match(line.strip()):
            return True
    return False


def _unfenced_lines(text: str) -> list[tuple[int, str]]:
    """Lines outside fenced code, with the offset of each line in the original text."""
    found: list[tuple[int, str]] = []
    fence_marker = ""
    pos = 0
    for line in text.splitlines(keepends=True):
        if fence_marker:
            if _closes_fence(line, fence_marker):
                fence_marker = ""
        else:
            opened = _open_fence(line)
            if opened:
                fence_marker = opened
            else:
                found.append((pos, line))
        pos += len(line)
    return found


def _section_body(text: str, heading: re.Pattern[str]) -> str | None:
    start: int | None = None
    level = 1
    for pos, line in _unfenced_lines(text):
        match = heading.match(line)
        if not match:
            continue
        marks = re.match(r"#+", line)
        level = len(marks.group(0)) if marks else 1
        start = pos + match.end()
        break
    if start is None:
        return None
    for pos, line in _unfenced_lines(text):
        if pos < start:
            continue
        if re.match(rf"#{{1,{level}}}\s+", line):
            return text[start:pos]
    return text[start:]


def _visible_lines(body: str) -> list[str]:
    return [line.strip() for _, line in _unfenced_lines(body)]


def _user_scenarios_filled(body: str) -> bool:
    for stripped in _visible_lines(body):
        if re.match(r"(?i)^###\s+user story\b", stripped) and "[Brief Title]" not in stripped:
            return True
        if re.match(r"(?i)^###\s+US\d+\b", stripped):
            return True
    return False


def _assumptions_filled(body: str) -> bool:
    for stripped in _visible_lines(body):
        if not stripped.startswith(("-", "*")):
            continue
        if "[Assumption" in stripped or "[Dependency" in stripped:
            continue
        return True
    return False


def _success_criteria_filled(body: str) -> bool:
    for stripped in _visible_lines(body):
        if not stripped or stripped.startswith("<!--") or stripped.startswith("-->"):
            continue
        if "[Measurable metric" in stripped:
            continue
        if re.search(r"\d", stripped) and (
            stripped.startswith(("-", "*")) or re.search(r"\bSC-\d+", stripped)
        ):
            return True
    return False


def spec_creation_gaps(paths: RepoPaths, feature: str, *, include_active: bool = True) -> list[str]:
    """Hard requirements before a spec can be marked complete."""
    gaps: list[str] = []
    spec_path = paths.root / "docs" / "specs" / feature / "spec.md"
    tasks_path = paths.root / "docs" / "specs" / feature / "tasks.md"
    if spec_path.is_file():
        spec_text = _read_saved_text(spec_path)
        scenarios = _section_body(spec_text, _USER_SCENARIOS_HEADING)
        assumptions = _section_body(spec_text, _ASSUMPTIONS_HEADING)
        success = _section_body(spec_text, _SUCCESS_HEADING)
        if scenarios is None:
            gaps.append("spec.md missing User Scenarios section (required by spec-template.md)")
        elif not _user_scenarios_filled(scenarios):
            gaps.append("spec.md User Scenarios section has no filled user story")
        if assumptions is None:
            gaps.append("spec.md missing Assumptions section (required by spec-template.md)")
        elif not _assumptions_filled(assumptions):
            gaps.append("spec.md Assumptions section has no filled assumption")
        if success is None:
            gaps.append("spec.md missing Success Criteria section (required by spec-template.md)")
        elif not _success_criteria_filled(success):
            gaps.append("spec.md Success Criteria section has no measurable criterion")
    if tasks_path.is_file():
        tasks_text = _read_saved_text(tasks_path)
        if not _tasks_have_wiring_audit_heading(tasks_text):
            gaps.append("tasks.md missing Integration wiring audit checklist")
    if include_active and feature not in parse_active_features(paths):
        listed = parse_active_features(paths)
        current = ", ".join(listed) if listed else "unset"
        gaps.append(f"AGENTS.md active feature is {current}, not {feature}")
    return gaps


def complete_spec_creation(paths: RepoPaths, feature: str) -> SpecHandoffReport:
    """Refuse completion until the template sections exist, then set the active feature."""
    try:
        validate_feature_id(feature)
    except ValueError:
        return SpecHandoffReport(feature=feature, ok=False, missing=[f"invalid feature id: {feature}"])
    gaps = spec_creation_gaps(paths, feature, include_active=False)
    required = handoff_artifact_paths(paths, feature)
    gaps.extend(label for label, path in required.items() if not path.exists())
    if gaps:
        return SpecHandoffReport(feature=feature, ok=False, missing=gaps)
    agents_path = paths.root / "AGENTS.md"
    before_bytes = agents_path.read_bytes() if agents_path.is_file() else None
    # set_active_feature promotes the lane without replacing the section, so
    # notes and comments survive. repair_agents_active_feature would overwrite them.
    repair = set_active_feature(paths, feature)
    if not repair.repaired and repair.detail not in {"already set", "already correct", "already active"}:
        return SpecHandoffReport(
            feature=feature,
            ok=False,
            missing=[repair.detail or "could not set AGENTS.md Active feature"],
        )
    report = check_spec_handoff(paths, feature)
    if not report.ok and before_bytes is not None and agents_path.is_file():
        if agents_path.read_bytes() != before_bytes:
            agents_path.write_bytes(before_bytes)
    return report


def check_spec_handoff(paths: RepoPaths, feature: str | None = None) -> SpecHandoffReport:
    from hive_planner.rosetta_nav import agents_missing_rosetta_section, missing_handoff_rosetta_navigation

    active = feature or parse_active_feature(paths)
    if not active:
        return SpecHandoffReport(feature=None, ok=False, missing=["active feature in AGENTS.md"])
    try:
        validate_feature_id(active)
    except ValueError:
        return SpecHandoffReport(feature=active, ok=False, missing=[f"invalid feature id: {active}"])

    required = handoff_artifact_paths(paths, active)
    agents_path = paths.root / "AGENTS.md"
    missing = [label for label, path in required.items() if not path.exists()]
    if not missing:
        missing.extend(missing_handoff_rosetta_navigation(paths, active))
        missing.extend(spec_creation_gaps(paths, active, include_active=True))
        if agents_path.is_file():
            agents_text = _read_saved_text(agents_path)
            if agents_missing_rosetta_section(agents_text):
                missing.append("AGENTS.md missing Planning Rosetta Stone section")
    return SpecHandoffReport(feature=active, ok=not missing, missing=missing)


def _read_spec_text(paths: RepoPaths, feature: str) -> str:
    spec_path = paths.root / "docs" / "specs" / feature / "spec.md"
    if not spec_path.exists():
        return ""
    return _read_saved_text(spec_path).lower()


_SEED_HEADING_RE = re.compile(r"^\s*#\s*Spec seed:.*$", re.IGNORECASE | re.MULTILINE)
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _normalize_seed_body(text: str) -> str:
    """Comparable form of a spec or specseed: no AUTO-SYNC comments, no seed title, one-space words."""
    without_comments = _HTML_COMMENT_RE.sub("", text)
    without_title = _SEED_HEADING_RE.sub("", without_comments)
    return re.sub(r"\s+", " ", without_title).strip()


def _specseed_divergence(paths: RepoPaths, feature: str) -> str | None:
    """Action text when cartridge/specs/<feature>.specseed.md differs from spec.md; None when in sync or absent."""
    seed_path = paths.root / "cartridge" / "specs" / f"{feature}.specseed.md"
    if not seed_path.is_file():
        return None
    spec_path = paths.root / "docs" / "specs" / feature / "spec.md"
    if not spec_path.is_file():
        return None
    seed = _normalize_seed_body(_read_saved_text(seed_path))
    spec = _normalize_seed_body(_read_saved_text(spec_path))
    if seed == spec:
        return None
    return (
        f"Specseed diverges from docs/specs/{feature}/spec.md; "
        f"re-emit or merge cartridge/specs/{feature}.specseed.md"
    )


def _bullet_reflected_in_spec(bullet: str, spec_text: str) -> bool:
    if not spec_text:
        return False
    normalized = _normalize_for_match(bullet)
    if len(normalized) < 12:
        return normalized in spec_text
    words = [w for w in re.findall(r"[a-z0-9]{4,}", normalized) if w not in {"must", "should", "always", "when"}]
    if not words:
        return normalized in spec_text
    hits = sum(1 for w in words[:8] if w in spec_text)
    return hits >= max(2, len(words[:8]) // 2)


def _collect_bullets_from_candidates(text: str) -> list[str]:
    from hive_planner.agents_memory import _parse_candidates

    return _parse_candidates(text)


def _collect_agents_facts(paths: RepoPaths) -> list[str]:
    agents_path = paths.root / "AGENTS.md"
    if not agents_path.exists():
        return []
    sections = parse_sections(_read_saved_text(agents_path))
    key = _match_section(sections, EDITABLE_SECTION)
    if key is None:
        return []
    return [b for _, b in _section_bullets(sections[key])]


def _dedupe_bullets(bullets: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for bullet in bullets:
        key = _normalize_for_match(bullet)
        if key in seen:
            continue
        seen.add(key)
        unique.append(bullet)
    return unique


def check_memory_spec_drift(
    paths: RepoPaths,
    *,
    feature: str | None = None,
    candidates_path: Path | None = None,
    include_agents_facts: bool = True,
) -> SpecDriftReport:
    active = feature or parse_active_feature(paths)
    handoff = check_spec_handoff(paths, active)

    spec_actions: list[str] = []
    candidate_bullets: list[str] = []
    if candidates_path is not None:
        candidate_file = candidates_path if candidates_path.is_absolute() else paths.root / candidates_path
        if not candidate_file.exists():
            try:
                rel = candidate_file.relative_to(paths.root)
                spec_actions.append(f"Candidates file not found: {rel.as_posix()}")
            except ValueError:
                spec_actions.append(f"Candidates file not found: {candidate_file}")
        else:
            candidate_bullets = _collect_bullets_from_candidates(
                _read_saved_text(candidate_file)
            )
    agent_bullets = _collect_agents_facts(paths) if include_agents_facts else []

    agents_feature = parse_active_feature(paths)
    spec_text = _read_spec_text(paths, active) if active else ""
    agents_spec_text = _read_spec_text(paths, agents_feature) if agents_feature else ""

    operational: list[str] = []
    behavioral: list[str] = []
    ambiguous: list[str] = []
    drift_items: list[str] = []
    seen_drift: set[str] = set()
    seen_operational: set[str] = set()
    seen_behavioral: set[str] = set()
    seen_ambiguous: set[str] = set()

    def _check_bullet(bullet: str, *, from_agents: bool) -> None:
        classified = classify_bullet(bullet)
        if classified.kind == "ambiguous":
            key = _normalize_for_match(bullet)
            if key not in seen_ambiguous:
                seen_ambiguous.add(key)
                ambiguous.append(bullet)
                spec_actions.append(f"Classification ambiguous — {AMBIGUOUS_TAG_HINT}: {bullet[:80]}")
            return
        if classified.kind == "operational":
            key = _normalize_for_match(bullet)
            if key not in seen_operational:
                seen_operational.add(key)
                operational.append(bullet)
            return
        key = _normalize_for_match(bullet)
        if key not in seen_behavioral:
            seen_behavioral.add(key)
            behavioral.append(bullet)
        compare_feature = agents_feature if from_agents else active
        compare_spec = agents_spec_text if from_agents else spec_text
        if not compare_feature or _bullet_reflected_in_spec(bullet, compare_spec):
            return
        key = _normalize_for_match(bullet)
        if key in seen_drift:
            return
        seen_drift.add(key)
        drift_items.append(bullet)
        spec_actions.append(
            f"Update docs/specs/{compare_feature}/spec.md before promoting: {bullet[:80]}"
        )

    for bullet in _dedupe_bullets(candidate_bullets):
        _check_bullet(bullet, from_agents=False)
    for bullet in _dedupe_bullets(agent_bullets):
        _check_bullet(bullet, from_agents=True)

    specseed_action = _specseed_divergence(paths, active) if active else None
    if specseed_action:
        spec_actions.append(specseed_action)

    ok = (
        not drift_items
        and not ambiguous
        and handoff.ok
        and specseed_action is None
        and not any("Candidates file not found" in a for a in spec_actions)
    )
    return SpecDriftReport(
        ok=ok,
        feature=active,
        operational=operational,
        behavioral=behavioral,
        ambiguous=ambiguous,
        drift_items=drift_items,
        spec_actions=spec_actions,
        handoff=handoff,
    )
