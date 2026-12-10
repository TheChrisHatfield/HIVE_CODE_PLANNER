"""Window drag modes (lavd-resize-scheduler R6, R7, R8).

The governor tests are pure. The launcher tests drive the launcher's own drag
methods on a real Tk window: a part-built app with a voice panel stand-in and a
content area, as the real window packs them. The virtual clock keeps the
scheduler deterministic. No screen is read: the picture is a stand-in.
"""

from __future__ import annotations

import random
import tkinter as tk

import pytest

from hive_planner.launcher import window_still
from hive_planner.lavd_resize import DRAG_MODES, DragGovernor, ResizeScheduler

# ----------------------------------------------------------------- governor (R8)


def test_governor_modes_are_the_three_in_the_spec() -> None:
    assert DRAG_MODES == ("live", "interlace", "still")


@pytest.mark.parametrize(
    ("interlace", "still", "expected"),
    [(True, True, "still"), (False, True, "still"), (True, False, "interlace"), (False, False, "live")],
)
def test_a_view_with_no_sample_uses_the_cheapest_mode_on_offer(interlace, still, expected) -> None:
    governor = DragGovernor()

    assert governor.layout_ms("tab:0") is None
    assert governor.is_fast("tab:0") is False
    assert governor.choose("tab:0", interlace=interlace, still=still) == expected


def test_a_view_at_or_under_the_target_is_dragged_live() -> None:
    governor = DragGovernor(target_ms=50.0)
    governor.observe_layout("tab:0", 50.0)

    assert governor.is_fast("tab:0") is True
    assert governor.choose("tab:0", interlace=True, still=True) == "live"


def test_a_view_over_the_target_is_not_dragged_live_when_another_mode_is_on_offer() -> None:
    governor = DragGovernor(target_ms=50.0)
    governor.observe_layout("tab:0", 50.1)

    assert governor.choose("tab:0", interlace=True, still=True) == "still"
    assert governor.choose("tab:0", interlace=True, still=False) == "interlace"
    assert governor.choose("tab:0", interlace=False, still=False) == "live"


def test_each_view_keeps_its_own_estimate() -> None:
    governor = DragGovernor()
    governor.observe_layout("tab:0", 400.0)
    governor.observe_layout("tab:1", 20.0)

    assert governor.choose("tab:0", interlace=False, still=True) == "still"
    assert governor.choose("tab:1", interlace=False, still=True) == "live"
    assert governor.snapshot() == {"tab:0": 400.0, "tab:1": 20.0}


def test_the_estimate_is_the_median_of_the_last_five_samples() -> None:
    governor = DragGovernor()
    for value in (900.0, 900.0, 10.0, 20.0, 30.0, 40.0, 50.0):
        governor.observe_layout("v", value)

    # The two 900s have dropped out of the window.
    assert governor.layout_ms("v") == 30.0


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, "soon", None])
def test_a_value_that_is_not_a_duration_is_dropped(bad) -> None:
    governor = DragGovernor()
    governor.observe_layout("v", bad)

    assert governor.layout_ms("v") is None


def test_a_live_drag_reports_the_lower_quartile_of_its_gaps() -> None:
    governor = DragGovernor()
    # A slow hand makes long gaps. The short ones are what a step costs.
    governor.observe_live_gaps("v", [300.0, 12.0, 250.0, 14.0, 500.0, 16.0, 18.0, 20.0])

    assert governor.layout_ms("v") == 14.0


def test_a_live_drag_with_too_few_gaps_teaches_nothing() -> None:
    governor = DragGovernor(min_gaps=4)
    governor.observe_live_gaps("v", [300.0, 300.0, float("nan")])

    assert governor.layout_ms("v") is None


@pytest.mark.parametrize("kwargs", [{"target_ms": 0}, {"target_ms": float("nan")}, {"window": 0}, {"min_gaps": 0}])
def test_governor_rejects_settings_that_cannot_work(kwargs) -> None:
    with pytest.raises(ValueError):
        DragGovernor(**kwargs)


# ----------------------------------------------------------------- launcher (R6, R7)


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


class _Pieces:
    def __init__(self, app, root, voice, container, canvas, window_id, virtual, button, grabs) -> None:
        self.app = app
        self.root = root
        self.voice = voice
        self.container = container
        self.canvas = canvas
        self.window_id = window_id
        self.virtual = virtual
        self.button = button
        self.grabs = grabs

    def packed(self) -> list:
        return [(widget, widget.pack_info()) for widget in self.root.pack_slaves()]


