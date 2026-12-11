"""Home, Controls and Projects keep their buttons and text whole in a narrow window."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pytest

from hive_planner.launcher import responsive
from hive_planner.launcher.app import HivePlannerApp
from hive_planner.portable_runtime import clear_stale_tk_library_env


@pytest.fixture
def root():
    clear_stale_tk_library_env()
    try:
        window = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no Tk: {exc}")
    window.attributes("-alpha", 0.0)  # mapped, so it has real sizes, but not seen
    window.geometry("900x700+0+0")
    yield window
    window.destroy()


def _settle(root, holder: tk.Frame, width: int) -> None:
    holder.place(x=0, y=0, width=width)
    for _ in range(4):
        root.update()


def test_flow_lines_fill_from_the_left() -> None:
    assert responsive.flow_lines([100, 100, 100], 400, 8) == [[0, 1, 2]]
    assert responsive.flow_lines([100, 100, 100], 220, 8) == [[0, 1], [2]]
    assert responsive.flow_lines([300, 100], 220, 8) == [[0], [1]]
    assert responsive.flow_lines([], 220, 8) == []


def test_status_tiles_go_from_one_row_to_two_to_one_column() -> None:
    assert responsive.columns_for(900, 100, 6) == 6
    assert responsive.columns_for(320, 100, 6) == 3
    assert responsive.columns_for(250, 100, 6) == 2
    assert responsive.columns_for(90, 100, 6) == 1


def test_buttons_move_to_new_lines_and_come_back(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    buttons = [ttk.Button(row, text=f"A fairly long button {n}") for n in range(4)]
    for button in buttons:
        button.pack(side="left")
    responsive.Flow(row)
    one = buttons[0].winfo_reqwidth()

    _settle(root, holder, one * 5)
    assert len({button.winfo_y() for button in buttons}) == 1
    single_line = row.winfo_height()

    _settle(root, holder, one + 20)
    assert len({button.winfo_y() for button in buttons}) == 4
    assert row.winfo_height() >= 4 * buttons[0].winfo_reqheight()
    for button in buttons:
        assert button.winfo_width() >= button.winfo_reqwidth()

    _settle(root, holder, one * 5)
    assert row.winfo_height() == single_line


def test_a_label_stays_with_its_box_and_the_box_takes_the_rest(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    first = tk.Label(row, text="Loop")
    first_box = ttk.Entry(row, width=30)
    second = tk.Label(row, text="Command")
    second_box = ttk.Entry(row, width=10)
    for widget in (first, first_box, second, second_box):
        widget.pack(side="left")
    responsive.Flow(row, together=[(first, first_box), (second, second_box)], stretch=[second_box], stretch_min=100)

    _settle(root, holder, first.winfo_reqwidth() + first_box.winfo_reqwidth() + 40)
    middle = lambda widget: widget.winfo_y() + widget.winfo_height() // 2
    assert abs(middle(first) - middle(first_box)) <= 1
    assert abs(middle(second) - middle(second_box)) <= 1
    assert second.winfo_y() > first.winfo_y()
    assert second_box.winfo_x() + second_box.winfo_width() == row.winfo_width()


def test_two_panels_stack_when_narrow(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    left, right = tk.Frame(row, height=20), tk.Frame(row, height=20)
    responsive.side_by_side(row, left, right, each=200)

    _settle(root, holder, 880)
    assert (int(right.grid_info()["row"]), int(right.grid_info()["column"])) == (0, 1)
    _settle(root, holder, 220)
    assert (int(right.grid_info()["row"]), int(right.grid_info()["column"])) == (1, 0)
    assert right.winfo_width() == row.winfo_width()


def test_fixed_wide_text_wraps_to_its_space(root) -> None:
    holder = tk.Frame(root)
    label = tk.Label(holder, text="word " * 60, wraplength=760)
    label.pack()
    small = tk.Label(holder, text="left alone", wraplength=200)
    small.pack()
    responsive.wrap_fixed_labels(holder)

    _settle(root, holder, 300)
    assert int(str(label.cget("wraplength"))) <= 300
    assert label.winfo_reqwidth() <= holder.winfo_width()
    assert int(str(small.cget("wraplength"))) == 200


def test_the_workspace_list_pane_gets_the_height_it_needs(root) -> None:
    split = tk.PanedWindow(root, orient=tk.VERTICAL, sashwidth=8, bd=0)  # as the app makes it
    split.place(x=0, y=0, width=500, height=600)
    top, bottom = tk.Frame(split), tk.Frame(split)
    split.add(top, stretch="always")
    split.add(bottom, stretch="always")
    tk.Frame(bottom, width=100, height=300).pack()
    root.update()

    app = HivePlannerApp.__new__(HivePlannerApp)
    app.projects_split = split
    app._projects_panes = (top, bottom)
    app._apply_projects_split_sash()
    root.update()
    assert bottom.winfo_height() >= 300

    # Content above that grows later must not push the divider back.
    tk.Frame(top, width=100, height=900).pack()
    root.update()
    assert bottom.winfo_height() >= 300


def test_every_settings_category_stays_on_screen_in_a_short_window(root) -> None:
    from hive_planner.launcher import settings_layout

    nav = tk.Frame(root)
    nav.place(x=0, y=0, width=200, height=600)
    pages = settings_layout.SettingsPages(nav, tk.Frame(root), tk.Canvas(root))
    for n in range(6):
        pages.add(f"p{n}", f"Page {n}", "Title", "About")
    root.update()
    buttons = list(pages.buttons.values())
    roomy = buttons[0].winfo_height()
    tight = sum(b.winfo_reqheight() for b in buttons) * 3 // 4

    nav.place_configure(height=tight)
    for _ in range(4):
        root.update()
    assert all(b.winfo_ismapped() and b.winfo_y() + b.winfo_height() <= tight for b in buttons)

    nav.place_configure(height=600)
    for _ in range(4):
        root.update()
    assert buttons[0].winfo_height() == roomy


def test_a_button_whose_text_grows_is_given_the_room(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    first, second = ttk.Button(row, text="Go"), ttk.Button(row, text="Stop")
    first.pack(side="left")
    second.pack(side="left")
    responsive.Flow(row)
    _settle(root, holder, 600)

    first.configure(text="A much longer label than before")
    _settle(root, holder, 600)
    assert first.winfo_width() == first.winfo_reqwidth()
    assert second.winfo_x() >= first.winfo_x() + first.winfo_width()


def test_a_status_value_longer_than_the_row_wraps(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    cells, values = [], []
    for text in ("one", "two"):
        cell = tk.Frame(row)
        value = tk.Label(cell, text=text, font=("Segoe UI", 14, "bold"))
        value.pack()
        cells.append(cell)
        values.append(value)
    responsive.tiles(row, cells)
    _settle(root, holder, 300)
    assert int(cells[1].grid_info()["row"]) == 0

    values[0].configure(text="an-extremely-long-feature-name-that-somebody-typed-in-full")
    _settle(root, holder, 300)
    assert int(cells[1].grid_info()["row"]) == 1
    assert values[0].winfo_reqwidth() <= values[0].winfo_width()

    values[0].configure(text="one")
    _settle(root, holder, 300)
    assert int(cells[1].grid_info()["row"]) == 0


def test_a_message_beside_buttons_is_never_clipped(root) -> None:
    holder = tk.Frame(root)
    row = tk.Frame(holder)
    row.pack(fill="x")
    for name in ("-", "Run", "Execute"):
        ttk.Button(row, text=name).pack(side="left")
    label = tk.Label(row, text="Could not reach that chat. Open it in the IDE first.", justify="left")
    label.pack(side="left")
    responsive.wrap_to_width(label)
    responsive.Flow(row, stretch=[label], stretch_min=130)  # the Controls tab's Execute row
    for width in range(240, 640, 15):
        _settle(root, holder, width)
        assert label.winfo_reqwidth() <= label.winfo_width() + 2, width
