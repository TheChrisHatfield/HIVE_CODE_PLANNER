from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from hive_planner.launcher.ide_projects import is_workspace_file
from hive_planner.text_files import read_text as _read_json_text


def default_config_dir() -> Path:
    from hive_planner.runtime_paths import default_config_dir as _portable_config_dir

    return _portable_config_dir()


def default_hive_root() -> Path:
    from hive_planner.runtime_paths import default_hive_root as _portable_hive_root

    return _portable_hive_root()


def _read_config_bool(value: object, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return default


def _read_project_ides(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    choices: dict[str, str] = {}
    for key, value in raw.items():
        if not (str(key).strip() and isinstance(value, str) and value):
            continue
        try:
            choices[normalize_project_path(key)] = value
        except (OSError, ValueError):  # a damaged path must not stop the app from starting
            continue
    return choices


def normalize_project_path(path: str | Path) -> str:
    raw = str(path).strip()
    if not raw:
        return ""
    return str(Path(raw).resolve())


def linked_project_exists(path: str | Path) -> bool:
    entry = Path(path)
    if is_workspace_file(entry):
        if not entry.is_file():
            return False
        # Require at least one resolvable folder so Home does not treat dead
        # workspace entries as an active Hive project root.
        from hive_planner.launcher.service import workspace_primary_folder

        primary = workspace_primary_folder(entry)
        return primary is not None and primary.is_dir()
    try:
        return entry.resolve().is_dir()
    except OSError:
        return False


def first_existing_recent_project(config: "LauncherConfig") -> str:
    """Return the first linked workspace that still exists on disk, else empty."""
    for entry in config.recent_projects:
        if linked_project_exists(entry):
            return normalize_project_path(entry)
    return ""


def prune_stale_projects(config: LauncherConfig) -> bool:
    """Dedupe linked workspaces and fall back active when its path is missing."""
    changed = False
    valid_recent: list[str] = []
    seen: set[str] = set()
    for entry in config.recent_projects:
        if not entry:
            changed = True
            continue
        normalized = normalize_project_path(entry)
        if not normalized or normalized in seen:
            changed = True
            continue
        seen.add(normalized)
        valid_recent.append(normalized)
    if valid_recent != config.recent_projects:
        config.recent_projects = valid_recent
        changed = True

    if config.active_project and not linked_project_exists(config.active_project):
        fallback = first_existing_recent_project(config)
        config.active_project = fallback
        changed = True
    elif not config.active_project and config.recent_projects:
        fallback = first_existing_recent_project(config)
        if fallback:
            config.active_project = fallback
            changed = True

    recent_keys = {normalize_project_path(p) for p in config.recent_projects}
    pruned_profiles = {
        normalize_project_path(k): v
        for k, v in config.project_profiles.items()
        if normalize_project_path(k) in recent_keys
    }
    if pruned_profiles != config.project_profiles:
        config.project_profiles = pruned_profiles
        changed = True
    return changed


@dataclass
class LauncherConfig:
    onboarding_complete: bool = False
    hive_planner_root: str = ""
    python_executable: str = "py -3.11"
    cursor_executable: str = ""
    # The IDE Open in IDE uses. "": automatic.
    ide: str = ""
    # Link path -> IDE chosen for that link in Add link. It wins over `ide`.
    project_ides: dict[str, str] = field(default_factory=dict)
    default_profile: str = "full"
    default_agent_handoff: str = "unified"
    theme: str = "light"
    default_cartridge_mark_draft: bool = True
    active_project: str = ""
    recent_projects: list[str] = field(default_factory=list)
    project_profiles: dict[str, str] = field(default_factory=dict)
    home_action_groups: list[dict] = field(default_factory=list)
    home_arrange_enabled: bool = False
    # Larger targets and drag to scroll, for a touch screen (launcher-shell-style R11).
    # None: no choice saved, so the touch screen decides (R15). True or False: the choice.
    touch_mode: bool | None = None
    # Voice panel width in pixels (launcher-shell-style R16). 0: the default width.
    voice_panel_width: int = 0
    # Keep the mouse focus where it is when a touch screen is tapped (launcher-shell-style R18). Off by default.
    touch_keep_focus: bool = False

    def normalized_hive_root(self) -> Path:
        from hive_planner.runtime_paths import is_portable_runtime, portable_app_root

        if is_portable_runtime():
            return portable_app_root().resolve()
        raw = self.hive_planner_root.strip()
        if raw:
            return Path(raw).resolve()
        return default_hive_root().resolve()

    def add_recent_project(self, project_root: Path) -> None:
        from hive_planner.project_profile import read_project_profile

        value = normalize_project_path(project_root)
        if not value:
            return
        self.recent_projects = [
            value,
            *(
                p
                for p in self.recent_projects
                if normalize_project_path(p) != value
            ),
        ]
        self.recent_projects = self.recent_projects[:8]
        self.active_project = value
        profile_root = Path(value)
        if is_workspace_file(profile_root):
            from hive_planner.launcher.service import workspace_primary_folder

            primary = workspace_primary_folder(profile_root)
            if primary:
                profile_root = primary
        meta = read_project_profile(profile_root)
        if meta:
            self.project_profiles[value] = meta.bootstrap_profile
        self.project_profiles = {
            p: self.project_profiles[p]
            for p in self.recent_projects
            if p in self.project_profiles
        }
        for recent in self.recent_projects:
            if recent in self.project_profiles:
                continue
            root = Path(recent)
            if is_workspace_file(root):
                from hive_planner.launcher.service import workspace_primary_folder

                primary = workspace_primary_folder(root)
                if primary:
                    root = primary
            stored = read_project_profile(root)
            if stored:
                self.project_profiles[recent] = stored.bootstrap_profile

    def remove_recent_project(self, project_root: Path | str) -> bool:
        value = normalize_project_path(project_root)
        if not value:
            return False
        match = next((p for p in self.recent_projects if normalize_project_path(p) == value), None)
        if match is None:
            return False
        self.recent_projects = [p for p in self.recent_projects if normalize_project_path(p) != value]
        clear_project_profile_cache(self, project_root)
        self.project_ides.pop(value, None)
        if normalize_project_path(self.active_project) == value:
            self.active_project = first_existing_recent_project(self)
        return True


def clear_project_profile_cache(config: LauncherConfig, project_root: Path | str) -> None:
    """Remove cached bootstrap profile labels for every key matching this link."""
    value = normalize_project_path(project_root)
    if not value:
        return
    stale = [key for key in config.project_profiles if normalize_project_path(key) == value]
    for key in stale:
        config.project_profiles.pop(key, None)


def touch_screen_present() -> bool:
    """True when Windows reports a touch digitizer (GetSystemMetrics SM_MAXIMUMTOUCHES, 95)."""
    import sys

    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return int(ctypes.windll.user32.GetSystemMetrics(95)) > 0
    except (AttributeError, OSError, ImportError, ValueError):
        return False


def touch_mode_on(cfg: object) -> bool:
    """The touch setting in force: the saved choice, or the touch screen when no choice is saved (R15)."""
    value = getattr(cfg, "touch_mode", None)
    if value is None:
        return touch_screen_present()
    return bool(value)


def touch_choice_of(cfg: object) -> str:
    """The Settings choice for touch: "auto" (no saved value), "on" or "off" (R15, R17)."""
    value = getattr(cfg, "touch_mode", None)
    if value is None:
        return "auto"
    return "on" if value else "off"


def touch_mode_from_choice(choice: str) -> bool | None:
    """The value to save for a Settings choice: None for "auto", so the touch screen decides."""
    return {"on": True, "off": False}.get(choice)


def _read_voice_width(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 < value <= 2000 else 0


def config_path() -> Path:
    return default_config_dir() / "config.json"


def _sync_portable_config_fields(cfg: LauncherConfig) -> bool:
    """Rewrite portable config paths to match the current exe folder."""
    import sys

    from hive_planner.runtime_paths import is_portable_runtime, portable_app_root

    if not is_portable_runtime():
        return False
    changed = False
    app_root = str(portable_app_root().resolve())
    if cfg.hive_planner_root != app_root:
        cfg.hive_planner_root = app_root
        changed = True
    runtime_python = sys.executable
    if cfg.python_executable != runtime_python:
        cfg.python_executable = runtime_python
        changed = True
    return changed


def load_config() -> LauncherConfig:
    from hive_planner.agent_handoff import normalize_agent_handoff_mode
    from hive_planner.launcher.home_groups import normalize_home_groups
    from hive_planner.launcher.service import auto_complete_onboarding_if_ready

    path = config_path()
    if not path.is_file():
        cfg = LauncherConfig(
            hive_planner_root=str(default_hive_root().resolve()),
            home_action_groups=normalize_home_groups(None),
        )
        auto_complete_onboarding_if_ready(cfg)
        save_config(cfg)
        return cfg
    try:
        data = json.loads(_read_json_text(path))
    except (OSError, UnicodeError, json.JSONDecodeError):
        cfg = LauncherConfig(
            hive_planner_root=str(default_hive_root().resolve()),
            home_action_groups=normalize_home_groups(None),
        )
        auto_complete_onboarding_if_ready(cfg)
        save_config(cfg)
        return cfg
    if not isinstance(data, dict):
        data = {}
    active = normalize_project_path(data.get("active_project") or "")
    recent_raw = data.get("recent_projects", [])
    # A string is one path. Iterating it would save one recent entry per character.
    if isinstance(recent_raw, str):
        recent_raw = [recent_raw]
    elif not isinstance(recent_raw, list):
        recent_raw = []
    # Null and other non-strings are not paths. str(None) is the folder name "None".
    recent = [
        normalize_project_path(item)
        for item in recent_raw
        if isinstance(item, str) and item.strip()
    ]
    profiles_raw = data.get("project_profiles") or {}
    if not isinstance(profiles_raw, dict):
        profiles_raw = {}
    profiles = {
        normalize_project_path(k): str(v)
        for k, v in profiles_raw.items()
        if str(v) in ("minimal", "full") and str(k).strip()
    }
    cfg = LauncherConfig(
        onboarding_complete=_read_config_bool(
            data.get("onboarding_complete", False),
            default=False,
        ),
        hive_planner_root=str(data.get("hive_planner_root") or default_hive_root().resolve()),
        python_executable=str(data.get("python_executable") or "py -3.11"),
        cursor_executable=str(data.get("cursor_executable") or ""),
        ide=str(data.get("ide") or ""),
        project_ides=_read_project_ides(data.get("project_ides")),
        default_profile=str(data.get("default_profile") or "full"),
        default_agent_handoff=normalize_agent_handoff_mode(
            data.get("default_agent_handoff"),
            default="unified",
        ),
        theme=str(data.get("theme") or "light"),
        default_cartridge_mark_draft=_read_config_bool(
            data.get("default_cartridge_mark_draft"),
            default=True,
        ),
        active_project=active,
        recent_projects=recent,
        project_profiles=profiles,
        home_action_groups=normalize_home_groups(data.get("home_action_groups")),
        home_arrange_enabled=_read_config_bool(data.get("home_arrange_enabled"), default=False),
        touch_mode=_read_config_bool(data.get("touch_mode"), default=None),
        voice_panel_width=_read_voice_width(data.get("voice_panel_width")),
        touch_keep_focus=_read_config_bool(data.get("touch_keep_focus"), default=False),
    )
    changed = prune_stale_projects(cfg)
    if _sync_portable_config_fields(cfg):
        changed = True
    if auto_complete_onboarding_if_ready(cfg):
        changed = True
    if changed:
        save_config(cfg)
    return cfg


def save_config(config: LauncherConfig) -> None:
    path = config_path()
    old_python: str | None = None
    if path.is_file():
        try:
            parsed = json.loads(_read_json_text(path))
            # A JSON array or null has no settings. .get would crash the save
            # that recovers that file.
            if isinstance(parsed, dict):
                old_python = str(parsed.get("python_executable") or "")
        except (OSError, UnicodeError, json.JSONDecodeError):
            old_python = None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
    if old_python is not None and old_python != config.python_executable:
        from hive_planner.launcher.service import clear_python_probe_cache

        clear_python_probe_cache()