@pytest.fixture()
def drag_app(monkeypatch, tk_root):
    from hive_planner.launcher import app as appmod

    # Keep the real pump from arming Tk timers; the test runs chunks directly.
    monkeypatch.setattr(appmod.HivePlannerApp, "_arm_resize_pump", lambda self: None)
    button = {"down": False}
    monkeypatch.setattr(appmod.HivePlannerApp, "_mouse_button_down", staticmethod(lambda: button["down"]))
    monkeypatch.setattr(appmod.sys, "platform", "win32")
    grabs: list[tuple] = []
    picture = {"ppm": window_still.bgrx_to_ppm(bytes(4 * 4 * 4), 4, 4)}

    def fake_grab(x, y, width, height):
        grabs.append((width, height))
        return picture["ppm"]

    monkeypatch.setattr(appmod.window_still, "grab_ppm", fake_grab)
    root = tk_root
    root.geometry("320x240")
    voice = tk.Frame(root, width=60)
    container = tk.Frame(root)
    try:
        app = appmod.HivePlannerApp.__new__(appmod.HivePlannerApp)
        app.root = root
        app._resize_scheduler = ResizeScheduler(rng=random.Random(0))
        app._resize_slots = {}
        app._resize_pump_job = None
        app._resize_in_chunk = False
        app._resize_hitch_clock = _steady_hitch_clock(0.010)
        virtual = {"t": 1000.0}
        app._resize_clock = lambda: virtual["t"]
        app._drag_reset()
        # The real window packs the voice panel first, then the content area.
        voice.pack(side="right", fill="y")
        container.pack(fill="both", expand=True)
        app.voice_panel = voice
        app.container = container
        inner, canvas = app._scrollable_tab(container)
        tk.Label(inner, text="row").pack(fill="x")
        root.update()
        pieces = _Pieces(app, root, voice, container, canvas, canvas.find_all()[0], virtual, button, grabs)
        pieces.picture = picture
        yield pieces
    finally:
        app._drag_cancel_release()
        app._still_drop_cover(app._still_restore())
        voice.destroy()
        container.destroy()
        root.update()


def test_first_drag_with_the_button_held_is_a_still_drag(drag_app) -> None:
    p = drag_app
    before = p.packed()
    assert [widget for widget, _info in before] == [p.voice, p.container]
    p.button["down"] = True

    p.app._on_root_configure()

    assert p.app._drag_mode == "still"
    assert p.root.pack_slaves() == []
    assert len(p.root.place_slaves()) == 1
    cover = p.root.place_slaves()[0]
    assert isinstance(cover, tk.Label) and str(cover.cget("image")) != ""
    assert len(p.grabs) == 1

    p.button["down"] = False
    p.app._drag_release()

    # SC-006: same children, same order, same pack options.
    assert p.packed() == before
    assert p.root.place_slaves() == []
    assert not cover.winfo_exists()
    assert p.app._still_photo is None
    assert p.app._drag_active is False


def test_still_release_gives_the_governor_one_layout_sample(drag_app) -> None:
    p = drag_app
    p.button["down"] = True
    p.app._on_root_configure()
    governor = p.app._drag_governor_obj()
    assert governor.layout_ms("screen") is None
    p.button["down"] = False

    p.app._drag_release()
    assert governor.layout_ms("screen") is None  # not until Tk is idle again
    p.root.update()

    # The test clock steps 10 ms per reading: one at the release, one when idle.
    assert governor.layout_ms("screen") == pytest.approx(10.0)


def test_a_view_measured_as_fast_is_dragged_live_even_with_the_button_held(drag_app) -> None:
    p = drag_app
    before = p.packed()
    p.app._drag_governor_obj().observe_layout("screen", 20.0)
    p.button["down"] = True

    p.app._on_root_configure()

    assert p.app._drag_mode == "live"
    assert p.app._drag_hold_canvas is False
    assert p.grabs == []
    assert p.packed() == before


def test_a_resize_without_the_button_held_is_not_a_still_drag(drag_app) -> None:
    p = drag_app
    before = p.packed()

    p.app._on_root_configure()  # keyboard resize or maximize

    assert p.app._drag_mode == "live"
    assert p.grabs == []
    assert p.packed() == before


def test_a_picture_that_fails_leaves_the_layout_alone_and_is_not_tried_again(drag_app) -> None:
    p = drag_app
    before = p.packed()
    p.picture["ppm"] = None
    p.button["down"] = True

    p.app._on_root_configure()

    assert p.app._drag_mode == "live"
    assert p.packed() == before
    assert p.root.place_slaves() == []
    assert len(p.grabs) == 1
    p.app._drag_release()

    p.picture["ppm"] = window_still.bgrx_to_ppm(bytes(4 * 4 * 4), 4, 4)
    p.app._on_root_configure()

    assert p.app._drag_mode == "live"
    assert len(p.grabs) == 1


