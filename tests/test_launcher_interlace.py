"""Interlaced drag paint (lavd-resize-scheduler R5) on a real Tk canvas.

Drives the launcher's own methods: root <Configure> enqueues drag_interlace,
the scheduler pump runs the tick, and the release restores every section in
original pack order. The virtual clock keeps the scheduler deterministic.
"""

from __future__ import annotations

import random
import tkinter as tk

import pytest

from hive_planner.lavd_resize import ResizeScheduler, SliceChooser


def _steady_hitch_clock(step_s: float = 0.0):
    state = {"t": 0.0}

    def clock() -> float:
        value = state["t"]
        state["t"] += step_s
        return value

    return clock


@pytest.fixture(scope="module")
def tk_root():
    """One Tk interpreter for the module. Creating one per test was flaky on Windows."""
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.attributes("-alpha", 0)
    except tk.TclError:
        pass
    root.geometry("320x240")
    yield root
    root.destroy()


@pytest.fixture()
def interlace_app(monkeypatch, tk_root):
    from hive_planner.launcher import app as appmod

    # Keep the real pump from arming Tk timers; the test runs chunks directly.
    monkeypatch.setattr(appmod.HivePlannerApp, "_arm_resize_pump", lambda self: None)
    root = tk_root
    try:
        app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
        app.root = root
        app._resize_scheduler = ResizeScheduler(rng=random.Random(0))
        app._resize_slots = {}
        app._resize_pump_job = None
        app._resize_in_chunk = False
        app._resize_hitch_clock = _steady_hitch_clock(0.0)
        # Pin the slice count to the default so the group tests stay deterministic.
        app._interlace_chooser = SliceChooser(arms=(4,), rng=random.Random(0))
        virtual = {"t": 1000.0}
        app._resize_clock = lambda: virtual["t"]
        app._drag_reset()

        parent = tk.Frame(root)
        parent.pack(fill="both", expand=True)
        canvas = tk.Canvas(parent, highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        inner = tk.Frame(canvas)
        canvas.create_window((0, 0), window=inner, anchor="nw")
        sections = []
        for index in range(6):
            label = tk.Label(inner, text=f"section {index}")
            label.pack(fill="x")
            sections.append(label)
        app._home_canvas = canvas
        root.update()
        yield app, root, inner, sections, virtual
    finally:
        app._drag_cancel_release()
        parent.destroy()


def _packed(inner) -> list:
    return list(inner.pack_slaves())


def test_each_event_shows_one_interlace_group_in_original_order(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    app._on_root_configure()
    assert app._interlace_active is True
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert _packed(inner) == [sections[0], sections[4]]

    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert _packed(inner) == [sections[1], sections[5]]

    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert _packed(inner) == [sections[2]]


def test_release_restores_every_section_in_original_order(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert len(_packed(inner)) < len(sections)

    app._drag_release()
    assert _packed(inner) == sections
    assert app._interlace_active is False


def test_no_interlace_when_home_is_not_viewable(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    app._home_canvas.pack_forget()
    root.update()
    app._on_root_configure()
    assert app._interlace_active is False
    assert _packed(inner) == sections


def test_tick_after_release_changes_nothing(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    app._on_root_configure()
    app._drag_release()
    app._interlace_tick()
    assert _packed(inner) == sections


def test_held_mouse_button_keeps_the_interlace_past_the_idle_window(interlace_app, monkeypatch) -> None:
    """A slow step can exceed INTERLACE_IDLE_MS. While the button is held, no release."""
    app, root, inner, sections, virtual = interlace_app
    monkeypatch.setattr(type(app), "_mouse_button_down", staticmethod(lambda: True))
    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    virtual["t"] += 5 * app.INTERLACE_IDLE_MS  # well past the idle window
    app._drag_check_release()
    assert app._interlace_active is True
    assert len(_packed(inner)) < len(sections)


def test_release_happens_once_the_button_is_up_and_idle(interlace_app, monkeypatch) -> None:
    app, root, inner, sections, virtual = interlace_app
    monkeypatch.setattr(type(app), "_mouse_button_down", staticmethod(lambda: False))
    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    app._drag_check_release()  # not idle long enough yet
    assert app._interlace_active is True
    virtual["t"] += app.INTERLACE_IDLE_MS
    app._drag_check_release()
    assert app._interlace_active is False
    assert _packed(inner) == sections


def test_move_without_size_change_does_not_interlace(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app

    class _Event:
        widget = root
        width = 320
        height = 240

    app._on_root_configure(_Event())  # first size seen: starts a drag
    assert app._interlace_active is True
    app._drag_release()
    app._on_root_configure(_Event())  # same size again (a pure move): ignored
    assert app._interlace_active is False
    assert _packed(inner) == sections


def test_chosen_slice_count_sets_how_many_sections_show(interlace_app) -> None:
    from hive_planner.lavd_resize import SliceChooser

    app, root, inner, sections, virtual = interlace_app
    app._interlace_chooser = SliceChooser(arms=(8,), rng=random.Random(0))
    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert app._interlace_slice_count == 8
    assert _packed(inner) == [sections[0]]


def test_gap_between_interlace_steps_teaches_the_slice_chooser(interlace_app) -> None:
    from hive_planner.lavd_resize import SliceChooser

    app, root, inner, sections, virtual = interlace_app
    app._interlace_chooser = SliceChooser(arms=(4,), min_reference=1, rng=random.Random(0))
    app._on_root_configure()
    virtual["t"] += 2.0
    app._run_resize_chunk()
    assert app._interlace_chooser.posterior(4) == (1.0, 1.0)  # first step has no gap yet

    app._on_root_configure()
    virtual["t"] += 100.0  # a fast step: sets the reference, no vote yet
    app._run_resize_chunk()
    assert app._interlace_chooser.posterior(4) == (1.0, 1.0)

    app._on_root_configure()
    virtual["t"] += 400.0  # a slower step than the reference of 100 ms: a miss
    app._run_resize_chunk()
    assert app._interlace_chooser.posterior(4) == (1.0, 2.0)


class _RecordingVoicePanel:
    def __init__(self) -> None:
        self.paused_calls: list[bool] = []

    def set_paint_paused(self, paused: bool) -> None:
        self.paused_calls.append(bool(paused))


def test_drag_pauses_the_voice_orb_and_release_resumes_it(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    panel = _RecordingVoicePanel()
    app.voice_panel = panel
    app._on_root_configure()
    assert panel.paused_calls == [True]
    app._drag_release()
    assert panel.paused_calls == [True, False]


def test_dashboard_reset_mid_drag_resumes_the_voice_orb(interlace_app) -> None:
    app, root, inner, sections, virtual = interlace_app
    panel = _RecordingVoicePanel()
    app.voice_panel = panel
    app._on_root_configure()
    app._drag_reset()
    assert panel.paused_calls[-1] is False
