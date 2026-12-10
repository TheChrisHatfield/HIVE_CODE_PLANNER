from __future__ import annotations

import json
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

from hive_planner.launcher import popup_placement
from hive_planner.launcher.popup_placement import (
    PlacementStore,
    SessionPlacementStore,
    format_geometry,
    format_position,
    install_popup_memory,
    parse_window_size,
    remember_popup,
    titlebar_on_a_monitor,
    _track_moves,
)


PRIMARY = [(0, 0, 1920, 1080)]
LEFT_AND_PRIMARY = [(-1920, 0, 0, 1080), (0, 0, 1920, 1080)]


def test_format_geometry_allows_negative_coordinates() -> None:
    # Tk reads a bare minus as "from the opposite screen edge".
    assert format_position(-1500, 80) == "+-1500+80"
    assert format_position(40, -20) == "+40+-20"
    assert format_geometry(600, 440, -1500, 80) == "600x440+-1500+80"
    assert format_geometry(600, 440, 40, -20) == "600x440+40+-20"
    assert parse_window_size("600x440+-1500+80") == (600, 440)
    assert parse_window_size("+50+50") is None


def test_titlebar_must_sit_on_a_monitor() -> None:
    assert titlebar_on_a_monitor(2000, 40, 600, LEFT_AND_PRIMARY) is False
    assert titlebar_on_a_monitor(-1500, 40, 600, LEFT_AND_PRIMARY) is True
    assert titlebar_on_a_monitor(100, 40, 600, PRIMARY) is True
    assert titlebar_on_a_monitor(100, 40, 1, PRIMARY) is True
    assert titlebar_on_a_monitor(100, 40, 600, []) is True