def test_the_picture_covers_the_smaller_of_the_old_and_new_size(drag_app) -> None:
    p = drag_app

    class _Event:
        widget = p.root
        width = 200
        height = 150

    p.app._on_root_configure(_Event())  # the size before the drag
    p.app._drag_release()
    p.button["down"] = True
    _Event.width, _Event.height = 400, 300

    p.app._on_root_configure(_Event())

    assert p.app._drag_mode == "still"
    # The window itself is 320x240. The old layout on screen was 200x150.
    assert p.grabs == [(200, 150)]


def test_dashboard_reset_during_a_still_drag_restores_the_layout_first(drag_app) -> None:
    p = drag_app
    before = p.packed()
    p.button["down"] = True
    p.app._on_root_configure()
    assert p.root.pack_slaves() == []

    p.app._drag_reset()

    assert p.packed() == before
    assert p.root.place_slaves() == []
    assert p.app._drag_active is False


def test_later_steps_of_a_still_drag_change_nothing_more(drag_app) -> None:
    p = drag_app
    p.button["down"] = True
    p.app._on_root_configure()
    cover = p.root.place_slaves()[0]

    for _ in range(3):
        p.virtual["t"] += 15.0
        p.app._on_root_configure()

    assert p.root.place_slaves() == [cover]
    assert len(p.grabs) == 1
    assert p.app._resize_scheduler.deadline("drag_interlace") is None


def _widen(p, width: int) -> None:
    """Resize the window so the canvas gets a real <Configure> and queues its layout."""
    p.root.geometry(f"{width}x240")
    p.root.update()


def test_canvas_layout_waits_for_the_release_during_a_drag(drag_app) -> None:
    p = drag_app
    scheduler = p.app._resize_scheduler
    p.app._on_root_configure()  # a live drag on a view with no sample: the canvas is held
    assert p.app._drag_mode == "live" and p.app._drag_hold_canvas is True
    _widen(p, 420)
    assert scheduler.deadline("canvas_redraw") == pytest.approx(p.virtual["t"] + 80.0)
    stale = int(p.canvas.itemcget(p.window_id, "width") or 0)
    assert stale != p.canvas.winfo_width()

    p.virtual["t"] += 100.0  # past the 80 ms hold, as a slow step is
    p.app._run_resize_chunk()

    # R6: the layout did not run, the kind is queued again, and no hitch was recorded.
    assert int(p.canvas.itemcget(p.window_id, "width") or 0) == stale
    assert scheduler.deadline("canvas_redraw") == pytest.approx(p.virtual["t"] + 80.0)
    assert scheduler.posterior("canvas_redraw") == (1.0, 1.0)

    p.app._drag_release()

    assert int(p.canvas.itemcget(p.window_id, "width")) == p.canvas.winfo_width()
    assert scheduler.deadline("canvas_redraw") is None


def test_canvas_layout_follows_the_plain_debounce_on_a_fast_view(drag_app) -> None:
    p = drag_app
    p.app._drag_governor_obj().observe_layout("screen", 20.0)
    p.app._on_root_configure()
    _widen(p, 440)
    assert int(p.canvas.itemcget(p.window_id, "width") or 0) != p.canvas.winfo_width()

    p.virtual["t"] += 100.0
    p.app._run_resize_chunk()

    assert p.app._drag_active is True
    assert int(p.canvas.itemcget(p.window_id, "width")) == p.canvas.winfo_width()
    assert p.app._resize_scheduler.posterior("canvas_redraw")[0] + p.app._resize_scheduler.posterior("canvas_redraw")[1] == 3.0


def test_canvas_layout_runs_as_before_when_no_drag_is_active(drag_app) -> None:
    p = drag_app
    assert p.app._drag_active is False
    _widen(p, 400)

    p.virtual["t"] += 100.0
    p.app._run_resize_chunk()

    assert int(p.canvas.itemcget(p.window_id, "width")) == p.canvas.winfo_width()


def test_a_live_drag_reports_its_step_gaps_at_the_release(drag_app) -> None:
    p = drag_app
    p.app._on_root_configure()
    for _ in range(5):
        p.virtual["t"] += 120.0
        p.app._on_root_configure()

    p.app._drag_release()

    assert p.app._drag_governor_obj().layout_ms("screen") == pytest.approx(120.0)


def test_release_check_ends_a_still_drag_only_when_the_button_is_up_and_idle(drag_app) -> None:
    p = drag_app
    before = p.packed()
    p.button["down"] = True
    p.app._on_root_configure()
    p.virtual["t"] += 5 * p.app.INTERLACE_IDLE_MS

    p.app._drag_check_release()
    assert p.app._drag_active is True and p.root.pack_slaves() == []

    p.button["down"] = False
    p.app._drag_check_release()
    assert p.app._drag_active is False
    assert p.packed() == before
