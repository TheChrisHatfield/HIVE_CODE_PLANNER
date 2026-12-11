from __future__ import annotations

import json
import os
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

from hive_planner.lavd_resize import DragGovernor, ResizeScheduler, SliceChooser

# Smallest delay for the resize pump's Tk timer. Below this, Windows timers
# fire late and unevenly (see _arm_resize_pump).
_RESIZE_PUMP_MIN_MS = 4
from hive_planner.launcher.bootstrap_state import (
    BootstrapState,
    LinkBootstrapChoice,
    summarize_bootstrap_state,
)
from hive_planner.launcher.config import (
    LauncherConfig,
    linked_project_exists,
    load_config,
    normalize_project_path,
    save_config,
    touch_choice_of,
    touch_mode_from_choice,
    touch_mode_on,
    touch_screen_present,
)
from hive_planner.launcher.home_groups import (
    HOME_ACTIONS,
    default_home_groups,
    place_home_action,
    place_home_group,
    normalize_home_groups,
    rename_home_group,
)
from hive_planner.launcher.service import (
    CursorWorkspace,
    classify_workspace,
    detect_active_cursor_project,
    discover_workspaces,
    ide_for_project,
    discover_python_installations,
    format_python_scan_report,
    get_setup_status,
    is_code_workspace_file,
    open_in_cursor,
    open_path_in_explorer,
    pick_hive_bootstrap_target,
    prepare_linked_project_root,
    resolve_linked_project_root,
    run_cartridge_import_folder,
    run_cartridge_load_sources,
    run_cartridge_translate,
    cartridge_load_needs_feature,
    cartridge_load_will_promote,
    candidates_path_in_project,
    find_staged_candidates,
    memory_candidates_picker_dir,
    run_agents_memory_apply,
    run_agents_memory_finalize_apply,
    run_agents_memory_propose,
    run_deploy_agent_handoff,
    run_update_linked_repo,
    run_portable_bootstrap,
    run_install,
    run_legacy_deployment_scan,
    run_cl_migrate,
    peek_agnostic_loop_status,
    peek_bug_hunt_status,
    run_project_agnostic_loop_arm,
    run_project_agnostic_loop_begin,
    run_project_agnostic_loop_choose,
    run_project_agnostic_loop_install,
    run_project_agnostic_loop_observe,
    run_project_agnostic_loop_review,
    run_project_agnostic_loop_rewards,
    run_project_agnostic_loop_status,
    run_project_bug_hunt_install,
    peek_hive_planner_mcp,
    peek_implementation_loop_pack,
    run_set_hive_planner_mcp,
    run_setup_agent_files,
    run_project_implementation_loop_accept,
    run_project_implementation_loop_check,
    run_project_implementation_loop_commit,
    run_project_implementation_loop_handoff,
    run_project_implementation_loop_install,
    run_project_implementation_loop_start,
    run_project_implementation_loop_status,
    run_project_ci_check,
    run_project_init,
    run_project_map_sync,
    run_set_cl_runtime,
    run_source4s_upload,
    run_unified_verify,
    run_wiring_audit_check,
    run_wiring_audit_record,
    summarize_linked_project,
    summarize_project,
    cl_runtime_status_label,
    wiring_audit_status_label,
    workspace_primary_folder,
)
from hive_planner.launcher.mcp_servers import format_mcp_server_summary
from hive_planner.config import validate_feature_id
from hive_planner.agent_handoff import validate_unified_handoff
from hive_planner.launcher.popup_placement import install_popup_memory, list_monitors, remember_popup
from hive_planner.launcher.voice_panel import PANEL_WIDTH, VoicePanel
from hive_planner.launcher.voice_mic_recorder import WavMicRecorder, list_input_devices
from hive_planner.voice_gpu import list_gpus

GPU_DEFAULT_LABEL = "default (CUDA device 0)"
from hive_planner.launcher.voice_panel_controller import VoicePanelController
from hive_planner.launcher.theme import (
    COLORS,
    FONT,
    FONT_BOLD,
    FONT_SUBTITLE,
    ENTRY_LOOK,
    FONT_TITLE,
    SURFACE_BASE,
    apply_app_icon,
    apply_ttk_style,
    attach_hover_tooltip,
    attach_combobox_tooltip,
    card,
    card_title,
    metrics as shell_metrics,
    panel,
    primary_button,
    secondary_button,
    set_touch_mode,
    touch_mode,
    tile,
    toggle_button,
    bind_mousewheel,
)
from hive_planner.runtime_paths import APP_DISPLAY_NAME
from hive_planner.launcher import console_win, shell_layout, touch_focus, window_still
from hive_planner.launcher import responsive
from hive_planner.launcher import home_drag, ide_agent_files, ide_projects
from hive_planner.launcher.guide_view import render_guide
from hive_planner.launcher import settings_layout as settings_ui
from hive_planner.launcher.agent_prompt_templates import (
    default_agent_prompt_templates,
    get_agent_prompt_template_by_title,
)
from hive_planner.launcher.user_guide import load_user_guide, user_guide_path
from hive_planner.project_profile import read_project_profile


def format_recent_project_label(path: str, profile: str | None = None, *, active: bool = False) -> str:
    entry = Path(path)
    if is_code_workspace_file(entry):
        folder = ide_projects.file_display_name(entry)
    else:
        folder = entry.name or path
    if profile:
        label = f"{folder}  [{profile}]"
    else:
        label = folder
    if active:
        return f"{label}  ← active"
    return label


def format_workspace_picker_label(workspace: CursorWorkspace) -> str:
    parts = [workspace.name, workspace.location]
    if workspace.source:  # before the folder, so a long path does not push it out of sight
        parts.insert(1, ide_projects.editor_name(workspace.source))
    label = "  ·  ".join(parts)
    if not workspace.exists:
        return f"{label}  ·  missing"
    return label


def format_linked_workspace_label(path: str, profile: str | None = None, *, active: bool = False) -> str:
    ws = classify_workspace(Path(path))
    if ws.exists:
        base = f"{ws.name}  ·  {ws.location}"
    else:
        base = f"{_linked_display_name(path)}  ·  missing"
    if profile and ws.exists:
        base = f"{ws.name}  [{profile}]  ·  {ws.location}"
    if active:
        return f"{base}  ← active"
    return base


def _linked_path_exists(path: str) -> bool:
    return linked_project_exists(path)


def _linked_display_name(path: str) -> str:
    entry = Path(path)
    if is_code_workspace_file(entry):
        return ide_projects.file_display_name(entry)
    return entry.name or path


IDE_AUTOMATIC = "Automatic"


class HivePlannerApp:
    RECENT_LIST_MIN_ROWS = 2
    RECENT_LIST_MAX_ROWS = 4
    PROJECTS_SPLIT_MIN_TOP = 120
    PROJECTS_SPLIT_MIN_BOTTOM = 200
    PROJECTS_SPLIT_MAX_BOTTOM = 320
    # Interlaced drag paint (lavd-resize-scheduler R5): Home sections split
    # into this many groups; one group is shown per drag event.
    INTERLACE_SLICES = 4
    INTERLACE_IDLE_MS = 120
    @staticmethod
    def projects_split_sash_y(
        total_height: int,
        *,
        min_bottom: int = PROJECTS_SPLIT_MIN_BOTTOM,
        max_bottom: int = PROJECTS_SPLIT_MAX_BOTTOM,
    ) -> int:
        """Y for the Projects sash so the linked-workspace pane starts tall enough to drag."""
        if total_height < 80:
            return 0
        bottom = min(max_bottom, max(min_bottom, total_height // 3))
        return max(80, total_height - bottom)

    @staticmethod
    def recent_list_visible_rows(widget_height: int, line_height: int, fallback: int) -> int:
        if widget_height > 1 and line_height > 0:
            return max(1, widget_height // line_height)
        return max(1, fallback)

    def _resize_now_ms(self) -> float:
        clock = getattr(self, "_resize_clock", None)
        if clock is not None:
            return float(clock())
        return time.monotonic() * 1000.0

    def _ensure_resize_scheduler(self) -> ResizeScheduler:
        scheduler = getattr(self, "_resize_scheduler", None)
        if scheduler is None:
            scheduler = ResizeScheduler()
            self._resize_scheduler = scheduler
        if not hasattr(self, "_resize_slots"):
            self._resize_slots = {}
        if not hasattr(self, "_resize_pump_job"):
            self._resize_pump_job = None
        if not hasattr(self, "_resize_in_chunk"):
            self._resize_in_chunk = False
        return scheduler

    def _resize_after_target(self):
        root = getattr(self, "root", None)
        if root is not None:
            return root
        return getattr(self, "_resize_after_host", None)

    def _cancel_resize_pump(self) -> None:
        job = getattr(self, "_resize_pump_job", None)
        self._resize_pump_job = None
        if job is None:
            return
        host = self._resize_after_target()
        if host is None:
            return
        try:
            host.after_cancel(job)
        except tk.TclError:
            return

    def _arm_resize_pump(self) -> None:
        """Wake at the next virtual deadline. One timer serves every resize kind."""
        scheduler = self._ensure_resize_scheduler()
        nxt = scheduler.next_deadline_ms()
        if nxt is None:
            self._cancel_resize_pump()
            return
        host = self._resize_after_target()
        if host is None:
            return
        remaining = nxt - self._resize_now_ms()
        # Truncating the delay wakes the pump before the deadline. Nothing is
        # due yet, so Thompson sampling can run a later job and leave the
        # earlier one queued. Ceil waits until the deadline. Tk timers on
        # Windows do not fire much below ~4 ms (measured: after(1) averaged
        # ~10 ms with spikes, after(4) ~4.4 ms), so the floor is 4 ms.
        if remaining <= 0:
            delay = _RESIZE_PUMP_MIN_MS
        else:
            delay = int(remaining)
            if remaining > delay:
                delay += 1
            delay = max(delay, _RESIZE_PUMP_MIN_MS)
        self._cancel_resize_pump()
        try:
            self._resize_pump_job = host.after(delay, self._run_resize_chunk)
        except tk.TclError:
            self._resize_pump_job = None

    def _run_resize_chunk(self) -> None:
        """Run the chunk that is due now and record each kind's own hitch."""
        self._resize_pump_job = None
        scheduler = self._ensure_resize_scheduler()
        self._resize_in_chunk = True
        try:
            kinds = scheduler.plan_chunk(self._resize_now_ms())
            hitches: dict[str, float] = {}
            for kind in kinds:
                payload = scheduler.ran_payload(kind)
                self._resize_payload_failed = False
                self._resize_payload_deferred = False
                self._resize_last_error = None
                started_clock = getattr(self, "_resize_hitch_clock", None)
                clock = started_clock if started_clock is not None else time.perf_counter
                started = float(clock())
                if callable(payload):
                    try:
                        payload()
                    except tk.TclError as exc:
                        self._resize_note_payload_failure(exc)
                if self._resize_payload_failed:
                    hitches[kind] = scheduler.hitch_limit_ms + 1.0
                elif not self._resize_payload_deferred:
                    # A payload that only put its work back did not run it: no sample (R6).
                    hitches[kind] = (float(clock()) - started) * 1000.0
                self._resize_payload_failed = False
                self._resize_payload_deferred = False
            if kinds:
                scheduler.observe(hitches)
        finally:
            self._resize_in_chunk = False
            self._arm_resize_pump()

    def _resize_note_payload_failure(self, exc: BaseException) -> None:
        """Remember a failed resize payload so its hitch is not counted as clean."""
        self._resize_payload_failed = True
        self._resize_last_error = exc

    def _resize_put(self, kind: str, key: str, work, *, hold_ms: float = 0.0) -> None:
        """Coalesce one callback under a resize kind and arm the scheduler.

        ``hold_ms`` > 0 debounces the kind: each call restarts its hold.
        """
        scheduler = self._ensure_resize_scheduler()
        slots = self._resize_slots.setdefault(kind, {})
        slots[key] = work

        def run(kind: str = kind) -> None:
            current = dict(self._resize_slots.get(kind, {}))
            for slot_key, fn in current.items():
                slots_now = self._resize_slots.get(kind, {})
                if slots_now.get(slot_key) is not fn:
                    continue
                slots_now.pop(slot_key, None)
                fn()

        scheduler.enqueue(kind, run, now_ms=self._resize_now_ms(), hold_ms=hold_ms)
        if not self._resize_in_chunk:
            self._arm_resize_pump()

    def _resize_drop(self, kind: str, key: str) -> None:
        """Remove one coalesced callback. Drop the kind when nothing remains."""
        scheduler = self._ensure_resize_scheduler()
        slots = self._resize_slots.setdefault(kind, {})
        slots.pop(key, None)
        if not slots:
            scheduler.cancel(kind)
            if not self._resize_in_chunk:
                self._arm_resize_pump()
            return

        def run(kind: str = kind) -> None:
            current = dict(self._resize_slots.get(kind, {}))
            for slot_key, fn in current.items():
                slots_now = self._resize_slots.get(kind, {})
                if slots_now.get(slot_key) is not fn:
                    continue
                slots_now.pop(slot_key, None)
                fn()

        scheduler.enqueue(kind, run, now_ms=self._resize_now_ms())
        if not self._resize_in_chunk:
            self._arm_resize_pump()

    def _resize_flush(self, kind: str) -> None:
        """Run a kind's waiting callbacks now and take the kind off the queue."""
        scheduler = self._ensure_resize_scheduler()
        slots = self._resize_slots.get(kind)
        if not slots:
            return
        work = list(slots.values())
        slots.clear()
        scheduler.cancel(kind)
        for fn in work:
            try:
                fn()
            except tk.TclError:
                pass
        if not self._resize_in_chunk:
            self._arm_resize_pump()

    def _schedule_label_wrap(self, widget, labels, width: int, pending: dict, *, delay_ms: int = 80) -> None:
        """Queue wraplength through the resize scheduler.

        ``delay_ms`` is unused. The kind's virtual deadline decides when the
        wrap runs. A too-narrow width cancels a wide wrap still waiting.
        """
        del delay_ms
        if getattr(self, "root", None) is None and getattr(self, "_resize_after_host", None) is None:
            self._resize_after_host = widget
        key = str(pending.setdefault("key", id(pending)))
        if width <= 40:
            pending["width"] = width
            pending["id"] = None
            self._resize_drop("label_rewrap", key)
            return
        if width == pending.get("width") and pending.get("id") is not None:
            return
        pending["width"] = width
        pending["id"] = key

        def apply(width: int = width) -> None:
            pending["id"] = None
            for label in labels:
                try:
                    if width != int(label.cget("wraplength")):
                        label.configure(wraplength=width)
                except tk.TclError:
                    return

        self._resize_put("label_rewrap", key, apply)

    # --- Window drag: one paint mode per drag (lavd-resize-scheduler R5-R8) ---

    @staticmethod
    def interlace_visible_indices(count: int, step: int, slices: int) -> list[int]:
        """Indices shown at one interlace step: every index in group ``step % slices``."""
        if count <= 0:
            return []
        if slices <= 1:
            return list(range(count))
        active = step % slices
        return [index for index in range(count) if index % slices == active]

    def _interlace_home_canvas(self):
        canvas = getattr(self, "_home_canvas", None)
        if canvas is None:
            return None
        try:
            if not canvas.winfo_exists() or not canvas.winfo_viewable():
                return None
        except tk.TclError:
            return None
        return canvas

    def _interlace_collect(self) -> list:
        """Home's packed sections with their pack options. Empty when Home cannot be interlaced (R5)."""
        canvas = self._interlace_home_canvas()
        if canvas is None:
            return []
        try:
            inner = canvas.nametowidget(canvas.itemcget(canvas.find_all()[0], "window"))
            sections = [
                (widget, widget.pack_info())
                for widget in inner.winfo_children()
                if widget.winfo_manager() == "pack"
            ]
        except (tk.TclError, IndexError, KeyError):
            return []
        return sections if len(sections) >= 2 else []

    def _set_voice_paint_paused(self, paused: bool) -> None:
        """Pause the Voice orb redraw during a window drag (lavd-resize-scheduler R5)."""
        panel = getattr(self, "voice_panel", None)
        if panel is not None and hasattr(panel, "set_paint_paused"):
            panel.set_paint_paused(paused)

    def _drag_cancel_release(self) -> None:
        job = getattr(self, "_drag_release_job", None)
        self._drag_release_job = None
        if job is None:
            return
        try:
            self.root.after_cancel(job)
        except tk.TclError:
            pass

    def _drag_reset(self) -> None:
        """Forget drag state. Used on dashboard rebuild, when old sections are gone.

        A still drag is ended first, so the content is rebuilt in a packed container (R7).
        The slice chooser and the governor are kept on purpose: what they measured carries over.
        """
        self._drag_cancel_release()
        self._still_drop_cover(self._still_restore())
        self._drag_active = False
        self._drag_mode = "live"
        self._drag_view = "screen"
        self._drag_hold_canvas = False
        self._drag_gaps: list[float] = []
        self._drag_last_ms: float | None = None
        self._interlace_active = False
        self._set_voice_paint_paused(False)
        self._interlace_sections: list = []
        self._interlace_step = 0
        self._interlace_slice_count = self.INTERLACE_SLICES
        self._interlace_last_tick_ms: float | None = None

    def _interlace_slice_chooser(self):
        chooser = getattr(self, "_interlace_chooser", None)
        if chooser is None:
            chooser = SliceChooser()
            self._interlace_chooser = chooser
        return chooser

    def _drag_governor_obj(self) -> DragGovernor:
        governor = getattr(self, "_drag_governor", None)
        if governor is None:
            governor = DragGovernor()
            self._drag_governor = governor
        return governor

    def _drag_view_key(self) -> str:
        """The view a layout cost belongs to: the selected dashboard tab, else one shared key (R8)."""
        notebook = getattr(self, "notebook", None)
        if notebook is not None:
            try:
                if notebook.winfo_exists():
                    return f"tab:{notebook.index(notebook.select())}"
            except tk.TclError:
                pass
        return "screen"

    def _drag_perf_clock(self):
        """Seconds clock for layout timing. Tests set ``_resize_hitch_clock``."""
        clock = getattr(self, "_resize_hitch_clock", None)
        return clock if clock is not None else time.perf_counter

    def _drag_holds_canvas(self) -> bool:
        """True while a canvas layout must wait for the release (R6)."""
        return bool(getattr(self, "_drag_active", False) and getattr(self, "_drag_hold_canvas", False))

    @staticmethod
    def _mouse_button_down() -> bool:
        """Left mouse button state (Windows). Off Windows this is False and the idle timer decides."""
        try:
            import ctypes

            return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
        except (AttributeError, OSError, ImportError):
            return False

    def _still_available(self) -> bool:
        """Still mode needs Windows, a held left button, and the two packed areas (R7)."""
        if getattr(self, "_still_broken", False) or sys.platform != "win32":
            return False
        if getattr(self, "container", None) is None or getattr(self, "voice_panel", None) is None:
            return False
        return self._mouse_button_down()

    def _still_enter(self, previous_size) -> bool:
        """Swap the voice panel and the content area for one picture of the window (R7).

        False leaves the layout as it was. A picture that fails is not tried again.
        """
        root = self.root
        cover = None
        try:
            width, height = int(root.winfo_width()), int(root.winfo_height())
            if previous_size:
                # The old layout is what is on screen. A strip the window just gained is not painted yet.
                width = min(width, int(previous_size[0]) or width)
                height = min(height, int(previous_size[1]) or height)
            side = getattr(self, "_voice_host", None) or self.voice_panel
            areas = [area for area in (side, self.container) if area.winfo_manager() == "pack"]
            if not areas:
                return False
            ppm = window_still.grab_ppm(int(root.winfo_rootx()), int(root.winfo_rooty()), width, height)
            if ppm is None:
                self._still_broken = True
                return False
            photo = tk.PhotoImage(master=root, data=ppm, format="ppm")
            try:
                focus = root.focus_get()
            except (KeyError, tk.TclError):
                focus = None
            packed = [(area, area.pack_info()) for area in areas]
            cover = tk.Label(root, image=photo, bd=0, highlightthickness=0, anchor="nw", bg=SURFACE_BASE)
            cover.place(x=0, y=0, relwidth=1, relheight=1)
            for area, _info in packed:
                area.pack_forget()
        except tk.TclError:
            self._still_broken = True
            if cover is not None:
                try:
                    cover.destroy()
                except tk.TclError:
                    pass
            return False
        self._still_cover = cover
        self._still_photo = photo  # the label does not keep the image alive on its own
        self._still_packed = packed
        self._still_focus = focus
        return True

    def _still_restore(self):
        """Pack the voice panel and the content area back. Returns the picture label, still up, or None."""
        packed = getattr(self, "_still_packed", None)
        cover = getattr(self, "_still_cover", None)
        focus = getattr(self, "_still_focus", None)
        self._still_packed = None
        self._still_cover = None
        self._still_focus = None
        for area, info in packed or []:
            try:
                area.pack(**info)
            except tk.TclError:
                pass
        if focus is not None:
            try:
                if focus.winfo_exists():
                    focus.focus_set()
            except tk.TclError:
                pass
        return cover

    def _still_drop_cover(self, cover) -> None:
        """Remove the picture label. The content under it shows again."""
        self._still_photo = None
        if cover is None:
            return
        try:
            cover.destroy()
        except tk.TclError:
            pass

    def _on_root_configure(self, event=None) -> None:
        """Each window size <Configure> is one drag step. The first one starts the drag.

        A move (position only) is ignored: it does not repaint the content.
        """
        root = getattr(self, "root", None)
        if event is not None and root is not None and str(getattr(event, "widget", "")) != str(root):
            return
        previous_size = getattr(self, "_drag_last_size", None)
        if event is not None:
            if root is not None:
                self._note_window_normal()
            size = (int(getattr(event, "width", 0) or 0), int(getattr(event, "height", 0) or 0))
            if size == previous_size:
                return
            self._drag_last_size = size
            self._apply_side_panel(size[0])
        now = self._resize_now_ms()
        if not getattr(self, "_drag_active", False):
            self._drag_begin(previous_size)
        else:
            last = getattr(self, "_drag_last_ms", None)
            if last is not None and len(self._drag_gaps) < 256:
                self._drag_gaps.append(now - float(last))
        self._drag_last_ms = now
        if self._interlace_active:
            self._resize_put("drag_interlace", "home", self._interlace_tick)
        if getattr(self, "_drag_release_job", None) is None:
            self._drag_schedule_check(self.INTERLACE_IDLE_MS)

    def _drag_begin(self, previous_size) -> None:
        """Start a drag: pause the orb and apply the mode the governor picks (R8)."""
        governor = self._drag_governor_obj()
        self._drag_active = True
        self._drag_gaps = []
        self._set_voice_paint_paused(True)
        view = self._drag_view_key()
        self._drag_view = view
        # A view measured as fast keeps the plain 80 ms debounce, so it catches up when the hand pauses.
        self._drag_hold_canvas = not governor.is_fast(view)
        sections = self._interlace_collect()
        mode = governor.choose(view, interlace=bool(sections), still=self._still_available())
        if mode == "still" and not self._still_enter(previous_size):
            mode = governor.choose(view, interlace=bool(sections), still=False)
        if mode == "interlace":
            self._interlace_active = True
            self._interlace_sections = sections
            self._interlace_step = 0
            self._interlace_last_tick_ms = None
            self._interlace_slice_count = self._interlace_slice_chooser().choose()
        self._drag_mode = mode

    def _interlace_tick(self) -> None:
        """Scheduler payload: show the next group of sections, pack the rest out."""
        if not getattr(self, "_interlace_active", False) or not self._interlace_sections:
            return
        if self._interlace_home_canvas() is None:
            return
        # Gap since the previous step covers the Tk paint the step caused. Tk paints
        # on its idle loop after this payload returns, so timing the payload alone misses it.
        now = self._resize_now_ms()
        last = getattr(self, "_interlace_last_tick_ms", None)
        if last is not None:
            self._interlace_slice_chooser().observe(self._interlace_slice_count, now - last)
        self._interlace_last_tick_ms = now
        shown = set(self.interlace_visible_indices(
            len(self._interlace_sections), self._interlace_step, self._interlace_slice_count,
        ))
        self._interlace_step += 1
        self._interlace_repack(shown)

    def _interlace_repack(self, shown: set[int]) -> None:
        """Forget every section, then pack ``shown`` in original order so order is kept."""
        for widget, _info in self._interlace_sections:
            try:
                if widget.winfo_manager() == "pack":
                    widget.pack_forget()
            except tk.TclError:
                pass
        for index, (widget, info) in enumerate(self._interlace_sections):
            if index not in shown:
                continue
            try:
                widget.pack(**info)
            except tk.TclError:
                pass

    _INTERLACE_POLL_MS = 30

    def _drag_schedule_check(self, delay_ms: float) -> None:
        try:
            self._drag_release_job = self.root.after(
                max(1, int(delay_ms)), self._drag_check_release,
            )
        except tk.TclError:
            self._drag_release_job = None

    def _drag_check_release(self) -> None:
        """Release only when the drag has ended.

        A drag ends when the left button is up and no size change arrived for
        INTERLACE_IDLE_MS. While the button is held, keep polling. Each step can
        take longer than the idle window, so a timer alone would release mid-drag.
        """
        self._drag_release_job = None
        if not getattr(self, "_drag_active", False):
            return
        idle = self._resize_now_ms() - float(getattr(self, "_drag_last_ms", None) or 0.0)
        if self._mouse_button_down():
            self._drag_schedule_check(self._INTERLACE_POLL_MS)
            return
        if idle >= self.INTERLACE_IDLE_MS:
            self._drag_release()
            return
        self._drag_schedule_check(self.INTERLACE_IDLE_MS - idle)

    def _drag_release(self) -> None:
        """End the drag: restore the layout, run held canvas work, and report the cost (R6-R8)."""
        self._drag_release_job = None
        if not getattr(self, "_drag_active", False):
            return
        mode = self._drag_mode
        view = self._drag_view
        gaps = self._drag_gaps
        clock = self._drag_perf_clock()
        started = float(clock())
        self._drag_active = False  # a canvas layout may run again (R6)
        cover = self._still_restore()
        self._apply_side_panel()  # held during a still drag (launcher-shell-style R8)
        if self._interlace_active:
            self._interlace_repack(set(range(len(self._interlace_sections))))
        self._interlace_active = False
        self._interlace_sections = []
        self._interlace_step = 0
        self._drag_mode = "live"
        self._drag_gaps = []
        self._set_voice_paint_paused(False)
        governor = self._drag_governor_obj()
        if mode == "live":
            self._resize_flush("canvas_redraw")
            governor.observe_live_gaps(view, gaps)
            return
        try:
            # Lay out now, under the picture when there is one. Canvases queue their own layout here.
            self.root.update_idletasks()
        except tk.TclError:
            pass
        self._resize_flush("canvas_redraw")
        self._still_drop_cover(cover)
        self._drag_time_layout(view, started)

    def _drag_time_layout(self, view: str, started: float) -> None:
        """Tell the governor how long the release layout took, once Tk is idle again (R8).

        The repaint runs as idle work after this call returns. Two idle callbacks
        in a row wait for it: the first is queued ahead of the repaint, the second after.
        """
        clock = self._drag_perf_clock()
        governor = self._drag_governor_obj()

        def done() -> None:
            governor.observe_layout(view, (float(clock()) - started) * 1000.0)

        def hop() -> None:
            try:
                self.root.after_idle(done)
            except tk.TclError:
                done()

        try:
            self.root.after_idle(hop)
        except tk.TclError:
            done()

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self._resize_scheduler = ResizeScheduler()
        self._resize_slots: dict[str, dict[str, object]] = {}
        self._resize_pump_job = None
        self._resize_in_chunk = False
        self._drag_reset()
        install_popup_memory(root)
        self.config = load_config()
        self.setup = get_setup_status(self.config)
        self._wizard_step = 0
        self._bg_generation = 0
        self._python_scan_active = False
        self._pending_home_log: list[str] = []
        self._home_log_history: list[str] = []
        self._home_log_scope = (
            normalize_project_path(self.config.active_project)
            if self.config.active_project
            else "__global__"
        )
        self._home_log_histories: dict[str, list[str]] = {
            self._home_log_scope: self._home_log_history,
        }
        self._last_ci_report: dict | None = None
        self._last_ci_link: str | None = None
        self._ci_check_target: str | None = None
        self._pending_memory_candidates: Path | None = None
        self._pending_memory_link: str | None = None
        self._memory_work_root: Path | None = None
        self._memory_work_candidates_path: Path | None = None
        self._agent_prompt_expanded = False
        self._agent_prompt_saved_title: str | None = None
        self._home_guide_expanded = False
        self._rosetta_eject_expanded = False
        self._rosetta_eject_project_names: dict[str, str] = {}
        self._dashboard_tab = 0
        self._home_scroll_y = 0.0
        self.notebook: ttk.Notebook | None = None
        self.controls_last = tk.StringVar(
            master=root,
            value="Pick the active project on Projects, then use these controls.",
        )
        self.controls_active_label = tk.StringVar(master=root, value="")
        self._controls_link_key = ""
        self._header_detail_label: tk.Label | None = None
        self._status_value_labels: dict[str, tk.Label] = {}
        self._home_canvas: tk.Canvas | None = None

        root.title(APP_DISPLAY_NAME)
        gap = shell_metrics().gap
        pad = self.SHELL_PANEL_PADDING
        min_size = (shell_layout.min_window_width(gap=gap, padding=pad), shell_layout.MIN_HEIGHT)
        root.minsize(*min_size)
        self._restore_window_state(min_size, shell_layout.default_window_size(PANEL_WIDTH, gap=gap, padding=pad))
        root.configure(bg=SURFACE_BASE)
        apply_app_icon(root)
        # Always set, on or off: the sizes are shared by the process, not kept per window.
        set_touch_mode(root, touch_mode_on(self.config))
        # Keep-mouse-focus (R18) is applied once the window has opened and been activated, so it opens focused.
        root.after(1500, self._apply_keep_focus)
        # Typing in Hive hands the keyboard to Hive and gives it back afterwards (R19).
        self._typing = touch_focus.TypingFocus(root)
        self._install_typing_hooks(root)
        apply_ttk_style(root)
        self._side_rule = shell_layout.SidePanelRule(
            shell_layout.side_panel_breakpoint(PANEL_WIDTH, gap=gap, padding=pad)
        )

        # Right-hand HIVE Voice bot panel. Packed before the container so it keeps its width.
        # T042 slice 5a: every control forwards to voice_panel_controller (no decorative no-ops).
        # Real mic: WavMicRecorder reads the saved input_device at each start (sounddevice, voice extra).
        self.voice_controller = VoicePanelController(
            self._voice_project_root,
            recorder=WavMicRecorder(lambda: self.voice_controller.status()["input_device"]),
            autostart_bridge=True,  # E3: a Moshi call starts the launcher-owned bridge when none is live
        )
        # The voice panel sits in its own rounded panel, one gap from the content (launcher-shell-style R2).
        self._voice_host = panel(root, fill=COLORS["card"], padding=pad)
        self.voice_panel = VoicePanel(
            self._voice_host,
            on_back=self._voice_on_back,
            on_menu=self._voice_on_menu,
            on_mic=self.voice_controller.on_mic,
            on_mute=self.voice_controller.on_mute,
            on_end=self._voice_on_end,
            on_side=self._voice_on_side,
            task_text=self.voice_controller.task_text,
            notice_feed=self.voice_controller.notice_feed,
            mic_connecting=lambda: self.voice_controller.mic_connecting,
            connecting_percent=self.voice_controller.connecting_percent,
            activity=self.voice_controller.activity_levels,
        )
        # The host draws the rounded edge, so the panel's own border line is off.
        self.voice_panel.configure(highlightthickness=0)
        # Grab strip on the panel's left edge: drag it to make the panel wider or narrower (R16).
        self._voice_grip = tk.Frame(
            self._voice_host, bg=COLORS["border"], width=self._voice_grip_width(), cursor="sb_h_double_arrow",
        )
        self._voice_grip.pack(side="left", fill="y")
        self._voice_grip.bind("<ButtonPress-1>", self._voice_grip_press, add="+")
        self._voice_grip.bind("<B1-Motion>", self._voice_grip_drag, add="+")
        self._voice_grip.bind("<ButtonRelease-1>", self._voice_grip_release, add="+")
        self.voice_panel.set_panel_width(self.config.voice_panel_width or PANEL_WIDTH)
        self.voice_panel.pack(fill="both", expand=True)
        self._voice_host.pack(side="right", fill="y", padx=(0, gap), pady=gap)
        # Startup autostart: bring the local Moshi server up now, not on the first mic press.
        self.voice_controller.prestart_moshi()
        from hive_planner.launcher.agent_control import start_agent_control

        self._agent_control = start_agent_control(self)
        self.root.protocol("WM_DELETE_WINDOW", self._on_app_close)

        self.container = panel(root, padding=pad)
        self.container.pack(fill="both", expand=True, padx=gap, pady=gap)
        root.bind("<Configure>", self._on_root_configure, add="+")

        if self._is_portable_mode() and not self.setup.unified_handoff_ready:
            self._run_bg(lambda: run_portable_bootstrap(force=False), self._portable_bootstrap_done)
        elif not self.config.onboarding_complete:
            self._show_onboarding()
        else:
            self._show_dashboard()

    def _is_portable_mode(self) -> bool:
        from hive_planner.runtime_paths import is_portable_runtime

        return is_portable_runtime()

    def _on_app_close(self) -> None:
        from hive_planner.launcher.agent_control import stop_agent_control

        # neither of these may keep the window from closing or the speech models loaded
        for step in (lambda: stop_agent_control(getattr(self, "_agent_control", None)), self._save_window_state):
            try:
                step()
            except Exception:  # noqa: BLE001 - the app is closing
                pass
        self._agent_control = None
        voice = getattr(self, "voice_controller", None)
        if voice is not None:
            try:
                self.root.withdraw()  # stopping the speech models can take a few seconds
            except tk.TclError:
                pass
            voice.shutdown()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # --- Shell layout: side panel rule and window memory (launcher-shell-style R8-R10) ---

    SHELL_PANEL_PADDING = 6

    def _window_state_path(self) -> Path:
        from hive_planner.launcher.config import default_config_dir

        return default_config_dir() / shell_layout.WINDOW_STATE_FILE

    def _restore_window_state(self, min_size: tuple[int, int], default_size: tuple[int, int]) -> None:
        """Open at the saved size and place when that is still on a monitor (R10)."""
        try:
            saved = shell_layout.read_window_state(self._window_state_path())
        except OSError:
            saved = None
        geometry, maximized = shell_layout.startup_geometry(
            saved, list_monitors(), min_size=min_size, default_size=default_size,
        )
        self._window_normal = saved
        try:
            self.root.geometry(geometry)
            if maximized:
                self.root.state("zoomed")
        except tk.TclError:
            pass

    def _note_window_normal(self) -> None:
        """Remember the size and place the window has while it is not maximized."""
        try:
            if self.root.state() != "normal":
                return
            parsed = shell_layout.parse_geometry(self.root.geometry())
        except tk.TclError:
            return
        if parsed is not None:
            self._window_normal = shell_layout.WindowState(*parsed)

    def _save_window_state(self) -> None:
        try:
            window_state = self.root.state()
            parsed = shell_layout.parse_geometry(self.root.geometry())
        except tk.TclError:
            return
        if window_state not in ("normal", "zoomed") or parsed is None:
            return  # minimized or withdrawn: keep what was saved before
        state = shell_layout.state_at_close(
            getattr(self, "_window_normal", None),
            width=parsed[0], height=parsed[1], x=parsed[2], y=parsed[3],
            maximized=window_state == "zoomed",
        )
        if state is None:
            return
        try:
            shell_layout.write_window_state(self._window_state_path(), state)
        except OSError:
            pass

    def _side_panel_call_live(self) -> bool:
        voice = getattr(self, "voice_panel", None)
        controller = getattr(self, "voice_controller", None)
        return bool(getattr(voice, "_listening", False) or getattr(controller, "mic_connecting", False))

    def _apply_side_panel(self, width: int | None = None) -> None:
        """Show or hide the voice panel for the window width (R8)."""
        rule = getattr(self, "_side_rule", None)
        host = getattr(self, "_voice_host", None)
        if rule is None or host is None:
            return
        if getattr(self, "_still_packed", None):
            return  # a still drag holds the layout; its release applies the rule
        try:
            width = int(self.root.winfo_width()) if width is None else int(width)
            rule.resize(width)
            if isinstance(self.voice_panel, VoicePanel) and self.voice_panel.panel_width() > self._voice_width_limit(width):
                self.voice_panel.set_panel_width(self._voice_width_limit(width))  # R16: the content keeps its minimum
            want = rule.visible(width, call_live=self._side_panel_call_live())
            shown = host.winfo_manager() == "pack"
            if want and not shown:
                gap = shell_metrics().gap
                host.pack(side="right", fill="y", padx=(0, gap), pady=gap, before=self.container)
            elif shown and not want:
                host.pack_forget()
        except tk.TclError:
            return

    # Settings fields that may hold text the user has not saved yet.
    _SETTINGS_VAR_NAMES = (
        "cfg_hive", "cfg_python", "cfg_cursor", "cfg_ide", "cfg_profile", "cfg_agent_handoff",
        "cfg_home_arrange",
    )

    def _on_touch_choice(self) -> None:
        """Settings > Display: save the touch input choice and apply it at once (launcher-shell-style R17)."""
        var = getattr(self, "cfg_touch_choice", None)
        if var is None:
            return
        try:
            choice = str(var.get())
        except tk.TclError:
            return
        if choice not in ("auto", "on", "off"):
            return
        value = touch_mode_from_choice(choice)
        self.config.touch_mode = value
        # Save this one setting only. The other Settings fields may hold edits that were not saved.
        try:
            stored = load_config()
            stored.touch_mode = value
            save_config(stored)
        except OSError as exc:
            self._queue_home_log(f"Touch input changed for this run only. Saving it failed: {exc}")
        self._apply_touch_mode()

    _TEXT_CLASSES = ("Entry", "TEntry", "Text", "TCombobox")

    def _install_typing_hooks(self, root) -> None:
        if getattr(root, "_hive_typing_hooks", False):
            return
        root._hive_typing_hooks = True  # type: ignore[attr-defined]
        for cls in self._TEXT_CLASSES:
            root.bind_class(cls, "<ButtonRelease-1>", self._on_text_tap, add="+")
        root.bind_all("<ButtonPress-1>", self._on_tap_elsewhere, add="+")

    def _on_text_tap(self, event) -> None:
        """A tap in a text box of the main window: make Hive active so typing reaches it (R19)."""
        typing = getattr(self, "_typing", None)
        if typing is None or not getattr(self.config, "touch_keep_focus", False):
            return
        widget = getattr(event, "widget", None)
        try:
            if not isinstance(widget, tk.Misc) or widget.winfo_toplevel() is not self.root:
                return  # a dialog's own text box keeps its normal focus
        except tk.TclError:
            return  # the widget was destroyed during the tap
        typing.begin()

    def _on_tap_elsewhere(self, event) -> None:
        """A tap outside the text boxes ends typing: the previous window gets the keyboard back (R19)."""
        typing = getattr(self, "_typing", None)
        if typing is None or not typing.active:
            return
        widget = getattr(event, "widget", None)
        try:
            if isinstance(widget, tk.Misc) and widget.winfo_class() in self._TEXT_CLASSES:
                return
        except tk.TclError:
            pass  # the widget was destroyed during the tap: treat the tap as elsewhere
        typing.end()

    def _apply_keep_focus(self) -> None:
        """Apply 'keep mouse focus' (R18): a tap does not activate the main window, and the mouse
        pointer goes back to where it was after a touch on any Hive window."""
        touch_focus.apply(self.root, bool(self.config.touch_keep_focus))

    def _on_keep_focus_toggle(self) -> None:
        """Settings > Display > Touch input: save the 'keep mouse focus' choice and apply it at once (R18)."""
        var = getattr(self, "cfg_touch_keep_focus", None)
        if var is None:
            return
        try:
            value = bool(var.get())
        except tk.TclError:
            return
        self.config.touch_keep_focus = value
        if not value and getattr(self, "_typing", None) is not None:
            self._typing.end()  # switching the option off hands the keyboard back at once
        # Save this one setting only. The other Settings fields may hold edits that were not saved.
        try:
            stored = load_config()
            stored.touch_keep_focus = value
            save_config(stored)
        except OSError as exc:
            self._queue_home_log(f"Keep mouse focus changed for this run only. Saving it failed: {exc}")
        self._apply_keep_focus()

    def _apply_touch_mode(self) -> None:
        """Put the sizes of the configured mode in force. Rebuilds the dashboard when the mode changed (R12)."""
        changed = set_touch_mode(self.root, touch_mode_on(self.config))
        grip = getattr(self, "_voice_grip", None)
        if grip is not None:
            try:
                grip.configure(width=self._voice_grip_width())  # R16: the grab strip follows the mode
            except tk.TclError:
                pass
        if not changed or getattr(self, "notebook", None) is None:
            return
        unsaved: dict[str, object] = {}
        for name in self._SETTINGS_VAR_NAMES:
            var = getattr(self, name, None)
            if var is None:
                continue
            try:
                unsaved[name] = var.get()
            except tk.TclError:
                continue
        # Rebuild after the callback returns: the radio button that asked for the change is one of the
        # widgets being rebuilt, and Tk should not destroy a widget while its own command is running.
        self.root.after_idle(self._rebuild_settings_after_touch, unsaved)

    def _rebuild_settings_after_touch(self, unsaved: dict[str, object]) -> None:
        self._keep_config_on_show = True
        self._show_dashboard()
        for name, value in unsaved.items():
            var = getattr(self, name, None)
            if var is None:
                continue
            try:
                var.set(value)
            except tk.TclError:
                continue

    def _voice_width_limit(self, width: int | None = None) -> int:
        """Widest the voice panel may be at this window width: the content area keeps its minimum (R16)."""
        gap = shell_metrics().gap
        pad = self.SHELL_PANEL_PADDING
        window = int(self.root.winfo_width()) if width is None else int(width)
        room = window - shell_layout.min_window_width(gap=gap, padding=pad) - 2 * pad - gap
        return max(PANEL_WIDTH, room)

    def _voice_grip_width(self) -> int:
        """Width of the grab strip: wider with touch mode on (R16)."""
        return 14 if touch_mode() else 6

    def _voice_grip_press(self, event) -> None:
        self._grip_start = (int(event.x_root), self.voice_panel.panel_width())

    def _voice_grip_drag(self, event) -> str:
        start = getattr(self, "_grip_start", None)
        if start is None:
            return "break"
        start_x, start_width = start
        wanted = start_width + start_x - int(event.x_root)  # dragging left makes the panel wider
        self.voice_panel.set_panel_width(min(wanted, self._voice_width_limit()))
        return "break"

    def _voice_grip_release(self, event) -> None:
        start = getattr(self, "_grip_start", None)
        if start is None:
            return
        self._grip_start = None
        width = self.voice_panel.panel_width()
        if width == start[1]:
            return  # a tap on the strip changes nothing, so nothing is saved
        self.config.voice_panel_width = width
        # Save this one value only. The other Settings fields may hold edits that were not saved.
        try:
            stored = load_config()
            stored.voice_panel_width = width
            save_config(stored)
        except OSError as exc:
            self._queue_home_log(f"Voice panel width changed for this run only. Saving it failed: {exc}")

    def _toggle_side_panel(self) -> None:
        """Header button: show or hide the voice panel by hand. Holds until the breakpoint is crossed."""
        rule = getattr(self, "_side_rule", None)
        host = getattr(self, "_voice_host", None)
        if rule is None or host is None:
            return
        try:
            rule.toggle(host.winfo_manager() == "pack")
        except tk.TclError:
            return
        self._apply_side_panel()

    # --- HIVE Voice bot panel (T042 slice 5a) ----------------------------

    def _voice_project_root(self) -> Path | None:
        raw = getattr(getattr(self, "config", None), "active_project", None)
        return Path(raw) if raw else None

    def _voice_on_back(self) -> None:
        """Header back arrow: move keyboard focus to the main shell. The panel stays."""
        self.container.focus_set()

    def _voice_on_menu(self) -> None:
        """Menu (slice 5c): status, then one yes/no to start (or stop) the bridge the launcher owns."""
        ctrl = self.voice_controller
        running = ctrl.bridge_running()
        question = "Stop the bridge now?" if running else "Start the bridge now?"
        if not messagebox.askyesno(
            "HIVE Voice bot", f"{ctrl.menu_text()}\n\n{question}", parent=self.root
        ):
            return
        result = ctrl.stop_bridge() if running else ctrl.start_bridge()
        messagebox.showinfo("HIVE Voice bot", result.message, parent=self.root)

    def _voice_on_end(self) -> None:
        result = self.voice_controller.on_end()
        if not self.voice_controller.speaker_muted:
            self.voice_panel.apply_mute(False)
        if not result.ok:
            messagebox.showinfo("HIVE Voice bot", result.message, parent=self.root)

    def _voice_on_side(self) -> None:
        """Side button (T042 slice 5b): typed instruction -> controller.submit_typed -> bridge /v1/submit."""
        ctrl = self.voice_controller
        text = simpledialog.askstring(
            "HIVE Voice bot",
            "Type an instruction for the active project.",
            initialvalue=ctrl.last_instruction or "",
            parent=self.root,
        )
        if text is None:  # cancelled: nothing sent
            return
        result = ctrl.submit_typed(text)
        if result.ok:
            self.voice_panel.show_message(result.message)
        else:
            messagebox.showinfo("HIVE Voice bot", result.message, parent=self.root)

    def _dialog(self) -> tk.Toplevel:
        dialog = tk.Toplevel(self.root)
        apply_app_icon(dialog)
        remember_popup(dialog)
        return dialog

    def _portable_bootstrap_done(self, result: dict) -> None:
        self.config = load_config()
        self.setup = get_setup_status(self.config)
        if not result.get("ok"):
            detail = result.get("detail") or result.get("error") or "Portable bootstrap failed"
            messagebox.showwarning("Portable setup", detail)
        if not self.config.onboarding_complete:
            self._show_onboarding()
        else:
            self._show_dashboard()

    def _clear_container(self) -> None:
        self._invalidate_bg_callbacks()
        for child in self.container.winfo_children():
            child.destroy()

    def _run_bg(self, work, on_done) -> None:
        generation = self._bg_generation
        result_target = getattr(self, "_controls_result_target", None)

        def runner() -> None:
            try:
                result = work()
            except Exception as exc:  # noqa: BLE001 — surface in UI log
                result = {"ok": False, "error": str(exc)}

            def finish() -> None:
                if generation != self._bg_generation:
                    if self._python_scan_active:
                        self._python_scan_active = False
                        try:
                            self._hide_python_scan_progress()
                        except tk.TclError:
                            pass
                    else:
                        self._note_stale_bg_result(result)
                    return
                previous = getattr(self, "_controls_result_target", None)
                self._controls_result_target = result_target
                try:
                    on_done(result)
                except tk.TclError:
                    return
                finally:
                    self._controls_result_target = previous

            self.root.after(0, finish)

        threading.Thread(target=runner, daemon=True).start()

    def _project_done_callback(self, label: str, on_done):
        """Deliver a background result only while its originating project is active."""
        origin = self._active_link_key()

        def scoped_done(result) -> None:
            if origin and origin != self._active_link_key():
                detail = self._result_detail(result)
                self._remember_home_log_for_scope(
                    origin,
                    f"{label} finished after switching profiles: {detail}",
                )
                return
            on_done(result)

        return scoped_done

    def _invalidate_bg_callbacks(self) -> None:
        self._bg_generation += 1
        self._python_scan_active = False
        self._hide_python_scan_progress()

    def _show_onboarding(self) -> None:
        self._clear_container()
        wrapper = tk.Frame(self.container, bg=COLORS["bg"])
        wrapper.pack(fill="both", expand=True, padx=32, pady=24)

        tk.Label(
            wrapper,
            text=APP_DISPLAY_NAME,
            font=FONT_TITLE,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
        ).pack(anchor="w")
        tk.Label(
            wrapper,
            text="Local planning control for your IDE — no browser required.",
            font=FONT_SUBTITLE,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
        ).pack(anchor="w", pady=(0, 16))

        steps = tk.Frame(wrapper, bg=COLORS["bg"])
        steps.pack(fill="x", pady=(0, 12))
        for i, label in enumerate(["Welcome", "Setup", "Paths", "Ready"], start=1):
            color = COLORS["primary"] if i - 1 <= self._wizard_step else COLORS["muted"]
            tk.Label(steps, text=f" {i} {label} ", font=FONT_BOLD, bg=color, fg="white" if i - 1 <= self._wizard_step else COLORS["fg"]).pack(
                side="left", padx=4
            )

        body = tk.Frame(wrapper, bg=COLORS["bg"])
        body.pack(fill="both", expand=True)
        actions = tk.Frame(wrapper, bg=COLORS["bg"])
        actions.pack(fill="x", pady=(12, 0))

        if self._wizard_step == 0:
            intro = card(body)
            card_title(intro, "What you get" if not self._is_portable_mode() else "Portable edition")
            intro_text = (
                "• Bootstrap Hive projects with Delta planning layout\n"
                "• Unified agent handoff: Spec Kit + Continual Learning (symbiotic)\n"
                "• Run ci-check health gates before handoff\n"
                "• Sync impact maps and open projects in your IDE"
            )
            if self._is_portable_mode():
                intro_text = (
                    "Self-contained Windows app — no Python install required.\n\n"
                    "• Spec Kit + Continual Learning vendored overlays deploy beside this exe\n"
                    "• Link or create IDE projects from the dashboard\n"
                    "• Deploy agent handoff copies the same unified bundle into your projects"
                )
            tk.Label(
                intro,
                text=intro_text,
                justify="left",
                font=FONT,
                bg=COLORS["card"],
                fg=COLORS["muted"],
            ).pack(anchor="w", padx=12, pady=(0, 12))
            ready = self.setup.python_ok and self.setup.hive_installed and self.setup.hive_root_ok
            if self._is_portable_mode():
                ready = ready and self.setup.unified_handoff_ready
            if ready:
                primary_button(actions, "Open dashboard →", self._finish_onboarding)
            else:
                primary_button(actions, "Get started →", lambda: self._advance_wizard(1))
        elif self._wizard_step == 1:
            self.setup = get_setup_status(self.config)
            status_card = card(body)
            card_title(status_card, "Environment")
            status_rows = [
                ("Python", self.setup.python_ok, self.setup.python_version),
                ("Hive installed", self.setup.hive_installed, self.setup.hive_version or "missing"),
            ]
            if self._is_portable_mode():
                status_rows = [
                    ("Runtime", self.setup.python_ok, self.setup.python_version),
                    (APP_DISPLAY_NAME, self.setup.hive_installed, self.setup.hive_version or "bundled"),
                    (
                        "Spec Kit + CL",
                        self.setup.unified_handoff_ready,
                        self.setup.unified_handoff_detail,
                    ),
                ]
            status_rows.append(
                ("Git", self.setup.git_available, "available" if self.setup.git_available else "optional")
            )
            for label, ok, detail in status_rows:
                row = tk.Frame(status_card, bg=COLORS["card"])
                row.pack(fill="x", padx=12, pady=4)
                tk.Label(row, text=label, width=16, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT).pack(side="left")
                badge = COLORS["success"] if ok else COLORS["warning"]
                tk.Label(row, text=detail, bg=COLORS["card"], fg=badge, font=FONT_BOLD).pack(side="left")
            secondary_button(actions, "← Back", lambda: self._advance_wizard(0))
            if not self._is_portable_mode():
                secondary_button(
                    actions,
                    "Scan for Python",
                    self._on_scan_python,
                    tooltip="Search this computer for a suitable Python installation.",
                )
            install_label = "Verify install" if self._is_portable_mode() else "Install / update"
            install_tip = (
                "Make sure the built-in planning and memory tools are installed next to this app."
                if self._is_portable_mode()
                else "Install or update Hive Planner from the folder you chose above."
            )
            secondary_button(actions, install_label, self._on_install, tooltip=install_tip)
            ready = self.setup.python_ok and self.setup.hive_installed and self.setup.hive_root_ok
            if self._is_portable_mode():
                ready = ready and self.setup.unified_handoff_ready
            if ready:
                primary_button(actions, "Open dashboard →", self._finish_onboarding)
            else:
                primary_button(actions, "Continue →", lambda: self._advance_wizard(2))
        elif self._wizard_step == 2 and self._is_portable_mode():
            paths_card = card(body)
            card_title(paths_card, "Portable folder")
            tk.Label(
                paths_card,
                text=f"App folder (settings + deployed overlays):\n{self.setup.hive_root}",
                justify="left",
                wraplength=640,
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=FONT,
            ).pack(anchor="w", padx=12, pady=(0, 12))
            tk.Label(
                paths_card,
                text="config\\config.json stores linked projects.\n"
                ".hive\\spec-kit and the IDE plugin folder are deployed here for project handoff.",
                justify="left",
                wraplength=640,
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=FONT_SUBTITLE,
            ).pack(anchor="w", padx=12, pady=(0, 12))
            secondary_button(actions, "← Back", lambda: self._advance_wizard(1))
            primary_button(actions, "Continue →", lambda: self._advance_wizard(3))
        elif self._wizard_step == 2:
            paths_card = card(body)
            card_title(paths_card, "Paths")
            self._hive_root_var = tk.StringVar(value=str(self.config.normalized_hive_root()))
            self._python_var = tk.StringVar(value=self.config.python_executable)
            self._field(paths_card, "Hive planner root", self._hive_root_var, browse=True)
            self._field(paths_card, "Python command", self._python_var, scan_python=True)
            secondary_button(actions, "← Back", lambda: self._advance_wizard(1))
            primary_button(actions, "Continue →", self._save_wizard_paths)
        else:
            done = card(body)
            card_title(done, "Ready")
            tk.Label(
                done,
                text="Open the dashboard to create projects, run health checks, and manage settings.",
                wraplength=640,
                justify="left",
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=FONT,
            ).pack(anchor="w", padx=12, pady=(0, 12))
            primary_button(actions, "Open dashboard", self._finish_onboarding)

    def _advance_wizard(self, step: int) -> None:
        self._wizard_step = step
        self._show_onboarding()

    def _save_wizard_paths(self) -> None:
        self.config.hive_planner_root = self._hive_root_var.get().strip()
        self.config.python_executable = self._python_var.get().strip() or "py -3.11"
        save_config(self.config)
        self._advance_wizard(3)

    def _finish_onboarding(self) -> None:
        self.setup = get_setup_status(self.config)
        if self._is_portable_mode() and not self.setup.unified_handoff_ready:
            messagebox.showwarning(
                "Setup incomplete",
                "Spec Kit + Continual Learning are not deployed yet.\n\n"
                "Use Verify install on the Setup step, then try again.",
            )
            return
        self.config.onboarding_complete = True
        save_config(self.config)
        self._show_dashboard()

    def _capture_dashboard_view(self) -> None:
        notebook = getattr(self, "notebook", None)
        if notebook is not None:
            try:
                if notebook.winfo_exists():
                    self._dashboard_tab = int(notebook.index(notebook.select()))
            except (tk.TclError, ValueError, TypeError):
                pass
        canvas = getattr(self, "_home_canvas", None)
        if canvas is not None:
            try:
                if canvas.winfo_exists():
                    self._home_scroll_y = float(canvas.yview()[0])
            except (tk.TclError, ValueError, TypeError, IndexError):
                pass

    def _restore_dashboard_view(self) -> None:
        notebook = getattr(self, "notebook", None)
        if notebook is not None:
            try:
                tabs = notebook.tabs()
                if tabs and 0 <= self._dashboard_tab < len(tabs):
                    notebook.select(self._dashboard_tab)
            except tk.TclError:
                pass
        # Defer scroll restore until canvas scrollregion is laid out (and Home may be mapped).
        try:
            self.root.after_idle(self._restore_home_scroll)
        except tk.TclError:
            self._restore_home_scroll()

    def _restore_home_scroll(self) -> None:
        canvas = getattr(self, "_home_canvas", None)
        if canvas is None or not self._home_scroll_y:
            return
        flush = getattr(canvas, "_hive_flush_scroll_layout", None)
        if flush is not None:
            flush()
        try:
            if canvas.winfo_exists():
                canvas.yview_moveto(self._home_scroll_y)
        except (tk.TclError, ValueError, TypeError):
            return

    def _on_dashboard_tab_changed(self, _event=None) -> None:
        notebook = getattr(self, "notebook", None)
        if notebook is None:
            return
        try:
            selected = notebook.select()
            self._dashboard_tab = int(notebook.index(selected))
        except (tk.TclError, ValueError, TypeError):
            return
        settings_frame = getattr(self, "_settings_tab_frame", None)
        if settings_frame is not None and str(selected) == str(settings_frame):
            self._refresh_voice_input_device_list()
            self._refresh_voice_gpu_list()
            self._sync_voice_bot_card_for_active()

    def _dashboard_alive(self) -> bool:
        notebook = getattr(self, "notebook", None)
        if notebook is None:
            return False
        try:
            return bool(notebook.winfo_exists())
        except tk.TclError:
            return False

    def _header_detail_text(self) -> str:
        proj = self.config.active_project
        if not proj:
            return "No project selected"
        proj_label = _linked_display_name(proj)
        profile_label = self._active_profile_label()
        if profile_label:
            return f"Active: {proj_label}  ·  profile: {profile_label}"
        return f"Active: {proj_label}"

    def _status_items(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = [
            ("Hive", self.setup.hive_version or "not installed"),
            ("Profile", self._active_profile_label() or "—"),
            ("Handoff", self._active_handoff_label()),
            ("CL runtime", self._active_cl_runtime_label()),
        ]
        if self.setup.portable_mode:
            items.append(("Bundle", "ready ✓" if self.setup.unified_handoff_ready else "repair"))
        items.extend(
            [
                ("Feature", self._active_feature_label()),
                ("Wiring", self._wiring_audit_label()),
            ]
        )
        return items

    def _sync_pending_memory_for_active(self) -> None:
        active_norm = (
            normalize_project_path(self.config.active_project)
            if self.config.active_project
            else ""
        )
        pending_link = getattr(self, "_pending_memory_link", None)
        pending_norm = normalize_project_path(pending_link) if pending_link else ""
        if pending_norm and pending_norm != active_norm:
            self._clear_memory_work_context()

    def _active_link_key(self) -> str:
        if not self.config.active_project:
            return ""
        return normalize_project_path(self.config.active_project)

    def _sync_ci_report_for_active(self) -> None:
        """Drop health-check results that belong to a different active project."""
        active = self._active_link_key()
        last_link = getattr(self, "_last_ci_link", None)
        last_n = normalize_project_path(last_link) if last_link else ""
        last_report = getattr(self, "_last_ci_report", None)
        if not last_report:
            self._last_ci_link = None
            self._last_ci_report = None
            return
        if last_n and active and last_n == active:
            return
        # Active switched (or cleared) — do not show another project's Latest ci-check.
        self._last_ci_report = None
        self._last_ci_link = None

    def _update_header_detail(self) -> None:
        label = getattr(self, "_header_detail_label", None)
        if label is None:
            return
        try:
            label.configure(text=self._header_detail_text())
        except tk.TclError:
            return

    def _update_status_cards(self) -> None:
        labels = getattr(self, "_status_value_labels", None) or {}
        for title, value in self._status_items():
            label = labels.get(title)
            if label is None:
                continue
            try:
                label.configure(text=value)
            except tk.TclError:
                continue

    def _soft_refresh_dashboard(self, *, reload_config: bool = True) -> None:
        """Update live dashboard widgets without destroying the notebook (no blink / tab reset).

        When reload_config is False, keep the in-memory LauncherConfig (preserves unsaved
        Settings StringVars) and only re-paint Home from the current active project.
        """
        if reload_config:
            self.config = load_config()
        self.setup = get_setup_status(self.config)
        self._sync_home_log_for_active()
        self._sync_pending_memory_for_active()
        self._sync_ci_report_for_active()
        self._update_header_detail()
        self._update_status_cards()
        self._sync_controls_for_active()
        self._sync_mcp_status_for_active()
        self._sync_voice_bot_card_for_active()
        self._sync_rosetta_eject_for_active()
        if hasattr(self, "recent_list"):
            try:
                self._populate_recent_list()
            except tk.TclError:
                pass
        self._populate_ci_list(self._last_ci_report)
        self._flush_pending_home_log()

    def _sync_new_project_defaults(self) -> None:
        """Keep Projects → New project comboboxes aligned with saved Settings defaults."""
        try:
            if hasattr(self, "new_profile"):
                self.new_profile.set(self.config.default_profile)
            if hasattr(self, "new_agent_handoff"):
                self.new_agent_handoff.set(self.config.default_agent_handoff)
        except tk.TclError:
            return

    def _show_dashboard(self) -> None:
        self._capture_dashboard_view()
        saved_tab = self._dashboard_tab
        saved_scroll = self._home_scroll_y
        self._drag_reset()
        self._clear_container()
        # A soft-refresh caller sets _keep_config_on_show so unsaved Settings edits survive.
        keep_config = bool(getattr(self, "_keep_config_on_show", False))
        self._keep_config_on_show = False
        if not keep_config:
            self.config = load_config()
        self.setup = get_setup_status(self.config)
        self._sync_home_log_for_active()
        self._sync_pending_memory_for_active()
        self._sync_ci_report_for_active()
        self._status_value_labels = {}
        self._header_detail_label = None
        self._home_canvas = None

        header = tk.Frame(self.container, bg=COLORS["bg"])
        header.pack(fill="x", padx=16, pady=(16, 8))
        tk.Label(header, text=APP_DISPLAY_NAME, font=FONT_TITLE, bg=COLORS["bg"], fg=COLORS["fg"]).pack(side="left")
        side_toggle = secondary_button(
            header, "Voice", self._toggle_side_panel, tooltip="Show or hide the voice panel.",
        )
        side_toggle.pack_configure(side="right", padx=(8, 0), pady=0)
        self._header_detail_label = tk.Label(
            header,
            text=self._header_detail_text(),
            font=FONT_SUBTITLE,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
        )
        self._header_detail_label.pack(side="right", padx=8)

        notebook = ttk.Notebook(self.container)
        notebook.pack(fill="both", expand=True, padx=16, pady=8)
        self.notebook = notebook
        notebook.bind("<<NotebookTabChanged>>", self._on_dashboard_tab_changed)

        home = tk.Frame(notebook, bg=COLORS["bg"])
        controls = tk.Frame(notebook, bg=COLORS["bg"])
        projects = tk.Frame(notebook, bg=COLORS["bg"])
        settings = tk.Frame(notebook, bg=COLORS["bg"])
        self._settings_tab_frame = settings
        notebook.add(home, text="Home")
        notebook.add(controls, text="Controls")
        notebook.add(projects, text="Projects")
        notebook.add(settings, text="Settings")

        self._build_home_tab(home)
        self._build_controls_tab(controls)
        self._build_projects_tab(projects)
        self._build_settings_tab(settings)

        self._dashboard_tab = saved_tab
        self._home_scroll_y = saved_scroll
        self._restore_dashboard_view()

    def _bind_scrolling_canvas(
        self,
        canvas: tk.Canvas,
        inner: tk.Frame,
        window_id: int,
        *,
        drag_pause_ms: int = 80,
    ) -> None:
        """Queue canvas width and scroll-region work on the resize scheduler.

        Tk fires ``<Configure>`` continuously while a border or sash moves.
        The handler only stores the latest size. ``canvas_redraw`` is a trailing
        debounce: it runs ``drag_pause_ms`` after the last event, so a drag does
        not force a full layout on every mouse move. During a window drag on a
        view not measured as fast it waits for the release (R6). Scroll restore
        still flushes immediately.
        """
        state = {"width": 0, "applying": False}
        slot = f"canvas:{id(canvas)}"
        if getattr(self, "root", None) is None and getattr(self, "_resize_after_host", None) is None:
            self._resize_after_host = canvas

        def _apply_width() -> None:
            state["applying"] = True
            try:
                width = int(state["width"])
                if width > 0:
                    canvas.itemconfig(window_id, width=width)
                    canvas.update_idletasks()
                bounds = canvas.bbox("all")
                if bounds is not None:
                    canvas.configure(scrollregion=bounds)
            except tk.TclError:
                return
            finally:
                state["applying"] = False

        def _apply_scroll() -> None:
            if state["applying"]:
                return
            try:
                canvas.configure(scrollregion=canvas.bbox("all"))
            except tk.TclError:
                return

        def _flush() -> None:
            """Apply a pending drag layout now. Scroll restore cannot wait on the deadline."""
            if state["applying"]:
                return
            self._resize_drop("canvas_redraw", slot)
            if int(state["width"] or 0) > 0:
                _apply_width()
            else:
                _apply_scroll()

        canvas._hive_flush_scroll_layout = _flush  # type: ignore[attr-defined]

        def _enqueue() -> None:
            def apply() -> None:
                if self._drag_holds_canvas():
                    # R6: wait for the release. Putting the work back is not a hitch sample.
                    self._resize_payload_deferred = True
                    _enqueue()
                    return
                if int(state["width"] or 0) > 0:
                    _apply_width()
                else:
                    _apply_scroll()

            self._resize_put("canvas_redraw", slot, apply, hold_ms=float(drag_pause_ms))

        def _on_width(event) -> None:
            if state["applying"]:
                return
            try:
                state["width"] = int(event.width)
            except (tk.TclError, TypeError, ValueError):
                return
            _enqueue()

        def _on_scroll(_event=None) -> None:
            if state["applying"]:
                return
            _enqueue()

        inner.bind("<Configure>", _on_scroll)
        canvas.bind("<Configure>", _on_width)

    def _scrollable_tab(self, parent: tk.Frame) -> tuple[tk.Frame, tk.Canvas]:
        canvas = tk.Canvas(parent, bg=COLORS["bg"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        bind_mousewheel(scrollbar, target=canvas)
        inner = tk.Frame(canvas, bg=COLORS["bg"])
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        self._bind_scrolling_canvas(canvas, inner, window_id)
        return inner, canvas

    _PAGE_WHEEL_SKIP = (tk.Listbox, tk.Text, scrolledtext.ScrolledText, tk.Scrollbar)

    def _note_stale_bg_result(self, result: object) -> None:
        if isinstance(result, dict) and result.get("cancelled"):
            line = self._result_detail(result)
            self._queue_home_log(line)
            self._set_controls_last(line)
            self._clear_memory_work_context()
            self._refresh_home_dashboard()
            return
        if isinstance(result, dict) and self._is_memory_propose_result(result):
            self._deliver_memory_propose_result(result, stale=True)
            return
        if isinstance(result, dict) and result.get("mode") in ("sources", "import", "translate"):
            self._queue_cartridge_result_log(result)
            line = "(Cartridge load finished after dashboard refresh — output preserved above.)"
            self._queue_home_log(line)
            self._set_controls_last(line)
            self._refresh_home_dashboard()
            return
        if isinstance(result, dict):
            err = result.get("error")
            mode = result.get("mode")
            if err:
                message = f"Background task finished after dashboard refresh: {err}"
            elif mode:
                message = (
                    f"Background task ({mode}) finished after dashboard refresh — "
                    "check project files or run the action again."
                )
            else:
                message = "Background task finished after dashboard refresh."
        else:
            message = f"Background task finished after dashboard refresh: {result}"
        self._queue_home_log(message)
        self._set_controls_last(message)
        self._refresh_home_dashboard()

    def _home_log_scope_key(self) -> str:
        config = getattr(self, "config", None)
        if config is not None and config.active_project:
            return normalize_project_path(config.active_project)
        return "__global__"

    def _remember_home_log_for_scope(self, scope: str, text: str) -> None:
        histories = getattr(self, "_home_log_histories", None)
        if histories is None:
            histories = {}
            self._home_log_histories = histories
        current_scope = getattr(self, "_home_log_scope", self._home_log_scope_key())
        active_scope = self._home_log_scope_key()
        if scope == active_scope:
            self._remember_home_log(text)
            return
        if scope == current_scope:
            histories[scope] = getattr(self, "_home_log_history", [])
        history = histories.setdefault(scope, [])
        history.append(text)
        overflow = len(history) - 500
        if overflow > 0:
            del history[:overflow]

    def _sync_home_log_for_active(self) -> None:
        """Switch Output history to the newly active project without mixing logs."""
        scope = self._home_log_scope_key()
        current_scope = getattr(self, "_home_log_scope", None)
        histories = getattr(self, "_home_log_histories", None)
        if histories is None:
            histories = {}
            self._home_log_histories = histories
        if current_scope is None:
            self._home_log_scope = scope
            histories[scope] = getattr(self, "_home_log_history", [])
            return
        if current_scope == scope:
            histories[scope] = getattr(self, "_home_log_history", [])
            return

        histories[current_scope] = list(getattr(self, "_home_log_history", []) or [])
        self._home_log_scope = scope
        self._home_log_history = list(histories.get(scope, []))
        histories[scope] = self._home_log_history
        self._pending_home_log = []

        log = getattr(self, "home_log", None)
        if log is None:
            return
        try:
            log.configure(state="normal")
            log.delete("1.0", "end")
            log.configure(state="disabled")
            self._restore_home_log_history()
        except (tk.TclError, AttributeError):
            return

    def _remember_home_log(self, text: str) -> None:
        self._sync_home_log_for_active()
        if not hasattr(self, "_home_log_history") or self._home_log_history is None:
            self._home_log_history = []
            self._home_log_histories[self._home_log_scope_key()] = self._home_log_history
        self._home_log_history.append(text)
        overflow = len(self._home_log_history) - 500
        if overflow > 0:
            del self._home_log_history[:overflow]

    def _restore_home_log_history(self) -> None:
        if not hasattr(self, "home_log"):
            return
        history = getattr(self, "_home_log_history", None) or []
        try:
            for line in history:
                self._append_log(self.home_log, line)
        except tk.TclError:
            return

    def _flush_pending_home_log(self) -> None:
        if not self._pending_home_log or not hasattr(self, "home_log"):
            return
        try:
            for line in self._pending_home_log:
                self._append_log(self.home_log, line)
        except tk.TclError:
            return
        self._pending_home_log.clear()

    def _queue_home_log(self, message: str) -> None:
        text = str(message).rstrip()
        if not text:
            return
        if not hasattr(self, "_pending_home_log") or self._pending_home_log is None:
            self._pending_home_log = []
        self._remember_home_log(text)
        self._pending_home_log.append(text)

    def _emit_home_log(self, message: str) -> None:
        """Write to Output now and retain in history for the next dashboard rebuild."""
        text = str(message).rstrip()
        if not text:
            return
        self._remember_home_log(text)
        if hasattr(self, "home_log"):
            try:
                self._append_log(self.home_log, text)
                return
            except tk.TclError:
                pass
        if not hasattr(self, "_pending_home_log") or self._pending_home_log is None:
            self._pending_home_log = []
        self._pending_home_log.append(text)

    def _queue_handoff_repair_warning(self, state: BootstrapState) -> None:
        if not state.needs_handoff_repair:
            return
        missing_preview = ", ".join(state.handoff_missing[:3])
        if len(state.handoff_missing) > 3:
            missing_preview += f", +{len(state.handoff_missing) - 3} more"
        self._queue_home_log(
            f"Warning: unified handoff incomplete — missing: {missing_preview}. "
            "Use Deploy agent handoff or re-link with repair.",
        )

    def _refresh_home_dashboard(self, *, reload_config: bool = True) -> None:
        """Refresh dashboard state without blinking when the notebook is already open."""
        if self._dashboard_alive():
            self._soft_refresh_dashboard(reload_config=reload_config)
            return
        self._keep_config_on_show = not reload_config
        self._show_dashboard()

    def _start_home_action(self, message: str) -> None:
        """Show an in-progress line immediately; keep it in history across full rebuilds."""
        text = str(message).rstrip()
        if not text:
            return
        self._remember_home_log(text)
        self._set_controls_last(text)
        if hasattr(self, "home_log"):
            try:
                self._append_log(self.home_log, text)
                return
            except tk.TclError:
                pass
        if not hasattr(self, "_pending_home_log") or self._pending_home_log is None:
            self._pending_home_log = []
        self._pending_home_log.append(text)

    def _bind_page_wheel(self, parent: tk.Misc, canvas: tk.Canvas) -> None:
        bind_mousewheel(canvas, target=canvas)
        self._bind_page_wheel_children(parent, canvas)

    def _bind_page_wheel_children(self, parent: tk.Misc, canvas: tk.Canvas) -> None:
        for child in parent.winfo_children():
            if isinstance(child, self._PAGE_WHEEL_SKIP):
                continue
            bind_mousewheel(child, target=canvas)
            self._bind_page_wheel_children(child, canvas)

    def _build_home_tab(self, parent: tk.Frame) -> None:
        body, canvas = self._scrollable_tab(parent)
        self._home_canvas = canvas

        self._build_home_guide_card(body)
        self._build_agent_prompt_templates_card(body)
        self._build_rosetta_eject_card(body)

        stats = card(body)
        card_title(stats, "Status")
        row = tk.Frame(stats, bg=COLORS["card"])
        row.pack(fill="x", padx=12, pady=(0, 12))
        self._status_value_labels = {}
        cells = []
        for title, value in self._status_items():
            cell = tile(row)
            cells.append(cell)
            value_label = tk.Label(
                cell,
                text=value,
                font=("Segoe UI", 14, "bold"),
                bg=COLORS["secondary"],
                fg=COLORS["primary"],
            )
            value_label.pack()
            self._status_value_labels[title] = value_label
            tk.Label(cell, text=title, font=FONT_SUBTITLE, bg=COLORS["secondary"], fg=COLORS["muted"]).pack()
        responsive.tiles(row, cells)

        self._build_home_action_groups(body)

        log_card = card(body)
        card_title(log_card, "Output")
        self.home_log = scrolledtext.ScrolledText(
            log_card,
            height=10,
            font=("Consolas", 9),
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        self.home_log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.home_log.configure(state="disabled")
        bind_mousewheel(self.home_log)

        check_card = card(body)
        card_title(check_card, "Latest ci-check")
        self.ci_list = tk.Listbox(check_card, height=6, font=FONT, bg=COLORS["card"], fg=COLORS["fg"], relief="flat")
        self.ci_list.pack(fill="x", padx=12, pady=(0, 12))
        bind_mousewheel(self.ci_list)
        self._populate_ci_list(self._last_ci_report)
        responsive.wrap_fixed_labels(body)
        self._bind_page_wheel(body, canvas)
        self._restore_home_log_history()
        self._pending_home_log.clear()

    def _on_install_browser_extension(self) -> None:
        from hive_planner.browser_ext import BROWSERS, BrowserExtError, detect_browsers, set_up_for_browser

        detected = detect_browsers()
        dialog = self._dialog()
        dialog.title("Install browser extension")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("560x420")
        dialog.minsize(520, 380)

        parent = tk.Frame(dialog, bg=COLORS["bg"])
        parent.pack(fill="both", expand=True, padx=16, pady=16)
        panel = card(parent)
        card_title(panel, "Install ChatGPT Share to Markdown")
        tk.Label(
            panel,
            text=(
                "Choose the browser you use. Hive copies the extension, opens that browser on "
                "its extensions page, and opens the folder. Then, in the browser: turn on "
                "Developer mode and click Load unpacked."
            ),
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=500,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))

        choice = tk.StringVar(value="")
        usable = [key for key, exe in detected.items() if exe and BROWSERS[key].page]
        choice.set(usable[0] if usable else "")
        for key, browser in BROWSERS.items():
            if browser.page is None:
                status = "not supported yet"
            elif detected[key]:
                status = "installed"
            else:
                status = "not found on this computer"
            ok = key in usable
            tk.Radiobutton(
                panel,
                text=f"{browser.name}  —  {status}",
                variable=choice,
                value=key,
                state="normal" if ok else "disabled",
                bg=COLORS["card"],
                fg=COLORS["fg"] if ok else COLORS["muted"],
                selectcolor=COLORS["card"],
                activebackground=COLORS["card"],
                anchor="w",
                font=FONT_SUBTITLE,
            ).pack(anchor="w", padx=12, pady=2)

        if not usable:
            tk.Label(
                panel,
                text="No supported browser was found on this computer. Install Chrome, Edge, Brave, Opera, or Vivaldi, then open this again.",
                bg=COLORS["card"],
                fg=COLORS["muted"],
                font=FONT_SUBTITLE,
                wraplength=500,
                justify="left",
            ).pack(anchor="w", padx=12, pady=(4, 0))

        status_var = tk.StringVar(value="")
        tk.Label(
            panel,
            textvariable=status_var,
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=500,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(10, 4))

        def on_install() -> None:
            key = choice.get()
            if not key:
                messagebox.showwarning("No browser", "Pick an installed browser first.", parent=dialog)
                return
            try:
                folder, steps = set_up_for_browser(key, detected)
            except BrowserExtError as exc:
                messagebox.showerror("Install browser extension", str(exc), parent=dialog)
                return
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(str(folder))
                copied_note = "(Folder path copied to the clipboard.)"
            except tk.TclError:
                copied_note = f"(Could not copy the path. It is: {folder})"
            status_var.set("\n".join(steps) + "\n" + copied_note)
            # The steps are longer than the dialog: grow it so they and the buttons stay on screen.
            dialog.update_idletasks()
            width = max(dialog.winfo_width(), dialog.winfo_reqwidth())
            height = max(dialog.winfo_height(), dialog.winfo_reqheight())
            dialog.geometry(f"{width}x{height}")

        row = tk.Frame(panel, bg=COLORS["card"])
        row.pack(anchor="w", padx=8, pady=(8, 8))
        primary_button(
            row,
            "Install",
            on_install,
            tooltip="Copy the extension and open the chosen browser on its extensions page.",
        )
        secondary_button(
            row,
            "Close",
            dialog.destroy,
            tooltip="Close without installing.",
        )

    def _on_features(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        from hive_planner.config import RepoPaths
        from hive_planner.spec_drift import (
            add_agents_active_feature,
            feature_combobox_selection,
            feature_picker_snapshot,
            FeaturePickerScope,
            find_candidate_features_report,
            merge_feature_choices,
            set_active_feature as set_project_active_feature,
        )

        dialog = self._dialog()
        dialog.title("Features")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("520x300")
        dialog.minsize(480, 260)

        parent = tk.Frame(dialog, bg=COLORS["bg"])
        parent.pack(fill="both", expand=True, padx=16, pady=16)
        feature_card = card(parent)
        card_title(feature_card, "Features")
        tk.Label(
            feature_card,
            text=(
                f"Active project: {Path(root).name}\n"
                "Select an existing feature or add a new feature lane for this project."
            ),
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=480,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 8))
        row = tk.Frame(feature_card, bg=COLORS["card"])
        row.pack(fill="x", padx=12, pady=(0, 10))
        feature_var = tk.StringVar()
        selector = ttk.Combobox(row, textvariable=feature_var, state="readonly", width=30)
        selector.pack(side="left", fill="x", expand=True)
        new_feature_var = tk.StringVar()
        new_feature_row = tk.Frame(feature_card, bg=COLORS["card"])
        new_feature_row.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(
            new_feature_row,
            text="New feature",
            width=12,
            anchor="w",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left")
        tk.Entry(
            new_feature_row,
            textvariable=new_feature_var,
            font=FONT,
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
        ).pack(side="left", fill="x", expand=True)

        def feature_paths() -> RepoPaths | None:
            live_root = self._active_linked_root()
            return RepoPaths(root=live_root) if live_root else None

        # Found ids belong to the project root they were scanned from.
        picker_scope = FeaturePickerScope()

        def find_features() -> None:
            paths = feature_paths()
            if paths is None:
                messagebox.showwarning("No project", "Link a workspace first (Projects tab).", parent=dialog)
                return
            try:
                candidates, warnings = find_candidate_features_report(paths)
            except (OSError, UnicodeError, ValueError, TypeError) as exc:
                self._queue_home_log(f"Find features failed: {exc}")
                return
            picker_scope.record(str(paths.root), [c.feature for c in candidates])
            for warning in warnings:
                self._queue_home_log(f"Find features warning: {warning}")
            if not candidates:
                self._queue_home_log("Find features: no feature lanes found outside the listed ones.")
            for c in candidates:
                self._queue_home_log(f"Found feature '{c.feature}' in {c.source}")
            refresh_features()

        def refresh_features(repaint: bool = True) -> None:
            paths = feature_paths()
            picker_scope.sync(str(paths.root) if paths is not None else None)
            if paths is None:
                choices: list[str] = []
                active: str | None = None
            else:
                try:
                    choices, active = feature_picker_snapshot(paths)
                except (OSError, UnicodeError, ValueError, TypeError):
                    choices = []
                    active = None
            choices = merge_feature_choices(choices, picker_scope.found)
            prior_state = "readonly"
            try:
                prior_state = str(selector.cget("state"))
                selector.configure(state="normal")
                selector.set("")
                selector.configure(values=tuple(choices))
                feature_var.set(feature_combobox_selection(choices, active))
            except tk.TclError:
                return
            finally:
                try:
                    selector.configure(state=prior_state or "readonly")
                except tk.TclError:
                    pass
            try:
                set_active_btn.configure(state="normal" if choices else "disabled")
            except tk.TclError:
                pass
            if repaint:
                # reload_config=False keeps unsaved Settings edits in memory.
                self._refresh_home_dashboard(reload_config=False)

        def set_active_feature() -> None:
            selected = feature_var.get().strip()
            if not selected:
                return
            paths = feature_paths()
            if paths is None:
                messagebox.showwarning("No project", "Link a workspace first (Projects tab).", parent=dialog)
                return
            if not picker_scope.owns(str(paths.root)):
                # The dropdown was built for another project. Never write a stale choice.
                self._queue_home_log("Project changed while the Features dialog was open; list refreshed. Pick again.")
                refresh_features()
                return
            result = set_project_active_feature(paths, selected)
            self._queue_home_log(
                f"Feature '{selected}' {'selected' if result.repaired else 'not changed'}: {result.detail}"
            )
            refresh_features()

        def add_new_feature() -> None:
            selected = new_feature_var.get().strip()
            if not selected:
                return
            try:
                validate_feature_id(selected)
            except ValueError as exc:
                messagebox.showerror("Invalid feature", str(exc), parent=dialog)
                return
            paths = feature_paths()
            if paths is None:
                messagebox.showwarning("No project", "Link a workspace first (Projects tab).", parent=dialog)
                return
            result = add_agents_active_feature(paths, selected)
            self._queue_home_log(
                f"Feature '{selected}' {'added' if result.repaired else 'not changed'}: {result.detail}"
            )
            if result.repaired:
                # Keep the typed name when nothing changed so the user can correct it.
                new_feature_var.set("")
            refresh_features()

        set_active_btn = secondary_button(
            row,
            "Set active",
            set_active_feature,
            tooltip="Add the selected feature lane to the project's active feature list.",
        )
        secondary_button(
            new_feature_row,
            "Add feature",
            add_new_feature,
            tooltip="Add a new feature lane to the linked project's active feature list.",
        )
        secondary_button(
            row,
            "Find",
            find_features,
            tooltip="Scan the whole linked project for features outside docs/specs/<feature>/ (delta briefs, any spec folder).",
        )
        secondary_button(
            row,
            "Refresh",
            refresh_features,
            tooltip="Reload active lanes from AGENTS.md and folders under docs/specs/.",
        )
        refresh_features(repaint=False)
        action_row = tk.Frame(parent, bg=COLORS["bg"])
        action_row.pack(fill="x", pady=(8, 0))
        secondary_button(
            action_row,
            "Close",
            dialog.destroy,
            tooltip="Close the feature list.",
        )

    def _home_action_command(self, action_id: str):
        # Home still shows these labels via HOME_ACTIONS: "Loop controls", "CodeSpec".
        return {
            "ci_check": self._on_ci_check,
            "open_cursor": self._on_open_cursor,
            "map_sync": self._on_map_sync,
            "deploy_handoff": self._on_deploy_agent_handoff,
            "update_repo": self._on_update_linked_repo,
            "load_cartridge": self._on_load_cartridge,
            "explore": self._on_explore,
            "install_browser_ext": self._on_install_browser_extension,
            "loop_controls": self._on_open_loop_controls,
            "codespec": self._on_open_codespec,
            "pager": self._on_open_pager,
            # Use the unified document loader for both Sources entry points.
            # The legacy source4s dialog does not expose GitHub repositories.
            "load_sources": self._on_load_cartridge,
            "features": self._on_features,
            "wiring_check": self._on_wiring_audit_check,
            "wiring_record": self._on_wiring_audit_record,
            "promote_memory": self._on_agents_propose,
            "apply_memory": self._on_agents_apply,
            "verify_pins": self._on_unified_verify,
            "scan_legacy": self._on_legacy_deployment_scan,
            "set_cl_runtime": self._on_set_cl_runtime,
            "migrate_cl": self._on_cl_migrate,
        }.get(action_id)

    def _persist_home_groups(self) -> None:
        self.config.home_action_groups = normalize_home_groups(self.config.home_action_groups)
        try:
            save_config(self.config)
        except OSError as exc:  # Home still shows the change; it is saved with the next one that works
            self._queue_home_log(f"The Home layout was not saved: {exc}")

    def _build_home_action_groups(self, parent: tk.Frame) -> None:
        wrap = tk.Frame(parent, bg=COLORS["bg"])
        wrap.pack(fill="x")
        self._home_groups_wrap = wrap
        self._fill_home_action_groups()

    def _fill_home_action_groups(self) -> None:
        wrap = getattr(self, "_home_groups_wrap", None)
        if wrap is None:
            return
        self._save_typed_home_titles()
        try:
            if not wrap.winfo_exists():
                return
            for child in wrap.winfo_children():
                child.destroy()
        except tk.TclError:
            return
        toolbar = tk.Frame(wrap, bg=COLORS["bg"])
        toolbar.pack(fill="x", padx=16, pady=(8, 0))
        self._home_arrange_btn = secondary_button(
            toolbar,
            "Done arranging" if self.config.home_arrange_enabled else "Arrange groups",
            self._on_toggle_home_arrange,
            tooltip="Drag Home buttons and groups where you want them, and rename groups.",
        )
        if self.config.home_arrange_enabled:
            secondary_button(
                toolbar,
                "Reset groups",
                self._on_reset_home_groups,
                tooltip="Restore the default Home group titles and button order.",
            )
        responsive.Flow(toolbar)
        if self.config.home_arrange_enabled:
            hint = tk.Label(
                wrap,
                text="Drag a button to any spot in any group. Drag ≡ to move a whole group. Esc cancels.",
                font=FONT_SUBTITLE,
                bg=COLORS["bg"],
                fg=COLORS["muted"],
                anchor="w",
                justify="left",
            )
            hint.pack(fill="x", padx=16, pady=(4, 0))
            responsive.wrap_to_width(hint)
        self._home_groups_host = tk.Frame(wrap, bg=COLORS["bg"])
        self._home_groups_host.pack(fill="x")
        self._render_home_action_groups()

    def _render_home_action_groups(self) -> None:
        host = getattr(self, "_home_groups_host", None)
        if host is None:
            return
        previous = getattr(self, "_home_drag", None)
        if previous is not None:
            previous.cancel()
        try:
            for child in host.winfo_children():
                child.destroy()
        except tk.TclError:
            return
        groups = normalize_home_groups(self.config.home_action_groups)
        self.config.home_action_groups = groups
        arrange = bool(self.config.home_arrange_enabled)
        drag = None
        if arrange:
            drag = home_drag.HomeDrag(
                host, getattr(self, "_home_canvas", None), self._on_drop_home_action, self._on_drop_home_group
            )
        self._home_drag = drag
        self._home_title_boxes = []  # (group id, box text, title it started with)
        self._home_rows = []  # (panel, its row of buttons), in group order
        for index, group in enumerate(groups):
            panel = card(host)
            header = tk.Frame(panel, bg=COLORS["card"])
            header.pack(fill="x", padx=4, pady=(4, 0))
            if arrange:
                title_var = tk.StringVar(value=str(group.get("title") or f"Group {index + 1}"))
                handle = tk.Label(
                    header, text="≡", font=("Segoe UI", 16), bg=COLORS["card"], fg=COLORS["muted"], cursor="fleur"
                )
                handle.pack(side="left", padx=(8, 0))
                attach_hover_tooltip(handle, "Drag to move this group.")
                entry = tk.Entry(
                    header,
                    textvariable=title_var,
                    font=FONT_BOLD,
                    bg=COLORS["card"],
                    fg=COLORS["fg"],
                    relief="flat",
                    highlightthickness=1,
                    highlightbackground=COLORS["border"],
                )
                entry.pack(side="left", fill="x", expand=True, padx=8, pady=8)
                self._home_title_boxes.append((str(group["id"]), title_var, title_var.get()))
                for sequence in ("<Return>", "<FocusOut>"):
                    entry.bind(
                        sequence,
                        lambda _e, gid=str(group["id"]), var=title_var: self._on_rename_home_group(gid, var),
                    )
            else:
                tk.Label(
                    header,
                    text=str(group.get("title") or f"Group {index + 1}"),
                    font=FONT_BOLD,
                    bg=COLORS["card"],
                    fg=COLORS["fg"],
                    anchor="w",
                ).pack(side="left", fill="x", expand=True, padx=12, pady=(8, 0))
            if drag is not None:
                drag.add_group(panel)
                drag.add_handle(handle, index, title_var.get)
            self._home_rows.append((panel, self._build_home_row(panel, index, group, drag)))

    def _build_home_row(self, panel: tk.Misc, index: int, group: dict, drag) -> tk.Frame:
        """The buttons of one group. A drop redraws only the rows it changed."""
        row = tk.Frame(panel, bg=COLORS["card"])
        row.pack(fill="x", padx=8, pady=(0, 8))
        if drag is not None:
            drag.set_row(index, row)
            if not group.get("actions"):
                tk.Label(
                    row, text="Drop buttons here", font=FONT_SUBTITLE, bg=COLORS["card"], fg=COLORS["muted"]
                ).pack(side="left", padx=4, pady=8)
        for action_id in group.get("actions") or []:
            spec = HOME_ACTIONS.get(action_id)
            command = self._home_action_command(str(action_id))
            if spec is None or command is None:
                continue
            cell = tk.Frame(row, bg=COLORS["card"])
            cell.pack(side="left", padx=(0, 4), pady=2)
            factory = primary_button if spec.get("primary") else secondary_button
            button = factory(
                cell,
                str(spec["label"]),
                (lambda: None) if drag is not None else command,
                tooltip=None if drag is not None else str(spec.get("tooltip") or ""),
            )
            if drag is not None:
                button.configure(cursor="fleur")
                drag.add_button(button, index, str(action_id), str(spec["label"]))
        responsive.Flow(row, gap=4)
        return row

    def _sync_home_arrange_checkbox(self) -> None:
        var = getattr(self, "cfg_home_arrange", None)
        if var is None:
            return
        try:
            var.set(bool(self.config.home_arrange_enabled))
        except tk.TclError:
            return

    def _on_toggle_home_arrange(self) -> None:
        self.config.home_arrange_enabled = not bool(self.config.home_arrange_enabled)
        self._persist_home_groups()
        self._sync_home_arrange_checkbox()
        self._fill_home_action_groups()

    def _on_reset_home_groups(self) -> None:
        self.config.home_action_groups = default_home_groups()
        self._persist_home_groups()
        self._render_home_action_groups()

    def _on_rename_home_group(self, group_id: str, title_var: tk.StringVar) -> None:
        """Save a typed group title. Home is not redrawn: that would end a drag that is just starting."""
        current = normalize_home_groups(self.config.home_action_groups)
        index = next((i for i, group in enumerate(current) if group["id"] == group_id), None)
        if index is None:
            return
        renamed = rename_home_group(current, index, title_var.get())
        title_var.set(renamed[index]["title"])
        if renamed[index]["title"] == current[index]["title"]:
            return
        self.config.home_action_groups = renamed
        self._persist_home_groups()

    def _redraw_home_rows(self, old: list, new: list) -> None:
        """Redraw the buttons of the groups that changed. Redrawing all of Home takes half a second."""
        drag = getattr(self, "_home_drag", None)
        for index, (before, after) in enumerate(zip(old, new)):
            if before["actions"] == after["actions"]:
                continue
            panel, row = self._home_rows[index]
            height = row.winfo_height()
            new_row = self._build_home_row(panel, index, after, drag)
            row.destroy()
            if height > 1:
                new_row.configure(height=height)  # so the page below does not jump while it is laid out
            self._home_rows[index] = (panel, new_row)

    def _save_typed_home_titles(self) -> None:
        """Keep a title that was typed but not entered: Done arranging does not move the cursor out of its box."""
        boxes, self._home_title_boxes = getattr(self, "_home_title_boxes", []), []
        for group_id, title_var, started_with in boxes:
            try:
                if title_var.get() != started_with:
                    self._on_rename_home_group(group_id, title_var)
            except tk.TclError:
                continue

    def _on_drop_home_action(self, action_id: str, group_index: int, before: str | None) -> None:
        self._apply_home_groups(place_home_action(self.config.home_action_groups, action_id, group_index, before))

    def _on_drop_home_group(self, index: int, gap: int) -> None:
        self._apply_home_groups(place_home_group(self.config.home_action_groups, index, gap))

    def _apply_home_groups(self, groups: list) -> None:
        """Save a new order and redraw Home without moving the page."""
        old = normalize_home_groups(self.config.home_action_groups)
        if groups == old:
            return
        self.config.home_action_groups = groups
        self._persist_home_groups()
        canvas = getattr(self, "_home_canvas", None)
        top = canvas.yview()[0] if canvas is not None else 0.0
        if [group["id"] for group in groups] == [group["id"] for group in old]:
            self._redraw_home_rows(old, groups)
        else:
            self._render_home_action_groups()
        if canvas is not None:
            canvas.update_idletasks()
            canvas.yview_moveto(top)

    LOOP_CONTROL_COMMANDS = {
        "Bug hunt": ("Enable", "Check install"),
        "CodeSpec": (
            "Enable",
            "Check pack",
            "Status",
            "Start",
            "Handoff",
            "Check",
            "Accept",
            "Commit",
        ),
        "Agnostic loop": (
            "Enable",
            "Check install",
            "Rewards",
            "Status",
            "Arm",
            "Begin",
            "Review",
            "Observe hit",
            "Observe miss",
            "Choose",
        ),
    }

    # One sentence per command, shown when the pointer rests on Command.
    CONTROLS_COMMAND_TIPS = {
        "Bug hunt": {
            "Enable": "Turns bug hunt on for this project. In the IDE chat, say bug hunt to find and fix bugs.",
            "Check install": "Shows whether bug hunt is already turned on in this project.",
        },
        "CodeSpec": {
            "Enable": "Turns CodeSpec on so this project can be coded from a finished spec.",
            "Check pack": "Shows whether CodeSpec is turned on, and which pack it is using.",
            "Status": "Shows whether this feature has a spec, a plan, and a task list, and is ready to code.",
            "Start": "Starts coding the next task for the feature named below.",
            "Handoff": "Writes the next instructions for the step this block is on.",
            "Check": "Runs this project's build and tests, and records the result.",
            "Accept": "Marks the latest result for the step this block is on.",
            "Commit": "Saves the accepted work as a local git commit on this computer.",
        },
        "Agnostic loop": {
            "Enable": "Turns the job picker on in this project.",
            "Check install": "Shows whether the job picker is already turned on.",
            "Rewards": "Lists the kinds of jobs this project can pick.",
            "Status": "Shows which job is in progress and how far along it is.",
            "Arm": "Sets the job type and how many times to repeat it.",
            "Begin": "Starts the next repeat of the job you set.",
            "Review": "Pauses the current job and saves the note below.",
            "Observe hit": "Records that this job type worked, so it gets picked more often.",
            "Observe miss": "Records that this job type did not work, so it gets picked less often.",
            "Choose": "Picks the next job type from the open counts below.",
        },
    }

    # One sentence per setting row.
    CONTROLS_SETTING_TIPS = {
        "fix_ceiling": "How many bug fixes to make before stopping. Enter a number from 1 to 200.",
        "pause_seconds": "Seconds to wait between passes. The box starts at 10. Enter 0 to skip the wait. Clearing the box still means 10. The next pass still starts. A number above 0 cannot be skipped.",
        "pack": "1-pack does the task in a single pass. 4-pack splits it into coding, checking, and review.",
        "feature": "Which feature to code. Leave blank to use the feature already set for this project.",
        "dirty": "Start even when other files in the project have uncommitted changes.",
        "force": "Start anyway if the loop is stuck, or switch to this feature while another one is running.",
        "overlap": "Starts even when this feature and the feature already in the loop declare the same files.",
        "cap": "Allows another handoff after this loop has already handed off 10 times.",
        "reward": "The job type to set or score, such as inspect or fill.",
        "cycles": "How many times to repeat that job.",
        "note": "A short note saved when you pause the current job.",
        "open": "How many of each job are still open, such as inspect=4, fill=1. Blank means one of each.",
        "sims": "How many trial picks to compare. 64 is usual.",
        "horizon": "How many steps ahead to look when picking. 4 is usual.",
        "seed": "A number that repeats the same pick. Leave blank for a new pick each time.",
        "arm": "After a job is picked, set it to repeat for the number of cycles above.",
    }

    # One plain line per loop, shown under the Controls heading.
    LOOP_SUMMARIES = (
        ("Bug hunt", "Looks through the project for bugs and fixes them one at a time."),
        ("CodeSpec", "Turns a finished spec and its task list into code, checking each step."),
        ("Agnostic loop", "Chooses the next small job from a list of job types, then waits for your result."),
    )

    # Settings each Controls block shows. Keys match row ids built in _mount_controls_instance.
    CONTROLS_LOOP_SETTINGS = {
        "Bug hunt": ("fix_ceiling", "pause_seconds"),
        "CodeSpec": ("pack", "feature", "dirty", "force", "overlap", "cap"),
        "Agnostic loop": ("reward", "cycles", "note", "open", "sims", "horizon", "seed", "arm"),
    }

    @classmethod
    def normalize_controls_loop(cls, raw: str) -> str | None:
        """Map typed labels such as 'code spec' onto a Controls loop name."""
        text = str(raw or "").strip()
        if text in cls.LOOP_CONTROL_COMMANDS:
            return text
        key = "".join(ch for ch in text.lower() if ch.isalnum())
        aliases = {
            "codespec": "CodeSpec",
            "implementationloop": "CodeSpec",
            "implloop": "CodeSpec",
            "bughunt": "Bug hunt",
            "agnosticloop": "Agnostic loop",
            "hiveloopkit": "Agnostic loop",
        }
        return aliases.get(key)

    @classmethod
    def controls_settings_for_loop(cls, loop: str) -> tuple[str, ...]:
        """Settings that belong to this loop. Derived from the gates that loop already runs."""
        return cls.CONTROLS_LOOP_SETTINGS.get(str(loop or ""), ())

    @staticmethod
    def can_remove_controls_instance(count: int) -> bool:
        """The last loop block stays."""
        return count > 1

    def _build_controls_tab(self, parent: tk.Frame) -> None:
        body, canvas = self._scrollable_tab(parent)
        self._controls_canvas = canvas
        panel = card(body)
        card_title(panel, "Loop command — active repo")
        tk.Label(
            panel,
            textvariable=self.controls_active_label,
            wraplength=760,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", padx=12, pady=(0, 8))
        tk.Label(
            panel,
            textvariable=self.controls_last,
            wraplength=760,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(anchor="w", padx=12, pady=(0, 8))

        add_row = tk.Frame(panel, bg=COLORS["card"])
        add_row.pack(fill="x", padx=12, pady=(0, 4))
        secondary_button(
            add_row,
            "+",
            self._on_add_controls_instance,
            tooltip="Add another loop for this same project. It starts folded.",
        )
        primary_button(
            add_row,
            "Install CodeSpec",
            self._on_codespec_install_active_cursor,
            tooltip="Installs CodeSpec on the IDE window in front, using this pack. Folds settings, then Enable.",
        )
        self._controls_instances_host = tk.Frame(panel, bg=COLORS["card"])
        self._controls_instances_host.pack(fill="x", padx=8, pady=(0, 8))
        if not getattr(self, "_controls_instances", None):
            self._controls_instances = [self._new_controls_instance_vars()]
        for inst in self._controls_instances:
            self._mount_controls_instance(inst)
        self._alias_primary_controls_instance()
        self._refresh_controls_remove_buttons()

        self._pager_card = self._pager_panel_for().build_controls(body)  # pager_system R110
        self._sync_controls_for_active()
        responsive.wrap_fixed_labels(body)
        self._bind_page_wheel(body, canvas)

    def _pager_root(self) -> Path | None:
        """The active project folder for the pager cards, or None when none is linked. A linked workspace
        file means its folder, the same one Run and Execute use."""
        root = self._codespec_project_root()
        return root if root is not None and root.is_dir() else None

    def _pager_panel_for(self):
        from hive_planner.launcher.pager_panel import PagerPanel

        panel = getattr(self, "_pager_panel", None)
        if panel is None:
            panel = self._pager_panel = PagerPanel(self._pager_root, self._on_open_messages)
        return panel

    def _on_open_messages(self, key: str | None = None) -> None:
        """The Controls pager card's `Messages…`: a popup with the pager as a text-message chat (R111)."""
        from hive_planner.launcher.messages_window import open_messages

        open_messages(self, key)

    def _on_open_pager(self) -> None:
        """Home `Pager & clusters`: the Controls tab, scrolled to the pager card (R110)."""
        self._on_open_loop_controls()
        card_ = getattr(self, "_pager_card", None)
        canvas = getattr(self, "_controls_canvas", None)
        if card_ is None or canvas is None:
            return

        def scroll() -> None:
            try:
                body_h = max(1, card_.master.winfo_height())
                canvas.yview_moveto(card_.winfo_y() / body_h)
            except tk.TclError:
                pass

        canvas.after_idle(scroll)
        self._pager_panel_for().refresh(force=True)

    def _new_controls_instance_vars(self) -> dict:
        from hive_planner.bug_hunt import DEFAULT_ITERATIONS, DEFAULT_PAUSE_SECONDS
        from hive_planner.implementation_loop import PACK_1

        feature = self._active_feature_label() if hasattr(self, "_active_feature_label") else ""
        return {
            "loop": tk.StringVar(value="CodeSpec"),
            "command": tk.StringVar(value="Status"),
            "tab_name": tk.StringVar(value=""),
            "tab_session": tk.StringVar(value=""),
            "execute_outcome": tk.StringVar(value=""),
            "bug_iterations": tk.StringVar(value=str(DEFAULT_ITERATIONS)),
            "bug_pause": tk.StringVar(value=str(DEFAULT_PAUSE_SECONDS)),
            "impl_pack": tk.StringVar(value=PACK_1),
            "impl_feature": tk.StringVar(value="" if feature in ("", "—") else feature),
            "impl_allow_dirty": tk.BooleanVar(value=False),
            "impl_force_feature": tk.BooleanVar(value=False),
            "impl_allow_overlap": tk.BooleanVar(value=False),
            "impl_continue_cap": tk.BooleanVar(value=False),
            "agn_reward": tk.StringVar(value="inspect"),
            "agn_cycles": tk.StringVar(value="1"),
            "agn_note": tk.StringVar(value=""),
            "agn_open": tk.StringVar(value=""),
            "agn_sims": tk.StringVar(value="64"),
            "agn_horizon": tk.StringVar(value="4"),
            "agn_seed": tk.StringVar(value=""),
            "agn_arm_choose": tk.BooleanVar(value=False),
            "collapsed": tk.BooleanVar(value=False),
        }

    def _alias_primary_controls_instance(self, inst: dict | None = None) -> None:
        """Point the single-loop handlers at one block. Defaults to the first block."""
        if inst is None:
            instances = getattr(self, "_controls_instances", None) or []
            if not instances:
                return
            inst = instances[0]
        self.controls_loop = inst["loop"]
        self.controls_command = inst["command"]
        self.controls_command_box = inst.get("command_box")
        self.controls_bug_iterations = inst["bug_iterations"]
        self.controls_bug_pause = inst["bug_pause"]
        self.controls_impl_pack = inst["impl_pack"]
        self.controls_impl_feature = inst["impl_feature"]
        self.controls_impl_allow_dirty = inst["impl_allow_dirty"]
        self.controls_impl_force_feature = inst["impl_force_feature"]
        self.controls_impl_allow_overlap = inst["impl_allow_overlap"]
        self.controls_impl_continue_cap = inst["impl_continue_cap"]
        self.controls_agn_reward = inst["agn_reward"]
        self.controls_agn_cycles = inst["agn_cycles"]
        self.controls_agn_note = inst["agn_note"]
        self.controls_agn_open = inst["agn_open"]
        self.controls_agn_sims = inst["agn_sims"]
        self.controls_agn_horizon = inst["agn_horizon"]
        self.controls_agn_seed = inst["agn_seed"]
        self.controls_agn_arm_choose = inst["agn_arm_choose"]

    def _mount_controls_instance(self, inst: dict) -> None:
        from hive_planner.implementation_loop import PACK_1, PACK_4

        host = self._controls_instances_host
        frame = tk.Frame(
            host,
            bg=COLORS["card"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        frame.pack(fill="x", padx=4, pady=6)
        inst["frame"] = frame
        if inst.get("collapsed") is None:
            inst["collapsed"] = self._controls_collapsed_flag(False)

        header = tk.Frame(frame, bg=COLORS["card"])
        header.pack(fill="x", padx=8, pady=(8, 0))
        loop_row = tk.Frame(header, bg=COLORS["card"])
        loop_row.pack(fill="x")
        inst["collapse_btn"] = secondary_button(
            loop_row,
            "▾",
            lambda current=inst: self._on_toggle_controls_collapse(current),
            tooltip="Fold or unfold the settings. Loop, Command, the tab name, Run, and Execute stay visible.",
        )
        loop_label = tk.Label(loop_row, text="Loop", width=10, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT)
        loop_label.pack(side="left")
        loop_box = ttk.Combobox(
            loop_row,
            textvariable=inst["loop"],
            values=tuple(self.LOOP_CONTROL_COMMANDS),
            state="normal",
            width=18,
        )
        loop_box.pack(side="left", padx=(0, 8))
        inst["loop_tips"] = attach_combobox_tooltip(loop_box, self.controls_loop_tip(inst["loop"].get()))
        inst["_loop_last"] = self.normalize_controls_loop(str(inst["loop"].get())) or "CodeSpec"
        loop_box.bind(
            "<<ComboboxSelected>>",
            lambda _event, current=inst: self._on_controls_instance_loop_changed(current),
        )
        loop_box.bind(
            "<Return>",
            lambda _event, current=inst: self._on_controls_instance_loop_changed(current),
        )
        loop_box.bind(
            "<FocusOut>",
            lambda _event, current=inst: self._on_controls_instance_loop_changed(current),
        )
        command_label = tk.Label(loop_row, text="Command", width=10, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT)
        command_label.pack(side="left")
        command_box = ttk.Combobox(
            loop_row,
            textvariable=inst["command"],
            values=self.LOOP_CONTROL_COMMANDS.get(inst["loop"].get(), self.LOOP_CONTROL_COMMANDS["CodeSpec"]),
            state="readonly",
            width=18,
        )
        command_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        inst["command_box"] = command_box
        inst["command_tips"] = attach_combobox_tooltip(
            command_box,
            self.controls_command_tip(inst["loop"].get(), inst["command"].get()),
        )
        command_box.bind(
            "<<ComboboxSelected>>",
            lambda _event, current=inst: self._refresh_controls_choice_tips(current),
        )
        responsive.Flow(
            loop_row,
            together=[(inst["collapse_btn"], loop_label, loop_box), (command_label, command_box)],
            stretch=[command_box],
        )
        tab_row = tk.Frame(header, bg=COLORS["card"])
        tab_row.pack(fill="x", pady=(4, 0))
        inst["tab_row"] = tab_row
        tab_label = tk.Label(
            tab_row,
            text="Chat",
            width=6,
            anchor="w",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        )
        tab_label.pack(side="left")
        tip = ("Where Execute sends. Chats open in this project are listed by tab title. For another editor, "
               "pick one of the New chat entries, or copy the command.")
        attach_hover_tooltip(tab_label, tip)
        if "tab_name" not in inst:
            inst["tab_name"] = tk.StringVar(value="")
        if "tab_session" not in inst:
            inst["tab_session"] = tk.StringVar(value="")
        tab_box = ttk.Combobox(
            tab_row,
            textvariable=inst["tab_name"],
            state="readonly",
            width=22,
            postcommand=lambda current=inst: self._refresh_controls_chats(current),
        )
        tab_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tab_box.bind(
            "<<ComboboxSelected>>",
            lambda _event, current=inst: self._on_controls_chat_picked(current),
        )
        inst["tab_box"] = tab_box
        attach_combobox_tooltip(tab_box, tip)
        responsive.Flow(tab_row, together=[(tab_label, tab_box)], stretch=[tab_box])
        self._refresh_controls_chats(inst)
        actions = tk.Frame(frame, bg=COLORS["card"])
        actions.pack(fill="x", padx=8, pady=(4, 0))
        inst["remove_btn"] = secondary_button(
            actions,
            "−",
            lambda current=inst: self._on_remove_controls_instance(current),
            tooltip="Remove this loop. One loop always stays.",
        )
        primary_button(
            actions,
            "Run",
            lambda current=inst: self._on_controls_instance_run(current),
            tooltip="Run the command selected above on the project at the top.",
        )
        primary_button(
            actions,
            "Execute",
            lambda current=inst: self._on_controls_execute(current),
            tooltip="Send this loop's start phrase to the chat picked above. The command above does not change the phrase.",
        )
        if "execute_outcome" not in inst:
            inst["execute_outcome"] = tk.StringVar(value="")
        outcome_label = tk.Label(
            actions,
            textvariable=inst["execute_outcome"],
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
            anchor="w",
            justify="left",
        )
        outcome_label.pack(side="left", padx=(8, 0))
        responsive.wrap_to_width(outcome_label)
        responsive.Flow(actions, stretch=[outcome_label], stretch_min=130)  # no narrower than the text wraps to
        if "last" not in inst:
            inst["last"] = tk.StringVar(value="")
        last_label = tk.Label(
            frame,
            textvariable=inst["last"],
            wraplength=720,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT,
        )
        last_label.pack(anchor="w", fill="x", padx=12, pady=(4, 0))
        inst["last_label"] = last_label
        last_label.configure(anchor="w")
        responsive.wrap_to_width(last_label)
        inst["steps"] = tk.StringVar(value="")
        steps_label = tk.Label(
            frame,
            textvariable=inst["steps"],
            justify="left",
            anchor="w",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        )
        inst["steps_label"] = steps_label
        responsive.wrap_to_width(steps_label)

        settings = tk.Frame(frame, bg=COLORS["card"])
        settings.pack(fill="x", padx=4, pady=(0, 8))
        inst["settings"] = settings
        inst["rows"] = {
            "fix_ceiling": self._controls_labeled_entry(
                settings,
                "Fix ceiling",
                inst["bug_iterations"],
                self.CONTROLS_SETTING_TIPS["fix_ceiling"],
            ),
            "pause_seconds": self._controls_labeled_entry(
                settings,
                "Pause seconds",
                inst["bug_pause"],
                self.CONTROLS_SETTING_TIPS["pause_seconds"],
            ),
            "pack": self._controls_pack_row(settings, inst["impl_pack"], [PACK_1, PACK_4]),
            "feature": self._controls_labeled_entry(
                settings,
                "Feature id",
                inst["impl_feature"],
                self.CONTROLS_SETTING_TIPS["feature"],
            ),
            "dirty": self._controls_check_row(
                settings,
                "Allow dirty start",
                inst["impl_allow_dirty"],
                self.CONTROLS_SETTING_TIPS["dirty"],
            ),
            "force": self._controls_check_row(
                settings,
                "Force feature",
                inst["impl_force_feature"],
                self.CONTROLS_SETTING_TIPS["force"],
            ),
            "overlap": self._controls_check_row(
                settings,
                "Allow overlap",
                inst["impl_allow_overlap"],
                self.CONTROLS_SETTING_TIPS["overlap"],
            ),
            "cap": self._controls_check_row(
                settings,
                "Continue after cap",
                inst["impl_continue_cap"],
                self.CONTROLS_SETTING_TIPS["cap"],
            ),
            "reward": self._controls_labeled_entry(
                settings,
                "Reward",
                inst["agn_reward"],
                self.CONTROLS_SETTING_TIPS["reward"],
            ),
            "cycles": self._controls_labeled_entry(
                settings,
                "Cycles",
                inst["agn_cycles"],
                self.CONTROLS_SETTING_TIPS["cycles"],
            ),
            "note": self._controls_labeled_entry(
                settings,
                "Review note",
                inst["agn_note"],
                self.CONTROLS_SETTING_TIPS["note"],
            ),
            "open": self._controls_labeled_entry(
                settings,
                "Open counts",
                inst["agn_open"],
                self.CONTROLS_SETTING_TIPS["open"],
            ),
            "sims": self._controls_labeled_entry(
                settings,
                "Sims",
                inst["agn_sims"],
                self.CONTROLS_SETTING_TIPS["sims"],
            ),
            "horizon": self._controls_labeled_entry(
                settings,
                "Horizon",
                inst["agn_horizon"],
                self.CONTROLS_SETTING_TIPS["horizon"],
            ),
            "seed": self._controls_labeled_entry(
                settings,
                "Seed",
                inst["agn_seed"],
                self.CONTROLS_SETTING_TIPS["seed"],
            ),
            "arm": self._controls_check_row(
                settings,
                "Arm after choose",
                inst["agn_arm_choose"],
                self.CONTROLS_SETTING_TIPS["arm"],
            ),
        }
        self._sync_controls_command_choices(inst)
        self._apply_controls_instance_settings(inst)
        self._apply_controls_collapse(inst)
        try:
            inst["impl_pack"].trace_add("write", lambda *_args, current=inst: self._refresh_codespec_steps(current))
        except (tk.TclError, AttributeError):
            pass
        self._refresh_codespec_steps(inst)

    def _controls_labeled_entry(self, parent, label: str, variable: tk.StringVar, tooltip: str) -> tk.Frame:
        row = tk.Frame(parent, bg=COLORS["card"])
        label_widget = tk.Label(row, text=label, width=16, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT)
        label_widget.pack(side="left")
        attach_hover_tooltip(label_widget, tooltip)
        entry = tk.Entry(row, textvariable=variable, font=FONT, bg=COLORS["card"], fg=COLORS["fg"], **ENTRY_LOOK)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        attach_hover_tooltip(entry, tooltip)
        return row

    def _controls_choice_row(self, parent, label: str, variable: tk.StringVar, values: list[str], tooltip: str) -> tk.Frame:
        row = tk.Frame(parent, bg=COLORS["card"])
        label_widget = tk.Label(row, text=label, width=16, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT)
        label_widget.pack(side="left")
        attach_hover_tooltip(label_widget, tooltip)
        box = ttk.Combobox(row, textvariable=variable, values=values, state="readonly", width=28)
        box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        attach_hover_tooltip(box, tooltip)
        return row

    def _controls_pack_row(self, parent, variable: tk.StringVar, values: list[str]) -> tk.Frame:
        return self._controls_choice_row(
            parent,
            "Pack",
            variable,
            values,
            self.CONTROLS_SETTING_TIPS["pack"],
        )

    def _controls_check_row(self, parent, text: str, variable: tk.BooleanVar, tooltip: str) -> tk.Frame:
        row = tk.Frame(parent, bg=COLORS["card"])
        box = tk.Checkbutton(
            row,
            text=text,
            variable=variable,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            selectcolor=COLORS["card"],
            activebackground=COLORS["card"],
            font=FONT,
        )
        box.pack(side="left", padx=(0, 8))
        attach_hover_tooltip(box, tooltip)
        return row

    def _apply_controls_instance_settings(self, inst: dict) -> None:
        if self.controls_instance_collapsed(inst):
            for row in (inst.get("rows") or {}).values():
                if row is not None:
                    row.pack_forget()
            return
        visible = set(self.controls_settings_for_loop(str(inst["loop"].get())))
        order = (
            "fix_ceiling",
            "pause_seconds",
            "pack",
            "feature",
            "dirty",
            "force",
            "overlap",
            "cap",
            "reward",
            "cycles",
            "note",
            "open",
            "sims",
            "horizon",
            "seed",
            "arm",
        )
        for key in order:
            row = inst["rows"].get(key)
            if row is None:
                continue
            if key in visible:
                row.pack(fill="x", padx=8, pady=3)
            else:
                row.pack_forget()

    @staticmethod
    def added_controls_block_collapsed() -> bool:
        """Blocks created with + start collapsed so extra loops do not fill the tab."""
        return True

    @staticmethod
    def controls_instance_collapsed(inst: dict) -> bool:
        var = inst.get("collapsed")
        if var is None:
            return False
        try:
            return bool(var.get())
        except tk.TclError:
            return False

    @staticmethod
    def _controls_collapsed_flag(value: bool):
        try:
            return tk.BooleanVar(value=bool(value))
        except (tk.TclError, RuntimeError):
            class _Flag:
                def __init__(self, current: bool) -> None:
                    self._value = bool(current)

                def get(self) -> bool:
                    return self._value

                def set(self, current: bool) -> None:
                    self._value = bool(current)

            return _Flag(value)

    def _apply_controls_collapse(self, inst: dict) -> None:
        collapsed = self.controls_instance_collapsed(inst)
        settings = inst.get("settings")
        last_label = inst.get("last_label")
        steps_label = inst.get("steps_label")
        button = inst.get("collapse_btn")
        if button is not None:
            try:
                button.configure(text="▸" if collapsed else "▾")
            except tk.TclError:
                pass
        try:
            if collapsed:
                if settings is not None:
                    settings.pack_forget()
                if last_label is not None:
                    last_label.pack_forget()
                if steps_label is not None:
                    steps_label.pack_forget()
                return
            if last_label is not None:
                last_label.pack(anchor="w", fill="x", padx=12, pady=(4, 0))
            if settings is not None:
                settings.pack(fill="x", padx=4, pady=(0, 8))
        except tk.TclError:
            return
        self._apply_controls_instance_settings(inst)
        self._refresh_codespec_steps(inst)

    def _on_toggle_controls_collapse(self, inst: dict) -> None:
        var = inst.get("collapsed")
        if var is None:
            # Missing flag means the block is drawn expanded.
            inst["collapsed"] = self._controls_collapsed_flag(False)
            var = inst["collapsed"]
        try:
            var.set(not bool(var.get()))
        except tk.TclError:
            return
        self._apply_controls_collapse(inst)

    def _set_controls_instance_collapsed(self, inst: dict, collapsed: bool) -> None:
        var = inst.get("collapsed")
        if var is None:
            inst["collapsed"] = self._controls_collapsed_flag(collapsed)
        else:
            try:
                var.set(collapsed)
            except tk.TclError:
                return
        self._apply_controls_collapse(inst)

    def _on_add_controls_instance(self) -> None:
        inst = self._new_controls_instance_vars()
        try:
            inst["collapsed"].set(self.added_controls_block_collapsed())
        except tk.TclError:
            inst["collapsed"] = self._controls_collapsed_flag(
                self.added_controls_block_collapsed()
            )
        if getattr(self, "_controls_instances", None) is None:
            self._controls_instances = []
        self._controls_instances.append(inst)
        self._mount_controls_instance(inst)
        self._bind_controls_instance_wheel(inst)
        self._refresh_controls_remove_buttons()

    def _on_remove_controls_instance(self, inst: dict) -> None:
        instances = getattr(self, "_controls_instances", None) or []
        if not self.can_remove_controls_instance(len(instances)):
            return
        if inst not in instances:
            return
        instances.remove(inst)
        frame = inst.get("frame")
        if frame is not None:
            try:
                frame.destroy()
            except tk.TclError:
                pass
        self._alias_primary_controls_instance()
        self._refresh_controls_remove_buttons()

    def _refresh_controls_remove_buttons(self) -> None:
        instances = getattr(self, "_controls_instances", None) or []
        allow = self.can_remove_controls_instance(len(instances))
        for inst in instances:
            button = inst.get("remove_btn")
            if button is None:
                continue
            try:
                button.configure(state="normal" if allow else "disabled")
            except tk.TclError:
                pass

    def _bind_controls_instance_wheel(self, inst: dict) -> None:
        """Added blocks are created after the page wheel bind, so bind them too."""
        canvas = getattr(self, "_controls_canvas", None)
        frame = inst.get("frame")
        if canvas is None or frame is None:
            return
        try:
            bind_mousewheel(frame, target=canvas)
            self._bind_page_wheel_children(frame, canvas)
        except tk.TclError:
            return

    def _on_controls_instance_loop_changed(self, inst: dict) -> None:
        raw = ""
        try:
            raw = str(inst["loop"].get())
        except (tk.TclError, KeyError, AttributeError):
            raw = ""
        name = self.normalize_controls_loop(raw)
        previous = str(inst.get("_loop_last") or "CodeSpec")
        chosen = name or previous
        if chosen != raw:
            try:
                inst["loop"].set(chosen)
            except (tk.TclError, KeyError, AttributeError):
                pass
        inst["_loop_last"] = chosen
        self._sync_controls_command_choices(inst)
        # Opening is for the switch onto Bug hunt. A later focus loss must not
        # unfold a block the user has folded again.
        if chosen == "Bug hunt" and previous != "Bug hunt":
            self._set_controls_instance_collapsed(inst, False)
        else:
            self._apply_controls_instance_settings(inst)
        self._refresh_codespec_steps(inst)

    def _show_execute_outcome(self, inst: dict, outcome: str, detail: str = "") -> None:
        from hive_planner.launcher.chat_target import outcome_text

        text = "sending…" if outcome == "sending" else outcome_text(outcome)
        if "execute_outcome" not in inst:
            inst["execute_outcome"] = tk.StringVar(value="")
        try:
            inst["execute_outcome"].set(text)
        except tk.TclError:
            pass
        if "last" not in inst:
            inst["last"] = tk.StringVar(value="")
        try:
            inst["last"].set(f"{text}: {detail}" if detail else text)
        except tk.TclError:
            pass

    def _copy_execute_phrase(self, phrase: str) -> str:
        """Put the start phrase on the clipboard so a failed Execute is one paste from done."""
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(phrase)
        except tk.TclError:
            return f"Type \"{phrase}\" in the chat yourself."
        return f"\"{phrase}\" is copied: paste it into the chat and press Enter."

    @staticmethod
    def controls_chat_choices(chats: list[dict]) -> dict[str, str]:
        """Chat list label -> session id. The label is the tab title; repeated titles add the agent id."""
        titles = [c.get("title") or c.get("name") or c["id"] for c in chats]
        choices: dict[str, str] = {}
        for chat, title in zip(chats, titles):
            label = title if titles.count(title) == 1 else f"{title} ({chat['id']})"
            HivePlannerApp.add_chat_choice(choices, label, chat["session"])
        return choices

    @staticmethod
    def add_chat_choice(choices: dict[str, str], label: str, target: str) -> None:
        """Add an entry without replacing another: a chat's title is free text and can match any label."""
        unique, number = label, 1
        while unique in choices:
            number += 1
            unique = f"{label} [{number}]"
        choices[unique] = target

    def _refresh_controls_chats(self, inst: dict) -> None:
        """Fill the Chat list: the chats open in the active project right now, other agents on its pager,
        then the fallbacks for editors whose chats cannot be written into."""
        from hive_planner import pager, pager_onboard
        from hive_planner.launcher import ide_targets
        from hive_planner.launcher.claude_chat_delivery import other_agents

        box = inst.get("tab_box")
        if box is None:
            return
        repo = self._codespec_project_root()
        try:
            chats = pager_onboard.open_chats(repo) if repo is not None else []
        except (pager.PagerError, OSError) as exc:
            chats = []
            self._write_block_last(f"Cannot list chats: {exc}", inst)
        choices = self.controls_chat_choices(chats)
        if repo is not None:
            try:
                extra = other_agents(repo)
            except (pager.PagerError, OSError):
                extra = {}  # the chat listing above has already said what is wrong with the pager
            for label, target in {**extra, **ide_targets.choices()}.items():
                self.add_chat_choice(choices, label, target)
        inst["tab_choices"] = choices
        try:
            box.configure(values=list(choices))
            picked = inst["tab_session"].get()
            label = next((text for text, session in choices.items() if session == picked), None)
            if label is not None:
                inst["tab_name"].set(label)  # the tab may have been renamed since it was picked
            elif picked:
                # the picked chat is gone: show nothing, so a new chat with the same title does not look picked
                inst["tab_name"].set("")
        except tk.TclError:
            pass

    def _on_controls_chat_picked(self, inst: dict) -> None:
        inst["tab_session"].set(inst.get("tab_choices", {}).get(inst["tab_name"].get(), ""))

    def _offer_execute_hooks(self, inst: dict, repo: Path) -> bool:
        """A chat can only be woken when the project has the pager hooks. Offer to add them."""
        from hive_planner import pager, pager_onboard

        if pager_onboard.hooks_installed(repo):
            return True
        if not messagebox.askyesno(
            "Let HIVE wake chats?",
            "To send a command into a chat, this project needs the pager's chat hooks "
            "(added to .claude/settings.local.json).\n\nInstall them now? "
            "Chats that are already open must be closed and opened again once.",
            parent=self.root,
        ):
            self._show_execute_outcome(inst, "refused", "The pager hooks are not installed, so nothing was sent.")
            return False
        try:
            pager_onboard.install_hooks(repo)
        except (pager.PagerError, OSError) as exc:
            self._show_execute_outcome(inst, "failed", str(exc))
            return False
        return True

    def _on_controls_execute(self, inst: dict) -> None:
        from hive_planner.launcher.chat_target import EXECUTE_PHRASES, execute_controls
        from hive_planner.launcher.claude_chat_delivery import ClaudeChatTarget
        from hive_planner.launcher.service import linked_install_directory

        if inst.get("_executing"):
            return  # a second press while the first is waiting would send twice
        link = self._require_active_link()
        if link is None:
            # The block still shows the last Execute result; a skipped submit
            # must not keep "sent" (controls-execute US2).
            self._show_execute_outcome(inst, "failed")
            return
        repo, error = linked_install_directory(link)
        try:
            loop = self.normalize_controls_loop(str(inst["loop"].get())) or ""
        except (tk.TclError, KeyError, AttributeError, TypeError):
            loop = ""
        try:
            picked = inst.get("tab_session")
            session = str(picked.get()) if picked is not None else ""
        except (tk.TclError, AttributeError, TypeError):
            session = ""
        if error or repo is None:
            self._show_execute_outcome(inst, "failed", str(error or ""))
            return
        # only a Claude Code chat needs the hooks; the other entries hold a colon
        if session and ":" not in session and not self._offer_execute_hooks(inst, repo):
            return
        origin = self._active_link_key()

        def send(anyway: bool) -> None:
            adapter = ClaudeChatTarget(anyway=anyway)
            inst["_executing"] = True
            self._show_execute_outcome(inst, "sending")

            def work() -> dict:
                # Reads chat logs and waits for pager file locks, so it runs off the window's thread.
                try:
                    return {"outcome": execute_controls(loop, session, repo, adapter)}
                finally:
                    inst["_executing"] = False

            def done(result: dict) -> None:
                if origin != self._active_link_key():
                    return  # the block now shows another project
                outcome = str(result.get("outcome") or "failed")
                detail = adapter.reason or str(result.get("error") or "")
                fallback = adapter.clipboard or EXECUTE_PHRASES.get(loop, "")
                if outcome in ("copied", "failed") and fallback:
                    said = self._copy_execute_phrase(fallback)  # says so if copying failed
                    detail = said if outcome == "copied" else f"{detail} {said}".strip()
                elif outcome == "opened":
                    self._copy_execute_phrase(adapter.clipboard)  # in case the new chat did not appear
                self._show_execute_outcome(inst, outcome, detail)
                if adapter.loop_running and messagebox.askyesno(
                    "Send anyway?",
                    f"{adapter.reason}\n\nIf no chat is working on it any more, you can send it again. "
                    "Send it to the picked chat anyway?",
                    parent=self.root,
                ):
                    send(True)

            self._run_bg(work, done)

        send(False)

    def _on_controls_instance_run(self, inst: dict) -> None:
        self._alias_primary_controls_instance(inst)
        if "last" not in inst:
            inst["last"] = tk.StringVar(value="")
        previous_target = getattr(self, "_controls_result_target", None)
        previous_instance = getattr(self, "_controls_result_instance", None)
        self._controls_result_target = inst["last"]
        # Handlers close over this block before the alias returns to the first one.
        self._controls_result_instance = inst
        try:
            self._on_controls_run()
        finally:
            self._controls_result_target = previous_target
            self._controls_result_instance = previous_instance
            self._alias_primary_controls_instance()

    @classmethod
    def controls_loop_summary(cls) -> str:
        return "\n".join(f"{name} — {line}" for name, line in cls.LOOP_SUMMARIES)

    @classmethod
    def controls_loop_tip(cls, loop: str) -> str:
        for name, line in cls.LOOP_SUMMARIES:
            if name == loop:
                return line
        return "Which loop this block runs."

    @classmethod
    def controls_command_tip(cls, loop: str, command: str) -> str:
        return cls.CONTROLS_COMMAND_TIPS.get(str(loop), {}).get(
            str(command),
            "Runs the command selected in this block.",
        )

    @staticmethod
    def _set_tooltip_text(tips: list | None, text: str) -> None:
        for tip in tips or []:
            tip.text = text

    def _controls_active_caption(self) -> str:
        active = self.config.active_project or "No project linked. Open Projects and set an active folder."
        return (
            f"{self.controls_loop_summary()}\n\n"
            "Each block is one loop with its own settings. "
            "Use + to keep another loop beside it. "
            "Every block runs on:\n"
            f"{active}"
        )

    def _sync_controls_for_active(self) -> None:
        """Keep Controls pointed at the live active repo after a project switch."""
        if hasattr(self, "controls_active_label"):
            self.controls_active_label.set(self._controls_active_caption())
        self._refresh_all_codespec_steps()
        key = self._active_link_key()
        last = getattr(self, "_controls_link_key", None)
        if last == key:
            return
        self._controls_link_key = key
        if hasattr(self, "controls_last"):
            self.controls_last.set(
                "Pick the active project on Projects, then use these controls."
            )
        feature = self._active_feature_label() if key else ""
        value = "" if feature == "—" else feature
        if hasattr(self, "controls_impl_feature"):
            self.controls_impl_feature.set(value)
        for inst in getattr(self, "_controls_instances", None) or []:
            var = inst.get("impl_feature")
            if var is not None and var is not getattr(self, "controls_impl_feature", None):
                var.set(value)
            last = inst.get("last")
            if last is not None:
                try:
                    last.set("")
                except tk.TclError:
                    pass
            shown = inst.get("execute_outcome")
            if shown is not None:
                try:
                    shown.set("")
                except tk.TclError:
                    pass
            if inst.get("tab_box") is not None:  # the picked chat belongs to the project just left
                try:
                    inst["tab_name"].set("")
                    inst["tab_session"].set("")
                except (tk.TclError, KeyError):
                    pass
                self._refresh_controls_chats(inst)

    def _sync_controls_command_choices(self, inst: dict | None = None) -> None:
        if inst is None:
            loop = str(self.controls_loop.get() if hasattr(self, "controls_loop") else "CodeSpec")
            choices = self.LOOP_CONTROL_COMMANDS.get(loop) or self.LOOP_CONTROL_COMMANDS["CodeSpec"]
            box = getattr(self, "controls_command_box", None)
            command = getattr(self, "controls_command", None)
        else:
            loop = str(inst["loop"].get())
            choices = self.LOOP_CONTROL_COMMANDS.get(loop) or self.LOOP_CONTROL_COMMANDS["CodeSpec"]
            box = inst.get("command_box")
            command = inst.get("command")
        if box is not None:
            try:
                box.configure(values=choices)
            except tk.TclError:
                pass
        if command is not None and str(command.get()) not in choices:
            command.set(choices[0])
        if inst is not None:
            self._refresh_controls_choice_tips(inst)

    def _refresh_controls_choice_tips(self, inst: dict) -> None:
        try:
            loop = str(inst["loop"].get())
            command = str(inst["command"].get())
        except (tk.TclError, KeyError, AttributeError):
            return
        self._set_tooltip_text(inst.get("loop_tips"), self.controls_loop_tip(loop))
        self._set_tooltip_text(inst.get("command_tips"), self.controls_command_tip(loop, command))

    def _on_controls_loop_changed(self, _event=None) -> None:
        self._sync_controls_command_choices()

    @staticmethod
    def codespec_block_needed(loop_names: list[str]) -> bool:
        """Add a CodeSpec block only when other loops are already on the tab."""
        names = [str(name) for name in loop_names]
        return bool(names) and "CodeSpec" not in names

    def _codespec_instance(self) -> dict | None:
        for inst in getattr(self, "_controls_instances", None) or []:
            try:
                if str(inst["loop"].get()) == "CodeSpec":
                    return inst
            except (tk.TclError, KeyError, AttributeError):
                continue
        return None

    def _on_open_codespec(self) -> None:
        """Home shortcut to CodeSpec. Loop controls still opens the same tab."""
        host = getattr(self, "_controls_instances_host", None)
        names: list[str] = []
        for inst in getattr(self, "_controls_instances", None) or []:
            try:
                names.append(str(inst["loop"].get()))
            except (tk.TclError, KeyError, AttributeError):
                continue
        if host is not None and self.codespec_block_needed(names):
            try:
                if host.winfo_exists():
                    self._on_add_controls_instance()
            except tk.TclError:
                pass
        self._on_open_loop_controls()
        root = getattr(self, "root", None)
        if root is None:
            return
        try:
            root.after_idle(self._reveal_codespec_block)
        except tk.TclError:
            return

    def _reveal_codespec_block(self) -> None:
        """Scroll Controls so the CodeSpec block is in view."""
        canvas = getattr(self, "_controls_canvas", None)
        inst = self._codespec_instance()
        if inst is not None:
            self._set_controls_instance_collapsed(inst, False)
        frame = None if inst is None else inst.get("frame")
        if canvas is None or frame is None:
            return
        try:
            if not canvas.winfo_exists() or not frame.winfo_exists():
                return
            flush = getattr(canvas, "_hive_flush_scroll_layout", None)
            if flush is not None:
                flush()
            canvas.update_idletasks()
            y = 0
            widget = frame
            while widget is not None and widget is not canvas:
                y += widget.winfo_y()
                widget = widget.master
            bounds = canvas.bbox("all")
            if not bounds:
                return
            height = max(bounds[3] - bounds[1], 1)
            canvas.yview_moveto(min(1.0, max(0.0, y / height)))
        except tk.TclError:
            return

    def _on_open_loop_controls(self) -> None:
        notebook = self.notebook
        if notebook is None:
            return
        try:
            for index, tab in enumerate(notebook.tabs()):
                if str(notebook.tab(tab, "text")) == "Controls":
                    notebook.select(tab)
                    self._dashboard_tab = index
                    return
        except tk.TclError:
            return

    @classmethod
    def resolved_loop_command(cls, loop: str, command: str) -> tuple[str, str] | None:
        loop_name = str(loop or "")
        cmd = str(command or "")
        choices = cls.LOOP_CONTROL_COMMANDS.get(loop_name)
        if not choices or cmd not in choices:
            return None
        return loop_name, cmd

    def _on_controls_run(self) -> None:
        loop = str(self.controls_loop.get() if hasattr(self, "controls_loop") else "")
        command = str(self.controls_command.get() if hasattr(self, "controls_command") else "")
        canonical = self.normalize_controls_loop(loop)
        if canonical:
            loop = canonical
            try:
                if hasattr(self, "controls_loop"):
                    self.controls_loop.set(canonical)
            except tk.TclError:
                pass
        resolved = self.resolved_loop_command(loop, command)
        if resolved is None:
            messagebox.showwarning(
                "Loop command",
                "Pick a loop and a command that belong together, then Run.",
            )
            self._sync_controls_command_choices()
            return
        loop, command = resolved
        if loop == "Bug hunt":
            if command == "Enable":
                self._on_bug_hunt_install()
            else:
                self._on_bug_hunt_status()
            return
        if loop == "CodeSpec":
            actions = {
                "Enable": lambda: self._on_implementation_loop_install(from_controls=True),
                "Check pack": self._on_implementation_loop_peek_pack,
                "Status": lambda: self._on_implementation_loop_status(from_controls=True),
                "Start": lambda: self._on_implementation_loop_start(from_controls=True),
                "Handoff": lambda: self._on_implementation_loop_handoff(from_controls=True),
                "Check": self._on_implementation_loop_check,
                "Accept": lambda: self._on_implementation_loop_accept(from_controls=True),
                "Commit": self._on_implementation_loop_commit,
            }
            handler = actions.get(command)
            if handler:
                handler()
            return
        if loop == "Agnostic loop":
            actions = {
                "Enable": self._on_agnostic_loop_install,
                "Check install": self._on_agnostic_loop_peek,
                "Rewards": self._on_agnostic_loop_rewards,
                "Status": self._on_agnostic_loop_status,
                "Arm": self._on_agnostic_loop_arm,
                "Begin": self._on_agnostic_loop_begin,
                "Review": self._on_agnostic_loop_review,
                "Observe hit": lambda: self._on_agnostic_loop_observe(True),
                "Observe miss": lambda: self._on_agnostic_loop_observe(False),
                "Choose": self._on_agnostic_loop_choose,
            }
            handler = actions.get(command)
            if handler:
                handler()

    def _build_projects_tab(self, parent: tk.Frame) -> None:
        split = tk.PanedWindow(
            parent,
            orient=tk.VERTICAL,
            sashwidth=8,
            sashrelief=tk.FLAT,
            bg=COLORS["border"],
            bd=0,
            opaqueresize=True,
        )
        # 8 px is the sash of normal mode. Touch mode has a wider one (launcher-shell-style R12).
        split.configure(sashwidth=shell_metrics().sash)
        split.pack(fill="both", expand=True)
        self.projects_split = split
        self._projects_split_place_queued = False
        self._projects_split_placing = False
        top_pane = tk.Frame(split, bg=COLORS["bg"])
        bottom_pane = tk.Frame(split, bg=COLORS["bg"])
        split.add(top_pane, minsize=self.PROJECTS_SPLIT_MIN_TOP, stretch="always")
        split.add(bottom_pane, minsize=self.PROJECTS_SPLIT_MIN_BOTTOM, stretch="always")
        self._projects_panes = (top_pane, bottom_pane)
        split.bind("<Configure>", self._place_projects_split_once)
        top_body, projects_top_canvas = self._scrollable_tab(top_pane)
        self._projects_top_canvas = projects_top_canvas
        self._projects_top_scroll = next(
            child for child in top_pane.winfo_children() if isinstance(child, ttk.Scrollbar)
        )
        self._projects_top_scroll_busy = False
        projects_top_canvas.bind("<Configure>", self._sync_projects_top_scroll, add="+")
        top_body.bind("<Configure>", self._sync_projects_top_scroll, add="+")

        top_row = tk.Frame(top_body, bg=COLORS["bg"])
        top_row.pack(fill="x")

        hub_host = tk.Frame(top_row, bg=COLORS["bg"])
        form_host = tk.Frame(top_row, bg=COLORS["bg"])
        responsive.side_by_side(top_row, hub_host, form_host)

        hub = card(hub_host)
        hub.pack(fill="both", expand=True)
        hub_set_active = tk.Frame(hub, bg=COLORS["card"])
        hub_set_active.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        secondary_button(
            hub_set_active,
            "Set as active",
            self._on_select_recent,
            tooltip="Make the selected folder the project Home uses for health checks and actions.",
        )
        card_title(hub, "IDE workspace hub")
        hub_blurb = tk.Label(
            hub,
            text="Link an IDE workspace to Hive Planner, then use Open in IDE to launch it. "
            "Health checks run when Hive planning files are present.",
            wraplength=200,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT,
        )
        hub_blurb.pack(anchor="w", padx=12, pady=(0, 8))

        def _fit_hub_blurb(event, label=hub_blurb, pending={"id": None, "width": 0}) -> None:
            self._schedule_label_wrap(hub, (label,), int(event.width) - 28, pending)

        hub.bind("<Configure>", _fit_hub_blurb)
        hub_actions = tk.Frame(hub, bg=COLORS["card"])
        hub_actions.pack(fill="x", padx=12, pady=(0, 12))
        primary_button(
            hub_actions,
            "Open in IDE",
            self._on_open_cursor,
            tooltip="Open the active linked project in your IDE.",
        )
        secondary_button(
            hub_actions,
            "Add link…",
            self._on_link_workspace,
            tooltip="Connect a folder you already use in your IDE to Hive Planner.",
        )
        responsive.Flow(hub_actions)

        form = card(form_host)
        card_title(form, "New project")
        self.new_name = tk.StringVar()
        self.new_target = tk.StringVar()
        self.new_profile = tk.StringVar(value=self.config.default_profile)
        self.new_git = tk.BooleanVar(value=True)
        self.new_agent_handoff = tk.StringVar(value=self.config.default_agent_handoff)
        self.new_cl_runtime = tk.StringVar(value="ide")
        self._field(form, "Project name", self.new_name)
        self._field(form, "Target folder", self.new_target, browse=True)
        profile_row = tk.Frame(form, bg=COLORS["card"])
        profile_row.pack(fill="x", padx=12, pady=4)
        tk.Label(profile_row, text="Profile", width=14, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT).pack(side="left")
        ttk.Combobox(
            profile_row,
            textvariable=self.new_profile,
            values=["full", "minimal"],
            state="readonly",
            width=8,
        ).pack(side="left", fill="x", expand=True)
        handoff_row = tk.Frame(form, bg=COLORS["card"])
        handoff_row.pack(fill="x", padx=12, pady=(4, 4))
        tk.Label(
            handoff_row,
            text="Agent handoff",
            width=14,
            anchor="w",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left")
        ttk.Combobox(
            handoff_row,
            textvariable=self.new_agent_handoff,
            values=["unified", "off"],
            state="readonly",
            width=8,
        ).pack(side="left", fill="x", expand=True)
        handoff_hint = tk.Label(
            form,
            text="Unified = Spec Kit + Continual Learning together",
            wraplength=200,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
        )
        handoff_hint.pack(anchor="w", padx=12, pady=(0, 4))
        cl_runtime_row = tk.Frame(form, bg=COLORS["card"])
        cl_runtime_row.pack(fill="x", padx=12, pady=(4, 4))
        tk.Label(
            cl_runtime_row,
            text="CL runtime",
            width=14,
            anchor="w",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left")
        ttk.Combobox(
            cl_runtime_row,
            textvariable=self.new_cl_runtime,
            values=["ide", "headless"],
            state="readonly",
            width=8,
        ).pack(side="left", fill="x", expand=True)
        cl_hint = tk.Label(
            form,
            text="ide = vendored IDE plugin; headless = CLI agents-propose path (other IDEs)",
            wraplength=200,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
        )
        cl_hint.pack(anchor="w", padx=12, pady=(0, 4))

        def _fit_form_hints(event, hints=(handoff_hint, cl_hint), pending={"id": None, "width": 0}) -> None:
            self._schedule_label_wrap(form, hints, int(event.width) - 28, pending)

        form.bind("<Configure>", _fit_form_hints)
        git_row = tk.Frame(form, bg=COLORS["card"])
        git_row.pack(fill="x", padx=12, pady=(4, 12))
        tk.Checkbutton(
            git_row,
            text="Git init",
            variable=self.new_git,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            activebackground=COLORS["card"],
            font=FONT,
        ).pack(anchor="w")
        btn_row = tk.Frame(form, bg=COLORS["card"])
        btn_row.pack(fill="x", padx=12, pady=(0, 12))
        primary_button(
            btn_row,
            "Create project",
            self._on_create_project,
            tooltip="Create a new project folder with Hive planning templates and optional Git setup.",
        )
        self._bind_page_wheel(top_body, self._projects_top_canvas)
        self._sync_projects_top_scroll()

        recent_card = card(bottom_pane)
        recent_card.pack(fill="both", expand=True)
        card_title(recent_card, "Linked workspaces")
        tk.Label(
            recent_card,
            text="Hive Planner only — add or remove links here without changing your IDE.",
            wraplength=760,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
        ).pack(anchor="w", padx=12, pady=(0, 8))
        btn_row2 = tk.Frame(recent_card, bg=COLORS["card"])
        btn_row2.pack(side="bottom", fill="x", padx=12, pady=(0, 12))
        recent_list_frame = tk.Frame(recent_card, bg=COLORS["card"])
        recent_list_frame.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.recent_scroll = ttk.Scrollbar(recent_list_frame, orient="vertical")
        self.recent_list = tk.Listbox(
            recent_list_frame,
            height=self.RECENT_LIST_MIN_ROWS,
            font=FONT,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            selectbackground=COLORS["primary"],
            selectforeground="white",
            activestyle="none",
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["primary"],
        )
        self.recent_list.pack(side="left", fill="both", expand=True)
        self.recent_scroll.config(command=self.recent_list.yview)
        self.recent_list.bind("<Double-Button-1>", self._on_recent_double_click)
        self.recent_list.bind("<Configure>", lambda _event: self._schedule_recent_scrollbar(), add="+")
        bind_mousewheel(self.recent_scroll, target=self.recent_list)
        bind_mousewheel(recent_list_frame, target=self.recent_list)
        bind_mousewheel(self.recent_list)
        self._recent_project_paths: list[str] = []
        self._populate_recent_list()
        primary_button(
            btn_row2,
            "Add link…",
            self._on_link_workspace,
            tooltip="Add an existing folder to Hive's linked workspace list.",
        )
        secondary_button(
            btn_row2,
            "Set as active",
            self._on_select_recent,
            tooltip="Make the selected folder the project Home uses for health checks and actions.",
        )
        secondary_button(
            btn_row2,
            "Remove link",
            self._on_remove_recent,
            tooltip="Remove the selected folder from Hive's list (does not delete files on disk).",
        )
        secondary_button(
            btn_row2,
            "Delete profile…",
            self._on_delete_profile,
            tooltip="Remove Hive planning files from the selected folder (use with care).",
        )
        responsive.Flow(btn_row2)
        responsive.wrap_fixed_labels(recent_card)

    def _build_settings_tab(self, parent: tk.Frame) -> None:
        """Settings: a category list on the left, one page of related settings on the right."""
        self.cfg_hive = tk.StringVar(value=str(self.config.normalized_hive_root()))
        self.cfg_python = tk.StringVar(value=self.config.python_executable)
        self.cfg_cursor = tk.StringVar(value=self.config.cursor_executable)
        self.cfg_ide = tk.StringVar(
            value=ide_projects.editor_name(self.config.ide) if self.config.ide else IDE_AUTOMATIC
        )
        self.cfg_profile = tk.StringVar(value=self.config.default_profile)
        self.cfg_agent_handoff = tk.StringVar(value=self.config.default_agent_handoff)
        nav = tk.Frame(parent, bg=COLORS["bg"])  # as wide as its longest category
        nav.pack(side="left", fill="y", padx=(settings_ui.px(parent, 8), settings_ui.px(parent, 8)))
        content = tk.Frame(parent, bg=COLORS["bg"])
        content.pack(side="left", fill="both", expand=True)
        body, canvas = self._scrollable_tab(content)
        pages = settings_ui.SettingsPages(nav, body, canvas, on_show=self._on_settings_page)
        self._settings_pages = pages

        self._build_general_settings(
            pages.add("general", "General", "General", "Where Hive Planner and your tools are on this computer.")
        )
        self._build_project_settings(
            pages.add("projects", "Projects", "Projects", "What new projects start with, and how Home is laid out.")
        )
        self._build_display_settings(
            pages.add("display", "Display", "Display and touch", "Changes on this page apply at once.")
        )
        pager_page = pages.add(
            "pager", "Pager", "Pager", "How agent chats in the active project join and message each other."
        )
        self._pager_panel_for().build_settings(pager_page)  # pager_system R110: the active project's pager options
        self._build_agent_settings(
            pages.add("agents", "Agent access", "Agent access", "Let AI agents operate Hive Planner.")
        )
        self._build_voice_settings(
            pages.add("voice", "Voice", "Voice", "Speech settings for the active project.")
        )
        self._bind_page_wheel(body, canvas)
        pages.follow_focus()
        # A rebuilt dashboard (touch sizes changed) comes back to the page that was open.
        pages.show(getattr(self, "_settings_section", "general"))

    def _on_settings_page(self, key: str) -> None:
        self._settings_section = key
        if key == "pager":  # hidden cards are not refreshed, so catch up as it appears
            panel = getattr(self, "_pager_panel", None)
            if panel is not None:
                panel.refresh()

    def _setting_path(
        self, form, label: str, variable: tk.StringVar, button: str, command, help_text: str, button_tip: str
    ) -> None:
        """A path or command: a wide text box with its picker button beside it."""
        _name, controls = form.field(label)
        picker = secondary_button(controls, button, command, tooltip=button_tip)
        picker.pack_configure(side="right", padx=(8, 0))
        tk.Entry(
            controls, textvariable=variable, font=FONT, bg=COLORS["card"], fg=COLORS["fg"], **ENTRY_LOOK
        ).pack(side="left", fill="x", expand=True)
        form.help(help_text)

    def _build_general_settings(self, page: tk.Frame) -> None:
        portable = self.setup.portable_mode
        tools = settings_ui.section(
            page, "Paths and tools", "Hive finds most of these itself. Change one if something is not found."
        )
        if portable:
            bundle_status = self.setup.unified_handoff_detail or "unknown"
            settings_ui.text(
                tools,
                f"App folder: {self.setup.hive_root}\nUnified handoff bundle: {bundle_status}",
                muted=False,
            ).pack(fill="x", pady=(0, 8))
        form = settings_ui.Form(tools)
        if not portable:
            self._setting_path(
                form,
                "Hive folder",
                self.cfg_hive,
                "Browse…",
                lambda: self._browse_into(self.cfg_hive),
                "The folder Hive Planner is installed in.",
                "Browse to the Hive Planner install folder.",
            )
            self._setting_path(
                form,
                "Python command",
                self.cfg_python,
                "Scan…",
                lambda: self._on_scan_python(self.cfg_python),
                "The command that runs Python 3.11 or newer, for example py -3.11.",
                "Search this computer for Python 3.11 or newer.",
            )
        _name, controls = form.field("Your IDE")
        ide_box = ttk.Combobox(controls, textvariable=self.cfg_ide, state="readonly", width=28)

        def list_ides() -> None:  # looked up when the list is opened, not at start-up
            names = [editor.name for editor in ide_projects.installed_editors()]
            ide_box.configure(values=[IDE_AUTOMATIC, *names])

        ide_box.configure(postcommand=list_ides, values=[IDE_AUTOMATIC])
        ide_box.pack(side="left")
        form.help("The editor Open in IDE uses. A choice made in Add link wins for that project.")
        self._setting_path(
            form,
            "IDE program",
            self.cfg_cursor,
            "Browse…",
            lambda: self._browse_exe_into(self.cfg_cursor),
            "Only needed if your IDE is not found. Used when Your IDE is Automatic.",
            "Browse to your IDE's program file if automatic detection fails.",
        )
        buttons = settings_ui.actions(tools)
        primary_button(
            buttons,
            "Save changes",
            self._on_save_settings,
            tooltip="Save these paths for next time you open Hive Planner.",
        )
        secondary_button(
            buttons,
            "Verify install" if portable else "Install / update Hive",
            self._on_install,
            tooltip=(
                "Make sure built-in planning and memory tools are installed next to this app."
                if portable
                else "Install or update Hive Planner from the folder above."
            ),
        )

        care = settings_ui.section(page, "Troubleshooting")
        form = settings_ui.Form(care)
        _name, controls = form.field("Setup wizard")
        secondary_button(
            controls,
            "Reset onboarding",
            self._on_reset_onboarding,
            tooltip="Show the welcome setup wizard again. Your links and saved settings are kept.",
        )
        form.help("Runs the welcome setup again. Your links and saved settings are kept.")
        if console_win.console_available():
            _name, controls = form.field("Console")
            self.console_btn = secondary_button(
                controls,
                "Show console",
                self._on_toggle_console,
                tooltip="Show or hide an extra window with technical log messages.",
            )
            if console_win.is_console_visible():
                self.console_btn.config(text="Hide console")
            form.help("A separate window with technical log messages.")

    def _build_project_settings(self, page: tk.Frame) -> None:
        defaults = settings_ui.section(page, "New projects", "Used when you create or set up a project.")
        form = settings_ui.Form(defaults)
        _name, controls = form.field("Template size")
        profile_combo = ttk.Combobox(
            controls, textvariable=self.cfg_profile, values=["full", "minimal"], state="readonly", width=18
        )
        profile_combo.pack(side="left")
        attach_combobox_tooltip(profile_combo, "Default template size when you create a new linked project.")
        form.help("full: richer planning templates.  minimal: lighter, faster setup.")
        _name, controls = form.field("AI agent tools")
        handoff_combo = ttk.Combobox(
            controls, textvariable=self.cfg_agent_handoff, values=["unified", "off"], state="readonly", width=18
        )
        handoff_combo.pack(side="left")
        attach_combobox_tooltip(
            handoff_combo, "Default agent tool setup for new projects and when bootstrapping a workspace."
        )
        form.help("unified: add the AI planning and memory tools to each new project.  off: skip them.")

        form.heading("Home screen")
        self.cfg_home_arrange = tk.BooleanVar(value=bool(self.config.home_arrange_enabled))
        _name, controls = form.field("Layout")
        settings_ui.option(controls, tk.Checkbutton, "Arrange Home groups", variable=self.cfg_home_arrange)
        form.help("Lets you drag Home buttons and groups where you want them, and rename the groups.")
        buttons = settings_ui.actions(defaults)
        primary_button(
            buttons,
            "Save changes",
            self._on_save_settings,
            tooltip="Save these defaults for next time you open Hive Planner.",
        )

    def _build_display_settings(self, page: tk.Frame) -> None:
        display = settings_ui.section(page, "Touch screen")
        form = settings_ui.Form(display)
        # Touch input (R17). Automatic follows the touch screen; On works whatever Windows reports, so a
        # touch screen reached through Miracast still gets the touch sizes; Off keeps the mouse sizes.
        self.cfg_touch_choice = tk.StringVar(value=touch_choice_of(self.config))
        touch_title, controls = form.field("Touch input")
        touch_title.grid_configure(sticky="nw")
        detected = "yes" if touch_screen_present() else "no"
        for value, label in (
            ("auto", f"Automatic (this PC reports a touch screen: {detected})"),
            ("on", "On: larger buttons and tabs, drag to scroll"),
            ("off", "Off: mouse sizes"),
        ):
            settings_ui.option(
                controls,
                tk.Radiobutton,
                label,
                value=value,
                variable=self.cfg_touch_choice,
                command=self._on_touch_choice,
            )
        form.help("Choose On for a touch screen reached through Miracast or a remote display.")
        attach_hover_tooltip(touch_title, "For a touch screen. Applies at once and is saved. No restart needed.")

        # Keep mouse focus (R18): a tap does not make this window active or move the mouse pointer.
        self.cfg_touch_keep_focus = tk.BooleanVar(value=bool(self.config.touch_keep_focus))
        _name, controls = form.field("Mouse pointer")
        keep_text = "Stay put when I tap the touch screen"
        if not touch_focus.supported():
            keep_text += " (Windows only)"
        keep_check = settings_ui.option(
            controls,
            tk.Checkbutton,
            keep_text,
            variable=self.cfg_touch_keep_focus,
            command=self._on_keep_focus_toggle,
        )
        form.help("A tap does not take the mouse away from the window you are working in.")
        attach_hover_tooltip(
            keep_check,
            "Tap the touch screen without making Hive the active window. The mouse pointer goes back to where "
            "it was once you lift your finger. "
            "A tap in a text box makes Hive active for typing; a tap elsewhere in Hive gives the mouse focus "
            "back to the window you were using. Applies at once and is saved.",
        )

    def _build_agent_settings(self, page: tk.Frame) -> None:
        mcp = settings_ui.section(
            page,
            "Agent MCP (control Hive Planner)",
            "An AI agent that speaks MCP can run health checks, loops and map sync for you.",
        )
        _name, controls = settings_ui.Form(mcp).field("Agent")
        self.mcp_agent_var = tk.StringVar(value=ide_agent_files.AGENT_NAMES["cursor"])
        self._mcp_agent_for = None  # the (project, IDE) the shown agent was suggested for
        agent_box = ttk.Combobox(
            controls,
            textvariable=self.mcp_agent_var,
            values=list(ide_agent_files.AGENT_NAMES.values()),
            state="readonly",
            width=28,
        )
        agent_box.pack(side="left")
        agent_box.bind("<<ComboboxSelected>>", lambda _event: self._sync_mcp_status_for_active())
        status = tk.Frame(mcp, bg=COLORS["secondary"])
        status.pack(fill="x")
        self.mcp_status_label = settings_ui.text(status, muted=False, bg=COLORS["secondary"])
        self.mcp_status_label.pack(fill="x", padx=12, pady=10)
        settings_ui.text(
            mcp,
            "Enable adds Hive Planner to the MCP settings the chosen agent reads in the active project. For any "
            "other agent, use Copy launch command. Add rules and commands copies the project's Hive rules and "
            "commands to where that agent looks for them.",
        ).pack(fill="x", pady=(8, 0))
        buttons = settings_ui.actions(mcp)
        primary_button(
            buttons,
            "Enable",
            self._on_enable_hive_mcp,
            tooltip="Let the chosen agent call this Hive Planner. Writes hive-planner into its MCP settings in the active project.",
        )
        secondary_button(
            buttons,
            "Disable",
            self._on_disable_hive_mcp,
            tooltip="Turn the Hive Planner entry off in the chosen agent's MCP settings.",
        )
        secondary_button(
            buttons,
            "Add rules and commands",
            self._on_add_agent_files,
            tooltip="Copy the project's Hive rules and commands for the chosen agent. Your own files are not replaced.",
        )
        secondary_button(
            buttons,
            "Copy launch command",
            self._on_copy_hive_mcp_command,
            tooltip="Copy the stdio command any MCP agent uses to start Hive Planner.",
        )
        self._sync_mcp_status_for_active()

    def _setting_value(
        self, form, label: str, variable: tk.StringVar, save, help_text: str, *, width: int = 0, secret: bool = False
    ) -> None:
        """A typed value with its own Save button (Enter saves too)."""
        _name, controls = form.field(label)
        if not width:  # a wide box: the button is placed first so it is never squeezed out
            secondary_button(controls, "Save", save).pack_configure(side="right", padx=(8, 0))
        entry = tk.Entry(
            controls,
            textvariable=variable,
            width=width or 20,
            show="*" if secret else "",
            font=FONT,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            **ENTRY_LOOK,
        )
        entry.pack(side="left", fill="x", expand=not width)
        entry.bind("<Return>", lambda _e: save())
        if width:
            secondary_button(controls, "Save", save).pack_configure(padx=(8, 0))
        form.help(help_text)

    def _build_voice_settings(self, page: tk.Frame) -> None:
        voice_card = settings_ui.section(page, "HIVE Voice Bot", "A change here is saved as soon as you pick it.")
        form = settings_ui.Form(voice_card)
        # T042c: microphone dropdown. Blank = null. Starts from the saved config input_device.
        current_mic = self.voice_controller.status()["input_device"] or ""
        _name, controls = form.field("Microphone")
        self.voice_input_device_var = tk.StringVar(value=current_mic)
        self._voice_input_device_names = list_input_devices()
        self.voice_input_device_box = ttk.Combobox(
            controls,
            textvariable=self.voice_input_device_var,
            values=self._voice_input_device_choices(current_mic),
            width=46,
        )
        self.voice_input_device_box.pack(side="left")

        def _save_voice_input_device(_event=None):
            self._on_voice_input_device_selected(self.voice_input_device_var.get())

        self.voice_input_device_box.bind("<<ComboboxSelected>>", _save_voice_input_device)
        self.voice_input_device_box.bind("<Return>", _save_voice_input_device)
        form.help("Leave blank to turn the microphone off.")

        # GPU dropdown for the local Moshi server. Detected via nvidia-smi; "default" = CUDA device 0.
        _name, controls = form.field("Speech GPU")
        self._voice_gpus = list_gpus()
        self.voice_gpu_var = tk.StringVar(value=self._voice_gpu_label(self.voice_controller.status()["gpu_index"]))
        self.voice_gpu_box = ttk.Combobox(
            controls,
            textvariable=self.voice_gpu_var,
            values=self._voice_gpu_choices(),
            width=46,
            state="readonly",
        )
        self.voice_gpu_box.pack(side="left")
        self.voice_gpu_box.bind("<<ComboboxSelected>>", lambda _e: self._on_voice_gpu_selected(self.voice_gpu_var.get()))
        form.help("The graphics card that runs speech.")

        # Editable MCP allow-list (JSON object) and Moshi-RAG env (JSON object). Both go through the
        # controller's validated save. The RAG env starts blank: its values are secrets and are never shown.
        advanced = settings_ui.section(page, "Advanced", "Press Save, or Enter, after editing a box.")
        form = settings_ui.Form(advanced)
        s_voice = self.voice_controller.status()
        self.voice_mcp_var = tk.StringVar(value=json.dumps(s_voice["mcp_allowlist"]) if s_voice["mcp_allowlist"] else "")
        self._setting_value(
            form,
            "Allowed tools",
            self.voice_mcp_var,
            lambda: self._save_voice_setting("mcp_allowlist", self.voice_mcp_var.get()),
            "The MCP servers and tools voice may use, as JSON (mcp_allowlist).",
        )
        self.voice_mcp_timeout_var = tk.StringVar(value=str(s_voice["mcp_timeout_s"]))
        self._setting_value(
            form,
            "Tool timeout",
            self.voice_mcp_timeout_var,
            self._save_mcp_timeout,
            "Seconds to wait for a tool before giving up (mcp_timeout_s).",
            width=8,
        )
        self.voice_rag_var = tk.StringVar(value="")
        self._setting_value(
            form,
            "RAG environment",
            self.voice_rag_var,
            lambda: self._save_voice_setting("moshi_rag_env", self.voice_rag_var.get()),
            "JSON (moshi_rag_env). Saved values stay hidden. Saving an empty box clears them.",
            secret=True,
        )
        # R40: retrieval sources (JSON list). Targets and API keys are written to config.json only, never shown.
        self.voice_retrieval_var = tk.StringVar(value="")
        self._setting_value(
            form,
            "Retrieval sources",
            self.voice_retrieval_var,
            lambda: self._save_voice_setting("retrieval_sources", self.voice_retrieval_var.get()),
            "JSON list (retrieval_sources). Saved values stay hidden. Saving an empty box clears them.",
            secret=True,
        )

        # T042 slice 5: read-only view of the Voice Bot config, folded away until asked for.
        details = settings_ui.section(page, "Current configuration", "What the voice bot is using now.")
        row = tk.Frame(details, bg=COLORS["card"])
        row.pack(fill="x")
        self._voice_details_button = secondary_button(row, "Show details", self._on_toggle_voice_details)
        self.voice_card_label = settings_ui.text(details, self._voice_bot_card_text(), muted=False)
        if self.voice_card_label.cget("text").startswith("Config error"):
            self._show_voice_details(True)  # a broken config must not stay folded away

    def _show_voice_details(self, show: bool) -> None:
        if show:
            self.voice_card_label.pack(fill="x", pady=(8, 0))
        else:
            self.voice_card_label.pack_forget()
        self._voice_details_button.configure(text="Hide details" if show else "Show details")

    def _on_toggle_voice_details(self) -> None:
        self._show_voice_details(not self.voice_card_label.winfo_manager())

    def _sync_voice_bot_card_for_active(self) -> None:
        """Re-read the read-only Voice Bot card (active project / Settings revisit)."""
        if not hasattr(self, "voice_card_label"):
            return
        try:
            summary = self._voice_bot_card_text()
            self.voice_card_label.config(text=summary)
            if summary.startswith("Config error") and getattr(self, "_voice_details_button", None) is not None:
                self._show_voice_details(True)
        except tk.TclError:
            return
        self._refresh_voice_input_device_widgets()
        self._refresh_voice_gpu_widgets()
        timeout_var = getattr(self, "voice_mcp_timeout_var", None)
        if timeout_var is not None:
            try:
                timeout_var.set(str(self.voice_controller.status().get("mcp_timeout_s", 30.0)))
            except tk.TclError:
                return

    def _refresh_voice_input_device_widgets(self) -> None:
        """T042c: reset the microphone dropdown to the saved config value for the active project."""
        var = getattr(self, "voice_input_device_var", None)
        box = getattr(self, "voice_input_device_box", None)
        if var is None or box is None:
            return
        saved = self.voice_controller.status()["input_device"] or ""
        try:
            var.set(saved)
            box.configure(values=self._voice_input_device_choices(saved))
        except tk.TclError:
            return

    def _voice_input_device_choices(self, saved: str) -> list[str]:
        """T042 UI-1: blank (system default), detected microphones, then the saved name if it is not detected."""
        names = list(getattr(self, "_voice_input_device_names", []) or [])
        choices = [""] + names
        if saved and saved not in names:
            choices.append(saved)
        return choices

    def _refresh_voice_input_device_list(self) -> None:
        """T042 UI-1: re-enumerate microphones when the Settings tab is opened (fail-soft to [])."""
        self._voice_input_device_names = list_input_devices()

    def _on_voice_input_device_selected(self, name: str | None):
        """T042c: Settings dropdown handler. Saves via the controller, refreshes from the reloaded value."""
        result = self.voice_controller.set_input_device(name)
        self._sync_voice_bot_card_for_active()
        if not result.ok:
            messagebox.showwarning("Microphone not saved", result.message)
        return result

    def _refresh_voice_gpu_widgets(self) -> None:
        """Reset the GPU dropdown to the saved `gpu_index` for the active project."""
        var = getattr(self, "voice_gpu_var", None)
        box = getattr(self, "voice_gpu_box", None)
        if var is None or box is None:
            return
        try:
            var.set(self._voice_gpu_label(self.voice_controller.status()["gpu_index"]))
            box.configure(values=self._voice_gpu_choices())
        except tk.TclError:
            return

    def _refresh_voice_gpu_list(self) -> None:
        """Re-detect GPUs when the Settings tab opens (fail-soft to [] when nvidia-smi is missing)."""
        self._voice_gpus = list_gpus()
        self._refresh_voice_gpu_widgets()

    @staticmethod
    def _gpu_row_text(gpu) -> str:
        mem = f", {gpu.memory_mib} MiB" if gpu.memory_mib else ""
        return f"{gpu.index}: {gpu.name}{mem}"

    def _voice_gpu_label(self, index: int | None) -> str:
        """Dropdown text for a saved index: the default, the detected GPU, or a not-detected placeholder."""
        if index is None:
            return GPU_DEFAULT_LABEL
        for gpu in getattr(self, "_voice_gpus", []) or []:
            if gpu.index == index:
                return self._gpu_row_text(gpu)
        return f"{index}: (not detected)"

    def _voice_gpu_choices(self) -> list[str]:
        """The default, then every detected GPU. A saved index that is not detected is listed too."""
        choices = [GPU_DEFAULT_LABEL] + [self._gpu_row_text(g) for g in getattr(self, "_voice_gpus", []) or []]
        saved = self.voice_controller.status()["gpu_index"]
        if saved is not None and self._voice_gpu_label(saved) not in choices:
            choices.append(self._voice_gpu_label(saved))
        return choices

    @staticmethod
    def _voice_gpu_index_from_label(label: str) -> int | None:
        if not label or label == GPU_DEFAULT_LABEL:
            return None
        head = label.split(":", 1)[0].strip()
        return int(head) if head.isdigit() else None

    def _on_voice_gpu_selected(self, label: str):
        """Settings GPU dropdown: save `gpu_index` through the controller, then re-read the card."""
        result = self.voice_controller.set_gpu_index(self._voice_gpu_index_from_label(label))
        self._sync_voice_bot_card_for_active()
        if not result.ok:
            messagebox.showwarning("GPU not saved", result.message)
        return result

    def _voice_bot_card_text(self) -> str:
        """Plain-text body for the read-only HIVE Voice Bot settings card (from controller.status)."""
        s = self.voice_controller.status()
        if s["config_error"]:
            return (
                f"Config error: {s['config_error']}\n"
                "Speech values are not shown until .hive/voice-bot/config.json is fixed."
            )
        return "\n".join(
            [
                f"Bridge: {'running' if s['bridge_running'] else 'not running'}",
                f"stt_provider: {s['stt_provider'] or 'off (typed only)'}",
                f"input_device: {s['input_device'] or 'off'}",
                f"Speech GPU (gpu_index): {'default (CUDA device 0)' if s['gpu_index'] is None else s['gpu_index']}",
                f"audio_enabled: {'on' if s['audio_enabled'] else 'off'}",
                f"edits_enabled (config): {'on' if s['edits_enabled'] else 'off'}"
                " (edits also need the G6 register pass)",
                f"MCP allow-list (mcp_allowlist): {self._voice_mcp_text(s)}",
                f"MCP timeout (mcp_timeout_s): {s.get('mcp_timeout_s', 30.0)}",
                f"Moshi-RAG env set (names only): {', '.join(s['moshi_rag_env_names']) or 'not set'}",
                f"Retrieval sources (R40): {self._voice_retrieval_text(s)}",
            ]
        )

    @staticmethod
    def _voice_retrieval_text(s: dict) -> str:
        """Configured retrieval sources as name (kind, on/off). Live check is `voice-bot retrieval-check`."""
        rows = s.get("retrieval_sources") or []
        if not rows:
            return "none (no retrieval)"
        return "; ".join(f"{r['name']} ({r['kind']}, {r['enabled']})" for r in rows)

    @staticmethod
    def _voice_mcp_text(s: dict) -> str:
        """Allow-listed servers with their tools and `.cursor/mcp.json` state (no MCP call is made)."""
        allow = s.get("mcp_allowlist") or {}
        if not allow:
            return "none (no MCP calls)"
        states = s.get("mcp_server_states") or {}
        parts = []
        for server, tools in allow.items():
            parts.append(f"{server} [{states.get(server, 'unknown')}]: {', '.join(tools)}")
        return "; ".join(parts)

    def _save_voice_setting(self, field_name: str, raw: str) -> None:
        ok, message = self.voice_controller.set_voice_setting_json(field_name, raw)
        self._sync_voice_bot_card_for_active()
        if ok:
            messagebox.showinfo("HIVE Voice Bot", message, parent=self.root)
        else:
            messagebox.showwarning("HIVE Voice Bot", message, parent=self.root)

    def _save_mcp_timeout(self) -> None:
        ok, message = self.voice_controller.set_mcp_timeout_s(self.voice_mcp_timeout_var.get())
        self._sync_voice_bot_card_for_active()
        if ok:
            messagebox.showinfo("HIVE Voice Bot", message, parent=self.root)
        else:
            messagebox.showwarning("HIVE Voice Bot", message, parent=self.root)

    def _sync_mcp_status_for_active(self) -> None:
        if not hasattr(self, "mcp_status_label"):
            return
        try:
            if not self.config.active_project:
                self.mcp_status_label.config(
                    text="Link a project first. Enable writes hive-planner into that repo's IDE MCP settings. Copy launch command for any other agent."
                )
                return
            self._suggest_mcp_agent()
            result = peek_hive_planner_mcp(Path(self.config.active_project), self.config, **self._mcp_agent_option())
            if not result.get("ok"):
                self.mcp_status_label.config(text=str(result.get("error") or "Could not read MCP config."))
                return
            state = "on" if result.get("enabled") else "off"
            snippet = str(result.get("launch_snippet") or "")
            path = str(result.get("path") or "")
            servers = format_mcp_server_summary(result.get("servers") or [])
            self.mcp_status_label.config(
                text=f"Active project: {state}\nConfig: {path}\nLaunch: {snippet}\n{servers}"
            )
        except tk.TclError:
            return

    def _mcp_dialog_parent(self):
        return getattr(self, "root", None)

    def _suggest_mcp_agent(self) -> None:
        """When the active project or its IDE changes, show the agent that goes with that IDE."""
        variable = getattr(self, "mcp_agent_var", None)
        active = self.config.active_project
        if variable is None or not active:
            return
        ide_key = self.config.project_ides.get(normalize_project_path(active)) or self.config.ide
        if getattr(self, "_mcp_agent_for", None) == (active, ide_key):
            return
        self._mcp_agent_for = (active, ide_key)
        variable.set(ide_agent_files.AGENT_NAMES[ide_agent_files.agent_for_ide(ide_key)])

    def _selected_agent(self) -> str:
        variable = getattr(self, "mcp_agent_var", None)
        shown = variable.get() if variable is not None else ""
        return next((key for key, name in ide_agent_files.AGENT_NAMES.items() if name == shown), "cursor")

    def _mcp_agent_option(self) -> dict:
        agent = self._selected_agent()
        return {} if agent == "cursor" else {"agent": agent}

    def _on_add_agent_files(self) -> None:
        path = self._require_active_link()
        if path is None:
            return
        parent = self._mcp_dialog_parent()
        agent = self._selected_agent()
        name = ide_agent_files.AGENT_NAMES[agent]
        try:
            result = run_setup_agent_files(path, agent)
        except Exception as exc:  # a button must say something; a silent one looks broken
            result = {"ok": False, "error": str(exc)}
        if not result.get("ok"):
            messagebox.showerror("Rules and commands", result.get("error") or "Could not add the files.", parent=parent)
            return
        if result.get("note"):
            messagebox.showinfo("Rules and commands", result["note"], parent=parent)
            return
        lines = [f"{name}: {len(result['written'])} file(s) written."]
        if not result["written"] and not result.get("failed"):
            lines = [f"{name}: already up to date."]
        if result.get("failed"):
            lines.append("Could not write (read-only or in use):\n" + "\n".join(result["failed"][:5]))
        if result.get("kept"):
            listed = "\n".join(result["kept"][:5])
            lines.append(f"Left alone because they are your own files:\n{listed}")
        if result.get("skipped"):
            lines.append("Could not read: " + ", ".join(result["skipped"][:5]))
        messagebox.showinfo("Rules and commands", "\n\n".join(lines), parent=parent)

    def _on_enable_hive_mcp(self) -> None:
        path = self._require_active_link()
        if path is None:
            return
        parent = self._mcp_dialog_parent()
        try:
            result = run_set_hive_planner_mcp(path, self.config, enabled=True, **self._mcp_agent_option())
            self._sync_mcp_status_for_active()
            if not result.get("ok"):
                messagebox.showerror(
                    "Agent MCP",
                    result.get("error") or "Could not enable Hive Planner MCP.",
                    parent=parent,
                )
                return
            messagebox.showinfo(
                "Agent MCP",
                "Enabled. Reload MCP in your agent. It may ask you to approve the new server.",
                parent=parent,
            )
        except Exception as exc:
            messagebox.showerror(
                "Agent MCP",
                str(exc) or "Could not enable Hive Planner MCP.",
                parent=parent,
            )

    def _on_disable_hive_mcp(self) -> None:
        path = self._require_active_link()
        if path is None:
            return
        parent = self._mcp_dialog_parent()
        try:
            result = run_set_hive_planner_mcp(path, self.config, enabled=False, **self._mcp_agent_option())
            self._sync_mcp_status_for_active()
            if not result.get("ok"):
                messagebox.showerror(
                    "Agent MCP",
                    result.get("error") or "Could not disable Hive Planner MCP.",
                    parent=parent,
                )
                return
        except Exception as exc:
            messagebox.showerror(
                "Agent MCP",
                str(exc) or "Could not disable Hive Planner MCP.",
                parent=parent,
            )

    def _on_copy_hive_mcp_command(self) -> None:
        path = self._require_active_link()
        if path is None:
            return
        parent = self._mcp_dialog_parent()
        result = peek_hive_planner_mcp(path, self.config, **self._mcp_agent_option())
        snippet = str(result.get("launch_snippet") or "").strip()
        if not result.get("ok") or not snippet:
            messagebox.showerror(
                "Agent MCP",
                result.get("error") or "No launch command to copy.",
                parent=parent,
            )
            return
        root = parent
        if root is not None:
            root.clipboard_clear()
            root.clipboard_append(snippet)
        messagebox.showinfo("Agent MCP", "Launch command copied.", parent=parent)

    def _field(
        self,
        parent,
        label: str,
        variable: tk.StringVar,
        *,
        browse: bool = False,
        browse_exe: bool = False,
        scan_python: bool = False,
        tooltip: str | None = None,
        browse_tooltip: str | None = None,
        scan_tooltip: str | None = None,
    ) -> None:
        row = tk.Frame(parent, bg=COLORS["card"])
        row.pack(fill="x", padx=12, pady=4)
        label_widget = tk.Label(row, text=label, width=14, anchor="w", bg=COLORS["card"], fg=COLORS["fg"], font=FONT)
        label_widget.pack(side="left")
        if tooltip:
            attach_hover_tooltip(label_widget, tooltip)
        entry = tk.Entry(row, textvariable=variable, font=FONT, bg=COLORS["card"], fg=COLORS["fg"], **ENTRY_LOOK)
        entry.pack(side="left", fill="x", expand=True)
        if tooltip:
            attach_hover_tooltip(entry, tooltip)
        if browse:
            secondary_button(
                row,
                "Browse…",
                lambda: self._browse_into(variable),
                tooltip=browse_tooltip or "Browse to choose a folder on your computer.",
            )
        if browse_exe:
            secondary_button(
                row,
                "Browse…",
                lambda: self._browse_exe_into(variable),
                tooltip=browse_tooltip or "Browse to choose a program file (.exe).",
            )
        if scan_python:
            secondary_button(
                row,
                "Scan…",
                lambda: self._on_scan_python(variable),
                tooltip=scan_tooltip or "Search this computer for Python installations.",
            )

    def _browse_exe_into(self, variable: tk.StringVar) -> None:
        path = filedialog.askopenfilename(
            title="Choose IDE executable",
            filetypes=[("Executables", "*.exe"), ("All files", "*.*")],
        )
        if path:
            variable.set(path)

    def _browse_into(self, variable: tk.StringVar) -> None:
        path = filedialog.askdirectory(title="Choose folder")
        if path:
            variable.set(path)

    def _populate_recent_list(self, *, prefer_path: str | None = None) -> None:
        selected_path: str | None = None
        if prefer_path:
            selected_path = prefer_path
        else:
            try:
                current = self._selected_recent_path()
                if current is not None:
                    selected_path = str(current)
            except (tk.TclError, AttributeError, IndexError):
                selected_path = None

        self.recent_list.delete(0, "end")
        self._recent_project_paths.clear()
        active_norm = (
            normalize_project_path(self.config.active_project)
            if self.config.active_project
            else ""
        )
        active_index: int | None = None
        prefer_index: int | None = None
        prefer_norm = normalize_project_path(selected_path) if selected_path else ""
        for path in self.config.recent_projects:
            hive_root = resolve_linked_project_root(Path(path))
            stored = read_project_profile(hive_root) if hive_root else None
            profile = stored.bootstrap_profile if stored else None
            is_active = bool(active_norm and normalize_project_path(path) == active_norm)
            label = format_linked_workspace_label(
                path,
                profile,
                active=is_active,
            )
            idx = len(self._recent_project_paths)
            if is_active:
                active_index = idx
            if prefer_norm and normalize_project_path(path) == prefer_norm:
                prefer_index = idx
            self._recent_project_paths.append(path)
            self.recent_list.insert("end", label)
        self._update_recent_scrollbar()
        select_index = prefer_index if prefer_index is not None else active_index
        if select_index is not None:
            self.recent_list.selection_set(select_index)
            self.recent_list.see(select_index)

    def _sync_projects_top_scroll(self, _event=None) -> None:
        """Queue the form scrollbar on the resize scheduler."""
        canvas = getattr(self, "_projects_top_canvas", None)
        if canvas is None:
            return
        if getattr(self, "root", None) is None and getattr(self, "_resize_after_host", None) is None:
            self._resize_after_host = canvas
        self._resize_put("scrollbar_pack", "projects_top", self._apply_projects_top_scroll)

    def _apply_projects_top_scroll(self) -> None:
        """Hide the form scrollbar until that pane is actually shorter than the form."""
        if getattr(self, "_projects_top_scroll_busy", False):
            return
        canvas = getattr(self, "_projects_top_canvas", None)
        bar = getattr(self, "_projects_top_scroll", None)
        if canvas is None or bar is None:
            return
        self._projects_top_scroll_busy = True
        try:
            top, bottom = canvas.yview()
            needs = float(bottom) - float(top) < 0.999
            mapped = bool(bar.winfo_ismapped())
            if needs and not mapped:
                bar.pack(side="right", fill="y", before=canvas)
            elif not needs and mapped:
                bar.pack_forget()
        except tk.TclError as exc:
            self._resize_note_payload_failure(exc)
            return
        finally:
            self._projects_top_scroll_busy = False

    def _place_projects_split_once(self, _event=None) -> None:
        """Queue the sash move. Placing it inside Configure is overwritten by layout."""
        if getattr(self, "_projects_split_placing", False):
            return
        split = getattr(self, "projects_split", None)
        if split is None:
            return
        if getattr(self, "root", None) is None and getattr(self, "_resize_after_host", None) is None:
            self._resize_after_host = split
        self._resize_put("split_reposition", "projects", self._apply_projects_split_sash)

    def _apply_projects_split_sash(self) -> None:
        self._projects_split_place_queued = False
        split = getattr(self, "projects_split", None)
        if split is None:
            return
        try:
            total = int(split.winfo_height())
        except tk.TclError:
            return
        # Zoomed text makes the list pane need more than its usual height. It may take all but the top pane's minimum.
        panes = getattr(self, "_projects_panes", None)
        try:
            sash = int(str(split.cget("sashwidth"))) if panes else 0
            room = total - self.PROJECTS_SPLIT_MIN_TOP
            needed = min(int(panes[1].winfo_reqheight()) + sash, room) if panes else 0
        except tk.TclError:
            return
        sash_y = self.projects_split_sash_y(
            total,
            min_bottom=max(self.PROJECTS_SPLIT_MIN_BOTTOM, needed),
            max_bottom=max(self.PROJECTS_SPLIT_MAX_BOTTOM, needed),
        )
        if sash_y <= 0:
            return
        if panes:
            # Without fixed heights the divider jumps back when the content above grows.
            try:
                split.paneconfigure(panes[0], height=sash_y)
                split.paneconfigure(panes[1], height=max(1, total - sash_y - sash))
            except tk.TclError:
                pass
            return
        try:
            current = split.sash_coord(0)
            if current is not None and abs(int(current[1]) - sash_y) <= 1:
                return
        except (tk.TclError, TypeError, ValueError, IndexError, AttributeError):
            pass
        self._projects_split_placing = True
        try:
            split.sash_place(0, 0, sash_y)
        except tk.TclError:
            return
        finally:
            self._projects_split_placing = False

    def _recent_list_needs_scroll(self) -> bool:
        """True when the list is taller than the pane, not merely past the 4-row request."""
        count = self.recent_list.size()
        if count <= 0:
            return False
        try:
            height = int(self.recent_list.winfo_height())
        except (AttributeError, tk.TclError, TypeError, ValueError):
            height = 0
        if height > 1:
            try:
                top, bottom = self.recent_list.yview()
                return float(bottom) - float(top) < 0.999
            except (AttributeError, tk.TclError, TypeError, ValueError):
                pass
        return count > max(1, int(self.recent_list.cget("height")))

    def _update_recent_scrollbar(self) -> None:
        count = self.recent_list.size()
        display_height = min(
            max(count, self.RECENT_LIST_MIN_ROWS),
            self.RECENT_LIST_MAX_ROWS,
        )
        self.recent_list.configure(height=display_height)
        self._sync_recent_scrollbar()

    def _sync_recent_scrollbar(self) -> None:
        try:
            if self._recent_list_needs_scroll():
                if not self.recent_scroll.winfo_ismapped():
                    self.recent_scroll.pack(side="right", fill="y")
                self.recent_list.configure(yscrollcommand=self.recent_scroll.set)
            else:
                self.recent_scroll.pack_forget()
                self.recent_list.configure(yscrollcommand=lambda *_args: None)
                self.recent_list.yview_moveto(0)
        except tk.TclError as exc:
            self._resize_note_payload_failure(exc)
            return

    def _schedule_recent_scrollbar(self) -> None:
        """Queue the recent-list scrollbar on the resize scheduler."""
        widget = getattr(self, "recent_list", None)
        if widget is None:
            return
        if getattr(self, "root", None) is None and getattr(self, "_resize_after_host", None) is None:
            self._resize_after_host = widget
        self._resize_put("scrollbar_pack", "recent", self._sync_recent_scrollbar)

    def _selected_recent_path(self) -> Path | None:
        selection = self.recent_list.curselection()
        if not selection:
            return None
        return Path(self._recent_project_paths[selection[0]])

    def _active_handoff_label(self) -> str:
        if not self.config.active_project:
            return "—"
        root, _repair = prepare_linked_project_root(Path(self.config.active_project), repair_agents=False)
        if not root:
            return "—"
        status = validate_unified_handoff(root)
        if status.mode == "unified":
            return "unified ✓" if status.complete else "unified (incomplete)"
        return "off"

    def _active_cl_runtime_label(self) -> str:
        if not self.config.active_project:
            return "\u2014"
        root, _repair = prepare_linked_project_root(Path(self.config.active_project), repair_agents=False)
        if not root:
            return "\u2014"
        return cl_runtime_status_label(root)

    def _active_feature_label(self) -> str:
        if not self.config.active_project:
            return "—"
        # Display-only: never repair AGENTS.md / Rosetta during status refresh.
        summary = summarize_linked_project(Path(self.config.active_project), repair_agents=False)
        if not summary.ok:
            return "—"
        return summary.active_feature or "—"

    def _wiring_audit_label(self) -> str:
        if not self.config.active_project:
            return "—"
        root, _repair = prepare_linked_project_root(Path(self.config.active_project), repair_agents=False)
        if not root:
            return "—"
        return wiring_audit_status_label(root)

    def _active_profile_label(self) -> str:
        if not self.config.active_project:
            return "—"
        # Display-only: never repair project files while painting Home status.
        root, _repair = prepare_linked_project_root(
            Path(self.config.active_project),
            repair_agents=False,
        )
        if not root:
            return ""
        stored = read_project_profile(root)
        if stored:
            return stored.bootstrap_profile
        return ""

    def _ask_cl_runtime(self, *, title: str, current: str) -> str | None:
        from hive_planner.cl_runtime import CL_RUNTIME_IDE, CL_RUNTIME_HEADLESS, cl_runtime_launcher_choice

        dialog_default = cl_runtime_launcher_choice(current)
        dialog = self._dialog()
        dialog.title(title)
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.geometry("520x280")

        choice = tk.StringVar(value=dialog_default)
        result: list[str | None] = [None]

        tk.Label(
            dialog,
            text="Continual Learning runtime for this project",
            font=FONT_TITLE,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
        ).pack(anchor="w", padx=16, pady=(16, 8))
        tk.Label(
            dialog,
            text="IDE plugin uses the vendored hive-continual-learning plugin.\n"
            "Headless uses the Hive CLI memory loop with no IDE hooks.",
            justify="left",
            wraplength=480,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", padx=16, pady=(0, 8))

        body = tk.Frame(dialog, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16)
        for value, label in (
            (CL_RUNTIME_IDE, "IDE plugin"),
            (CL_RUNTIME_HEADLESS, "Headless / other IDE (.hive/continual-learning/ + CLI)"),
        ):
            tk.Radiobutton(
                body,
                text=label,
                variable=choice,
                value=value,
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                activebackground=COLORS["bg"],
                activeforeground=COLORS["fg"],
                selectcolor=COLORS["card"],
                anchor="w",
                justify="left",
            ).pack(anchor="w", pady=4)

        actions = tk.Frame(dialog, bg=COLORS["bg"])
        actions.pack(fill="x", padx=16, pady=(8, 16))

        def _confirm() -> None:
            result[0] = choice.get()
            dialog.destroy()

        def _cancel() -> None:
            result[0] = None
            dialog.destroy()

        primary_button(actions, "Continue", _confirm)
        secondary_button(actions, "Cancel", _cancel)
        dialog.wait_window()
        return result[0]

    def _on_set_cl_runtime(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        from hive_planner.cl_runtime import resolve_cl_runtime

        current = resolve_cl_runtime(root)
        selected = self._ask_cl_runtime(title="Set CL runtime", current=current)
        if selected is None:
            return
        self._start_home_action(f"Setting CL runtime to {selected}…")
        self._run_bg(
            lambda r=root, rt=selected: run_set_cl_runtime(r, rt),
            self._project_done_callback("CL runtime update", self._set_cl_runtime_done),
        )

    def _set_cl_runtime_done(self, result: dict) -> None:
        if self._is_bg_error(result) or not result.get("ok"):
            self._queue_home_log(self._result_detail(result))
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
            self._refresh_home_dashboard()
            return
        runtime = result.get("cl_runtime", "")
        self._queue_home_log(f"Set cl_runtime={runtime} in .hive/project.json.")
        for hint in result.get("hints", []):
            self._queue_home_log(f"Tip: {hint}")
        self._refresh_home_dashboard()

    def _append_log(self, widget: scrolledtext.ScrolledText, text: str) -> None:
        widget.configure(state="normal")
        widget.insert("end", text.rstrip() + "\n")
        widget.see("end")
        widget.configure(state="disabled")

    def _on_install(self) -> None:
        self._run_bg(lambda: run_install(load_config()), self._install_done)

    def _on_scan_python(self, target_var: tk.StringVar | None = None) -> None:
        if self._python_scan_active:
            return
        self._python_scan_active = True
        self._python_scan_target = target_var
        self._show_python_scan_progress()

        def work():
            def on_progress(current: int, total: int, message: str) -> None:
                self.root.after(
                    0,
                    lambda c=current, t=total, m=message: self._update_python_scan_progress(c, t, m),
                )

            return discover_python_installations(on_progress=on_progress)

        self._run_bg(work, self._python_scan_done)

    def _show_python_scan_progress(self) -> None:
        self._hide_python_scan_progress()
        dialog = self._dialog()
        dialog.title("Scanning for Python")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.geometry("440x130")
        self._python_scan_dialog = dialog

        tk.Label(
            dialog,
            text="Scanning for Python installations",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT_BOLD,
        ).pack(anchor="w", padx=16, pady=(16, 4))

        self._python_scan_status = tk.StringVar(value="Starting scan…")
        tk.Label(
            dialog,
            textvariable=self._python_scan_status,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
            wraplength=400,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        self._python_scan_bar = ttk.Progressbar(dialog, mode="determinate", maximum=100, length=400)
        self._python_scan_bar.pack(padx=16, pady=(0, 16))
        self._python_scan_bar["value"] = 0

    def _update_python_scan_progress(self, current: int, total: int, message: str) -> None:
        dialog = getattr(self, "_python_scan_dialog", None)
        if dialog is None:
            return
        try:
            if not dialog.winfo_exists():
                return
        except tk.TclError:
            return

        if message == "Collecting candidates":
            self._python_scan_status.set("Collecting Python locations…")
            self._python_scan_bar["value"] = 5
            return
        if message == "Done":
            self._python_scan_status.set("Finishing scan…")
            self._python_scan_bar["value"] = 100
            return

        safe_total = max(total, 1)
        pct = min(99, int(((current + 1) / safe_total) * 100))
        self._python_scan_bar["value"] = pct
        self._python_scan_status.set(f"Checking {message} ({current + 1}/{safe_total})…")

    def _hide_python_scan_progress(self) -> None:
        dialog = getattr(self, "_python_scan_dialog", None)
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.grab_release()
                    dialog.destroy()
            except tk.TclError:
                pass
        self._python_scan_dialog = None

    def _python_scan_done(self, result) -> None:
        self._python_scan_active = False
        self._hide_python_scan_progress()
        if self._is_bg_error(result):
            messagebox.showerror("Python scan failed", self._result_detail(result))
            return
        installations = result if isinstance(result, list) else []
        target_var = getattr(self, "_python_scan_target", None)
        self._show_python_scan_results(installations, target_var)

    def _show_python_scan_results(self, installations, target_var: tk.StringVar | None) -> None:
        if not installations:
            messagebox.showwarning("Python scan", format_python_scan_report([]))
            return

        dialog = self._dialog()
        dialog.title("Python installations")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("640x360")

        tk.Label(
            dialog,
            text="Select a Python to use for pip install and Hive commands.",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
            wraplength=600,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(16, 8))

        list_frame = tk.Frame(dialog, bg=COLORS["bg"])
        list_frame.pack(fill="both", expand=True, padx=16, pady=8)
        picker = tk.Listbox(
            list_frame,
            height=10,
            font=FONT,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            relief="flat",
            activestyle="dotbox",
        )
        picker.pack(side="left", fill="both", expand=True)
        scroll = tk.Scrollbar(list_frame, command=picker.yview)
        scroll.pack(side="right", fill="y")
        picker.configure(yscrollcommand=scroll.set)
        bind_mousewheel(scroll, target=picker)
        bind_mousewheel(list_frame, target=picker)
        bind_mousewheel(picker)

        default_index = 0
        supported = [i for i, inst in enumerate(installations) if inst.supported]
        if supported:
            default_index = supported[0]
        for index, inst in enumerate(installations):
            status = "OK" if inst.supported else "old"
            label = f"{status}  {inst.version}  —  {inst.command}"
            picker.insert("end", label)
        picker.selection_set(default_index)
        picker.activate(default_index)

        report = scrolledtext.ScrolledText(
            dialog,
            height=5,
            font=("Consolas", 9),
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        report.pack(fill="x", padx=16, pady=(0, 8))
        report.insert("end", format_python_scan_report(installations))
        report.configure(state="disabled")
        bind_mousewheel(report)

        actions = tk.Frame(dialog, bg=COLORS["bg"])
        actions.pack(fill="x", padx=16, pady=(0, 16))

        def apply_selection() -> None:
            selection = picker.curselection()
            if not selection:
                messagebox.showwarning("No selection", "Pick a Python installation.", parent=dialog)
                return
            inst = installations[selection[0]]
            if not inst.supported:
                if not messagebox.askyesno(
                    "Python too old",
                    f"Python {inst.version} is older than 3.10.\n\nUse it anyway?",
                    parent=dialog,
                ):
                    return
            if target_var is not None:
                target_var.set(inst.command)
            else:
                self.config.python_executable = inst.command
                save_config(self.config)
                self.setup = get_setup_status(self.config)
            dialog.destroy()
            if target_var is None and not self.config.onboarding_complete:
                self._show_onboarding()

        primary_button(actions, "Use selected", apply_selection)
        secondary_button(actions, "Close", dialog.destroy)

    def _is_bg_error(self, result) -> bool:
        """True only for _run_bg bare exception wrappers, not structured failure payloads."""
        if not isinstance(result, dict) or not result.get("error"):
            return False
        structured_keys = (
            "files_written",
            "handoff",
            "steps",
            "warnings",
            "mode",
            "promote",
            "recorded",
            "check",
            "skipped",
            "hints",
            "proposal_path",
            "accepted",
            "rejected",
            "findings",
            "issues",
            "detail",
            "warnings",
            "actions",
            "merged_bullets",
        )
        return not any(key in result for key in structured_keys)

    def _result_failed(self, result) -> bool:
        if isinstance(result, dict):
            return result.get("ok") is False or bool(result.get("error"))
        return not getattr(result, "ok", True)

    def _result_detail(self, result) -> str:
        if isinstance(result, dict):
            return str(result.get("error") or result.get("detail") or result)
        return str(getattr(result, "detail", result))

    def _install_done(self, result) -> None:
        detail = self._result_detail(result)
        if self._result_failed(result):
            messagebox.showerror("Install failed", detail)
        else:
            messagebox.showinfo("Install", detail)
        self.config = load_config()
        self.setup = get_setup_status(self.config)
        if self.config.onboarding_complete:
            self._show_dashboard()
        else:
            self._show_onboarding()

    def _active_linked_root(self) -> Path | None:
        if not self.config.active_project:
            return None
        return resolve_linked_project_root(Path(self.config.active_project))

    def _populate_ci_list(self, report: dict | None) -> None:
        if not hasattr(self, "ci_list"):
            return
        try:
            self.ci_list.delete(0, "end")
            if not report:
                return
            for step in report.get("steps", []):
                mark = "✓" if step.get("ok") else "✗"
                self.ci_list.insert("end", f"{mark}  {step.get('name')}: {step.get('detail')}")
        except tk.TclError:
            return

    def _queue_ci_check_log(self, report: dict, *, link: str | None = None) -> None:
        if self._is_bg_error(report):
            self._last_ci_report = None
            self._last_ci_link = None
            self._queue_home_log(self._result_detail(report))
            return
        self._last_ci_report = report
        link_n = normalize_project_path(link) if link else ""
        if not link_n:
            target = getattr(self, "_ci_check_target", None)
            link_n = (
                normalize_project_path(target) if target else self._active_link_key()
            ) or ""
        self._last_ci_link = link_n or None
        for step in report.get("steps", []):
            mark = "✓" if step.get("ok") else "✗"
            self._queue_home_log(f"  {mark}  {step.get('name')}: {step.get('detail')}")
        summary = "All checks passed." if report.get("ok") else "Some checks failed."
        self._queue_home_log(summary)
        repair = report.get("repair")
        if repair:
            self._queue_home_log(
                f"Repaired AGENTS.md — {repair.get('detail', 'updated Active feature')}."
            )
        for hint in report.get("hints", []):
            self._queue_home_log(f"Tip: {hint}")

    def _on_ci_check(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).", parent=self.root)
            return
        job_target = self._active_link_key() or normalize_project_path(str(root))
        self._ci_check_target = job_target
        self._start_home_action("Running ci-check…")
        # Stamp expected_link on the callback so overlapping jobs cannot overwrite
        # shared _ci_check_target and mis-attribute an older result.
        self._run_bg(
            lambda r=root: run_project_ci_check(r),
            lambda report, expected=job_target: self._ci_check_done(
                report, expected_link=expected
            ),
        )

    def _ci_check_done(self, report: dict, *, expected_link: str | None = None) -> None:
        expected_n = normalize_project_path(expected_link) if expected_link else ""
        if not expected_n:
            shared = getattr(self, "_ci_check_target", None)
            expected_n = normalize_project_path(shared) if shared else ""
        active_n = self._active_link_key()
        if expected_n and active_n and expected_n != active_n:
            self._remember_home_log_for_scope(
                expected_n,
                "Health check finished after switching profiles; discarded for the prior project.",
            )
            shared = getattr(self, "_ci_check_target", None)
            if shared and normalize_project_path(shared) == expected_n:
                self._ci_check_target = None
            return
        self._queue_ci_check_log(report, link=expected_n or None)
        shared = getattr(self, "_ci_check_target", None)
        if not shared or normalize_project_path(shared) == expected_n:
            self._ci_check_target = None
        if self._is_bg_error(report):
            messagebox.showerror("Health check", self._result_detail(report), parent=self.root)
        elif report.get("ok"):
            messagebox.showinfo("Health check", "All checks passed.", parent=self.root)
        else:
            messagebox.showwarning(
                "Health check",
                "Some checks failed — see Latest ci-check and Output below.",
                parent=self.root,
            )
        self._refresh_home_dashboard()

    def _on_wiring_audit_check(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        self._start_home_action("Checking wiring audit attestation…")
        self._run_bg(
            lambda r=root: run_wiring_audit_check(r),
            self._project_done_callback("Wiring audit check", self._wiring_audit_check_done),
        )

    def _wiring_audit_check_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if result.get("skipped"):
            self._queue_home_log(result.get("detail", "Wiring audit not enforced."))
            self._refresh_home_dashboard()
            return
        detail = result.get("detail", "ok")
        mark = "ok" if result.get("ok") else "failed"
        self._queue_home_log(f"Wiring audit: {mark} — {detail}")
        for hint in result.get("hints", []):
            self._queue_home_log(f"Tip: {hint}")
        self._refresh_home_dashboard()

    def _on_wiring_audit_record(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        dialog = self._dialog()
        dialog.title("Record wiring audit")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        tk.Label(
            dialog,
            text="Integration validation command (evidence):",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(anchor="w", padx=16, pady=(16, 4))
        evidence_var = tk.StringVar(value="pytest -q")
        entry = tk.Entry(dialog, textvariable=evidence_var, width=52, font=FONT)
        entry.pack(padx=16, pady=(0, 8))
        entry.focus_set()
        tk.Label(
            dialog,
            text="Complete tasks.md wiring audit checklist before recording.",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 12))

        def submit() -> None:
            evidence = evidence_var.get().strip()
            if not evidence:
                messagebox.showwarning("Evidence required", "Enter the validation command you ran.", parent=dialog)
                return
            dialog.destroy()
            self._start_home_action(f"Recording wiring audit (evidence: {evidence})…")
            self._run_bg(
                lambda r=root, e=evidence: run_wiring_audit_record(r, e),
                self._project_done_callback("Wiring audit record", self._wiring_audit_record_done),
            )

        btn_row = tk.Frame(dialog, bg=COLORS["bg"])
        btn_row.pack(fill="x", padx=16, pady=(0, 16))
        primary_button(btn_row, "Record", submit)
        secondary_button(btn_row, "Cancel", dialog.destroy)

    def _wiring_audit_record_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if result.get("skipped"):
            self._queue_home_log(result.get("detail", "Wiring audit not enforced."))
            self._refresh_home_dashboard()
            return
        if result.get("recorded"):
            self._queue_home_log(f"Wrote {result['recorded']}")
        if result.get("ok"):
            self._queue_home_log("Wiring audit attestation valid.")
        else:
            self._queue_home_log(self._result_detail(result))
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
        self._refresh_home_dashboard()

    def _set_pending_memory_candidates(self, root: Path, candidates: Path) -> None:
        self._pending_memory_candidates = candidates
        self._memory_work_root = root.resolve()
        self._memory_work_candidates_path = candidates
        link = self.config.active_project
        self._pending_memory_link = (
            normalize_project_path(link) if link else normalize_project_path(str(root))
        )

    def _clear_memory_work_context(self) -> None:
        self._pending_memory_candidates = None
        self._pending_memory_link = None
        self._memory_work_root = None
        self._memory_work_candidates_path = None

    def _pending_memory_for_root(self, root: Path) -> Path | None:
        if not self._pending_memory_candidates:
            return None
        active = (
            normalize_project_path(self.config.active_project)
            if self.config.active_project
            else normalize_project_path(str(root))
        )
        if self._pending_memory_link != active:
            return None
        return self._pending_memory_candidates

    def _memory_work_candidates(self) -> Path | None:
        work_root = getattr(self, "_memory_work_root", None)
        work_candidates = getattr(self, "_memory_work_candidates_path", None)
        if work_root and work_candidates:
            return work_candidates
        root = self._resolve_memory_work_root()
        if root is None:
            return None
        return self._pending_memory_for_root(root)

    def _resolve_memory_work_root(self) -> Path | None:
        work_root = getattr(self, "_memory_work_root", None)
        if work_root is not None:
            return work_root
        pending_link = getattr(self, "_pending_memory_link", None)
        pending_candidates = getattr(self, "_pending_memory_candidates", None)
        if pending_link and pending_candidates:
            root = resolve_linked_project_root(Path(pending_link))
            if root is not None:
                return root
        return self._active_linked_root()

    @staticmethod
    def _is_memory_propose_result(result: dict) -> bool:
        return isinstance(result.get("proposal_path"), str) and (
            "accepted" in result or "rejected" in result or result.get("all_rejected")
        )

    def _deliver_memory_propose_result(self, result: dict, *, stale: bool = False) -> None:
        if stale:
            self._queue_home_log(
                "Memory propose finished after dashboard refresh — showing result below.",
            )
        if not result.get("ok"):
            self._queue_home_log(self._result_detail(result))
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
            root = self._resolve_memory_work_root()
            if root and result.get("proposal_path"):
                if result.get("accepted"):
                    self._show_memory_proposal_preview(result, root=root, allow_apply=False)
                elif result.get("rejected"):
                    self._show_memory_rejection_preview(result, root=root)
            self._refresh_home_dashboard()
            return
        self._queue_home_log(f"Wrote proposal: {result.get('proposal_path')}")
        accepted = result.get("accepted") or []
        rejected = result.get("rejected") or []
        if rejected:
            self._queue_home_log(f"Rejected {len(rejected)} candidate(s) — see proposal file.")
        if result.get("noop"):
            self._queue_home_log("AGENTS.md unchanged — accepted bullets already present.")
            self._clear_memory_work_context()
            self._refresh_home_dashboard()
            return
        if result.get("applied"):
            if accepted:
                self._queue_home_log(f"Accepted {len(accepted)} candidate(s).")
            self._queue_home_log("Applied to AGENTS.md.")
            for item in result.get("routing") or []:
                arm = item.get("arm")
                reason = item.get("reason")
                if arm or reason:
                    self._queue_home_log(f"  route/{arm}: {reason}")
            self._clear_memory_work_context()
            self._refresh_home_dashboard()
            return
        root = self._resolve_memory_work_root()
        candidates = self._memory_work_candidates()
        if accepted and root and candidates:
            if stale:
                self._queue_home_log(
                    "Memory promotion finished after dashboard refresh — "
                    "check AGENTS.md or re-run Promote memory if needed.",
                )
                self._refresh_home_dashboard()
                return
            # Autonomous path: apply without modal preview (CLI/CL parity).
            # Defer accepted-count logging until apply_done confirms outcome.
            self._start_home_action(f"Running agents-apply on {candidates.name}…")
            generation = getattr(self, "_bg_generation", 0)
            self._run_bg(
                lambda r=root, c=candidates, g=generation, p=result: self._run_memory_apply_if_current(
                    r, c, g, prior=p
                ),
                self._project_done_callback("Memory apply", self._agents_apply_done),
            )
            return
        if accepted:
            self._queue_home_log(f"Accepted {len(accepted)} candidate(s).")
        self._refresh_home_dashboard()

    def _run_memory_apply_if_current(
        self,
        root: Path,
        candidates: Path,
        generation: int,
        *,
        prior: dict | None = None,
    ) -> dict:
        if generation != self._bg_generation:
            return {
                "ok": False,
                "error": "Memory apply cancelled — project or dashboard changed.",
                "cancelled": True,
            }
        if prior and prior.get("accepted"):
            return run_agents_memory_finalize_apply(root, prior)
        return run_agents_memory_apply(root, candidates)

    def _open_project_file(self, root: Path, rel_path: str) -> None:
        project_root = root.resolve()
        target = (project_root / rel_path).resolve()
        try:
            target.relative_to(project_root)
        except ValueError:
            messagebox.showwarning(
                "Invalid path",
                "The proposal file must stay inside the linked project.",
                parent=self.root,
            )
            return
        if not target.is_file():
            messagebox.showwarning("File not found", f"Could not find:\n{target}", parent=self.root)
            return
        if sys.platform == "win32":
            try:
                os.startfile(target)  # noqa: S606
                return
            except OSError:
                open_path_in_explorer(target.parent)
                messagebox.showinfo(
                    "Open proposal file",
                    "No app is associated with .md files, so the containing folder was opened instead:\n"
                    f"{target.parent}",
                    parent=self.root,
                )
                return
        open_path_in_explorer(target)

    def _format_memory_proposal_preview(self, result: dict) -> str:
        lines: list[str] = []
        accepted = result.get("accepted") or []
        if accepted:
            lines.extend(["Proposed additions", ""])
            for bullet in accepted:
                lines.append(f"- {bullet}")
            lines.append("")
        before = (result.get("current_facts") or "").strip()
        lines.extend(["Current memory (Durable Workspace Facts)", ""])
        lines.append(before if before else "(section missing or empty)")
        lines.append("")
        after = (result.get("after_section") or "").strip()
        lines.extend(["After apply", ""])
        lines.append(after if after else before or "(unchanged)")
        lines.append("")
        rejected = result.get("rejected") or []
        if rejected:
            lines.extend([f"Rejected ({len(rejected)})", ""])
            for item in rejected:
                if isinstance(item, dict):
                    candidate = item.get("candidate", "")
                    reason = item.get("reason", "")
                else:
                    candidate, reason = item
                lines.append(f"- {candidate}")
                if reason:
                    lines.append(f"  Reason: {reason}")
            lines.append("")
        spec_actions = result.get("spec_actions") or []
        if spec_actions:
            lines.extend(["Spec Kit actions required", ""])
            for action in spec_actions:
                lines.append(f"- {action}")
            lines.append("")
        proposal = result.get("proposal_path")
        if proposal:
            lines.append(f"Full proposal file: {proposal}")
        return "\n".join(lines).rstrip() + "\n"

    def _show_memory_proposal_preview(
        self, result: dict, *, root: Path, allow_apply: bool = True
    ) -> bool:
        """Show before/after preview; return True when user chooses Apply."""
        accepted = result.get("accepted") or []
        if not accepted:
            return False

        dialog = self._dialog()
        dialog.title("Memory proposal preview" if allow_apply else "Apply failed — review proposal")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("620x520")
        dialog.minsize(520, 420)

        body = tk.Frame(dialog, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(
            body,
            text=(
                "Review what would change in AGENTS.md before applying. "
                "Behavioral requirements belong in spec.md, not memory."
            ),
            wraplength=560,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", pady=(0, 8))

        proposal_rel = result.get("proposal_path")
        if proposal_rel:
            tk.Label(
                body,
                text=f"Proposal: {proposal_rel}",
                bg=COLORS["bg"],
                fg=COLORS["muted"],
                font=FONT_SUBTITLE,
                wraplength=560,
                justify="left",
            ).pack(anchor="w", pady=(0, 8))

        preview = scrolledtext.ScrolledText(
            body,
            height=18,
            font=("Consolas", 9),
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        preview.pack(fill="both", expand=True, pady=(0, 12))
        preview.insert("1.0", self._format_memory_proposal_preview(result))
        preview.configure(state="disabled")
        bind_mousewheel(preview)

        apply_choice = {"value": False}

        def choose_apply() -> None:
            apply_choice["value"] = True
            dialog.destroy()

        btn_row = tk.Frame(dialog, bg=COLORS["bg"])
        btn_row.pack(side="bottom", fill="x", padx=16, pady=(0, 16))
        if allow_apply:
            primary_button(
                btn_row,
                f"Apply {len(accepted)} bullet(s) to AGENTS.md",
                choose_apply,
                tooltip="Merge accepted operational bullets into Durable Workspace Facts.",
            )
        if proposal_rel:
            secondary_button(
                btn_row,
                "Open proposal file",
                lambda: self._open_project_file(root, proposal_rel),
                tooltip="Open the saved proposal markdown in your default editor.",
            )
        secondary_button(
            btn_row,
            "Close" if allow_apply else "Close",
            dialog.destroy,
            tooltip="Close without changing AGENTS.md." if allow_apply else "Return without retrying apply.",
        )

        dialog.wait_window()
        return apply_choice["value"]

    def _show_memory_rejection_preview(self, result: dict, *, root: Path) -> None:
        """Show why every candidate was rejected (no apply path)."""
        dialog = self._dialog()
        dialog.title("Memory promotion rejected")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("620x520")
        dialog.minsize(520, 420)

        body = tk.Frame(dialog, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(
            body,
            text=(
                "Every candidate was rejected. Nothing will be written to AGENTS.md. "
                "Fix the candidates file or update spec.md for behavioral requirements."
            ),
            wraplength=560,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", pady=(0, 8))

        proposal_rel = result.get("proposal_path")
        if proposal_rel:
            tk.Label(
                body,
                text=f"Proposal: {proposal_rel}",
                bg=COLORS["bg"],
                fg=COLORS["muted"],
                font=FONT_SUBTITLE,
                wraplength=560,
                justify="left",
            ).pack(anchor="w", pady=(0, 8))

        preview = scrolledtext.ScrolledText(
            body,
            height=18,
            font=("Consolas", 9),
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        preview.pack(fill="both", expand=True, pady=(0, 12))
        preview.insert("1.0", self._format_memory_proposal_preview(result))
        preview.configure(state="disabled")
        bind_mousewheel(preview)

        btn_row = tk.Frame(dialog, bg=COLORS["bg"])
        btn_row.pack(side="bottom", fill="x", padx=16, pady=(0, 16))
        if proposal_rel:
            secondary_button(
                btn_row,
                "Open proposal file",
                lambda: self._open_project_file(root, proposal_rel),
                tooltip="Open the saved rejection report in your default editor.",
            )
        secondary_button(btn_row, "Close", dialog.destroy, tooltip="Return without changing AGENTS.md.")
        dialog.wait_window()

    def _on_agents_propose(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        default = find_staged_candidates(root)
        selected = filedialog.askopenfilename(
            title="Select CL candidates file",
            initialdir=memory_candidates_picker_dir(root, default),
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not selected:
            return
        candidates = Path(selected)
        if not candidates_path_in_project(root, candidates):
            messagebox.showerror(
                "Invalid candidates file",
                "Select a candidates file inside the linked project (docs/proposals/).",
                parent=self.root,
            )
            return
        self._set_pending_memory_candidates(root, candidates)
        self._start_home_action(f"Running agents-propose --apply on {candidates.name}…")
        self._run_bg(
            lambda r=root, c=candidates: run_agents_memory_propose(r, c, apply=True),
            self._project_done_callback("Memory promotion", self._agents_propose_done),
        )

    def _on_agents_apply(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        default = self._pending_memory_for_root(root) or find_staged_candidates(root)
        selected = filedialog.askopenfilename(
            title="Select CL candidates file to apply",
            initialdir=memory_candidates_picker_dir(root, default),
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if not selected:
            return
        candidates = Path(selected)
        if not candidates_path_in_project(root, candidates):
            messagebox.showerror(
                "Invalid candidates file",
                "Select a candidates file inside the linked project (docs/proposals/).",
                parent=self.root,
            )
            return
        self._set_pending_memory_candidates(root, candidates)
        self._start_home_action(f"Applying memory from {candidates.name}…")
        self._run_bg(
            lambda r=root, c=candidates: run_agents_memory_propose(r, c, apply=True),
            self._project_done_callback("Memory apply", self._agents_propose_done),
        )

    def _agents_apply_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if result.get("cancelled"):
            self._queue_home_log(self._result_detail(result))
            self._clear_memory_work_context()
            self._refresh_home_dashboard()
            return
        if not result.get("ok"):
            self._queue_home_log(self._result_detail(result))
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
            root = self._resolve_memory_work_root()
            if root and result.get("proposal_path"):
                if result.get("accepted"):
                    self._show_memory_proposal_preview(result, root=root, allow_apply=False)
                elif result.get("rejected"):
                    self._show_memory_rejection_preview(result, root=root)
            self._refresh_home_dashboard()
            return
        self._queue_home_log(f"Proposal: {result.get('proposal_path')}")
        accepted = result.get("accepted") or []
        rejected = result.get("rejected") or []
        if rejected:
            self._queue_home_log(f"Rejected {len(rejected)} candidate(s) — see proposal file.")
        if result.get("noop"):
            self._queue_home_log("AGENTS.md unchanged — accepted bullets already present.")
        elif result.get("applied"):
            if accepted:
                self._queue_home_log(f"Accepted {len(accepted)} candidate(s).")
            self._queue_home_log("AGENTS.md updated.")
            for item in result.get("routing") or []:
                arm = item.get("arm")
                reason = item.get("reason")
                if arm or reason:
                    self._queue_home_log(f"  route/{arm}: {reason}")
        self._clear_memory_work_context()
        self._refresh_home_dashboard()

    def _agents_propose_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        self._deliver_memory_propose_result(result)

    def _on_unified_verify(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        self._start_home_action("Verifying upstream pins and vendored overlays…")
        self._run_bg(
            lambda r=root: run_unified_verify(r),
            self._project_done_callback("Vendor verification", self._unified_verify_done),
        )

    def _unified_verify_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if result.get("ok"):
            self._queue_home_log("Vendor pins and overlays OK.")
        else:
            self._queue_home_log(self._result_detail(result))
            for issue in result.get("issues") or []:
                self._queue_home_log(f"  issue: {issue}")
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
        pins_match = result.get("pins_match")
        if pins_match is not None:
            self._queue_home_log(f"Pins match packaged manifest: {pins_match}")
        self._refresh_home_dashboard()

    def _on_legacy_deployment_scan(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        self._start_home_action("Scanning for legacy deployment traces…")
        self._run_bg(
            lambda r=root: run_legacy_deployment_scan(r),
            self._project_done_callback("Legacy deployment scan", self._legacy_deployment_scan_done),
        )

    def _legacy_deployment_scan_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        self._queue_home_log(result.get("detail", "Scan complete."))
        for finding in result.get("findings") or []:
            severity = finding.get("severity", "info")
            prefix = "WARN" if severity == "warn" else "info"
            self._queue_home_log(f"  [{prefix}] {finding.get('detail')}")
            repair = finding.get("repair")
            if repair:
                self._queue_home_log(f"    repair: {repair}")
        self._refresh_home_dashboard()

    def _on_cl_migrate(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        remove_plugin = messagebox.askyesno(
            "Remove marketplace plugin?",
            "Also remove the IDE Continual Learning plugin from this project?\n\n"
            "Choose Yes to avoid dual CL hooks (recommended after Deploy agent handoff).\n"
            "Choose No to merge AGENTS.md data only.",
            parent=self.root,
        )
        self._start_home_action("Migrating marketplace Continual Learning data to Hive format…")
        self._run_bg(
            lambda r=root, rm=remove_plugin: run_cl_migrate(r, remove_marketplace_plugin=rm),
            self._project_done_callback("Continual Learning migration", self._cl_migrate_done),
        )

    def _cl_migrate_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if not result.get("ok"):
            self._queue_home_log(self._result_detail(result))
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
            for warning in result.get("warnings", []):
                self._queue_home_log(f"Warning: {warning}")
            self._refresh_home_dashboard()
            return
        for action in result.get("actions") or []:
            self._queue_home_log(f"  {action}")
        for warning in result.get("warnings", []):
            self._queue_home_log(f"Warning: {warning}")
        merged = result.get("merged_bullets", 0)
        if merged:
            self._queue_home_log(f"Merged {merged} bullet(s) into ## Durable Workspace Facts.")
        if result.get("removed_marketplace_plugin"):
            self._queue_home_log("Removed marketplace continual-learning plugin from project.")
        if result.get("cl_source"):
            self._queue_home_log(f"Set cl_source={result['cl_source']} in .hive/project.json.")
        if result.get("dry_run"):
            self._queue_home_log("CL migration dry run complete.")
        else:
            self._queue_home_log("CL migration complete.")
        self._refresh_home_dashboard()

    def _on_map_sync(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        self._start_home_action("Syncing impact maps…")
        self._run_bg(
            lambda r=root: run_project_map_sync(r),
            self._project_done_callback("Impact map sync", self._map_sync_done),
        )

    def _map_sync_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if result.get("ok") is False:
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        added = len(result.get("project_added", [])) + len(result.get("test_added", []))
        updated = len(result.get("project_updated", [])) + len(result.get("test_updated", []))
        if added or updated:
            self._queue_home_log(f"Impact maps synced: {added} added, {updated} updated.")
        else:
            self._queue_home_log("Impact maps already up to date.")
        self._refresh_home_dashboard()

    def _controls_bug_hunt_iterations(self) -> int | None:
        from hive_planner.bug_hunt import (
            MAX_ITERATIONS,
            MIN_ITERATIONS,
            BugHuntError,
            parse_iterations,
        )

        raw = str(self.controls_bug_iterations.get() if hasattr(self, "controls_bug_iterations") else "").strip()
        try:
            return parse_iterations(raw)
        except BugHuntError as exc:
            detail = str(exc).replace("iterations", "the fix ceiling")
            messagebox.showwarning(
                "Fix ceiling",
                f"{detail}. Enter a whole number from {MIN_ITERATIONS} to {MAX_ITERATIONS}.",
            )
            return None

    def _controls_bug_hunt_pause(self) -> int | None:
        from hive_planner.bug_hunt import BugHuntError, parse_pause_seconds

        raw = str(self.controls_bug_pause.get() if hasattr(self, "controls_bug_pause") else "").strip()
        try:
            return parse_pause_seconds(raw)
        except BugHuntError as exc:
            messagebox.showwarning(
                "Pause seconds",
                f"Pause seconds: {exc}. The box starts at 10, and clearing it still means 10. Enter 0 to skip the wait.",
            )
            return None

    def _on_bug_hunt_install(self) -> None:
        if not self.config.active_project:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        link = Path(self.config.active_project)
        iterations = self._controls_bug_hunt_iterations()
        if iterations is None:
            return
        pause = self._controls_bug_hunt_pause()
        if pause is None:
            return
        self._start_home_action("Installing bug-hunt chat trigger…")
        self._run_bg(
            lambda r=link, n=iterations, p=pause: run_project_bug_hunt_install(
                r, iterations=n, pause_seconds=p
            ),
            self._project_done_callback("Bug-hunt install", self._bind_controls_writer(self._bug_hunt_install_done)),
        )

    def _bug_hunt_install_done(self, result: dict, inst: dict | None = None) -> None:
        if self._is_bg_error(result) or result.get("ok") is not True:
            self._controls_action_failed(result, inst)
            return
        count = len(result.get("files_written") or [])
        iterations = result.get("iterations", 50)
        pause = result.get("pause_seconds", 10)
        pause_note = "no wait" if pause == 0 else f"{pause}s pause"
        files_note = f"{count} file(s)" if count else "already current"
        message = (
            f"Bug hunt enabled ({files_note}, {iterations} committed fixes, {pause_note}). "
            "In any IDE chat on this project, say bug hunt — or hunt for bugs / start a bug hunt."
        )
        self._queue_home_log(message)
        self._write_block_last(message, inst)
        self._refresh_home_dashboard()

    def _on_agnostic_loop_install(self) -> None:
        if not self.config.active_project:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        link = Path(self.config.active_project)
        self._start_home_action("Installing hive-loop-kit…")
        self._run_bg(
            lambda r=link: run_project_agnostic_loop_install(r),
            self._project_done_callback("Agnostic-loop install", self._bind_controls_writer(self._agnostic_loop_install_done)),
        )

    def _agnostic_loop_install_done(self, result: dict, inst: dict | None = None) -> None:
        if self._is_bg_error(result) or result.get("ok") is not True:
            self._controls_action_failed(result, inst)
            return
        count = len(result.get("files_written") or [])
        message = (
            f"Agnostic loop enabled ({count} file(s)). "
            "Use Controls → Agnostic loop, or say agnostic loop / hive loop kit in the IDE chat."
        )
        self._queue_home_log(message)
        self._write_block_last(message, inst)
        self._refresh_home_dashboard()

    def _codespec_controls_instance(self) -> dict | None:
        for inst in getattr(self, "_controls_instances", None) or []:
            try:
                name = self.normalize_controls_loop(str(inst["loop"].get()))
            except (tk.TclError, KeyError, AttributeError):
                continue
            if name == "CodeSpec":
                return inst
        return None

    def _prepare_codespec_block_for_enable(self, inst: dict) -> None:
        """Select CodeSpec, keep the pack, fold settings, then Enable. Compact does not write."""
        try:
            inst["loop"].set("CodeSpec")
        except (tk.TclError, KeyError, AttributeError):
            return
        inst["_loop_last"] = "CodeSpec"
        self._on_controls_instance_loop_changed(inst)
        try:
            inst["command"].set("Enable")
        except (tk.TclError, KeyError, AttributeError):
            pass
        self._refresh_controls_choice_tips(inst)
        self._set_controls_instance_collapsed(inst, True)

    def _on_codespec_install_active_cursor(self) -> None:
        found = detect_active_cursor_project(hive_active=self.config.active_project)
        if found is None or not found.exists:
            messagebox.showwarning(
                "No IDE project",
                "Could not find an IDE window or a recent workspace to install CodeSpec on.",
            )
            return
        target = Path(found.path)
        self.config.add_recent_project(target)
        save_config(self.config)
        prepare_linked_project_root(target, repair_agents=True)
        self._sync_controls_for_active()
        inst = self._codespec_controls_instance()
        if inst is None:
            inst = self._new_controls_instance_vars()
            if getattr(self, "_controls_instances", None) is None:
                self._controls_instances = []
            self._controls_instances.append(inst)
            if getattr(self, "_controls_instances_host", None) is not None:
                self._mount_controls_instance(inst)
        self._prepare_codespec_block_for_enable(inst)
        self._on_controls_instance_run(inst)

    def _on_implementation_loop_install(self, *, from_controls: bool = False) -> None:
        if not self.config.active_project:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        from hive_planner.implementation_loop import PACK_1, PACK_4

        if from_controls and hasattr(self, "controls_impl_pack"):
            pack = str(self.controls_impl_pack.get() or "").strip()
        else:
            pack = simpledialog.askstring(
                "Implementation loop pack",
                f"Pack ({PACK_1} or {PACK_4}):",
                parent=self.root,
            )
            if not pack:
                return
            pack = pack.strip()
        if pack not in (PACK_1, PACK_4):
            messagebox.showwarning("Invalid pack", f"Use {PACK_1} or {PACK_4}.")
            return
        link = Path(self.config.active_project)
        peek = peek_implementation_loop_pack(link)
        if peek.get("ok") is not True:
            messagebox.showwarning("No project", peek.get("error") or "Could not resolve the linked project.")
            return
        existing = peek.get("pack")
        force_pack = False
        if existing and existing != pack:
            if not messagebox.askyesno(
                "Replace pack",
                f"This project already has {existing}. Replace it with {pack}?",
                parent=self.root,
            ):
                return
            force_pack = True
        self._start_home_action(f"Installing CodeSpec ({pack})…")
        self._run_bg(
            lambda r=link, p=pack, f=force_pack: run_project_implementation_loop_install(r, p, force_pack=f),
            self._project_done_callback("Implementation loop install", self._bind_controls_writer(self._implementation_loop_install_done)),
        )

    def _implementation_loop_install_done(self, result: dict, inst: dict | None = None) -> None:
        if self._is_bg_error(result) or result.get("ok") is not True:
            self._controls_action_failed(result, inst)
            return
        count = len(result.get("files_written") or [])
        pack = result.get("pack", "")
        message = (
            f"CodeSpec enabled ({pack}, {count} file(s)). "
            "Use Controls → CodeSpec, or say code spec in the IDE chat."
        )
        self._queue_home_log(message)
        self._write_block_last(message, inst)
        self._refresh_home_dashboard()
        self._refresh_all_codespec_steps()

    def _codespec_project_root(self) -> Path | None:
        """Folder the step list reads. Same folder Run uses when the link is a workspace file."""
        raw = getattr(getattr(self, "config", None), "active_project", None)
        if not raw:
            return None
        from hive_planner.launcher.service import linked_install_directory

        target, error = linked_install_directory(Path(raw))
        if error or target is None:
            return None
        return target

    def _refresh_all_codespec_steps(self, failed_step: str | None = None) -> None:
        for inst in getattr(self, "_controls_instances", None) or []:
            self._refresh_codespec_steps(inst, failed_step=failed_step)

    def _refresh_codespec_steps(self, inst: dict, failed_step: str | None = None) -> None:
        """Show this pack's step order, and mark the step that is running or stopped."""
        from hive_planner.implementation_loop import codespec_progress_text

        label = inst.get("steps_label")
        variable = inst.get("steps")
        if label is None or variable is None:
            return
        try:
            loop_name = str(inst["loop"].get())
        except (tk.TclError, KeyError, AttributeError):
            return
        try:
            if loop_name != "CodeSpec":
                label.pack_forget()
                return
        except tk.TclError:
            return
        try:
            pack_hint = str(inst["impl_pack"].get() or "")
        except (tk.TclError, KeyError, AttributeError):
            pack_hint = ""
        variable.set(
            codespec_progress_text(
                self._codespec_project_root(),
                pack_hint,
                failed_step=failed_step,
            )
        )
        try:
            if label.winfo_ismapped():
                return
            settings = inst.get("settings")
            if settings is not None and int(settings.winfo_ismapped()):
                label.pack(anchor="w", fill="x", padx=12, pady=(4, 4), before=settings)
            else:
                label.pack(anchor="w", fill="x", padx=12, pady=(4, 4))
        except tk.TclError:
            return

    def _codespec_pack_hint(self, inst: dict | None = None) -> str:
        source = inst if inst is not None else None
        variable = None
        if source is not None:
            variable = source.get("impl_pack")
        elif hasattr(self, "controls_impl_pack"):
            variable = self.controls_impl_pack
        if variable is None:
            return ""
        try:
            return str(variable.get() or "")
        except (tk.TclError, AttributeError):
            return ""

    def _codespec_failed_step(self, result: dict, inst: dict | None = None) -> str | None:
        from hive_planner.implementation_loop import codespec_active_pack, codespec_gate_step

        if result.get("ok") is True and not result.get("error") and str(result.get("blocked_reason") or "") not in {
            "fail",
            "needs-sign-off",
        }:
            return None
        pack_hint = self._codespec_pack_hint(inst)
        pack = codespec_active_pack(self._codespec_project_root(), pack_hint)
        return codespec_gate_step(pack, str(result.get("action") or ""), str(result.get("role") or ""))

    def _codespec_inferred_role(self, action: str) -> str:
        from hive_planner.implementation_loop import codespec_role_for

        pack_hint = ""
        if hasattr(self, "controls_impl_pack"):
            try:
                pack_hint = str(self.controls_impl_pack.get() or "")
            except tk.TclError:
                pack_hint = ""
        return codespec_role_for(self._codespec_project_root(), pack_hint, action)

    def _require_active_link(self) -> Path | None:
        if not self.config.active_project:
            messagebox.showwarning("No project", "Link a workspace first.")
            return None
        return Path(self.config.active_project)

    def _ask_loop_feature(self) -> str | None:
        initial = self._active_feature_label()
        if initial == "—":
            initial = ""
        value = simpledialog.askstring(
            "Implementation loop feature",
            "Feature id (leave blank to use AGENTS.md Active feature):",
            initialvalue=initial,
            parent=self.root,
        )
        if value is None:
            return None
        return value.strip()

    def _format_loop_gate(self, result: dict) -> str:
        parts: list[str] = []
        if "ready" in result:
            parts.append(f"ready={result.get('ready')}")
        for key in (
            "ok",
            "action",
            "feature",
            "task",
            "current_task",
            "role",
            "next_role",
            "round_trips",
            "blocked_reason",
            "commit",
            "pr_url",
            "pack",
            "state_status",
        ):
            val = result.get(key)
            if val not in (None, "", []):
                parts.append(f"{key}={val}")
        missing = result.get("missing") or []
        if missing:
            parts.append("missing=" + ", ".join(str(item) for item in missing))
        dirty = result.get("dirty") or []
        if dirty:
            parts.append("dirty=" + ", ".join(str(item) for item in dirty))
        for key in ("feature_scope", "related_dirty", "unrelated_dirty"):
            values = result.get(key) or []
            if values:
                parts.append(key + "=" + ", ".join(str(item) for item in values))
        for key in ("dirty_confidence", "dirty_confidence_tier", "dirty_auto_start"):
            if key in result:
                parts.append(f"{key}={result.get(key)}")
        reasons = result.get("dirty_confidence_reasons") or []
        if reasons:
            parts.append("dirty_confidence_reasons=" + ", ".join(str(item) for item in reasons))
        err = result.get("error")
        if err and result.get("blocked_reason") != err:
            parts.append(str(err))
        detail = result.get("detail")
        if detail and detail != err:
            parts.append(str(detail))
        if parts:
            return "CodeSpec: " + "; ".join(parts)
        return "CodeSpec: " + str(result)

    def _bind_controls_writer(self, writer):
        """Run a result writer against the block that started the command."""
        inst = getattr(self, "_controls_result_instance", None)
        return lambda result, bound=inst: writer(result, bound)

    def _write_block_last(self, line: str, inst: dict | None = None) -> None:
        wrote_block = False
        if inst is not None:
            last = inst.get("last")
            if last is not None:
                try:
                    last.set(line)
                    wrote_block = True
                except tk.TclError:
                    wrote_block = False
        if not wrote_block:
            self._set_controls_last(line)

    def _set_controls_last(self, text: str) -> None:
        if hasattr(self, "controls_last"):
            self.controls_last.set(text)
        target = getattr(self, "_controls_result_target", None)
        if target is not None:
            try:
                target.set(text)
            except tk.TclError:
                pass

    def _controls_action_failed(self, result, inst: dict | None = None) -> None:
        line = self._result_detail(result)
        self._queue_home_log(line)
        self._write_block_last(line, inst)
        self._refresh_home_dashboard()

    def _finish_loop_gate(self, result: dict, inst: dict | None = None) -> None:
        if inst is None:
            self._log_loop_gate(result)
            return
        self._log_loop_gate(result, inst)

    def _loop_gate_for_current_block(self):
        """Keep the step mark on the block that started the command."""
        inst = getattr(self, "_controls_result_instance", None)
        return lambda result, bound=inst: self._log_loop_gate(result, bound)

    def _log_loop_gate(self, result: dict, inst: dict | None = None) -> None:
        line = self._format_loop_gate(result) if isinstance(result, dict) else self._result_detail(result)
        self._queue_home_log(line)
        self._write_block_last(line, inst)
        self._refresh_home_dashboard()
        failed = self._codespec_failed_step(result, inst) if isinstance(result, dict) else None
        if inst is None:
            self._refresh_all_codespec_steps(failed_step=failed)
            return
        self._refresh_codespec_steps(inst, failed_step=failed)
        for other in getattr(self, "_controls_instances", None) or []:
            if other is not inst:
                self._refresh_codespec_steps(other)

    def _controls_feature_value(self) -> str:
        if hasattr(self, "controls_impl_feature"):
            return str(self.controls_impl_feature.get() or "").strip()
        return ""

    def _on_implementation_loop_status(self, *, from_controls: bool = False) -> None:
        link = self._require_active_link()
        if link is None:
            return
        if from_controls:
            feature = self._controls_feature_value()
        else:
            feature = self._ask_loop_feature()
            if feature is None:
                return
        self._start_home_action("Checking CodeSpec status…")
        self._run_bg(
            lambda r=link, f=feature: run_project_implementation_loop_status(r, f or None),
            self._project_done_callback("Implementation loop status", self._loop_gate_for_current_block()),
        )

    def _on_implementation_loop_start(self, *, from_controls: bool = False) -> None:
        link = self._require_active_link()
        if link is None:
            return
        if from_controls:
            feature = self._controls_feature_value()
            allow_dirty = bool(self.controls_impl_allow_dirty.get()) if hasattr(self, "controls_impl_allow_dirty") else False
            force_feature = bool(self.controls_impl_force_feature.get()) if hasattr(self, "controls_impl_force_feature") else False
            allow_overlap = bool(self.controls_impl_allow_overlap.get()) if hasattr(self, "controls_impl_allow_overlap") else False
        else:
            feature = self._ask_loop_feature()
            if feature is None:
                return
            allow_dirty = False
            force_feature = False
            allow_overlap = False
        self._run_loop_start(
            link,
            feature,
            allow_dirty=allow_dirty,
            force_feature=force_feature,
            allow_overlap=allow_overlap,
        )

    def _run_loop_start(
        self,
        link: Path,
        feature: str,
        *,
        allow_dirty: bool,
        force_feature: bool,
        allow_overlap: bool = False,
        controls_instance: dict | None = None,
    ) -> None:
        if controls_instance is None:
            controls_instance = getattr(self, "_controls_result_instance", None)
        ctx = {
            "link": link,
            "feature": feature,
            "allow_dirty": allow_dirty,
            "force_feature": force_feature,
            "allow_overlap": allow_overlap,
            "controls_instance": controls_instance,
        }
        self._loop_start_ctx = ctx
        self._start_home_action("Starting CodeSpec…")
        self._run_bg(
            lambda r=link, f=feature, d=allow_dirty, ff=force_feature, ov=allow_overlap: run_project_implementation_loop_start(
                r,
                f or None,
                allow_dirty=d,
                force_feature=ff,
                allow_overlap=ov,
            ),
            self._project_done_callback(
                "Implementation loop start",
                lambda result, bound=ctx: self._implementation_loop_start_done(result, bound),
            ),
        )

    def _implementation_loop_start_done(self, result: dict, ctx: dict | None = None) -> None:
        if ctx is None:
            ctx = getattr(self, "_loop_start_ctx", None) or {}
        if self._is_bg_error(result) or result.get("ok") is not True:
            err = str(result.get("error") or result.get("blocked_reason") or "")
            if (
                ("unrelated dirty" in err or "low-confidence dirty" in err)
                and not ctx.get("allow_dirty")
            ):
                dirty = result.get("unrelated_dirty") or result.get("dirty") or []
                related = result.get("related_dirty") or []
                extra = ""
                if related:
                    extra += "\n\nFeature-scoped dirty files:\n" + "\n".join(
                        str(path) for path in related[:12]
                    )
                    if len(related) > 12:
                        extra += f"\n(+{len(related) - 12} more)"
                if dirty:
                    listed = "\n".join(str(path) for path in dirty[:12])
                    if len(dirty) > 12:
                        listed += f"\n(+{len(dirty) - 12} more)"
                    extra += f"\n\nOther dirty files:\n{listed}"
                if messagebox.askyesno(
                    "Unrelated dirty files",
                    "Unrelated dirty paths block start. Continue anyway (same as --allow-dirty)?"
                    + extra,
                    parent=self.root,
                ):
                    link = ctx.get("link")
                    if link is not None:
                        self._run_loop_start(
                            link,
                            ctx.get("feature") or "",
                            allow_dirty=True,
                            force_feature=bool(ctx.get("force_feature")),
                            allow_overlap=bool(ctx.get("allow_overlap")),
                            controls_instance=ctx.get("controls_instance"),
                        )
                        return
            if ("loop is blocked" in err or "loop is running for" in err) and not ctx.get("force_feature"):
                if messagebox.askyesno(
                    "Force start",
                    "The loop is blocked or already running for another feature. Force start (same as --force-feature)?",
                    parent=self.root,
                ):
                    link = ctx.get("link")
                    if link is not None:
                        self._run_loop_start(
                            link,
                            ctx.get("feature") or "",
                            allow_dirty=bool(ctx.get("allow_dirty")),
                            force_feature=True,
                            allow_overlap=bool(ctx.get("allow_overlap")),
                            controls_instance=ctx.get("controls_instance"),
                        )
                        return
            self._finish_loop_gate(result, ctx.get("controls_instance"))
            return
        self._finish_loop_gate(result, ctx.get("controls_instance"))

    def _on_implementation_loop_handoff(self, *, from_controls: bool = False) -> None:
        link = self._require_active_link()
        if link is None:
            return
        role = self._codespec_inferred_role("handoff")
        continue_after_cap = False
        if from_controls and hasattr(self, "controls_impl_continue_cap"):
            try:
                continue_after_cap = bool(self.controls_impl_continue_cap.get())
            except tk.TclError:
                continue_after_cap = False
        self._run_loop_handoff(link, role, continue_after_cap=continue_after_cap)

    def _run_loop_handoff(
        self,
        link: Path,
        role: str,
        *,
        continue_after_cap: bool,
        controls_instance: dict | None = None,
    ) -> None:
        if controls_instance is None:
            controls_instance = getattr(self, "_controls_result_instance", None)
        ctx = {
            "link": link,
            "role": role,
            "continue_after_cap": continue_after_cap,
            "controls_instance": controls_instance,
        }
        self._loop_handoff_ctx = ctx
        self._start_home_action(f"Writing CodeSpec handoff ({role})…")
        self._run_bg(
            lambda r=link, n=role, c=continue_after_cap: run_project_implementation_loop_handoff(
                r,
                n,
                continue_after_cap=c,
            ),
            self._project_done_callback(
                "Implementation loop handoff",
                lambda result, bound=ctx: self._implementation_loop_handoff_done(result, bound),
            ),
        )

    def _implementation_loop_handoff_done(self, result: dict, ctx: dict | None = None) -> None:
        if ctx is None:
            ctx = getattr(self, "_loop_handoff_ctx", None) or {}
        if self._is_bg_error(result) or result.get("ok") is not True:
            err = str(result.get("error") or result.get("blocked_reason") or "")
            if "continue-after-cap" in err and not ctx.get("continue_after_cap"):
                if messagebox.askyesno(
                    "Round-trip cap",
                    "This slice has 10 round trips. Continue anyway (same as --continue-after-cap)?",
                    parent=self.root,
                ):
                    link = ctx.get("link")
                    role = ctx.get("role")
                    if link is not None and role:
                        self._run_loop_handoff(
                            link,
                            role,
                            continue_after_cap=True,
                            controls_instance=ctx.get("controls_instance"),
                        )
                        return
            self._finish_loop_gate(result, ctx.get("controls_instance"))
            return
        self._finish_loop_gate(result, ctx.get("controls_instance"))

    def _on_implementation_loop_check(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Running CodeSpec check…")
        self._run_bg(
            lambda r=link: run_project_implementation_loop_check(r),
            self._project_done_callback("Implementation loop check", self._loop_gate_for_current_block()),
        )

    def _on_implementation_loop_accept(self, *, from_controls: bool = False) -> None:
        del from_controls
        link = self._require_active_link()
        if link is None:
            return
        role = self._codespec_inferred_role("accept")
        self._start_home_action(f"Accepting CodeSpec result ({role})…")
        self._run_bg(
            lambda r=link, n=role: run_project_implementation_loop_accept(r, n),
            self._project_done_callback("Implementation loop accept", self._loop_gate_for_current_block()),
        )

    def _on_implementation_loop_commit(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Running CodeSpec commit…")
        self._run_bg(
            lambda r=link: run_project_implementation_loop_commit(r),
            self._project_done_callback("Implementation loop commit", self._loop_gate_for_current_block()),
        )

    def _on_bug_hunt_status(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Checking bug-hunt install…")
        self._run_bg(
            lambda r=link: peek_bug_hunt_status(r),
            self._project_done_callback("Bug-hunt status", self._bind_controls_writer(self._log_controls_result)),
        )

    def _on_implementation_loop_peek_pack(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Checking CodeSpec pack…")
        self._run_bg(
            lambda r=link: peek_implementation_loop_pack(r),
            self._project_done_callback("Implementation loop pack", self._bind_controls_writer(self._log_controls_result)),
        )

    def _on_agnostic_loop_peek(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Checking agnostic-loop install…")
        self._run_bg(
            lambda r=link: peek_agnostic_loop_status(r),
            self._project_done_callback("Agnostic-loop install check", self._bind_controls_writer(self._log_controls_result)),
        )

    def _on_agnostic_loop_rewards(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Listing agnostic-loop rewards…")
        self._run_bg(
            lambda r=link: run_project_agnostic_loop_rewards(r),
            self._project_done_callback("Agnostic-loop rewards", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _on_agnostic_loop_status(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Reading agnostic-loop status…")
        self._run_bg(
            lambda r=link: run_project_agnostic_loop_status(r),
            self._project_done_callback("Agnostic-loop status", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _controls_positive_int(self, raw: str, label: str, default: int) -> int | None:
        text = str(raw or "").strip()
        if not text:
            return default
        try:
            value = int(text)
        except ValueError:
            messagebox.showwarning(label, f"{label} must be a whole number.")
            return None
        if value < 1:
            messagebox.showwarning(label, f"{label} must be at least 1.")
            return None
        return value

    def _controls_agn_cycles(self) -> int | None:
        raw = str(self.controls_agn_cycles.get() if hasattr(self, "controls_agn_cycles") else "1").strip() or "1"
        try:
            value = int(raw)
        except ValueError:
            messagebox.showwarning("Cycles", "Cycles must be a whole number.")
            return None
        if value < 1:
            messagebox.showwarning("Cycles", "Cycles must be at least 1.")
            return None
        return value

    def _on_agnostic_loop_arm(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        reward = str(self.controls_agn_reward.get() if hasattr(self, "controls_agn_reward") else "").strip()
        if not reward:
            messagebox.showwarning("Reward", "Enter a catalog reward name.")
            return
        cycles = self._controls_agn_cycles()
        if cycles is None:
            return
        self._start_home_action(f"Arming agnostic-loop reward {reward}…")
        self._run_bg(
            lambda r=link, w=reward, n=cycles: run_project_agnostic_loop_arm(r, w, n),
            self._project_done_callback("Agnostic-loop arm", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _on_agnostic_loop_begin(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        self._start_home_action("Beginning agnostic-loop tick…")
        self._run_bg(
            lambda r=link: run_project_agnostic_loop_begin(r),
            self._project_done_callback("Agnostic-loop begin", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _on_agnostic_loop_review(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        note = str(self.controls_agn_note.get() if hasattr(self, "controls_agn_note") else "").strip()
        if not note:
            messagebox.showwarning("Review note", "Enter a review note.")
            return
        self._start_home_action("Writing agnostic-loop review…")
        self._run_bg(
            lambda r=link, n=note: run_project_agnostic_loop_review(r, n),
            self._project_done_callback("Agnostic-loop review", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _on_agnostic_loop_observe(self, hit: bool) -> None:
        link = self._require_active_link()
        if link is None:
            return
        reward = str(self.controls_agn_reward.get() if hasattr(self, "controls_agn_reward") else "").strip()
        if not reward:
            messagebox.showwarning("Reward", "Enter a catalog reward name.")
            return
        self._start_home_action("Recording agnostic-loop observation…")
        self._run_bg(
            lambda r=link, w=reward, h=hit: run_project_agnostic_loop_observe(r, w, h),
            self._project_done_callback("Agnostic-loop observe", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _on_agnostic_loop_choose(self) -> None:
        link = self._require_active_link()
        if link is None:
            return
        open_text = str(self.controls_agn_open.get() if hasattr(self, "controls_agn_open") else "").strip() or None
        do_arm = bool(self.controls_agn_arm_choose.get()) if hasattr(self, "controls_agn_arm_choose") else False
        cycles = 1
        if do_arm:
            parsed = self._controls_agn_cycles()
            if parsed is None:
                return
            cycles = parsed
        sims = self._controls_positive_int(
            self.controls_agn_sims.get() if hasattr(self, "controls_agn_sims") else "64",
            "Sims",
            64,
        )
        if sims is None:
            return
        horizon = self._controls_positive_int(
            self.controls_agn_horizon.get() if hasattr(self, "controls_agn_horizon") else "4",
            "Horizon",
            4,
        )
        if horizon is None:
            return
        seed_raw = str(self.controls_agn_seed.get() if hasattr(self, "controls_agn_seed") else "").strip()
        seed: int | None = None
        if seed_raw:
            try:
                seed = int(seed_raw)
            except ValueError:
                messagebox.showwarning("Seed", "Seed must be a whole number, or blank.")
                return
        self._start_home_action("Choosing agnostic-loop reward…")
        self._run_bg(
            lambda r=link, o=open_text, a=do_arm, n=cycles, s=sims, h=horizon, sd=seed: run_project_agnostic_loop_choose(
                r, o, do_arm=a, cycles=n, sims=s, horizon=h, seed=sd
            ),
            self._project_done_callback("Agnostic-loop choose", self._bind_controls_writer(self._log_agnostic_gate)),
        )

    def _format_agnostic_gate(self, result: dict) -> str:
        parts: list[str] = []
        for key in (
            "ok",
            "action",
            "reward",
            "hook",
            "hit",
            "completed",
            "max_cycles",
            "blocked_reason",
            "installed",
            "pack",
        ):
            val = result.get(key)
            if val not in (None, "", []):
                parts.append(f"{key}={val}")
        names = result.get("rewards") or []
        if names:
            parts.append("rewards=" + ", ".join(str(item) for item in names))
        missing = result.get("missing") or []
        if missing:
            parts.append("missing=" + ", ".join(str(item) for item in missing))
        err = result.get("error")
        if err and "blocked_reason" not in (result or {}):
            parts.append(str(err))
        elif err and result.get("blocked_reason") != err:
            parts.append(str(err))
        if parts:
            return "Agnostic loop: " + "; ".join(parts)
        return "Agnostic loop: " + str(result)

    def _log_agnostic_gate(self, result: dict, inst: dict | None = None) -> None:
        line = self._format_agnostic_gate(result) if isinstance(result, dict) else self._result_detail(result)
        self._queue_home_log(line)
        self._write_block_last(line, inst)
        self._refresh_home_dashboard()

    def _log_controls_result(self, result: dict, inst: dict | None = None) -> None:
        if isinstance(result, dict) and result.get("action", "").startswith("bug-hunt"):
            installed = result.get("installed")
            missing = result.get("missing") or []
            if result.get("ok") is True and installed:
                line = f"Bug hunt: installed in {result.get('root')}"
            else:
                line = "Bug hunt: " + (result.get("error") or ("missing " + ", ".join(str(item) for item in missing) if missing else self._result_detail(result)))
        elif isinstance(result, dict) and result.get("action") == "agnostic-status":
            missing = result.get("missing") or []
            if result.get("ok") is True and result.get("installed"):
                line = f"Agnostic loop: installed in {result.get('root')}"
            else:
                line = "Agnostic loop: " + (result.get("error") or ("missing " + ", ".join(str(item) for item in missing) if missing else self._result_detail(result)))
        elif isinstance(result, dict) and "pack" in result:
            line = f"CodeSpec pack: {result.get('pack') or 'not installed'}"
            if result.get("error"):
                line = f"CodeSpec pack: {result.get('error')}"
        else:
            line = self._result_detail(result)
        self._queue_home_log(line)
        self._write_block_last(line, inst)
        self._refresh_home_dashboard()

    def _on_deploy_agent_handoff(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        from hive_planner.cl_runtime import resolve_cl_runtime

        current = resolve_cl_runtime(root)
        selected = self._ask_cl_runtime(title="Deploy agent handoff", current=current)
        if selected is None:
            return
        cfg = load_config()
        self._start_home_action(
            f"Deploying unified agent handoff (Spec Kit + Continual Learning, cl_runtime={selected})…"
        )
        hive_root = cfg.normalized_hive_root()
        self._run_bg(
            lambda r=root, h=hive_root, rt=selected: run_deploy_agent_handoff(
                r,
                hive_planner_root=h,
                force=False,
                cl_runtime=rt,
            ),
            self._project_done_callback("Agent handoff deployment", self._deploy_handoff_done),
        )

    def _on_update_linked_repo(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        cfg = load_config()
        self._start_home_action("Comparing the linked project to this Hive Planner…")
        hive_root = cfg.normalized_hive_root()
        self._run_bg(
            lambda r=root, h=hive_root: run_update_linked_repo(r, hive_planner_root=h),
            self._project_done_callback("Project update", self._deploy_handoff_done),
        )

    def _on_load_sources(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        summary = summarize_linked_project(Path(self.config.active_project))
        default_feature = summary.active_feature or "example-feature"

        from hive_planner.config import RepoPaths
        from hive_planner.source4s import list_source4s_files

        existing = list_source4s_files(RepoPaths(root=root))
        existing_hint = (
            f"{len(existing)} file(s) already in context-library/sources/source4s/"
            if existing
            else "No reference sources staged yet in this project."
        )

        dialog = self._dialog()
        dialog.title("Load Sources")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("520x580")
        dialog.minsize(480, 520)

        body = tk.Frame(dialog, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(
            body,
            text=(
                "Upload .txt and .pdf files for agents to reference during planning. "
                "Files are indexed in context-library and linked to your cartridge via source-context.md."
            ),
            wraplength=480,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", pady=(0, 8))

        tk.Label(
            body,
            text=existing_hint,
            wraplength=480,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
        ).pack(anchor="w", pady=(0, 12))

        feature_row = tk.Frame(body, bg=COLORS["bg"])
        feature_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            feature_row,
            text="Feature id",
            width=12,
            anchor="w",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left")
        feature_var = tk.StringVar(value=default_feature)
        tk.Entry(feature_row, textvariable=feature_var, font=FONT).pack(side="left", fill="x", expand=True)

        link_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            body,
            text="Update cartridge source-context.md (link excerpts to active feature)",
            variable=link_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
        ).pack(anchor="w", pady=4)

        force_var = tk.BooleanVar(value=False)
        force_cb = tk.Checkbutton(
            body,
            text="Force overwrite source-context (ignore draft/manual banners)",
            variable=force_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
        )
        force_cb.pack(anchor="w", pady=4)

        embed_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            body,
            text="Build embeddings (hybrid retrieval — slower, optional)",
            variable=embed_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
        ).pack(anchor="w", pady=4)

        from hive_planner.ocr_runtime import ensure_ocr_runtime

        ocr_status = ensure_ocr_runtime()
        ocr_default = ocr_status.available
        ocr_var = tk.BooleanVar(value=ocr_default)
        ocr_hint = (
            "OCR image-only PDFs with Tesseract (scanned documents)"
            if ocr_status.available
            else "OCR unavailable — install Tesseract or set HIVE_TESSERACT_EXE"
        )
        ocr_cb = tk.Checkbutton(
            body,
            text=ocr_hint,
            variable=ocr_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
        )
        ocr_cb.pack(anchor="w", pady=4)
        if not ocr_status.available:
            ocr_cb.configure(state="disabled")
            ocr_var.set(False)

        from hive_planner.format_deps import pdf_support_available, pdf_support_message

        pdf_ok = pdf_support_available()
        if not pdf_ok:
            tk.Label(
                body,
                text=pdf_support_message(),
                bg=COLORS["bg"],
                fg=COLORS.get("warn", "#c9a227"),
                font=FONT_SUBTITLE,
                wraplength=470,
                justify="left",
            ).pack(anchor="w", pady=(0, 8))

        def sync_force_control(*_args: object) -> None:
            if link_var.get():
                force_cb.configure(state="normal")
            else:
                force_cb.configure(state="disabled")
                force_var.set(False)

        link_var.trace_add("write", sync_force_control)
        sync_force_control()

        selection_mode_var = tk.StringVar(value="multiple")
        mode_row = tk.Frame(body, bg=COLORS["bg"])
        mode_row.pack(fill="x", pady=(0, 4))
        tk.Label(
            mode_row,
            text="Add via",
            width=12,
            anchor="w",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left", anchor="n")
        mode_col = tk.Frame(mode_row, bg=COLORS["bg"])
        mode_col.pack(side="left", fill="x", expand=True)
        for value, label in (
            ("folder", "Folder — all .txt and .pdf files in a directory (recursive)"),
            ("single", "Single file"),
            ("multiple", "Multiple files — pick from one or more directories"),
        ):
            tk.Radiobutton(
                mode_col,
                text=label,
                variable=selection_mode_var,
                value=value,
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                activebackground=COLORS["bg"],
                activeforeground=COLORS["fg"],
                selectcolor=COLORS["card"],
                anchor="w",
                justify="left",
                font=FONT,
                wraplength=400,
            ).pack(anchor="w", pady=1)

        selection_var = tk.StringVar(value="(none selected)")
        tk.Label(
            body,
            textvariable=selection_var,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=480,
            justify="left",
        ).pack(anchor="w", pady=(12, 4))

        selected_files: list[Path] = []
        selected_folder: Path | None = None

        def refresh_selection_label() -> None:
            if not selected_files:
                selection_var.set("(none selected)")
            elif len(selected_files) == 1 and selected_files[0].is_dir():
                folder_path = selected_files[0]
                count = len(discover_source4s_files_in_folder(folder_path))
                selection_var.set(f"{count} file(s) from folder {folder_path}")
            elif len(selected_files) == 1:
                selection_var.set(str(selected_files[0]))
            elif selected_folder is not None:
                selection_var.set(
                    f"{len(selected_files)} file(s) from folder {selected_folder}"
                )
            elif all(path.is_dir() for path in selected_files):
                selection_var.set(f"{len(selected_files)} folder(s) selected")
            else:
                selection_var.set(f"{len(selected_files)} files selected")

        def clear_selection(*_args: object) -> None:
            nonlocal selected_folder
            selected_files.clear()
            selected_folder = None
            selection_var.set("(none selected)")

        def set_selection(
            files: list[Path],
            *,
            folder: Path | None = None,
            append: bool = False,
        ) -> None:
            nonlocal selected_folder
            from hive_planner.source4s import merge_source4s_selection

            if append and files:
                selected_files[:] = merge_source4s_selection(selected_files, files)
                selected_folder = None
            else:
                selected_files[:] = files
                selected_folder = folder
            refresh_selection_label()

        selection_mode_var.trace_add("write", clear_selection)

        from hive_planner.source4s import SOURCE4S_FILETYPES, discover_source4s_files_in_folder

        def browse(*, append: bool = False) -> None:
            mode = selection_mode_var.get()
            if mode == "folder":
                folder = filedialog.askdirectory(
                    title="Choose folder with .txt or .pdf reference files",
                    parent=dialog,
                )
                if not folder:
                    return
                folder_path = Path(folder)
                discovered = discover_source4s_files_in_folder(folder_path)
                if not discovered:
                    messagebox.showwarning(
                        "No supported files",
                        f"No .txt or .pdf files found under:\n{folder_path}",
                        parent=dialog,
                    )
                    if not append:
                        clear_selection()
                    return
                if append:
                    set_selection([folder_path], append=True)
                else:
                    set_selection([folder_path], folder=folder_path)
                return
            if mode == "single":
                path = filedialog.askopenfilename(
                    title="Choose a .txt or .pdf reference file",
                    parent=dialog,
                    filetypes=SOURCE4S_FILETYPES,
                )
                if not path:
                    return
                set_selection([Path(path)])
                return
            paths = filedialog.askopenfilenames(
                title="Choose .txt or .pdf reference files",
                parent=dialog,
                filetypes=SOURCE4S_FILETYPES,
            )
            if not paths:
                return
            picked = [Path(p) for p in paths]
            if append:
                set_selection(picked, append=True)
            else:
                set_selection(picked)

        browse_row = tk.Frame(body, bg=COLORS["bg"])
        browse_row.pack(fill="x", pady=(0, 8))
        browse_btn = secondary_button(
            browse_row,
            "Choose files…",
            lambda: browse(append=False),
            tooltip="Pick reference files or a folder, depending on the mode you selected above.",
        )
        add_more_btn = secondary_button(
            browse_row,
            "Add more…",
            lambda: browse(append=True),
            tooltip="Add more files or another folder to the current selection.",
        )
        secondary_button(
            browse_row,
            "Clear",
            clear_selection,
            tooltip="Clear the file list and start over.",
        )

        def sync_selection_mode(*_args: object) -> None:
            mode = selection_mode_var.get()
            if mode == "folder":
                browse_btn.configure(text="Choose folder…")
                add_more_btn.configure(state="normal")
            elif mode == "single":
                browse_btn.configure(text="Choose file…")
                add_more_btn.configure(state="disabled")
            else:
                browse_btn.configure(text="Choose files…")
                add_more_btn.configure(state="normal")

        selection_mode_var.trace_add("write", sync_selection_mode)
        sync_selection_mode()

        action_row = tk.Frame(dialog, bg=COLORS["bg"])
        action_row.pack(side="bottom", fill="x", padx=16, pady=(8, 16))

        def run_upload() -> None:
            if not selected_files:
                mode = selection_mode_var.get()
                if mode == "folder":
                    hint = "Choose a folder containing .txt or .pdf files."
                elif mode == "single":
                    hint = "Choose one .txt or .pdf file."
                else:
                    hint = "Choose one or more .txt or .pdf files."
                messagebox.showwarning("Nothing selected", hint, parent=dialog)
                return
            from hive_planner.config import RepoPaths
            from hive_planner.source4s import (
                expand_source4s_inputs,
                source4s_needs_pdf_support,
                source4s_selection_error,
            )

            expanded_selection = expand_source4s_inputs(selected_files)
            check_files = expanded_selection if expanded_selection else selected_files
            selection_problem = source4s_selection_error(check_files)
            if selection_problem:
                messagebox.showwarning("Invalid selection", selection_problem, parent=dialog)
                return

            repo_paths = RepoPaths(root=root)
            if not pdf_ok and source4s_needs_pdf_support(repo_paths, check_files):
                messagebox.showerror("PDF support missing", pdf_support_message(), parent=dialog)
                return
            feature = feature_var.get().strip()
            if link_var.get():
                try:
                    validate_feature_id(feature)
                except ValueError as exc:
                    messagebox.showerror("Invalid feature id", str(exc), parent=dialog)
                    return
            upload_root = root
            upload_files = list(selected_files)
            upload_feature = feature if link_var.get() else None
            upload_embed = embed_var.get()
            upload_cartridge = link_var.get()
            upload_force = force_var.get()
            upload_ocr = ocr_var.get()
            file_count = len(check_files)
            ingest_only = not upload_cartridge
            dialog.destroy()
            self._start_home_action(
                f"Loading {file_count} source file(s)"
                + (f" for '{feature}'…" if not ingest_only else " (ingest only)…"),
            )
            self._run_bg(
                lambda: run_source4s_upload(
                    upload_root,
                    upload_files,
                    upload_feature,
                    embed=upload_embed,
                    update_cartridge=upload_cartridge,
                    force_delta=upload_force,
                    ocr_pdf=upload_ocr,
                ),
                self._project_done_callback("Source loading", self._load_sources_done),
            )

        primary_button(
            action_row,
            "Load Sources",
            run_upload,
            tooltip="Copy your selected files into the project and index them for AI agents.",
        )
        secondary_button(
            action_row,
            "Cancel",
            dialog.destroy,
            tooltip="Close without uploading anything.",
        )

    def _load_sources_done(self, result: dict) -> None:
        from hive_planner.source4s import pdf_ocr_quality_warnings

        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        warnings = result.get("warnings", [])
        ocr_warnings = pdf_ocr_quality_warnings(warnings)
        if not result.get("ok"):
            if result.get("error"):
                self._queue_home_log(f"Load Sources failed: {result['error']}")
            elif result.get("copied"):
                self._queue_home_log("Load Sources incomplete — see warnings below.")
            if ocr_warnings:
                self._queue_home_log(
                    f"  PDF OCR warnings on {len(ocr_warnings)} staged file(s) — see warnings below."
                )
            indexed = result.get("indexed_staged", 0)
            copied_count = len(result.get("copied", []))
            if indexed and copied_count and indexed < copied_count:
                self._queue_home_log(
                    f"  partial: {indexed} of {copied_count} staged file(s) indexed before failure."
                )
        else:
            indexed = result.get("indexed_staged", len(result.get("copied", [])))
            copied_count = len(result.get("copied", []))
            self._queue_home_log(
                f"Sources loaded — staged {copied_count} file(s), "
                f"indexed {indexed} staged file(s).",
            )
        for rel in result.get("copied", []):
            self._queue_home_log(f"  staged: {rel}")
        if result.get("source_context_path"):
            self._queue_home_log(f"  cartridge link: {result['source_context_path']}")
        for warning in result.get("warnings", []):
            self._queue_home_log(f"Warning: {warning}")
        existing = result.get("existing_sources") or []
        if existing:
            self._queue_home_log(
                f"Reference library: {len(existing)} file(s) in context-library/sources/source4s/"
            )
        self._refresh_home_dashboard()

    def _on_load_cartridge(self) -> None:
        root = self._active_linked_root()
        if not root:
            messagebox.showwarning("No project", "Link a workspace first (Projects tab).")
            return
        summary = summarize_linked_project(Path(self.config.active_project))
        default_feature = summary.active_feature or "example-feature"

        dialog = self._dialog()
        dialog.title("Bring documents into your project")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("540x580")
        dialog.minsize(500, 500)

        action_row = tk.Frame(dialog, bg=COLORS["bg"])
        action_row.pack(side="bottom", fill="x", padx=16, pady=(8, 16))

        body_host = tk.Frame(dialog, bg=COLORS["bg"])
        body_host.pack(fill="both", expand=True)
        canvas = tk.Canvas(body_host, bg=COLORS["bg"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(body_host, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(canvas, bg=COLORS["bg"])
        body_window = canvas.create_window((0, 0), window=body, anchor="nw")
        self._bind_scrolling_canvas(canvas, body, body_window)
        bind_mousewheel(canvas, target=canvas)
        bind_mousewheel(body, target=canvas)

        from hive_planner.format_deps import pdf_support_available, pdf_support_message

        pdf_ok = pdf_support_available()

        tk.Label(
            body,
            text="Choose how to bring outside documents into your linked project.",
            wraplength=480,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT_BOLD,
        ).pack(anchor="w", padx=16, pady=(16, 4))
        tk.Label(
            body,
            text=(
                "Reference files go into your project's library so AI agents can search them. "
                "Planning drafts update your spec and delta docs when promotion is enabled."
            ),
            wraplength=480,
            justify="left",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", padx=16, pady=(0, 10))

        tk.Label(
            body,
            text="What do you want to do?",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT_BOLD,
        ).pack(anchor="w", padx=16, pady=(0, 6))

        mode_var = tk.StringVar(value="sources")
        mode_options: tuple[tuple[str, str, str, str], ...] = (
            (
                "sources",
                "Add reference files (recommended)",
                "PDFs, notes, specs, or markdown — copy into your searchable project library.",
                "Best for research papers, exports, and notes you want AI to find later. "
                "Files are indexed and linked in cartridge/source-context.md.",
            ),
            (
                "translate",
                "Turn one research note into planning drafts",
                "One markdown file → draft holistic/macro/micro/memory files in cartridge/.",
                "Use when you already wrote a planning summary and want draft cartridge files quickly. "
                "Does not add the file to your searchable library — choose Add reference files for that.",
            ),
            (
                "import",
                "Copy an existing cartridge folder",
                "Paste in a cartridge/ folder you exported or copied from another machine.",
                "Use when you already have a complete cartridge/ directory (manifest + markdown layers).",
            ),
        )
        for value, title, subtitle, tip in mode_options:
            row = tk.Frame(body, bg=COLORS["bg"])
            row.pack(fill="x", padx=16, pady=3)
            rb = tk.Radiobutton(
                row,
                text=title,
                variable=mode_var,
                value=value,
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                activebackground=COLORS["bg"],
                activeforeground=COLORS["fg"],
                selectcolor=COLORS["card"],
                anchor="w",
                justify="left",
                font=FONT,
                wraplength=460,
            )
            rb.pack(anchor="w")
            tk.Label(
                row,
                text=subtitle,
                wraplength=440,
                justify="left",
                bg=COLORS["bg"],
                fg=COLORS["muted"],
                font=FONT_SUBTITLE,
            ).pack(anchor="w", padx=(22, 0))
            attach_hover_tooltip(row, tip)
            attach_hover_tooltip(rb, tip)

        tk.Label(
            body,
            text="Options",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT_BOLD,
        ).pack(anchor="w", padx=16, pady=(12, 6))

        feature_row = tk.Frame(body, bg=COLORS["bg"])
        feature_row.pack(fill="x", padx=16, pady=(0, 4))
        feature_label = tk.Label(
            feature_row,
            text="Feature name",
            width=12,
            anchor="w",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT,
        )
        feature_label.pack(side="left")
        feature_var = tk.StringVar(value=default_feature)
        feature_entry = tk.Entry(feature_row, textvariable=feature_var, font=FONT, bg=COLORS["card"], fg=COLORS["fg"])
        feature_entry.pack(side="left", fill="x", expand=True)
        attach_hover_tooltip(
            feature_label,
            "Short id for the feature you are planning (letters, numbers, hyphens only). "
            "Example: mlp-decimacon. Used to pick the right spec and delta files.",
        )
        attach_hover_tooltip(
            feature_entry,
            "Short id for the feature you are planning (letters, numbers, hyphens only). "
            "Example: mlp-decimacon.",
        )

        handoff_status = validate_unified_handoff(root)
        handoff_unified = handoff_status.mode == "unified"
        promote_var = tk.BooleanVar(value=handoff_unified)
        force_promote_var = tk.BooleanVar(value=False)
        mark_draft_var = tk.BooleanVar(value=self.config.default_cartridge_mark_draft)
        promote_row = tk.Frame(body, bg=COLORS["bg"])
        promote_row.pack(fill="x", padx=16, pady=(0, 4))
        promote_cb = tk.Checkbutton(
            promote_row,
            text="Update planning files in the project (spec, delta, memory candidates)",
            variable=promote_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            justify="left",
            state="normal" if handoff_unified else "disabled",
        )
        promote_cb.pack(anchor="w")
        attach_hover_tooltip(
            promote_cb,
            "After loading, merge draft cartridge content into docs/delta/, stage memory bullets for AGENTS.md, "
            "and run alignment checks. Requires unified agent handoff to be deployed.",
        )
        if not handoff_unified:
            promote_var.set(False)

        force_row = tk.Frame(body, bg=COLORS["bg"])
        force_row.pack(fill="x", padx=16, pady=(0, 4))
        force_cb = tk.Checkbutton(
            force_row,
            text="Replace existing planning files (review carefully)",
            variable=force_promote_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            justify="left",
            state="disabled",
        )
        force_cb.pack(anchor="w")
        attach_hover_tooltip(
            force_cb,
            "Overwrite delta and spec files even when they already contain real content. "
            "Use only when you intend to replace what is there.",
        )

        mark_draft_row = tk.Frame(body, bg=COLORS["bg"])
        mark_draft_row.pack(fill="x", padx=16, pady=(0, 4))
        mark_draft_cb = tk.Checkbutton(
            mark_draft_row,
            text="Mark synced cartridge files as draft (only if delta→cartridge sync wrote them)",
            variable=mark_draft_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            justify="left",
            state="disabled",
        )
        mark_draft_cb.pack(anchor="w")
        attach_hover_tooltip(
            mark_draft_cb,
            "Adds a draft banner to cartridge layer files this Sources run actually wrote "
            "(usually only when docs/delta already exists and was synced into cartridge/). "
            "Uploading reference files alone does not create holistic/macro drafts — "
            "use 'Turn one research note into planning drafts' for that.",
        )

        embed_var = tk.BooleanVar(value=False)
        embed_row = tk.Frame(body, bg=COLORS["bg"])
        embed_row.pack(fill="x", padx=16, pady=(0, 4))
        embed_cb = tk.Checkbutton(
            embed_row,
            text="Improve AI search quality — build embeddings (slower, recommended for new uploads)",
            variable=embed_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            justify="left",
            state="disabled",
        )
        embed_cb.pack(anchor="w")
        attach_hover_tooltip(
            embed_cb,
            "Creates semantic search vectors so agents can find the best excerpts from your uploaded files. "
            "Turn on when adding new reference documents.",
        )

        from hive_planner.ocr_runtime import ensure_ocr_runtime

        ocr_status = ensure_ocr_runtime()
        ocr_var = tk.BooleanVar(value=ocr_status.available)
        ocr_cb = tk.Checkbutton(
            body,
            text=(
                "OCR image-only PDFs with Tesseract (scanned documents)"
                if ocr_status.available
                else "OCR unavailable — install Tesseract or set HIVE_TESSERACT_EXE"
            ),
            variable=ocr_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            state="disabled",
        )
        ocr_cb.pack(anchor="w", padx=16, pady=(0, 4))

        mode_hint_var = tk.StringVar(value="")
        mode_hint = tk.Label(
            body,
            textvariable=mode_hint_var,
            bg=COLORS["bg"],
            fg=COLORS.get("warn", "#c9a227"),
            font=FONT_SUBTITLE,
            wraplength=480,
            justify="left",
        )
        mode_hint.pack(anchor="w", padx=16, pady=(0, 4))

        overwrite_var = tk.BooleanVar(value=False)
        overwrite_row = tk.Frame(body, bg=COLORS["bg"])
        overwrite_row.pack(fill="x", padx=16, pady=(0, 4))
        overwrite_cb = tk.Checkbutton(
            overwrite_row,
            text="Replace cartridge files already in this project",
            variable=overwrite_var,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            activebackground=COLORS["bg"],
            activeforeground=COLORS["fg"],
            selectcolor=COLORS["card"],
            anchor="w",
            font=FONT,
            wraplength=470,
            justify="left",
            state="disabled",
        )
        overwrite_cb.pack(anchor="w")
        attach_hover_tooltip(
            overwrite_cb,
            "When importing a cartridge folder, copy over matching files in cartridge/ instead of skipping them.",
        )

        def sync_promote_controls(*_args: object) -> None:
            if not handoff_unified:
                force_cb.configure(state="disabled")
                force_promote_var.set(False)
                mark_draft_cb.configure(state="disabled")
                return
            if promote_var.get():
                force_cb.configure(state="normal")
            else:
                force_cb.configure(state="disabled")
                force_promote_var.set(False)
            sources_promote = mode_var.get() == "sources" and promote_var.get()
            mark_draft_cb.configure(state="normal" if sources_promote else "disabled")

        def sync_mode_hints(*_args: object) -> None:
            sync_promote_controls()
            mode = mode_var.get()
            ocr_cb.configure(
                state="normal" if mode == "sources" and ocr_status.available else "disabled"
            )
            if mode == "sources":
                for entry in github_url_entries:
                    entry.configure(state="normal")
                embed_cb.configure(state="normal")
                mode_hint_var.set(
                    "Reference files are copied into your project library and linked for AI search. "
                    "Turn on Improve AI search quality when adding new documents."
                )
            elif mode == "translate":
                for entry, url_var in zip(github_url_entries, github_url_vars):
                    entry.configure(state="disabled")
                    url_var.set("")
                embed_cb.configure(state="disabled")
                embed_var.set(False)
                mode_hint_var.set(
                    "Creates draft planning files from one markdown note. "
                    "It does not add the file to your searchable library — use Add reference files for that."
                )
            else:
                for entry, url_var in zip(github_url_entries, github_url_vars):
                    entry.configure(state="disabled")
                    url_var.set("")
                embed_cb.configure(state="disabled")
                embed_var.set(False)
                mode_hint_var.set(
                    "Copies an entire cartridge/ folder into your project. "
                    "Use when you already exported or copied cartridge files elsewhere."
                )

        promote_var.trace_add("write", sync_mode_hints)
        mode_var.trace_add("write", sync_mode_hints)

        def sync_import_controls(*_args: object) -> None:
            if mode_var.get() == "import":
                overwrite_cb.configure(state="normal")
            else:
                overwrite_cb.configure(state="disabled")
                overwrite_var.set(False)

        mode_var.trace_add("write", sync_import_controls)
        sync_import_controls()

        selection_var = tk.StringVar(value="(none selected)")
        tk.Label(
            body,
            text="Your selection",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT_BOLD,
        ).pack(anchor="w", padx=16, pady=(8, 2))
        selection_label = tk.Label(
            body,
            textvariable=selection_var,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=480,
            justify="left",
        )
        selection_label.pack(anchor="w", padx=16, pady=(0, 4))
        attach_hover_tooltip(
            selection_label,
            "Shows the file or folder you picked with Browse. Sources can also be loaded from the optional GitHub URL.",
        )

        github_rows = tk.Frame(body, bg=COLORS["bg"])
        github_rows.pack(fill="x", padx=16, pady=(4, 8))
        github_url_vars: list[tk.StringVar] = []
        github_url_entries: list[tk.Entry] = []

        def add_github_url_row(*_args: object) -> None:
            row = tk.Frame(github_rows, bg=COLORS["bg"])
            row.pack(fill="x", pady=(0, 4))
            tk.Label(
                row,
                text="GitHub URL" if not github_url_vars else "",
                width=12,
                anchor="w",
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                font=FONT,
            ).pack(side="left", anchor="n")
            url_var = tk.StringVar()
            entry = tk.Entry(
                row,
                textvariable=url_var,
                font=FONT,
                bg=COLORS["card"],
                fg=COLORS["fg"],
            )
            entry.pack(side="left", fill="x", expand=True)
            attach_hover_tooltip(
                entry,
                "Optional public repository URL, for example https://github.com/org/repo. "
                "Supported source files are downloaded and indexed with your selected files.",
            )
            if github_url_vars:
                remove_button = secondary_button(
                    row,
                    "Remove",
                    lambda: remove_github_url_row(row, url_var, entry),
                    tooltip="Remove this GitHub repository from the load.",
                )
                remove_button.pack(side="left", padx=(4, 0))
            github_url_vars.append(url_var)
            github_url_entries.append(entry)

        def remove_github_url_row(
            row: tk.Frame,
            url_var: tk.StringVar,
            entry: tk.Entry,
        ) -> None:
            if len(github_url_vars) <= 1:
                return
            github_url_vars.remove(url_var)
            github_url_entries.remove(entry)
            row.destroy()

        add_github_url_row()
        secondary_button(
            body,
            "Add GitHub link",
            add_github_url_row,
            tooltip="Add another public GitHub repository URL to load in the same operation.",
        )
        sync_mode_hints()
        tk.Label(
            body,
            text="Optional: add a public GitHub repository instead of, or in addition to, local files.",
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            wraplength=480,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 4))
        sync_mode_hints()

        selected_files: list[Path] = []
        selected_folder: Path | None = None

        def clear_cartridge_selection(*_args: object) -> None:
            nonlocal selected_folder
            selected_files.clear()
            selected_folder = None
            selection_var.set("(none selected)")

        mode_var.trace_add("write", clear_cartridge_selection)

        source_types = [
            ("Supported sources", "*.md *.txt *.pdf *.docx *.html *.htm *.csv *.pptx"),
            ("Markdown", "*.md"),
            ("All files", "*.*"),
        ]

        def browse() -> None:
            nonlocal selected_folder
            mode = mode_var.get()
            if mode == "import":
                folder = filedialog.askdirectory(title="Choose cartridge folder", parent=dialog)
                if not folder:
                    return
                selected_folder = Path(folder)
                selected_files.clear()
                selection_var.set(selected_folder.as_posix())
                return
            if mode == "translate":
                path = filedialog.askopenfilename(
                    title="Choose research markdown",
                    parent=dialog,
                    filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
                )
                if not path:
                    return
                selected_files[:] = [Path(path)]
                selected_folder = None
                selection_var.set(path)
                return
            paths = filedialog.askopenfilenames(
                title="Choose source files",
                parent=dialog,
                filetypes=source_types,
            )
            if not paths:
                return
            selected_files[:] = [Path(p) for p in paths]
            selected_folder = None
            if len(selected_files) == 1:
                selection_var.set(str(selected_files[0]))
            else:
                selection_var.set(f"{len(selected_files)} files selected")

        browse_row = tk.Frame(body, bg=COLORS["bg"])
        browse_row.pack(fill="x", padx=16, pady=(4, 16))
        secondary_button(
            browse_row,
            "Browse…",
            browse,
            tooltip="Pick the file(s) or folder for the option you selected above.",
        )

        def run_load() -> None:
            mode = mode_var.get()
            feature = feature_var.get().strip()
            will_promote = cartridge_load_will_promote(
                promote_checked=promote_var.get(),
                handoff_unified=handoff_unified,
            )
            needs_feature = cartridge_load_needs_feature(mode, will_promote=will_promote)
            if needs_feature:
                if not feature:
                    messagebox.showwarning(
                        "Feature name required",
                        "Enter a feature name (for example mlp-decimacon).",
                        parent=dialog,
                    )
                    return
                try:
                    validate_feature_id(feature)
                except ValueError as exc:
                    messagebox.showerror("Invalid feature", str(exc), parent=dialog)
                    return
            if mode == "import" and not selected_folder:
                messagebox.showwarning("Nothing selected", "Choose a cartridge folder first.", parent=dialog)
                return
            github_urls = [var.get().strip() for var in github_url_vars if var.get().strip()]
            if mode == "sources" and not selected_files and not github_urls:
                messagebox.showwarning(
                    "Nothing selected",
                    "Choose one or more source files or enter a GitHub repository URL first.",
                    parent=dialog,
                )
                return
            if mode == "translate" and not selected_files:
                messagebox.showwarning("Nothing selected", "Choose a research markdown file first.", parent=dialog)
                return
            if feature and feature != "example-feature":
                try:
                    validate_feature_id(feature)
                except ValueError as exc:
                    messagebox.showerror("Invalid feature name", str(exc), parent=dialog)
                    return
            if mode == "sources":
                from hive_planner.config import RepoPaths
                from hive_planner.source4s import expand_source4s_inputs, source4s_needs_pdf_support

                check_files = expand_source4s_inputs(selected_files) or selected_files
                if not pdf_ok and source4s_needs_pdf_support(RepoPaths(root=root), check_files):
                    messagebox.showerror("PDF support missing", pdf_support_message(), parent=dialog)
                    return

            do_promote = will_promote
            do_feature = feature.strip() if feature.strip() else None
            do_force = force_promote_var.get()
            do_mark_draft = (
                mark_draft_var.get()
                if mode == "sources" and will_promote
                else False
            )
            do_overwrite = overwrite_var.get() if mode == "import" else False

            if mode == "sources" and will_promote:
                self.config.default_cartridge_mark_draft = mark_draft_var.get()
                save_config(self.config)

            dialog.destroy()
            if mode == "sources":
                source_count = len(selected_files) + len(github_urls)
                self._start_home_action(
                    f"Loading {source_count} source input(s) and emitting cartridge for '{feature}'…",
                )
                self._run_bg(
                    lambda: run_cartridge_load_sources(
                        root,
                        selected_files,
                        do_feature,
                        github_urls=github_urls,
                        embed=embed_var.get(),
                        ocr_pdf=ocr_var.get(),
                        promote=do_promote,
                        force_promote=do_force,
                        mark_emitted_draft=do_mark_draft,
                    ),
                    self._project_done_callback("Cartridge source load", self._cartridge_load_done),
                )
            elif mode == "translate":
                self._start_home_action(
                    f"Translating research into draft cartridge for '{feature}'…",
                )
                self._run_bg(
                    lambda: run_cartridge_translate(
                        root,
                        selected_files[0],
                        do_feature,
                        promote=do_promote,
                        force_promote=do_force,
                    ),
                    self._project_done_callback("Cartridge translation", self._cartridge_load_done),
                )
            else:
                self._start_home_action("Importing cartridge folder…")
                self._run_bg(
                    lambda: run_cartridge_import_folder(
                        root,
                        selected_folder,
                        overwrite=do_overwrite,
                        feature=do_feature,
                        promote=do_promote,
                        force_promote=do_force,
                    ),
                    self._project_done_callback("Cartridge import", self._cartridge_load_done),
                )

        primary_button(
            action_row,
            "Bring into project",
            run_load,
            tooltip="Run the steps for your selected option: add reference files, translate a note, or import a folder.",
        )
        secondary_button(
            action_row,
            "Cancel",
            dialog.destroy,
            tooltip="Close this window without changing your project.",
        )

    def _queue_cartridge_result_log(self, result: dict) -> None:
        worked = bool(
            result.get("files_written")
            or result.get("copied")
            or result.get("written")
            or result.get("outputs")
        )

        if result.get("ok") is False:
            if result.get("error"):
                self._queue_home_log(self._result_detail(result))
            for rel in result.get("copied", []):
                self._queue_home_log(f"  copied: {rel}")
            for rel in result.get("skipped", []):
                self._queue_home_log(f"  skipped (exists): cartridge/{rel}")
            for warning in result.get("warnings", []):
                self._queue_home_log(f"Warning: {warning}")
            if worked:
                self._queue_home_log(
                    "Cartridge load incomplete — partial work saved; see errors above.",
                )
            elif result.get("mode") == "import" and result.get("skipped") and "already exist" in str(result.get("error", "")):
                self._queue_home_log(
                    "Tip: re-open Load cartridge, enable Overwrite existing cartridge files, then try again.",
                )
            self._log_cartridge_promote(result.get("promote"))
            promote = result.get("promote") or {}
            if promote and promote.get("ok") is False:
                self._queue_home_log(
                    "Cartridge load incomplete — files saved but promotion/handoff needs review (see above).",
                )
            return

        mode = result.get("mode")
        if mode == "sources":
            self._queue_home_log(
                f"Cartridge sources loaded ({result.get('processed', 0)} indexed, feature: {result.get('feature')}).",
            )
            for rel in result.get("copied", []):
                self._queue_home_log(f"  copied: {rel}")
            for name, rel in (result.get("outputs") or {}).items():
                self._queue_home_log(f"  wrote {name}: {rel}")
            mark_draft = result.get("mark_draft")
            if mark_draft:
                self._queue_home_log("Marked emitted cartridge layers as draft:")
                for layer, status in sorted(mark_draft.items()):
                    self._queue_home_log(f"  {layer}: {status}")
        elif mode == "translate":
            self._queue_home_log(
                f"Draft cartridge written for '{result.get('feature')}' ({len(result.get('files_written', []))} file(s)).",
            )
            for rel in result.get("files_written", []):
                self._queue_home_log(f"  cartridge/{rel}")
        elif mode == "import":
            self._queue_home_log(
                f"Imported {len(result.get('written', []))} cartridge file(s).",
            )
            for rel in result.get("written", []):
                self._queue_home_log(f"  wrote: cartridge/{rel}")
            for rel in result.get("skipped", []):
                self._queue_home_log(f"  skipped (exists): cartridge/{rel}")
            adapt = result.get("adapt")
            if adapt and adapt.get("adapted"):
                self._queue_home_log(
                    f"Adapted custom files to standard layout (feature: {adapt.get('feature')}).",
                )
                for rel in adapt.get("adapted", []):
                    self._queue_home_log(f"  layer file: cartridge/{rel}")
                for src, dst in sorted((adapt.get("mappings") or {}).items()):
                    if src != dst:
                        self._queue_home_log(f"  mapped: {src} -> cartridge/{dst}")
            if result.get("feature"):
                self._queue_home_log(f"  using feature id: {result['feature']}")
        self._log_cartridge_promote(result.get("promote"))
        promote = result.get("promote") or {}
        if promote and promote.get("ok") is False:
            self._queue_home_log(
                "Cartridge load incomplete — files saved but promotion/handoff needs review (see above).",
            )
        for warning in result.get("warnings", []):
            self._queue_home_log(f"Warning: {warning}")

    def _cartridge_load_done(self, result: dict) -> None:
        if not isinstance(result, dict):
            self._queue_home_log(str(result))
            self._refresh_home_dashboard()
            return
        self._queue_cartridge_result_log(result)
        self._refresh_home_dashboard()

    def _log_cartridge_promote(self, promote: dict | None) -> None:
        if not promote:
            return
        from hive_planner.cartridge_promote import promote_nothing_written_guidance, promote_wrote_layers

        self._queue_home_log("Promotion / symbiotic handoff:")
        if promote.get("feature"):
            self._queue_home_log(f"  feature: {promote['feature']}")
        for layer, status in sorted(promote.get("promotions", {}).items()):
            self._queue_home_log(f"  {layer}: {status}")
        if promote.get("candidates_path"):
            self._queue_home_log(
                f"  CL candidates (review, then promote memory): {promote['candidates_path']}",
            )
            self._queue_home_log(
                "  Next: Home → Record wiring audit, then Home → Promote memory (or agents-propose CLI).",
            )
        if promote.get("ok") is False and promote.get("promotions", {}).get("status") == "skipped (agent handoff off)":
            self._queue_home_log(
                "  Enable unified handoff (Deploy agent handoff) to promote cartridge drafts.",
            )
        repair = promote.get("agents_repair")
        if repair:
            self._queue_home_log(f"  AGENTS.md repair: {repair.get('detail')}")
        rosetta = promote.get("rosetta_repair")
        if rosetta:
            self._queue_home_log(f"  Rosetta navigation: {rosetta.get('detail')}")
            for rel in rosetta.get("patched") or []:
                self._queue_home_log(f"    patched: {rel}")
        if promote_wrote_layers(promote.get("promotions", {})) or rosetta:
            self._queue_home_log(
                "  Agent startup: load docs/planning-rosetta-stone.md (hook planning.rosetta) before spec/delta",
            )
        drift = promote.get("spec_drift")
        if drift is not None:
            mark = "ok" if drift.get("ok") else "review needed"
            self._queue_home_log(f"  spec-drift: {mark}")
        for warning in promote.get("warnings", []):
            self._queue_home_log(f"  Warning: {warning}")
        guidance = promote_nothing_written_guidance(promote)
        if guidance:
            self._queue_home_log(f"  Note: {guidance}")
        if promote.get("ok") is False:
            self._queue_home_log("Promotion/spec-drift needs review before handoff.")

    def _deploy_handoff_done(self, result: dict) -> None:
        if self._is_bg_error(result):
            self._queue_home_log(self._result_detail(result))
            self._refresh_home_dashboard()
            return
        if not result.get("ok"):
            if result.get("error"):
                self._queue_home_log(self._result_detail(result))
            if result.get("backup_dir"):
                self._queue_home_log(f"Your earlier copies of replaced files are in {result['backup_dir']}")
            count = len(result.get("files_written", []))
            if count:
                action = "update" if result.get("refresh_changed") else "deploy"
                self._queue_home_log(
                    f"Partial {action} — {count} file(s) written; unified handoff still incomplete."
                )
            repair = result.get("repair")
            if repair:
                self._queue_home_log(f"Repaired AGENTS.md — {repair.get('detail', 'updated')}.")
            rosetta = result.get("rosetta_repair")
            if rosetta:
                self._queue_home_log(f"  Rosetta navigation: {rosetta.get('detail')}")
                for rel in rosetta.get("patched") or []:
                    self._queue_home_log(f"    patched: {rel}")
            handoff = result.get("handoff") or {}
            for rel in handoff.get("missing") or []:
                self._queue_home_log(f"  missing: {rel}")
            for warning in result.get("warnings", []):
                self._queue_home_log(f"Warning: {warning}")
            for hint in result.get("hints", []):
                self._queue_home_log(f"Tip: {hint}")
            kept = result.get("files_kept") or []
            if kept:
                self._queue_home_log(f"Kept {len(kept)} customized seed file(s).")
                for rel in kept:
                    self._queue_home_log(f"  kept: {rel}")
            self._refresh_home_dashboard()
            return
        count = len(result.get("files_written", []))
        runtime = result.get("cl_runtime", "")
        if result.get("refresh_changed"):
            updated = result.get("files_written") or []
            kept = result.get("files_kept") or []
            unchanged = int(result.get("files_unchanged") or 0)
            repaired = bool(result.get("repair")) or bool(result.get("rosetta_repair"))
            if updated:
                self._queue_home_log(
                    f"Updated {len(updated)} file(s) that differed from this Hive Planner."
                )
                removed = set(result.get("files_removed") or [])
                for rel in updated:
                    what = "removed (no longer part of Hive)" if rel in removed else "updated"
                    self._queue_home_log(f"  {what}: {rel}")
                if result.get("backup_dir"):
                    self._queue_home_log(f"Your earlier copies of replaced files are in {result['backup_dir']}")
            elif kept and not repaired:
                self._queue_home_log(
                    "No Hive-owned files differed. Customized seeds were left in place."
                )
            elif kept:
                self._queue_home_log("Customized seeds were left in place.")
            elif repaired:
                self._queue_home_log(
                    "Copied files already matched. Navigation or AGENTS.md was repaired."
                )
            else:
                self._queue_home_log("Linked project already matches this Hive Planner.")
            if unchanged:
                self._queue_home_log(f"Left {unchanged} file(s) unchanged (already the same).")
            if kept:
                self._queue_home_log(f"Kept {len(kept)} customized seed file(s).")
                for rel in kept:
                    self._queue_home_log(f"  kept: {rel}")
        else:
            self._queue_home_log(
                f"Agent handoff deployed ({count} file(s)). Mode: {result.get('agent_handoff_mode', 'unified')}"
                + (f", cl_runtime={runtime}." if runtime else ".")
            )
        repair = result.get("repair")
        if repair:
            self._queue_home_log(f"Repaired AGENTS.md — {repair.get('detail', 'updated')}.")
        rosetta = result.get("rosetta_repair")
        if rosetta:
            self._queue_home_log(f"  Rosetta navigation: {rosetta.get('detail')}")
            for rel in rosetta.get("patched") or []:
                self._queue_home_log(f"    patched: {rel}")
        for warning in result.get("warnings", []):
            self._queue_home_log(f"Warning: {warning}")
        for hint in result.get("hints", []):
            self._queue_home_log(f"Tip: {hint}")
        self._refresh_home_dashboard()

    def _on_explore(self) -> None:
        if not self.config.active_project:
            messagebox.showwarning("No project", "Link a workspace first.")
            return
        linked = Path(self.config.active_project)
        if is_code_workspace_file(linked):
            explore_target = workspace_primary_folder(linked) or linked.parent
        else:
            explore_target = linked
        result = open_path_in_explorer(explore_target)
        if not result.get("ok"):
            messagebox.showerror("Open in Explorer", result.get("error", "Failed to open folder"))
            return
        if hasattr(self, "home_log"):
            self._emit_home_log(f"Opened in Explorer: {result.get('path')}")

    def _toggle_home_guide(self) -> None:
        self._home_guide_expanded = not self._home_guide_expanded
        if self._home_guide_expanded:
            self._home_guide_body.pack(fill="x", padx=0, pady=0)
            self._home_guide_toggle_btn.configure(text="▼")
            self._home_guide_summary.configure(
                text="Quick start, button reference and troubleshooting.",
            )
        else:
            self._home_guide_body.pack_forget()
            self._home_guide_toggle_btn.configure(text="▶")
            self._home_guide_summary.configure(
                text="Collapsed — expand to read the Hive Planner guide.",
            )

    def _build_home_guide_card(self, parent: tk.Frame) -> None:
        guide_card = card(parent)
        header = tk.Frame(guide_card, bg=COLORS["card"])
        header.pack(fill="x", padx=12, pady=(12, 6))

        self._home_guide_toggle_btn = toggle_button(
            header,
            text="▼" if self._home_guide_expanded else "▶",
            command=self._toggle_home_guide,
        )
        self._home_guide_toggle_btn.pack(side="left", padx=(0, 8))
        attach_hover_tooltip(
            self._home_guide_toggle_btn,
            "Expand or collapse the Hive Planner guide.",
        )

        title_block = tk.Frame(header, bg=COLORS["card"])
        title_block.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_block,
            text="How to use Hive Planner",
            font=FONT_BOLD,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            anchor="w",
        ).pack(fill="x")
        self._home_guide_summary = tk.Label(
            title_block,
            text=(
                "Quick start, button reference and troubleshooting."
                if self._home_guide_expanded
                else "Collapsed — expand to read the Hive Planner guide."
            ),
            wraplength=700,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            anchor="w",
        )
        self._home_guide_summary.pack(fill="x", pady=(2, 0))

        self._home_guide_body = tk.Frame(guide_card, bg=COLORS["card"])
        if self._home_guide_expanded:
            self._home_guide_body.pack(fill="x")

        jump_row = tk.Frame(self._home_guide_body, bg=COLORS["card"])
        jump_row.pack(fill="x", padx=12, pady=(0, 6))
        jump_label = tk.Label(jump_row, text="Jump to", font=FONT, bg=COLORS["card"], fg=COLORS["fg"])
        jump_label.pack(side="left")
        jump_box = ttk.Combobox(jump_row, state="readonly", width=32)
        jump_box.pack(side="left")
        self._home_guide_jump = jump_box

        self.home_guide = scrolledtext.ScrolledText(
            self._home_guide_body,
            height=22,
            font=FONT,
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
            padx=14,
            pady=10,
        )
        self.home_guide.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        sections = render_guide(self.home_guide, load_user_guide(self.config))
        self.home_guide.configure(state="disabled")
        bind_mousewheel(self.home_guide)
        positions = dict(sections)
        jump_box.configure(values=[title for title, _position in sections])
        jump_box.set("Choose a section…")
        jump_box.bind(
            "<<ComboboxSelected>>",
            lambda _event: self.home_guide.yview(positions.get(jump_box.get(), "1.0")),
        )
        responsive.Flow(jump_row, stretch=[jump_box])

        guide_actions = tk.Frame(self._home_guide_body, bg=COLORS["card"])
        guide_actions.pack(fill="x", padx=12, pady=(0, 12))
        secondary_button(
            guide_actions,
            "Open guide in Explorer",
            self._on_open_user_guide,
            tooltip="Open the user guide folder in Windows File Explorer.",
        )
        secondary_button(
            guide_actions,
            "Run setup wizard",
            self._on_reset_onboarding,
            tooltip="Walk through first-time setup again. Your linked projects stay as they are.",
        )
        responsive.Flow(guide_actions)

    def _toggle_agent_prompt_templates(self) -> None:
        self._agent_prompt_expanded = not self._agent_prompt_expanded
        if self._agent_prompt_expanded:
            self._agent_prompt_body.pack(fill="x", padx=0, pady=0)
            self._agent_prompt_toggle_btn.configure(text="▼")
            self._agent_prompt_summary.configure(
                text="Copy-paste prompts into your IDE — Rosetta, specs, sources, and cartridges.",
            )
        else:
            self._agent_prompt_body.pack_forget()
            self._agent_prompt_toggle_btn.configure(text="▶")
            self._agent_prompt_summary.configure(
                text="Collapsed — expand to browse and copy agent prompts.",
            )

    def _build_agent_prompt_templates_card(self, parent: tk.Frame) -> None:
        templates = default_agent_prompt_templates()
        titles = [template.title for template in templates]
        saved_title = self._agent_prompt_saved_title
        initial_title = (
            saved_title
            if saved_title in titles
            else (titles[0] if titles else "")
        )
        initial_template = get_agent_prompt_template_by_title(initial_title)

        prompt_card = card(parent)
        header = tk.Frame(prompt_card, bg=COLORS["card"])
        header.pack(fill="x", padx=12, pady=(12, 6))

        self._agent_prompt_toggle_btn = toggle_button(
            header,
            text="▼" if self._agent_prompt_expanded else "▶",
            command=self._toggle_agent_prompt_templates,
        )
        self._agent_prompt_toggle_btn.pack(side="left", padx=(0, 8))
        attach_hover_tooltip(
            self._agent_prompt_toggle_btn,
            "Expand or collapse agent prompt templates.",
        )

        title_block = tk.Frame(header, bg=COLORS["card"])
        title_block.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_block,
            text="Agent prompt templates",
            font=FONT_BOLD,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            anchor="w",
        ).pack(fill="x")
        self._agent_prompt_summary = tk.Label(
            title_block,
            text=(
                "Copy-paste prompts into your IDE — Rosetta, specs, sources, and cartridges."
                if self._agent_prompt_expanded
                else "Collapsed — expand to browse and copy agent prompts."
            ),
            wraplength=700,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            anchor="w",
        )
        self._agent_prompt_summary.pack(fill="x", pady=(2, 0))

        self._agent_prompt_body = tk.Frame(prompt_card, bg=COLORS["card"])
        if self._agent_prompt_expanded:
            self._agent_prompt_body.pack(fill="x")

        picker_row = tk.Frame(self._agent_prompt_body, bg=COLORS["card"])
        picker_row.pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(
            picker_row,
            text="Template",
            bg=COLORS["card"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left", padx=(0, 8))
        self._agent_prompt_var = tk.StringVar(value=initial_title)
        self._agent_prompt_combo = ttk.Combobox(
            picker_row,
            textvariable=self._agent_prompt_var,
            values=titles,
            state="readonly",
            width=52,
        )
        self._agent_prompt_combo.pack(side="left", fill="x", expand=True)
        attach_combobox_tooltip(
            self._agent_prompt_combo,
            "Pick a scenario — session start, implement task, Load Sources, memory promotion, etc.",
        )

        self._agent_prompt_desc = tk.Label(
            self._agent_prompt_body,
            text=initial_template.description if initial_template else "",
            wraplength=760,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
        )
        self._agent_prompt_desc.pack(anchor="w", padx=12, pady=(0, 6))

        self._agent_prompt_preview = scrolledtext.ScrolledText(
            self._agent_prompt_body,
            height=7,
            font=("Consolas", 9),
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        self._agent_prompt_preview.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        bind_mousewheel(self._agent_prompt_preview)

        prompt_actions = tk.Frame(self._agent_prompt_body, bg=COLORS["card"])
        prompt_actions.pack(fill="x", padx=12, pady=(0, 12))
        primary_button(
            prompt_actions,
            "Copy prompt",
            self._on_copy_agent_prompt,
            tooltip="Copy the selected prompt to the clipboard — paste into the IDE chat.",
        )
        secondary_button(
            prompt_actions,
            "Copy all templates",
            self._on_copy_all_agent_prompts,
            tooltip="Copy every template as markdown for docs or sharing.",
        )
        responsive.Flow(prompt_actions)
        responsive.Flow(picker_row, stretch=[self._agent_prompt_combo])

        if initial_template:
            self._show_agent_prompt_template(initial_template)
        self._agent_prompt_combo.bind("<<ComboboxSelected>>", self._on_agent_prompt_selected)

    def _toggle_rosetta_eject(self) -> None:
        self._rosetta_eject_expanded = not self._rosetta_eject_expanded
        if self._rosetta_eject_expanded:
            self._rosetta_eject_body.pack(fill="x", padx=0, pady=0)
            self._rosetta_eject_toggle_btn.configure(text="▼")
            self._rosetta_eject_summary.configure(
                text="Portable planning pack for Gemini, Perplexity, or ChatGPT — teaches hook tagging and Rosetta legend output.",
            )
            self._refresh_rosetta_eject_preview()
        else:
            self._rosetta_eject_body.pack_forget()
            self._rosetta_eject_toggle_btn.configure(text="▶")
            self._rosetta_eject_summary.configure(
                text="Collapsed — expand to export a Rosetta cartridge for external planning AIs.",
            )

    def _rosetta_eject_scope_key(self) -> str:
        from hive_planner.launcher.config import normalize_project_path

        if not self.config.active_project:
            return ""
        return normalize_project_path(self.config.active_project)

    def _saved_rosetta_eject_project_name(self) -> str | None:
        key = self._rosetta_eject_scope_key()
        if key:
            saved = (self._rosetta_eject_project_names.get(key) or "").strip()
            return saved or None
        saved = (self._rosetta_eject_project_names.get("__default__") or "").strip()
        return saved or None

    def _sync_rosetta_eject_for_active(self) -> None:
        """Retarget Rosetta name/preview when the active linked project changes (soft refresh)."""
        if not hasattr(self, "_rosetta_eject_name_var"):
            return
        scope = self._rosetta_eject_scope_key()
        if getattr(self, "_rosetta_eject_synced_scope", None) == scope:
            return
        from hive_planner.rosetta_eject import infer_project_name

        try:
            saved = self._saved_rosetta_eject_project_name()
            default_name = saved if saved else infer_project_name(self._active_linked_root())
            self._rosetta_eject_name_var.set(default_name)
            self._rosetta_eject_synced_scope = scope
            if getattr(self, "_rosetta_eject_expanded", False):
                self._refresh_rosetta_eject_preview()
        except tk.TclError:
            return

    def _rosetta_eject_project_name(self) -> str:
        from hive_planner.rosetta_eject import infer_project_name

        if hasattr(self, "_rosetta_eject_name_var"):
            name = self._rosetta_eject_name_var.get().strip()
            if name:
                return name
        saved = self._saved_rosetta_eject_project_name()
        if saved:
            return saved
        root = self._active_linked_root()
        return infer_project_name(root)

    def _save_rosetta_eject_project_name(self) -> None:
        if not hasattr(self, "_rosetta_eject_name_var"):
            return
        name = self._rosetta_eject_name_var.get().strip()
        key = self._rosetta_eject_scope_key() or "__default__"
        if name:
            self._rosetta_eject_project_names[key] = name
        else:
            self._rosetta_eject_project_names.pop(key, None)

    def _refresh_rosetta_eject_preview(self) -> None:
        if not hasattr(self, "_rosetta_eject_preview"):
            return
        from hive_planner.rosetta_eject import build_session_start_prompt

        text = build_session_start_prompt(project_name=self._rosetta_eject_project_name())
        self._rosetta_eject_preview.configure(state="normal")
        self._rosetta_eject_preview.delete("1.0", "end")
        self._rosetta_eject_preview.insert("1.0", text)
        self._rosetta_eject_preview.configure(state="disabled")

    def _build_rosetta_eject_card(self, parent: tk.Frame) -> None:
        from hive_planner.rosetta_eject import (
            CONTRACT_FILENAME,
            ROSETTA_CARTRIDGE_BLURB,
            ROSETTA_EJECT_TOOLTIP,
            infer_project_name,
        )

        eject_card = card(parent)
        header = tk.Frame(eject_card, bg=COLORS["card"])
        header.pack(fill="x", padx=12, pady=(12, 6))

        self._rosetta_eject_toggle_btn = toggle_button(
            header,
            text="▼" if self._rosetta_eject_expanded else "▶",
            command=self._toggle_rosetta_eject,
        )
        self._rosetta_eject_toggle_btn.pack(side="left", padx=(0, 8))
        attach_hover_tooltip(
            self._rosetta_eject_toggle_btn,
            ROSETTA_EJECT_TOOLTIP,
        )

        title_block = tk.Frame(header, bg=COLORS["card"])
        title_block.pack(side="left", fill="x", expand=True)
        title_label = tk.Label(
            title_block,
            text="Rosetta cartridge eject",
            font=FONT_BOLD,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            anchor="w",
        )
        title_label.pack(fill="x")
        attach_hover_tooltip(title_label, ROSETTA_EJECT_TOOLTIP)
        self._rosetta_eject_summary = tk.Label(
            title_block,
            text=(
                "Portable planning pack for Gemini, Perplexity, or ChatGPT — teaches hook tagging and Rosetta legend output."
                if self._rosetta_eject_expanded
                else "Collapsed — expand to export a Rosetta cartridge for external planning AIs."
            ),
            wraplength=700,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            anchor="w",
        )
        self._rosetta_eject_summary.pack(fill="x", pady=(2, 0))

        self._rosetta_eject_body = tk.Frame(eject_card, bg=COLORS["card"])
        if self._rosetta_eject_expanded:
            self._rosetta_eject_body.pack(fill="x")

        intro = tk.Label(
            self._rosetta_eject_body,
            text=ROSETTA_CARTRIDGE_BLURB,
            wraplength=700,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            anchor="w",
        )
        intro.pack(anchor="w", padx=12, pady=(0, 4))
        steps = tk.Label(
            self._rosetta_eject_body,
            text=(
                f"1. Copy or export {CONTRACT_FILENAME} and upload it to your planning AI.\n"
                "2. Paste the session prompt below as your first message.\n"
                "3. Save the produced Planning Rosetta Stone to docs/planning-rosetta-stone.md."
            ),
            wraplength=700,
            justify="left",
            bg=COLORS["card"],
            fg=COLORS["muted"],
            font=FONT_SUBTITLE,
            anchor="w",
        )
        steps.pack(anchor="w", padx=12, pady=(0, 8))

        name_row = tk.Frame(self._rosetta_eject_body, bg=COLORS["card"])
        name_row.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(name_row, text="Project name", font=FONT, bg=COLORS["card"], fg=COLORS["fg"]).pack(side="left")
        saved_name = self._saved_rosetta_eject_project_name()
        default_name = saved_name if saved_name else infer_project_name(self._active_linked_root())
        self._rosetta_eject_name_var = tk.StringVar(value=default_name)
        self._rosetta_eject_synced_scope = self._rosetta_eject_scope_key()
        name_entry = tk.Entry(
            name_row,
            textvariable=self._rosetta_eject_name_var,
            font=FONT,
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
        )
        name_entry.pack(side="left", fill="x", expand=True, padx=(8, 0))
        name_entry.bind("<KeyRelease>", self._on_rosetta_eject_name_changed)

        self._rosetta_eject_preview = scrolledtext.ScrolledText(
            self._rosetta_eject_body,
            height=8,
            font=FONT,
            bg=COLORS["secondary"],
            fg=COLORS["fg"],
            relief="flat",
            wrap="word",
        )
        self._rosetta_eject_preview.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        bind_mousewheel(self._rosetta_eject_preview)
        self._refresh_rosetta_eject_preview()

        eject_actions = tk.Frame(self._rosetta_eject_body, bg=COLORS["card"])
        eject_actions.pack(fill="x", padx=12, pady=(0, 12))
        secondary_button(
            eject_actions,
            "Copy session prompt",
            self._on_copy_rosetta_session_prompt,
            tooltip="Paste after uploading the contract — tells the AI to tag hooks and deliver a Rosetta Stone legend.",
        )
        secondary_button(
            eject_actions,
            "Copy contract",
            self._on_copy_rosetta_contract,
            tooltip="The cartridge core — upload this markdown file to Gemini, Perplexity, or ChatGPT.",
        )
        secondary_button(
            eject_actions,
            "Export to folder…",
            self._on_export_rosetta_cartridge,
            tooltip="Save the full Rosetta cartridge (contract, session prompt, README) to a folder for upload.",
        )
        responsive.Flow(eject_actions)
        responsive.Flow(name_row, stretch=[name_entry])

    def _on_rosetta_eject_name_changed(self, _event=None) -> None:
        self._save_rosetta_eject_project_name()
        self._refresh_rosetta_eject_preview()

    def _on_copy_rosetta_session_prompt(self) -> None:
        from hive_planner.rosetta_eject import build_session_start_prompt

        self._save_rosetta_eject_project_name()
        text = build_session_start_prompt(project_name=self._rosetta_eject_project_name())
        self._copy_text_to_clipboard(text)
        self._emit_home_log("Copied Rosetta session-start prompt to clipboard.")
        messagebox.showinfo(
            "Copied",
            "Session prompt copied — upload the contract to your planning AI, then paste this prompt.",
            parent=self.root,
        )

    def _on_copy_rosetta_contract(self) -> None:
        from hive_planner.rosetta_eject import RosettaEjectError, load_session_contract_text

        root = self._active_linked_root()
        try:
            text = load_session_contract_text(repo_root=root)
        except RosettaEjectError as exc:
            messagebox.showerror("Rosetta eject", str(exc), parent=self.root)
            return
        self._copy_text_to_clipboard(text)
        self._emit_home_log("Copied Rosetta Planning Session Contract to clipboard.")
        messagebox.showinfo(
            "Copied",
            "Rosetta Planning Session Contract copied — upload this file to Perplexity, Gemini, ChatGPT, or Claude.",
            parent=self.root,
        )

    def _on_export_rosetta_cartridge(self) -> None:
        from hive_planner.rosetta_eject import RosettaEjectError, eject_rosetta_cartridge

        self._save_rosetta_eject_project_name()
        initial = self._active_linked_root() or Path.home()
        folder = filedialog.askdirectory(
            title="Export Rosetta cartridge to folder",
            initialdir=str(initial),
        )
        if not folder:
            return
        root = self._active_linked_root()
        try:
            result = eject_rosetta_cartridge(
                Path(folder),
                repo_root=root,
                project_name=self._rosetta_eject_project_name(),
            )
        except RosettaEjectError as exc:
            messagebox.showerror("Rosetta eject", str(exc), parent=self.root)
            return
        self._emit_home_log(f"Rosetta cartridge ejected to {result.output_dir}")
        for rel in result.files_written:
            self._emit_home_log(f"  {rel}")
        messagebox.showinfo(
            "Rosetta eject",
            f"Exported to:\n{result.output_dir}\n\nUpload {result.contract_path.name} to your planning AI, "
            f"then paste {result.prompt_path.name}.",
            parent=self.root,
        )

    def _agent_prompt_template_by_title(self, title: str):
        return get_agent_prompt_template_by_title(title)

    def _show_agent_prompt_template(self, template) -> None:
        if template is None:
            self._agent_prompt_desc.configure(text="")
            self._agent_prompt_preview.configure(state="normal")
            self._agent_prompt_preview.delete("1.0", "end")
            self._agent_prompt_preview.configure(state="disabled")
            return
        self._agent_prompt_desc.configure(text=template.description)
        self._agent_prompt_preview.configure(state="normal")
        self._agent_prompt_preview.delete("1.0", "end")
        self._agent_prompt_preview.insert("1.0", template.prompt)
        self._agent_prompt_preview.configure(state="disabled")

    def _on_agent_prompt_selected(self, _event=None) -> None:
        title = self._agent_prompt_var.get()
        self._agent_prompt_saved_title = title
        self._show_agent_prompt_template(self._agent_prompt_template_by_title(title))

    def _selected_agent_prompt_title(self) -> str:
        if hasattr(self, "_agent_prompt_var"):
            try:
                title = self._agent_prompt_var.get().strip()
            except tk.TclError:
                title = ""
            if title:
                return title
        return (self._agent_prompt_saved_title or "").strip()

    def _copy_text_to_clipboard(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    def _on_copy_agent_prompt(self) -> None:
        title = self._selected_agent_prompt_title()
        template = self._agent_prompt_template_by_title(title)
        if template is None:
            messagebox.showwarning(
                "Agent prompts",
                "Select a template from the list before copying.",
                parent=self.root,
            )
            return
        self._copy_text_to_clipboard(template.prompt)
        self._emit_home_log(f"Copied agent prompt: {template.title}")
        messagebox.showinfo(
            "Copied",
            f"Prompt copied — paste into the IDE chat.\n\n{template.title}",
            parent=self.root,
        )

    def _on_copy_all_agent_prompts(self) -> None:
        from hive_planner.launcher.agent_prompt_templates import format_agent_prompt_templates_markdown

        text = format_agent_prompt_templates_markdown()
        self._copy_text_to_clipboard(text)
        count = len(default_agent_prompt_templates())
        self._emit_home_log(f"Copied all {count} agent prompt templates (markdown)")
        messagebox.showinfo(
            "Copied",
            f"All {count} templates copied as markdown.",
            parent=self.root,
        )

    def _on_open_user_guide(self) -> None:
        path = user_guide_path(self.config)
        if not path.is_file():
            messagebox.showwarning("Guide not found", f"Could not find:\n{path}")
            return
        result = open_path_in_explorer(path.parent)
        if not result.get("ok"):
            messagebox.showerror("Open guide", result.get("error", "Failed to open guide folder"))
            return
        messagebox.showinfo("User guide", f"Open this file in the folder:\n{path.name}")

    def _show_workspace_picker(self, *, open_after_link: bool = False) -> None:
        self.config = load_config()
        linked_paths = {
            normalize_project_path(entry) for entry in self.config.recent_projects if entry
        }
        workspaces = discover_workspaces()
        editors = {editor.name: editor.key for editor in ide_projects.installed_editors()}
        sources = {ide_projects.editor_name(w.source): w.source for w in workspaces if w.source}
        dialog = self._dialog()
        dialog.title("Add workspace link")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.configure(bg=COLORS["bg"])
        # Sized for the zoom level, but never larger than the screen.
        wide, high = dialog.winfo_screenwidth() - 40, dialog.winfo_screenheight() - 80
        px = settings_ui.px
        dialog.geometry(f"{min(px(dialog, 640), wide)}x{min(px(dialog, 500), high)}")
        dialog.minsize(min(px(dialog, 520), wide), min(px(dialog, 400), high))

        tk.Label(
            dialog,
            text="Add workspace link",
            font=FONT_TITLE,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
        ).pack(anchor="w", padx=16, pady=(16, 4))
        intro = tk.Label(
            dialog,
            text="Pick a recent project from any of your IDEs, or browse to a folder or project file. "
            "Links are saved only in Hive Planner — your IDE is not changed.",
            wraplength=590,
            justify="left",
            anchor="w",
            font=FONT_SUBTITLE,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
        )
        intro.pack(fill="x", padx=16, pady=(0, 12))
        responsive.wrap_to_width(intro)

        def choice_row(label: str, values: list[str], variable: tk.StringVar) -> tuple[tk.Frame, ttk.Combobox]:
            row = tk.Frame(dialog, bg=COLORS["bg"])
            tk.Label(row, text=label, width=18, anchor="w", font=FONT, bg=COLORS["bg"], fg=COLORS["fg"]).pack(
                side="left"
            )
            box = ttk.Combobox(row, textvariable=variable, values=values, state="readonly", width=28)
            box.pack(side="left")
            return row, box

        show_all = "All IDEs"
        show_var = tk.StringVar(master=dialog, value=show_all)
        show_row, show_box = choice_row("Show projects from", [show_all, *sources], show_var)
        show_row.pack(fill="x", padx=16, pady=(0, 8))

        # Packed from the bottom first, so a short window shrinks the list and never hides the buttons.
        actions = tk.Frame(dialog, bg=COLORS["bg"])
        actions.pack(side="bottom", fill="x", padx=16, pady=(0, 16))
        use_default = "Default (from Settings)"
        open_var = tk.StringVar(master=dialog, value=use_default)
        open_row, open_box = choice_row("Open with", [use_default, *editors], open_var)
        open_row.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
        chosen_by_person = [False]

        list_card = tk.Frame(dialog, bg=COLORS["card"], highlightbackground=COLORS["border"], highlightthickness=1)
        list_card.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        picker_list = tk.Listbox(
            list_card,
            font=FONT,
            bg=COLORS["card"],
            fg=COLORS["fg"],
            selectbackground=COLORS["primary"],
            selectforeground="white",
            activestyle="none",
            relief="flat",
            highlightthickness=0,
            exportselection=False,
        )
        picker_list.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        picker_scroll = ttk.Scrollbar(list_card, orient="vertical", command=picker_list.yview)
        picker_scroll.pack(side="right", fill="y", pady=8)
        picker_list.configure(yscrollcommand=picker_scroll.set)
        bind_mousewheel(picker_scroll, target=picker_list)
        bind_mousewheel(list_card, target=picker_list)
        bind_mousewheel(picker_list)

        workspace_rows: list[CursorWorkspace] = []

        def suggestion(workspace: CursorWorkspace) -> str:
            """The IDE a new link should be tied to: the one it came from, when Settings leaves that open
            and Hive would otherwise open it in a different one. "" ties it to none."""
            if self.config.ide or self.config.cursor_executable.strip():
                return ""
            if workspace.source not in editors.values():
                return ""
            automatic = ide_for_project(Path(workspace.path))[0] or "cursor"
            return "" if workspace.source == automatic else workspace.source

        def follow_selection(_event=None) -> None:
            """Show what Add link will use, unless the person already chose."""
            selection = picker_list.curselection()
            if chosen_by_person[0] or not selection or not workspace_rows:
                return
            workspace = workspace_rows[selection[0]]
            key = normalize_project_path(workspace.path)
            ide_key = self.config.project_ides.get(key, "") if key in linked_paths else suggestion(workspace)
            name = ide_projects.editor_name(ide_key)
            open_var.set(name if name in editors else use_default)

        def fill_list(_event=None) -> None:
            wanted = sources.get(show_var.get(), "")
            workspace_rows.clear()
            seen: set[str] = set()
            for workspace in workspaces:
                if wanted and workspace.source != wanted:
                    continue
                key = normalize_project_path(workspace.path)
                if key not in seen:
                    seen.add(key)
                    workspace_rows.append(workspace)
            picker_list.delete(0, "end")
            for workspace in workspace_rows:
                label = format_workspace_picker_label(workspace)
                if normalize_project_path(workspace.path) in linked_paths:
                    label = f"{label}  (linked)"
                picker_list.insert("end", label)
            if workspace_rows:
                picker_list.selection_set(0)
                follow_selection()
            else:
                picker_list.insert("end", "(No recent projects found — use Browse folder…)")

        def person_chose(_event=None) -> None:
            chosen_by_person[0] = True

        show_box.bind("<<ComboboxSelected>>", fill_list)
        open_box.bind("<<ComboboxSelected>>", person_chose)
        picker_list.bind("<<ListboxSelect>>", follow_selection)
        fill_list()

        def finish_link(path: Path, ide_key: str | None) -> None:
            """``ide_key`` None keeps what the link already has."""
            key = normalize_project_path(path)
            previous = self.config.project_ides.get(key, "")
            if ide_key is not None:
                self._set_project_ide(key, ide_key)
            if not self._link_workspace(path):
                self._set_project_ide(key, previous)
            elif open_after_link:
                self._on_open_cursor()

        def link_selected() -> None:
            selection = picker_list.curselection()
            if not selection or not workspace_rows:
                messagebox.showwarning(
                    "No selection",
                    "Pick a project from the list, or use Browse folder…",
                    parent=dialog,
                )
                return
            workspace = workspace_rows[selection[0]]
            if not workspace.exists:
                messagebox.showerror(
                    "Missing folder",
                    f"That workspace folder no longer exists:\n{workspace.path}\n\n"
                    "Pick another project or browse to a valid folder.",
                    parent=dialog,
                )
                return
            if chosen_by_person[0]:
                ide_key = editors.get(open_var.get(), "")
            elif normalize_project_path(workspace.path) in linked_paths:
                ide_key = None  # already linked: keep what it has
            else:
                ide_key = suggestion(workspace)
            dialog.destroy()
            finish_link(Path(workspace.path), ide_key)

        def browsed_choice() -> str | None:
            """For a browsed path only a choice the person made counts, not the one the list suggested."""
            return editors.get(open_var.get(), "") if chosen_by_person[0] else None

        def browse_folder() -> None:
            ide_key = browsed_choice()
            dialog.destroy()
            path = filedialog.askdirectory(title="Choose project folder")
            if path:
                finish_link(Path(path), ide_key)

        def browse_file() -> None:
            ide_key = browsed_choice()
            dialog.destroy()
            path = filedialog.askopenfilename(title="Choose project file", filetypes=ide_projects.BROWSE_FILE_TYPES)
            if path:
                finish_link(Path(path), ide_key)

        primary_button(actions, "Add link", link_selected)
        secondary_button(actions, "Browse folder…", browse_folder)
        secondary_button(actions, "Browse file…", browse_file)
        secondary_button(actions, "Cancel", dialog.destroy)

        picker_list.bind("<Double-Button-1>", lambda _event: link_selected())
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.wait_window()

    def _set_project_ide(self, key: str, ide_key: str) -> None:
        """Remember which IDE opens one link. "" forgets it, so Settings decides."""
        if ide_key == self.config.project_ides.get(key, ""):
            return
        if ide_key:
            self.config.project_ides[key] = ide_key
        else:
            self.config.project_ides.pop(key, None)
        save_config(self.config)

    def _link_workspace(self, path: Path, *, notify: bool = True) -> bool:
        workspace = classify_workspace(path)
        if not workspace.exists:
            messagebox.showerror("Workspace not found", f"Path does not exist:\n{workspace.path}")
            if hasattr(self, "recent_list") and callable(getattr(self.recent_list, "delete", None)):
                self._populate_recent_list()
            return False

        target = Path(workspace.path)
        hive_folder = (
            resolve_linked_project_root(target)
            or pick_hive_bootstrap_target(target)
            or workspace_primary_folder(target)
            or target
        )
        # Keep in-memory Settings (python/cursor paths, etc.) — do not load_config().
        bootstrap_target = pick_hive_bootstrap_target(hive_folder) or hive_folder
        state = summarize_bootstrap_state(bootstrap_target)
        already_known = any(
            normalize_project_path(entry) == normalize_project_path(target)
            for entry in self.config.recent_projects
        )

        needs_setup = notify and (
            state.is_empty
            or state.needs_handoff_repair
            or (not state.hive_ready and (state.has_partial_hive or not already_known))
            or (state.hive_ready and not already_known)
        )
        if needs_setup:
            choice = self._prompt_link_bootstrap_setup(
                bootstrap_target,
                state,
                workspace_label=workspace.name,
            )
            if choice is None:
                return False
            if choice.action == "link_only":
                self.config.add_recent_project(target)
                save_config(self.config)
                _, repair = prepare_linked_project_root(target, repair_agents=True)
                self._queue_handoff_repair_warning(state)
                if notify:
                    messagebox.showinfo(
                        "Workspace linked",
                        f"{workspace.name}\n\nLinked without changing Hive planning files.",
                    )
                self._refresh_home_dashboard(reload_config=False)
                return True
            return self._bootstrap_and_activate(
                bootstrap_target,
                notify=notify,
                link_path=target,
                profile=choice.profile,
                agent_handoff=choice.agent_handoff,
                cl_runtime=choice.cl_runtime,
                setup_action=choice.action,
            )

        self.config.add_recent_project(target)
        save_config(self.config)
        _, repair = prepare_linked_project_root(target, repair_agents=True)
        self._queue_handoff_repair_warning(state)
        if notify:
            if state.hive_ready and bootstrap_target.is_dir():
                summary = summarize_linked_project(target, repair_agents=False)
                profile = summary.bootstrap_profile or "—"
                feature_line = summary.active_feature or "—"
                if repair and repair.repaired:
                    feature_line = repair.feature or feature_line
                messagebox.showinfo(
                    "Workspace linked",
                    f"{workspace.name}\n\nProfile: {profile}\nFeature: {feature_line}",
                )
            else:
                messagebox.showinfo(
                    "Workspace linked",
                    f"Linked: {workspace.name}\n\n"
                    "Use Open in IDE to launch it. Add Hive planning files when you want health checks.",
                )
        self._refresh_home_dashboard(reload_config=False)
        return True

    def _on_link_workspace(self) -> None:
        self._show_workspace_picker()

    def _prompt_link_bootstrap_setup(
        self,
        bootstrap_target: Path,
        state: BootstrapState,
        *,
        workspace_label: str,
    ) -> LinkBootstrapChoice | None:
        from hive_planner.agent_handoff import normalize_agent_handoff_mode
        from hive_planner.cl_runtime import resolve_cl_runtime

        cfg = load_config()
        dialog = self._dialog()
        if state.hive_ready and state.needs_handoff_repair:
            dialog.title("Repair Hive handoff")
        elif state.hive_ready:
            dialog.title("Hive project found")
        elif state.is_empty:
            dialog.title("Set up this folder?")
        else:
            dialog.title("Add Hive planning files?")
        dialog.configure(bg=COLORS["bg"])
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.geometry("560x520")

        profile_var = tk.StringVar(value=cfg.default_profile)
        handoff_var = tk.StringVar(value=cfg.default_agent_handoff)
        try:
            default_runtime = resolve_cl_runtime(bootstrap_target)
        except OSError:
            default_runtime = "ide"
        cl_runtime_var = tk.StringVar(value=default_runtime)

        if state.hive_ready and state.needs_handoff_repair and not state.has_partial_hive:
            default_action = "add_missing"
        elif state.has_existing_hive_files and state.allows_add_missing:
            default_action = "add_missing"
        elif state.has_existing_hive_files:
            default_action = "link_only"
        elif state.is_empty:
            default_action = "create"
        else:
            default_action = "add_missing"
        action_var = tk.StringVar(value=default_action)

        result: list[LinkBootstrapChoice | None] = [None]

        tk.Label(
            dialog,
            text=workspace_label,
            font=FONT_TITLE,
            bg=COLORS["bg"],
            fg=COLORS["fg"],
        ).pack(anchor="w", padx=16, pady=(16, 4))
        tk.Label(
            dialog,
            text=f"Hive files target:\n{bootstrap_target}",
            justify="left",
            wraplength=520,
            bg=COLORS["bg"],
            fg=COLORS["muted"],
            font=FONT,
        ).pack(anchor="w", padx=16, pady=(0, 8))

        if state.hive_ready and state.needs_handoff_repair:
            missing_preview = ", ".join(state.handoff_missing[:4])
            if len(state.handoff_missing) > 4:
                missing_preview += f", +{len(state.handoff_missing) - 4} more"
            tk.Label(
                dialog,
                text=f"Unified handoff incomplete — missing: {missing_preview}",
                justify="left",
                wraplength=520,
                bg=COLORS["bg"],
                fg=COLORS["muted"],
                font=FONT,
            ).pack(anchor="w", padx=16, pady=(0, 8))

        body = tk.Frame(dialog, bg=COLORS["bg"])
        body.pack(fill="both", expand=True, padx=16)

        profile_row = tk.Frame(body, bg=COLORS["bg"])
        profile_row.pack(fill="x", pady=4)
        tk.Label(profile_row, text="Profile", width=14, anchor="w", bg=COLORS["bg"], fg=COLORS["fg"], font=FONT).pack(
            side="left"
        )
        ttk.Combobox(
            profile_row,
            textvariable=profile_var,
            values=["full", "minimal"],
            state="readonly",
            width=30,
        ).pack(side="left", fill="x", expand=True)

        handoff_row = tk.Frame(body, bg=COLORS["bg"])
        handoff_row.pack(fill="x", pady=4)
        tk.Label(
            handoff_row,
            text="Agent handoff",
            width=14,
            anchor="w",
            bg=COLORS["bg"],
            fg=COLORS["fg"],
            font=FONT,
        ).pack(side="left")
        ttk.Combobox(
            handoff_row,
            textvariable=handoff_var,
            values=["unified", "off"],
            state="readonly",
            width=30,
        ).pack(side="left", fill="x", expand=True)

        cl_row = tk.Frame(body, bg=COLORS["bg"])
        cl_row.pack(fill="x", pady=4)
        tk.Label(cl_row, text="CL runtime", width=14, anchor="w", bg=COLORS["bg"], fg=COLORS["fg"], font=FONT).pack(
            side="left"
        )
        ttk.Combobox(
            cl_row,
            textvariable=cl_runtime_var,
            values=["ide", "headless"],
            state="readonly",
            width=30,
        ).pack(side="left", fill="x", expand=True)

        if state.has_existing_hive_files:
            tk.Label(
                body,
                text="Existing Hive files detected:",
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                font=FONT_BOLD,
            ).pack(anchor="w", pady=(12, 4))
            for value, label in (
                ("link_only", "Link only — add workspace to list without changing files"),
                (
                    "add_missing",
                    "Add missing files only — keep existing Hive files; fill gaps",
                ),
                (
                    "overwrite",
                    "Overwrite bootstrap files — replace START_HERE, AGENTS, rosetta, and profile metadata",
                ),
            ):
                if value == "add_missing" and not state.allows_add_missing:
                    continue
                tk.Radiobutton(
                    body,
                    text=label,
                    variable=action_var,
                    value=value,
                    bg=COLORS["bg"],
                    fg=COLORS["fg"],
                    activebackground=COLORS["bg"],
                    activeforeground=COLORS["fg"],
                    selectcolor=COLORS["card"],
                    anchor="w",
                    justify="left",
                    font=FONT,
                    wraplength=500,
                ).pack(anchor="w", pady=2)
            if action_var.get() == "add_missing" and not state.allows_add_missing:
                action_var.set("link_only")
        else:
            tk.Label(
                body,
                text="Setup choice:",
                bg=COLORS["bg"],
                fg=COLORS["fg"],
                font=FONT_BOLD,
            ).pack(anchor="w", pady=(12, 4))
            for value, label in (
                ("create", "Create Hive planning files in this folder"),
                ("link_only", "Link without Hive files — add workspace to list only"),
            ):
                tk.Radiobutton(
                    body,
                    text=label,
                    variable=action_var,
                    value=value,
                    bg=COLORS["bg"],
                    fg=COLORS["fg"],
                    activebackground=COLORS["bg"],
                    activeforeground=COLORS["fg"],
                    selectcolor=COLORS["card"],
                    anchor="w",
                    justify="left",
                    font=FONT,
                    wraplength=500,
                ).pack(anchor="w", pady=2)

        actions = tk.Frame(dialog, bg=COLORS["bg"])
        actions.pack(fill="x", padx=16, pady=(8, 16))

        def _confirm() -> None:
            action = action_var.get()
            if action == "overwrite" and not messagebox.askyesno(
                "Overwrite Hive files?",
                "This will overwrite core bootstrap files (START_HERE.md, AGENTS.md, "
                "docs/planning-rosetta-stone.md, and profile metadata).\n\n"
                "Other project files are kept. Continue?",
            ):
                return
            result[0] = LinkBootstrapChoice(
                action=action,  # type: ignore[arg-type]
                profile=profile_var.get().strip() or cfg.default_profile,
                agent_handoff=normalize_agent_handoff_mode(handoff_var.get(), default=cfg.default_agent_handoff),
                cl_runtime=cl_runtime_var.get().strip() or "ide",
            )
            dialog.destroy()

        def _cancel() -> None:
            result[0] = None
            dialog.destroy()

        primary_button(actions, "Continue", _confirm)
        secondary_button(actions, "Cancel", _cancel)
        dialog.protocol("WM_DELETE_WINDOW", _cancel)
        dialog.wait_window()
        return result[0]

    def _bootstrap_and_activate(
        self,
        path: Path,
        *,
        notify: bool = True,
        force: bool = False,
        link_path: Path | None = None,
        profile: str | None = None,
        agent_handoff: str | None = None,
        cl_runtime: str | None = None,
        setup_action: str | None = None,
    ) -> bool:
        from hive_planner.agent_handoff import AGENT_HANDOFF_UNIFIED, normalize_agent_handoff_mode

        cfg = load_config()
        # Prefer the live in-memory config (preserves unsaved Settings). Tests and
        # cold paths may not have set self.config yet — fall back to the disk load.
        if getattr(self, "config", None) is None:
            self.config = cfg
        bootstrap_target = pick_hive_bootstrap_target(path) or path
        state = summarize_bootstrap_state(bootstrap_target)
        resolved_profile = (profile or cfg.default_profile).strip() or cfg.default_profile
        resolved_handoff = normalize_agent_handoff_mode(
            agent_handoff or cfg.default_agent_handoff,
            default=cfg.default_agent_handoff,
        )
        resolved_cl_runtime = (cl_runtime or "ide").strip() or "ide"

        action = setup_action
        if action is None and state.has_existing_hive_files:
            choice = self._prompt_link_bootstrap_setup(
                bootstrap_target,
                state,
                workspace_label=bootstrap_target.name,
            )
            if choice is None:
                return False
            action = choice.action
            resolved_profile = choice.profile
            resolved_handoff = choice.agent_handoff
            resolved_cl_runtime = choice.cl_runtime

        if action == "link_only":
            self.config.add_recent_project(link_path or path)
            save_config(self.config)
            prepare_linked_project_root(link_path or path, repair_agents=True)
            self._queue_handoff_repair_warning(state)
            self._refresh_home_dashboard(reload_config=False)
            return True

        init_force = force
        if action == "overwrite":
            init_force = True
        elif action == "add_missing":
            init_force = False
        elif action == "create":
            init_force = not state.is_empty and not state.has_partial_hive
        elif state.has_existing_hive_files and not init_force:
            init_force = False

        result = run_project_init(
            cfg,
            target=bootstrap_target,
            name=bootstrap_target.name,
            profile=resolved_profile,
            git_init=False,
            force=init_force,
            agent_handoff=resolved_handoff,
            cl_runtime=resolved_cl_runtime if resolved_handoff == AGENT_HANDOFF_UNIFIED else None,
        )
        if not result.get("ok"):
            detail = result.get("error", "Could not create Hive project.")
            if result.get("files_written"):
                detail = (
                    f"{detail}\n\nPartial bootstrap — {len(result['files_written'])} file(s) written to:\n"
                    f"{result.get('target', bootstrap_target)}"
                )
            messagebox.showerror("Setup failed", detail)
            self._queue_home_log(detail)
            if result.get("files_written"):
                self.config.add_recent_project(link_path or path)
                save_config(self.config)
                prepare_linked_project_root(link_path or path, repair_agents=True)
            self._refresh_home_dashboard(reload_config=False)
            return False
        self.config.add_recent_project(link_path or path)
        save_config(self.config)
        prepare_linked_project_root(link_path or path, repair_agents=True)
        if notify:
            messagebox.showinfo(
                "Hive project ready",
                f"Created planning files in:\n{bootstrap_target}\n\n"
                f"Profile: {resolved_profile}\nHandoff: {resolved_handoff}",
            )
        self._refresh_home_dashboard(reload_config=False)
        return True

    def _projects_tab_selected(self) -> bool:
        notebook = getattr(self, "notebook", None)
        if notebook is None:
            return False
        try:
            if not notebook.winfo_exists():
                return False
            return str(notebook.tab(notebook.select(), "text")).strip().lower() == "projects"
        except tk.TclError:
            return False

    def _resolve_open_cursor_target(self) -> str | None:
        """Pick which linked path Open in IDE should launch.

        On the Projects tab, prefer a valid list selection (highlighted row). Elsewhere
        (Home), prefer active_project so the dashboard's Active project is what opens.
        Fall back to the first recent link that still exists on disk.
        """
        from hive_planner.launcher.config import first_existing_recent_project

        if self._projects_tab_selected():
            selected: Path | None = None
            if hasattr(self, "recent_list") and hasattr(self, "_recent_project_paths"):
                try:
                    selected = self._selected_recent_path()
                except (IndexError, tk.TclError, AttributeError):
                    selected = None
            if selected is not None:
                selected_s = normalize_project_path(selected)
                if selected_s and _linked_path_exists(selected_s):
                    return selected_s

        active = normalize_project_path(self.config.active_project) if self.config.active_project else ""
        if active and _linked_path_exists(active):
            return active

        fallback = first_existing_recent_project(self.config)
        return fallback or None

    def _on_open_cursor(self) -> None:
        root = self._resolve_open_cursor_target()
        if not root:
            if messagebox.askyesno(
                "No linked workspace",
                "Link a project first?\n\n"
                "Pick one from your IDE's recent list, or browse to your repo folder.",
            ):
                self._show_workspace_picker(open_after_link=True)
            return
        # Keep Home/dashboard in sync when opening a list selection that was not active yet.
        if normalize_project_path(self.config.active_project or "") != normalize_project_path(root):
            # Do not load_config() here — that would discard unsaved Settings tab edits.
            self.config.add_recent_project(Path(root))
            save_config(self.config)
            if self._dashboard_alive():
                # Refresh header/status/CI/Rosetta/Output for the newly active project.
                self._soft_refresh_dashboard(reload_config=False)
            else:
                # Dashboard not built yet — still retarget scoped in-memory state.
                self._sync_home_log_for_active()
                self._sync_pending_memory_for_active()
                self._sync_ci_report_for_active()
                if hasattr(self, "recent_list"):
                    self._populate_recent_list(prefer_path=root)
        result = open_in_cursor(Path(root), config=self.config)
        if not result.get("ok"):
            messagebox.showerror("Open in IDE", result.get("error", "Failed to launch the IDE"))
            return
        if hasattr(self, "home_log"):
            name = _linked_display_name(root)
            hive_note = "hive ready" if result.get("hive_ready") else "IDE workspace"
            ide_name = result.get("ide")
            with_ide = f" with {ide_name}" if ide_name else ""
            self._emit_home_log(f"Opened in IDE{with_ide}: {name} ({hive_note})")

    def _on_create_project(self) -> None:
        target = self.new_target.get().strip()
        if not target:
            messagebox.showwarning("Missing path", "Choose a target folder.")
            return
        name = self.new_name.get().strip() or None
        profile = self.new_profile.get().strip() or "full"
        git_init = self.new_git.get()
        from hive_planner.agent_handoff import normalize_agent_handoff_mode

        agent_handoff = normalize_agent_handoff_mode(self.new_agent_handoff.get(), default="unified")
        cl_runtime = self.new_cl_runtime.get().strip() or "ide"
        cfg = load_config()

        def work():
            return run_project_init(
                cfg,
                target=Path(target),
                name=name,
                profile=profile,
                git_init=git_init,
                force=False,
                agent_handoff=agent_handoff,
                cl_runtime=cl_runtime if agent_handoff == "unified" else None,
            )

        self._run_bg(work, self._create_done)

    def _create_done(self, result: dict) -> None:
        if not result.get("ok"):
            detail = result.get("error", "Unknown error")
            if result.get("target") and result.get("files_written"):
                detail = (
                    f"{detail}\n\nPartial bootstrap — {len(result['files_written'])} file(s) written to:\n"
                    f"{result['target']}"
                )
            messagebox.showerror("Create failed", detail)
            self._queue_home_log(detail)
            for warning in result.get("warnings", []):
                self._queue_home_log(f"Warning: {warning}")
            handoff = result.get("handoff") or {}
            for rel in handoff.get("missing") or []:
                self._queue_home_log(f"  missing: {rel}")
            if result.get("target") and result.get("files_written"):
                prepare_linked_project_root(Path(result["target"]), repair_agents=True)
            self._refresh_home_dashboard()
            return
        self.config = load_config()
        self.config.add_recent_project(Path(result["target"]))
        save_config(self.config)
        prepare_linked_project_root(Path(result["target"]), repair_agents=True)
        messagebox.showinfo("Created", f"Project ready at:\n{result['target']}")
        self._clear_new_project_form()
        self._refresh_home_dashboard()

    def _clear_new_project_form(self) -> None:
        """Blank create fields after success; keep profile/handoff defaults."""
        try:
            if hasattr(self, "new_name"):
                self.new_name.set("")
            if hasattr(self, "new_target"):
                self.new_target.set("")
            if hasattr(self, "new_git"):
                self.new_git.set(True)
            if hasattr(self, "new_profile"):
                self.new_profile.set(self.config.default_profile)
            if hasattr(self, "new_agent_handoff"):
                self.new_agent_handoff.set(self.config.default_agent_handoff)
            if hasattr(self, "new_cl_runtime"):
                self.new_cl_runtime.set("ide")
        except tk.TclError:
            return

    def _on_select_recent(self) -> None:
        path = self._selected_recent_path()
        if path is None:
            messagebox.showwarning("No selection", "Pick a linked workspace.")
            return
        self._link_workspace(path, notify=False)

    def _on_recent_double_click(self, _event=None) -> None:
        path = self._selected_recent_path()
        if path is None:
            return
        linked = Path(path)
        if is_code_workspace_file(linked):
            explore_target = workspace_primary_folder(linked) or linked.parent
        else:
            explore_target = linked
        result = open_path_in_explorer(explore_target)
        if not result.get("ok"):
            messagebox.showerror("Open folder", result.get("error", "Failed to open folder"))

    def _on_remove_recent(self) -> None:
        path = self._selected_recent_path()
        if path is None:
            messagebox.showwarning("No selection", "Pick a linked workspace.")
            return
        label = _linked_display_name(str(path))
        if not messagebox.askyesno(
            "Remove link",
            f"Remove the Hive Planner link for:\n{label}\n\n"
            "This only updates Hive Planner. Your IDE and your files on disk are not changed.",
        ):
            return
        self.config = load_config()
        if not self.config.remove_recent_project(path):
            messagebox.showwarning("Not found", "That workspace link is not in your list.")
            return
        save_config(self.config)
        self._refresh_home_dashboard()

    def _on_delete_profile(self) -> None:
        from hive_planner.project_profile import delete_project_profile, project_meta_path

        path = self._selected_recent_path()
        if path is None:
            messagebox.showwarning("No selection", "Pick a linked workspace.")
            return
        profile_root = resolve_linked_project_root(path)
        if profile_root is None:
            messagebox.showerror(
                "Delete profile",
                "Could not resolve a project folder for this link.\n\n"
                "If this is a workspace file, check that its folders still exist on disk.",
            )
            return
        folder = profile_root.name
        meta_file = project_meta_path(profile_root)
        if not messagebox.askyesno(
            "Delete Hive profile",
            f"Delete Hive profile metadata for:\n{folder}\n\n"
            f"File removed: {meta_file.name}\n"
            "Your project code, docs, and other files are kept.\n\n"
            "Continue?",
        ):
            return
        if not messagebox.askyesno(
            "Confirm permanent deletion",
            f"Permanent action — delete the Hive profile for \"{folder}\"?\n\n"
            "This cannot be undone.",
        ):
            return
        ok, detail = delete_project_profile(profile_root)
        if not ok:
            messagebox.showerror("Delete profile", detail)
            return
        self.config = load_config()
        from hive_planner.launcher.config import clear_project_profile_cache

        clear_project_profile_cache(self.config, path)
        save_config(self.config)
        messagebox.showinfo("Profile deleted", detail)
        self._refresh_home_dashboard()

    def _on_save_settings(self) -> None:
        if not self.setup.portable_mode:
            self.config.hive_planner_root = self.cfg_hive.get().strip()
            self.config.python_executable = self.cfg_python.get().strip() or "py -3.11"
        self.config.cursor_executable = self.cfg_cursor.get().strip()
        ide_var = getattr(self, "cfg_ide", None)
        if ide_var is not None:
            self.config.ide = next(
                (editor.key for editor in ide_projects.EDITORS if editor.name == ide_var.get()), ""
            )
        self.config.default_profile = self.cfg_profile.get().strip() or "full"
        from hive_planner.agent_handoff import normalize_agent_handoff_mode

        self.config.default_agent_handoff = normalize_agent_handoff_mode(
            self.cfg_agent_handoff.get(),
            default="unified",
        )
        if hasattr(self, "cfg_home_arrange"):
            self.config.home_arrange_enabled = bool(self.cfg_home_arrange.get())
        self.config.home_action_groups = normalize_home_groups(self.config.home_action_groups)
        save_config(self.config)
        self.setup = get_setup_status(self.config)
        self._sync_new_project_defaults()
        self._refresh_home_dashboard()
        self._fill_home_action_groups()
        self._sync_mcp_status_for_active()
        messagebox.showinfo("Saved", "Settings updated.")

    def _on_reset_onboarding(self) -> None:
        if not messagebox.askyesno(
            "Setup wizard",
            "Show the first-time setup wizard again?\n\nYour install and settings are kept.",
        ):
            return
        self.config.onboarding_complete = False
        save_config(self.config)
        self._wizard_step = 0
        self._show_onboarding()

    def _on_toggle_console(self) -> None:
        if not console_win.console_available():
            messagebox.showinfo("Console", "Console toggle is only available on Windows.")
            return
        if console_win.is_console_visible():
            console_win.hide_console()
            if hasattr(self, "console_btn"):
                self.console_btn.config(text="Show console")
            return
        if console_win.show_console():
            if console_win.is_console_visible() and hasattr(self, "console_btn"):
                self.console_btn.config(text="Hide console")
            print("Hive Planner — log output will appear here when running installs or checks.")
        else:
            messagebox.showerror("Console", "Could not open debug console.")


def run_app() -> None:
    from hive_planner.launcher.theme import enable_windows_dpi_awareness
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    enable_windows_dpi_awareness()
    clear_stale_tk_library_env()
    # A launcher started from inside an agent chat inherits that chat's pager slot, and the pager would then
    # refuse everything the person sends as the operator.
    for name in ("HIVE_PAGER_SLOT", "HIVE_PAGER_SESSION"):
        os.environ.pop(name, None)
    root = tk.Tk()
    HivePlannerApp(root)
    root.mainloop()