def test_placement_store_roundtrip_skips_corrupt_entries(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_text(
        json.dumps(
            {
                "Add workspace link": {"x": -1600, "y": 120},
                "bad": {"x": "nope"},
                "far": {"x": 999999, "y": 1},
                "": {"x": 1, "y": 1},
            }
        ),
        encoding="utf-8",
    )
    store = PlacementStore(path)
    assert store.get("Add workspace link") == (-1600, 120)
    assert store.get("bad") is None
    assert store.get("far") is None
    store.set("Load Sources", 30, 44)
    reloaded = PlacementStore(path)
    assert reloaded.get("Add workspace link") == (-1600, 120)
    assert reloaded.get("Load Sources") == (30, 44)


def test_get_sees_a_title_saved_by_another_store(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    first = PlacementStore(path)
    assert first.get("Add workspace link") is None
    second = PlacementStore(path)
    second.set("Add workspace link", 10, 20)
    assert first.get("Add workspace link") == (10, 20)


def test_two_store_objects_keep_each_others_titles(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    first = PlacementStore(path)
    second = PlacementStore(path)
    first.set("Add workspace link", 10, 20)
    second.set("Load Sources", 30, 40)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["Add workspace link"] == {"x": 10, "y": 20}
    assert saved["Load Sources"] == {"x": 30, "y": 40}


def test_overflowing_coordinate_is_skipped(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_text(
        '{"Add workspace link": {"x": 1e309, "y": 4}, "Load Sources": {"x": 8, "y": 9}}',
        encoding="utf-8",
    )
    store = PlacementStore(path)
    assert store.get("Add workspace link") is None
    assert store.get("Load Sources") == (8, 9)


def test_corrupt_file_does_not_raise(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_text("{", encoding="utf-8")
    store = PlacementStore(path)
    assert store.get("Add workspace link") is None
    store.set("Add workspace link", 8, 9)
    assert json.loads(path.read_text(encoding="utf-8"))["Add workspace link"] == {"x": 8, "y": 9}


def test_utf16_placements_file_still_loads(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_text(
        json.dumps({"Add workspace link": {"x": -1600, "y": 120}}),
        encoding="utf-16",
    )
    store = PlacementStore(path)
    assert store.get("Add workspace link") == (-1600, 120)
    store.set("Load Sources", 30, 44)
    assert json.loads(path.read_text(encoding="utf-8"))["Load Sources"] == {"x": 30, "y": 44}


def test_utf8_bom_placements_file_still_loads(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"Load Sources": {"x": 30, "y": 44}}).encode("utf-8"))
    store = PlacementStore(path)
    assert store.get("Load Sources") == (30, 44)


def test_json_true_is_not_a_saved_position(tmp_path: Path) -> None:
    path = tmp_path / "popup-placements.json"
    path.write_text(
        json.dumps(
            {
                "Add workspace link": {"x": True, "y": 10},
                "Load Sources": {"x": 1, "y": 0},
            }
        ),
        encoding="utf-8",
    )
    store = PlacementStore(path)
    assert store.get("Add workspace link") is None
    assert store.get("Load Sources") == (1, 0)


def _pump(root, ms: int) -> None:
    root.after(ms, root.quit)
    root.mainloop()


@pytest.fixture(scope="module")
def tk_root():
    from hive_planner.portable_runtime import clear_stale_tk_library_env
    clear_stale_tk_library_env()
    root = tk.Tk()
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def _show_main(root, geometry: str = "920x680+400+200"):
    """Put the main window on screen at a known place, as the launcher has it."""
    root.attributes("-alpha", 0.0)
    root.deiconify()
    root.geometry(geometry)
    root.update()
    return root


def _hide_main(root) -> None:
    root.withdraw()
    root.attributes("-alpha", 1.0)
    root.update()


class _Anchor:
    """A main window at a fixed screen place, for the _track_moves test."""

    def __init__(self, x: int, y: int, width: int = 1920, height: int = 1080) -> None:
        self.box = (x, y, width, height)

    def winfo_viewable(self) -> bool:
        return True

    def update_idletasks(self) -> None:
        return None

    def winfo_rootx(self) -> int:
        return self.box[0]

    def winfo_rooty(self) -> int:
        return self.box[1]

    def winfo_width(self) -> int:
        return self.box[2]

    def winfo_height(self) -> int:
        return self.box[3]


def test_dialog_opens_at_its_offset_from_the_main_window_and_remembers_a_move(tmp_path: Path, tk_root) -> None:
    root = _show_main(tk_root)
    store = PlacementStore(tmp_path / "popup-offsets.json")
    store.set("Add workspace link", 320, 140)
    dialog = tk.Toplevel(root)
    remember_popup(dialog, store=store, monitors=lambda: PRIMARY, save_delay_ms=0)
    dialog.title("Add workspace link")
    dialog.grab_set()
    dialog.geometry("600x440")
    root.update()
    assert dialog.winfo_x() == root.winfo_rootx() + 320
    assert dialog.winfo_y() == root.winfo_rooty() + 140
    assert dialog.winfo_width() == 600
    assert dialog.winfo_height() == 440

    dialog.geometry(f"600x440+{root.winfo_rootx() + 410}+{root.winfo_rooty() + 180}")
    root.update()
    assert store.get("Add workspace link") == (410, 180)  # stored as an offset from the main window

    dialog.grab_release()
    dialog.destroy()
    root.update()
    _hide_main(root)


def test_dialog_follows_the_main_window_to_another_monitor(tmp_path: Path, tk_root) -> None:
    """The offset is applied to wherever the main window is now, not to a screen place from an earlier run."""
    root = _show_main(tk_root, "920x680+400+200")
    store = PlacementStore(tmp_path / "popup-offsets.json")
    store.set("Add workspace link", 50, 60)
    main = _show_main(root, "920x680+2300+120")  # the main window is now on the second monitor
    monitors = [(0, 0, 1920, 1080), (1920, 0, 4480, 1080)]
    dialog = tk.Toplevel(main)
    remember_popup(dialog, store=store, monitors=lambda: monitors, save_delay_ms=0)
    dialog.title("Add workspace link")
    dialog.geometry("600x440")
    root.update()
    assert dialog.winfo_x() == main.winfo_rootx() + 50
    assert dialog.winfo_y() == main.winfo_rooty() + 60
    assert dialog.winfo_x() >= 1920  # on the second monitor, beside the main window
    dialog.destroy()
    _hide_main(root)


def test_a_dialog_that_was_never_moved_saves_nothing_and_stays_tethered(tmp_path: Path, tk_root) -> None:
    """Default: tethered to the main window. Only a dialog the user moved keeps a place (R7)."""
    root = _show_main(tk_root)
    store = PlacementStore(tmp_path / "popup-offsets.json")
    dialog = tk.Toplevel(root)
    remember_popup(dialog, store=store, monitors=lambda: PRIMARY, save_delay_ms=0)
    dialog.title("Add workspace link")
    dialog.geometry("600x440")
    root.update()
    _pump(root, 20)
    assert dialog.winfo_x() == root.winfo_rootx() + (920 - 600) // 2
    dialog.destroy()
    root.update()
    assert store.get("Add workspace link") is None

    main = _show_main(root, "920x680+600+300")  # the main window moves; the next open follows it
    again = tk.Toplevel(main)
    remember_popup(again, store=store, monitors=lambda: PRIMARY, save_delay_ms=0)
    again.title("Add workspace link")
    again.geometry("600x440")
    root.update()
    _pump(root, 20)
    assert again.winfo_x() == main.winfo_rootx() + (920 - 600) // 2
    again.destroy()
    _hide_main(root)


def test_offset_that_falls_off_the_main_window_monitor_is_pulled_back_onto_it(tmp_path: Path, tk_root) -> None:
    root = _show_main(tk_root)
    store = PlacementStore(tmp_path / "popup-offsets.json")
    store.set("Add workspace link", 9000, 40)
    dialog = tk.Toplevel(root)
    remember_popup(dialog, store=store, monitors=lambda: PRIMARY, save_delay_ms=0)
    dialog.title("Add workspace link")
    dialog.geometry("300x200")
    root.update()
    _pump(root, 50)
    assert 0 <= dialog.winfo_x() <= 1920 - 300
    assert dialog.winfo_width() == 300
    assert dialog.winfo_height() == 200
    assert store.get("Add workspace link") == (9000, 40)  # kept until the dialog is moved
    dialog.destroy()
    root.update()
    _hide_main(root)


def test_other_titled_popups_share_memory_tooltips_do_not(tmp_path: Path, tk_root) -> None:
    root = _show_main(tk_root)
    store = PlacementStore(tmp_path / "popup-offsets.json")
    store.set("Implementation loop feature", 240, 90)
    install_popup_memory(root, store=store, monitors=lambda: PRIMARY, save_delay_ms=0)
    prompt = tk.Toplevel(root)
    prompt.withdraw()
    prompt.title("Implementation loop feature")
    prompt.geometry("280x120+20+20")
    prompt.deiconify()
    root.update()
    assert prompt.winfo_x() == root.winfo_rootx() + 240
    assert prompt.winfo_y() == root.winfo_rooty() + 90
    assert prompt.winfo_width() == 280
    assert prompt.winfo_height() == 120

    tip = tk.Toplevel(root)
    tip.overrideredirect(True)
    tip.title("Implementation loop feature")
    tip.geometry("40x20+12+12")
    root.update()
    assert tip.winfo_x() == 12
    assert tip.winfo_y() == 12
    assert store.get("Implementation loop feature") == (240, 90)
    prompt.destroy()
    tip.destroy()
    root.update()
    _hide_main(root)


def test_unsaved_popup_at_origin_opens_on_the_parent(tmp_path: Path, tk_root) -> None:
    root = _show_main(tk_root)
    store = PlacementStore(tmp_path / "popup-offsets.json")
    install_popup_memory(root, store=store, monitors=lambda: PRIMARY)
    dialog = tk.Toplevel(root)
    dialog.withdraw()
    dialog.title("Ask")
    dialog.geometry("280x120+0+0")
    dialog.deiconify()
    root.update()
    expected_x = root.winfo_rootx() + max(0, (root.winfo_width() - 280) // 2)
    expected_y = root.winfo_rooty() + max(0, (root.winfo_height() - 120) // 2)
    assert dialog.winfo_x() == expected_x
    assert dialog.winfo_y() == expected_y
    assert dialog.winfo_x() != 0
    assert store.get("Ask") is None
    dialog.destroy()
    _hide_main(root)


def test_destroy_saves_when_after_id_is_an_int(tmp_path: Path) -> None:
    """Tk after ids are ints on some Windows builds; those still have to save."""

    class _Win:
        def __init__(self) -> None:
            self.x = 40
            self.y = 80
            self.handlers: dict[str, object] = {}
            self.cancelled: list[object] = []
            self._next = 1
            self.jobs: dict[int, object] = {}

        def update_idletasks(self) -> None:
            return None

        def winfo_x(self) -> int:
            return self.x

        def winfo_y(self) -> int:
            return self.y

        def bind(self, seq: str, fn, add=None) -> None:
            self.handlers[seq] = fn

        def after(self, _ms: int, fn):
            token = self._next
            self._next += 1
            self.jobs[token] = fn
            return token

        def after_cancel(self, job) -> None:
            self.cancelled.append(job)
            self.jobs.pop(job, None)

    store = PlacementStore(tmp_path / "popup-offsets.json")
    window = _Win()
    _track_moves(window, "Add workspace link", store, save_delay_ms=250, anchor=_Anchor(0, 0))
    window.x, window.y = 410, 180
    event = type("E", (), {"widget": window})()
    window.handlers["<Configure>"](event)
    assert window.jobs and all(isinstance(job, int) for job in window.jobs)
    window.handlers["<Destroy>"](event)
    assert window.cancelled
    assert store.get("Add workspace link") == (410, 180)  # an offset from a main window at (0, 0)


def test_dialog_helper_uses_shared_popup_memory() -> None:
    source = (Path(__file__).resolve().parents[1] / "src/hive_planner/launcher/app.py").read_text(
        encoding="utf-8"
    )
    assert "remember_popup(dialog)" in source
    assert "install_popup_memory(root)" in source


def test_default_store_is_for_this_run_only_and_writes_nothing(tmp_path: Path, monkeypatch) -> None:
    """R7: a moved dialog keeps its place until Hive Planner closes; nothing is written to disk."""
    from hive_planner.launcher import config as configmod

    monkeypatch.setattr(configmod, "default_config_dir", lambda: tmp_path / "cfg")
    monkeypatch.setattr(popup_placement, "_default_store", None)
    store = popup_placement.default_store()
    assert isinstance(store, SessionPlacementStore)
    store.set("Add workspace link", 30, 40)
    assert store.get("Add workspace link") == (30, 40)
    assert not (tmp_path / "cfg").exists()  # nothing written

    monkeypatch.setattr(popup_placement, "_default_store", None)  # a new run of Hive Planner
    assert popup_placement.default_store().get("Add workspace link") is None


def test_session_store_ignores_blank_titles_and_overflow() -> None:
    store = SessionPlacementStore()
    store.set("   ", 1, 2)
    store.set("Ask", 99999, 2)
    assert store.get("   ") is None
    assert store.get("Ask") is None



def test_a_dialog_grows_until_its_button_row_fits() -> None:
    """A dialog fixed at a small size must grow so no button is cut off at the right edge."""
    import tkinter as tk

    from hive_planner.launcher.popup_placement import grow_to_content

    from hive_planner.portable_runtime import clear_stale_tk_library_env
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.withdraw()
        dialog = tk.Toplevel(root)
        dialog.geometry("200x120+50+50")
        row = tk.Frame(dialog)
        row.pack(padx=8, pady=8)
        for label in ("Set active", "Find", "Clear", "Add feature"):
            tk.Button(row, text=label, width=14).pack(side="left", padx=4)
        dialog.update()
        needed = dialog.winfo_reqwidth()
        assert needed > 200  # the row really is wider than the fixed size
        grow_to_content(dialog)
        dialog.update()
        assert dialog.winfo_width() >= min(needed, dialog.winfo_screenwidth() - 40)
        assert dialog.winfo_x() == 50 and dialog.winfo_y() == 50  # position kept
        dialog.destroy()
    finally:
        root.destroy()


def test_grow_to_content_never_shrinks_a_dialog() -> None:
    import tkinter as tk

    from hive_planner.launcher.popup_placement import grow_to_content

    from hive_planner.portable_runtime import clear_stale_tk_library_env
    clear_stale_tk_library_env()
    root = tk.Tk()
    try:
        root.withdraw()
        dialog = tk.Toplevel(root)
        dialog.geometry("600x400+10+10")
        tk.Label(dialog, text="small").pack()
        dialog.update()
        grow_to_content(dialog)
        dialog.update()
        assert dialog.winfo_width() == 600 and dialog.winfo_height() == 400
        dialog.destroy()
    finally:
        root.destroy()
