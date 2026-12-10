"""Launcher shapes, surfaces, and helpers (launcher-shell-style R1-R7)."""

from __future__ import annotations

import pytest

from hive_planner.launcher import shape_images

tk = pytest.importorskip("tkinter")
from tkinter import ttk

from hive_planner.launcher import theme

# R1: the palette as it was before this feature. A change here needs a spec edit first.
PALETTE = {
    "bg": "#faf8f5",
    "fg": "#050a0f",
    "card": "#ffffff",
    "primary": "#10b981",
    "primary_light": "#34d399",
    "secondary": "#f0ebe5",
    "muted": "#6b7280",
    "border": "#e5e0da",
    "success": "#10b981",
    "warning": "#f59e0b",
    "error": "#ef4444",
}


def test_the_palette_is_unchanged() -> None:
    assert theme.COLORS == PALETTE


def test_surfaces_are_palette_colours() -> None:
    assert theme.SURFACE_BASE == PALETTE["secondary"]
    assert theme.SURFACE_PANEL == PALETTE["bg"]
    assert theme.SURFACE_CARD == PALETTE["card"]


# ----------------------------------------------------------------- pixels (R3)


def test_a_rounded_rectangle_is_fill_inside_and_surface_at_the_corners() -> None:
    rows = shape_images.rounded_rows(40, 30, 10, fill="#10b981", outside="#ffffff")

    assert len(rows) == 30 and all(len(row) == 40 for row in rows)
    assert rows[15][20] == "#10b981"
    for y, x in ((0, 0), (0, 39), (29, 0), (29, 39)):
        assert rows[y][x] == "#ffffff"
    # Straight edges are solid: only the corners are cut.
    assert rows[0][20] == "#10b981" and rows[15][0] == "#10b981"


def test_edge_pixels_are_blends_of_the_two_colours_only() -> None:
    rows = shape_images.rounded_rows(40, 30, 10, fill="#000000", outside="#ffffff")
    seen = {pixel for row in rows for pixel in row}

    assert len(seen) > 2  # the curve is smoothed
    for pixel in seen:
        red, green, blue = shape_images.hex_to_rgb(pixel)
        assert red == green == blue  # a grey: nothing but black and white went in


def test_a_border_line_runs_just_inside_the_edge() -> None:
    rows = shape_images.rounded_rows(40, 30, 8, fill="#ffffff", outside="#faf8f5", line="#e5e0da")

    assert rows[0][20] == "#e5e0da"
    assert rows[1][20] == "#ffffff"
    assert rows[15][0] == "#e5e0da"
    assert rows[15][20] == "#ffffff"


def test_an_inset_keeps_surface_colour_around_the_shape() -> None:
    rows = shape_images.rounded_rows(40, 20, 4, fill="#000000", outside="#ffffff", inset=(0, 0, 8, 0))

    assert rows[10][20] == "#000000"
    assert all(rows[10][x] == "#ffffff" for x in range(32, 40))


def test_mix_and_hex_helpers() -> None:
    assert shape_images.mix("#000000", "#ffffff", 0) == "#000000"
    assert shape_images.mix("#000000", "#ffffff", 1) == "#ffffff"
    assert shape_images.mix("#000000", "#ffffff", 0.5) == "#808080"
    assert shape_images.mix("#000000", "#ffffff", 7) == "#ffffff"
    assert shape_images.hex_to_rgb("#10b981") == (16, 185, 129)
    for bad in ("10b981", "#fff", "#zzzzzz", ""):
        with pytest.raises(ValueError):
            shape_images.hex_to_rgb(bad)


@pytest.mark.parametrize("kwargs", [{"width": 0}, {"height": 0}, {"radius": -1}, {"inset": (0, -1, 0, 0)}])
def test_rounded_rows_rejects_sizes_that_cannot_be_drawn(kwargs) -> None:
    args = {"width": 10, "height": 10, "radius": 2, "inset": (0, 0, 0, 0)}
    args.update(kwargs)
    with pytest.raises(ValueError):
        shape_images.rounded_rows(
            args["width"], args["height"], args["radius"], fill="#000000", outside="#ffffff", inset=args["inset"]
        )


def _paint(pieces, size) -> list[list[str]]:
    """What ``PhotoImage.put(..., to=box)`` gives: each piece repeated to fill its box."""
    width, height = size
    grid = [["" for _ in range(width)] for _ in range(height)]
    for block, (x1, y1, x2, y2) in pieces:
        for y in range(y1, y2):
            source = block[(y - y1) % len(block)]
            for x in range(x1, x2):
                grid[y][x] = source[(x - x1) % len(source)]
    return grid


@pytest.mark.parametrize(
    ("radius", "border", "inset", "line"),
    [
        (10, (10, 10, 10, 10), (0, 0, 0, 0), "#e5e0da"),  # card
        (14, (14, 14, 22, 14), (0, 0, 8, 0), None),  # tab chip with its gap
        (3, (0, 6, 0, 6), (2, 2, 2, 2), None),  # vertical scroll thumb: not stretched across
    ],
)
def test_stretching_a_small_shape_gives_the_pixels_of_the_large_one(radius, border, inset, line) -> None:
    left, top, right, bottom = border
    small = (left + right + 2 if left + right else 10, top + bottom + 2)
    large = (small[0] + (90 if left + right else 0), small[1] + 70)
    kwargs = {"fill": "#ffffff", "outside": "#faf8f5", "line": line, "inset": inset}

    pieces = shape_images.stretch_plan(shape_images.rounded_rows(*small, radius, **kwargs), border, large)

    assert len(pieces) <= 9
    assert _paint(pieces, large) == shape_images.rounded_rows(*large, radius, **kwargs)


def test_stretch_plan_at_the_same_size_is_the_rows_themselves() -> None:
    rows = shape_images.rounded_rows(12, 12, 4, fill="#000000", outside="#ffffff")

    assert _paint(shape_images.stretch_plan(rows, (4, 4, 4, 4), (12, 12)), (12, 12)) == rows


@pytest.mark.parametrize(
    ("border", "size"),
    [((6, 6, 6, 6), (40, 40)), ((4, 4, 4, 4), (11, 40)), ((4, 4, 4, 4), (40, 11)), ((-1, 4, 4, 4), (40, 40))],
)
def test_stretch_plan_rejects_what_cannot_be_stretched(border, size) -> None:
    rows = shape_images.rounded_rows(12, 12, 4, fill="#000000", outside="#ffffff")

    with pytest.raises(ValueError):
        shape_images.stretch_plan(rows, border, size)


def test_put_data_is_one_braced_list_per_row() -> None:
    assert shape_images.put_data([["#000000", "#ffffff"], ["#111111", "#222222"]]) == (
        "{#000000 #ffffff} {#111111 #222222}"
    )


# ----------------------------------------------------------------- widgets (R2-R7)


@pytest.fixture(scope="module")
def tk_root():
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"tk unavailable: {exc}")
    try:
        root.attributes("-alpha", 0)
    except tk.TclError:
        pass
    root.geometry("500x400")
    theme.apply_ttk_style(root)
    yield root
    root.destroy()


@pytest.fixture()
def stage(tk_root):
    """A panel-coloured frame to build on, removed after the test."""
    frame = tk.Frame(tk_root, bg=theme.SURFACE_PANEL)
    frame.pack(fill="both", expand=True)
    yield frame
    frame.destroy()
    tk_root.update()


def test_a_card_is_one_ttk_widget_packed_across_its_parent(stage) -> None:
    made = theme.card(stage, padx=20, pady=6)

    assert isinstance(made, ttk.Frame)
    assert made.winfo_children() == []  # R3: no corner widget
    info = made.pack_info()
    assert info["fill"] == "x" and int(info["padx"]) == 20 and int(info["pady"]) == 6
    assert theme.surface_of(made) == theme.SURFACE_CARD


def test_helper_buttons_are_ttk_and_keep_text_state_and_command(stage) -> None:
    calls: list[str] = []
    primary = theme.primary_button(stage, "Run", lambda: calls.append("run"))
    secondary = theme.secondary_button(stage, "Open", lambda: calls.append("open"))

    for button in (primary, secondary):
        assert isinstance(button, ttk.Button)
        assert button.winfo_children() == []
        assert button.pack_info()["side"] == "left"
    primary.invoke()
    secondary.invoke()
    assert calls == ["run", "open"]

    secondary.configure(text="Choose files…", state="disabled", command=lambda: calls.append("later"))
    assert secondary.cget("text") == "Choose files…"
    assert str(secondary.cget("state")) == "disabled"
    secondary.invoke()  # a disabled button does nothing
    assert calls == ["run", "open"]
    secondary.configure(state="normal")
    secondary.invoke()
    assert calls == ["run", "open", "later"]


def test_a_pill_has_one_style_per_surface_and_builds_its_images_once(stage, tk_root) -> None:
    on_panel = theme.secondary_button(stage, "a", lambda: None)
    card_frame = theme.card(stage)
    row = tk.Frame(card_frame, bg=theme.COLORS["card"])
    row.pack()
    on_card = theme.secondary_button(row, "b", lambda: None)
    assert on_panel.cget("style") != on_card.cget("style")

    state = tk_root._hive_theme_state
    images = len(state.images)
    again = theme.secondary_button(row, "c", lambda: None)

    assert again.cget("style") == on_card.cget("style")
    assert len(state.images) == images


def test_primary_text_is_card_colour_and_disabled_text_is_muted(stage, tk_root) -> None:
    button = theme.primary_button(stage, "Go", lambda: None)
    style = ttk.Style(tk_root)
    name = button.cget("style")

    assert str(style.lookup(name, "foreground")) == theme.COLORS["card"]
    assert str(style.lookup(name, "foreground", ["disabled"])) == theme.COLORS["muted"]


def test_a_button_in_normal_mode_is_under_the_touch_height(stage, tk_root) -> None:
    button = theme.secondary_button(stage, "Open in IDE", lambda: None)
    tk_root.update_idletasks()

    assert 24 <= button.winfo_reqheight() < 44


def test_a_button_is_only_as_wide_as_its_text_needs(stage, tk_root) -> None:
    short = theme.secondary_button(stage, "+", lambda: None)
    long = theme.secondary_button(stage, "Deploy agent handoff", lambda: None)
    tk_root.update_idletasks()

    assert short.winfo_reqwidth() < 70 < long.winfo_reqwidth()


def test_tile_panel_and_toggle_button_are_ttk_and_left_for_the_caller_to_place(stage) -> None:
    made_tile = theme.tile(stage)
    made_panel = theme.panel(stage, fill=theme.COLORS["card"])
    made_toggle = theme.toggle_button(stage, "▶", lambda: None)

    assert isinstance(made_tile, ttk.Frame) and isinstance(made_panel, ttk.Frame)
    assert isinstance(made_toggle, ttk.Button)
    for widget in (made_tile, made_panel, made_toggle):
        assert widget.winfo_manager() == ""
    assert theme.surface_of(made_tile) == theme.COLORS["secondary"]
    assert theme.surface_of(made_panel) == theme.COLORS["card"]
    made_toggle.configure(text="▼")
    assert made_toggle.cget("text") == "▼"


def _layout_names(layout) -> list[str]:
    names: list[str] = []
    for name, options in layout:
        names.append(name)
        names.extend(_layout_names(options.get("children", [])))
    return names


def test_tabs_are_chips_and_scroll_bars_have_no_arrows(tk_root) -> None:
    style = ttk.Style(tk_root)

    tab = _layout_names(style.layout("TNotebook.Tab"))
    assert tab[0].endswith(".chip") and "Notebook.label" in tab
    assert str(style.lookup("TNotebook.Tab", "foreground", ["selected"])) == theme.COLORS["card"]

    for orient in ("Vertical", "Horizontal"):
        names = _layout_names(style.layout(f"{orient}.TScrollbar"))
        assert not any("arrow" in name for name in names)
        assert any(name.endswith(".thumb") for name in names)


def _looks(tk_root, layout_name: str, tail: str) -> dict:
    """Fill colour by ttk state for the image element of ``layout_name`` that ends in ``tail``."""
    names = _layout_names(ttk.Style(tk_root).layout(layout_name))
    element = next(name for name in names if name.endswith(tail))
    return {spec: fill for spec, fill, _line in tk_root._hive_theme_state.elements[element]}


def test_the_selected_chip_is_dark_and_the_others_are_the_base_colour(tk_root) -> None:
    looks = _looks(tk_root, "TNotebook.Tab", ".chip")

    assert looks[()] == theme.COLORS["secondary"]
    assert looks[("selected",)] == theme.COLORS["fg"]
    assert looks[("active",)] == theme.COLORS["border"]


def test_the_scroll_thumb_darkens_under_the_pointer(tk_root) -> None:
    for orient in ("Vertical", "Horizontal"):
        looks = _looks(tk_root, f"{orient}.TScrollbar", ".thumb")

        assert looks[()] == theme.COLORS["border"]
        assert looks[("active",)] == looks[("pressed",)] == theme.COLORS["muted"]


def test_a_ttk_scroll_bar_is_thin(stage, tk_root) -> None:
    bar = ttk.Scrollbar(stage, orient="vertical")
    bar.pack(side="right", fill="y")
    tk_root.update_idletasks()

    assert bar.winfo_reqwidth() == theme.metrics().scrollbar == 10


def test_shape_images_have_a_large_middle_and_the_widgets_stay_small(stage, tk_root) -> None:
    # Tk repeats the middle of the image to fill a widget. A small middle made one
    # window size step 690 ms; see theme._FRAME_MIDDLE.
    state = tk_root._hive_theme_state
    before = len(state.images)
    probe = tk.Frame(stage, bg="#fdfcfb")  # a surface no other test uses, so the images are new
    probe.pack()

    made_card = theme.card(probe)
    card_image = state.images[before]
    button = theme.secondary_button(tk.Frame(probe, bg="#fdfcfa"), "Go", lambda: None)
    pill_image = state.images[-1]
    tk_root.update_idletasks()

    assert card_image.width() >= 500 and card_image.height() >= 500
    assert pill_image.width() >= 240
    assert button.winfo_reqwidth() < 100  # the element does not ask for the whole image
    assert made_card.winfo_reqheight() < 100
    # The stretched image is the shape itself: corner cut, border line, fill.
    last_x, last_y = card_image.width() - 1, card_image.height() - 1

    def pixel(x: int, y: int) -> str:
        red, green, blue = card_image.get(x, y)
        return f"#{red:02x}{green:02x}{blue:02x}"

    assert pixel(0, 0) == "#fdfcfb"
    assert pixel(last_x // 2, 0) == theme.COLORS["border"]
    assert pixel(last_x // 2, last_y // 2) == theme.COLORS["card"]
    assert pixel(last_x, last_y // 2) == theme.COLORS["border"]
    assert pixel(last_x, last_y) == "#fdfcfb"


def test_a_scroll_thumb_can_be_short(tk_root) -> None:
    # The shortest thumb is the element's own minimum, not the length of its stretched image.
    bar = ttk.Scrollbar(tk_root, orient="vertical")
    try:
        bar.set(0.0, 0.01)  # a very long list: the thumb is as short as it gets
        bar.place(x=0, y=0, width=theme.metrics().scrollbar, height=200)
        tk_root.update()

        assert bar.identify(5, 4).endswith("thumb")
        assert bar.identify(5, 100).endswith("trough")
    finally:
        bar.destroy()


def test_applying_the_style_twice_is_safe_and_makes_no_new_image(tk_root) -> None:
    state = tk_root._hive_theme_state
    images = len(state.images)

    theme.apply_ttk_style(tk_root)
    theme.apply_ttk_style(tk_root)

    assert len(state.images) == images


def test_a_plain_text_field_gets_the_flat_look(stage) -> None:
    field = tk.Entry(stage)

    assert str(field.cget("relief")) == "flat"
    assert int(field.cget("highlightthickness")) == 1
    assert theme._hex(field, str(field.cget("highlightcolor"))) == theme.COLORS["primary"]


def test_type_scale() -> None:
    assert theme.FONT == ("Segoe UI", 10)
    assert theme.FONT_SUBTITLE == ("Segoe UI", 9)
    assert theme.FONT_SECTION == ("Segoe UI", 12, "bold")
    assert theme.FONT_TITLE == ("Segoe UI", 20, "bold")


# ----------------------------------------------------------------- touch mode (R11-R13)


@pytest.fixture()
def touch(tk_root):
    """Touch mode on for one test, off again after it."""
    theme.set_touch_mode(tk_root, True)
    yield tk_root
    theme._drag_scroll.reset()
    theme.set_touch_mode(tk_root, False)


def _tab_height(tk_root, stage) -> int:
    notebook = ttk.Notebook(stage)
    notebook.add(tk.Frame(notebook, width=200, height=40), text="Home")
    notebook.pack()
    tk_root.update()
    rows = [y for y in range(100) if str(notebook.tk.call(notebook, "identify", "tab", 20, y)) == "0"]
    notebook.destroy()
    return len(rows)


def test_touch_mode_is_off_until_it_is_set(tk_root) -> None:
    assert theme.touch_mode() is False
    assert theme.metrics() is theme.NORMAL_METRICS


def test_set_touch_mode_reports_a_change_once(tk_root) -> None:
    try:
        assert theme.set_touch_mode(tk_root, True) is True
        assert theme.set_touch_mode(tk_root, True) is False
        assert theme.touch_mode() is True
    finally:
        assert theme.set_touch_mode(tk_root, False) is True
    assert theme.set_touch_mode(tk_root, False) is False
    assert theme.metrics() is theme.NORMAL_METRICS


def test_touch_buttons_and_tabs_are_at_least_44_px_high(stage, touch) -> None:
    primary = theme.primary_button(stage, "Run", lambda: None)
    secondary = theme.secondary_button(stage, "Open in IDE", lambda: None)
    toggle = theme.toggle_button(stage, "▶", lambda: None)
    toggle.pack()
    touch.update_idletasks()

    for button in (primary, secondary, toggle):
        assert button.winfo_reqheight() >= 44
    assert _tab_height(touch, stage) >= 44


def test_normal_tabs_are_under_44_px_high(stage, tk_root) -> None:
    assert 20 <= _tab_height(tk_root, stage) < 44


def test_touch_scroll_bar_is_18_px_and_the_sash_is_12(stage, touch) -> None:
    bar = ttk.Scrollbar(stage, orient="vertical")
    bar.pack(side="right", fill="y")
    touch.update_idletasks()

    assert bar.winfo_reqwidth() == 18
    assert theme.metrics().sash == 12
    assert theme.NORMAL_METRICS.sash == 8


def test_touch_fields_and_check_boxes_are_at_least_40_px_high(stage, touch) -> None:
    plain = tk.Entry(stage)
    shared = tk.Entry(stage, **theme.ENTRY_LOOK)
    drop = ttk.Combobox(stage, values=["a"], state="readonly")
    check = tk.Checkbutton(stage, text="Touch mode")
    for widget in (plain, shared, drop, check):
        widget.pack()
    touch.update_idletasks()

    for widget in (plain, shared, drop, check):
        assert widget.winfo_reqheight() >= 40, widget.winfo_class()


def test_sizes_return_when_touch_mode_is_turned_off(stage, tk_root) -> None:
    theme.set_touch_mode(tk_root, True)
    touch_style = theme.pill_style(stage, "Secondary")
    theme.set_touch_mode(tk_root, False)

    button = theme.secondary_button(stage, "Open", lambda: None)
    field = tk.Entry(stage, **theme.ENTRY_LOOK)
    check = tk.Checkbutton(stage, text="x")
    bar = ttk.Scrollbar(stage, orient="vertical")
    tk_root.update_idletasks()

    assert button.cget("style") != touch_style
    assert button.winfo_reqheight() < 44
    assert field.winfo_reqheight() < 40 and check.winfo_reqheight() < 40
    assert bar.winfo_reqwidth() == 10


@pytest.fixture()
def scroller(stage, tk_root):
    """A 200 px high canvas over 1000 px of rows, wired for the wheel the way the launcher does it."""
    canvas = tk.Canvas(stage, width=300, height=200, highlightthickness=0, bg=theme.SURFACE_PANEL)
    canvas.pack()
    inner = tk.Frame(canvas, bg=theme.SURFACE_PANEL)
    canvas.create_window((0, 0), window=inner, anchor="nw")
    clicks: list[str] = []
    rows = tk.Frame(inner, bg=theme.SURFACE_PANEL, width=300, height=1000)
    rows.pack()
    rows.pack_propagate(False)
    ttk_button = theme.secondary_button(rows, "ttk", lambda: clicks.append("ttk"))
    tk_button = tk.Button(rows, text="tk", command=lambda: clicks.append("tk"))
    tk_button.pack(side="left")
    label = tk.Label(rows, text="row")
    label.pack(side="left")
    field = tk.Entry(rows)
    field.pack(side="left")
    tk_root.update()
    canvas.configure(scrollregion=canvas.bbox("all"))
    theme.bind_mousewheel(canvas, target=canvas)
    theme.bind_mousewheel(inner, target=canvas)
    tk_root.update()

    class Pieces:
        pass

    made = Pieces()
    made.canvas, made.inner, made.rows, made.clicks = canvas, inner, rows, clicks
    made.ttk_button, made.tk_button, made.label, made.field = ttk_button, tk_button, label, field
    yield made
    theme._drag_scroll.reset()
    canvas.destroy()
    tk_root.update()


class _At:
    """A pointer event on ``widget`` at screen row ``y``."""

    def __init__(self, widget, y: int) -> None:
        self.widget = widget
        self.y_root = y
        self.x_root = 0


def _finger(widget, start: int, *moves: int) -> None:
    theme._touch_press(_At(widget, start))
    for y in moves:
        theme._touch_motion(_At(widget, y))


def test_a_drag_of_more_than_10_px_scrolls_with_the_finger(scroller, touch) -> None:
    s = scroller

    _finger(s.label, 500, 485, 455)  # up 45 px; the first 15 are the slip that starts the drag

    # 30 px of a 1000 px page.
    assert s.canvas.yview()[0] == pytest.approx(0.03, abs=0.002)

    theme._touch_motion(_At(s.label, 485))  # back down to where the drag began

    assert s.canvas.yview()[0] == pytest.approx(0.0, abs=0.002)


def test_the_content_does_not_jump_when_the_drag_starts(scroller, touch) -> None:
    s = scroller

    _finger(s.label, 500, 489)

    assert theme._drag_scroll.dragging is True
    assert s.canvas.yview()[0] == 0.0


def test_a_press_that_moves_10_px_or_less_is_not_a_drag(scroller, touch) -> None:
    s = scroller

    _finger(s.label, 500, 490, 510)

    assert theme._drag_scroll.dragging is False
    assert s.canvas.yview()[0] == 0.0
    assert theme._touch_release(_At(s.label, 510)) is None


def test_turning_touch_mode_on_binds_the_drag_handlers_once(tk_root) -> None:
    try:
        theme.set_touch_mode(tk_root, True)
        bound = {seq: tk_root.bind_all(seq) for seq in ("<ButtonPress-1>", "<B1-Motion>", "<B1-Enter>", "<ButtonRelease-1>")}
        theme.set_touch_mode(tk_root, False)
        theme.set_touch_mode(tk_root, True)

        assert tk_root._hive_theme_state.touch_scroll is True
        assert all(script.strip() for script in bound.values())
        # Turning it on again adds no second handler.
        assert {seq: tk_root.bind_all(seq) for seq in bound} == bound
    finally:
        theme.set_touch_mode(tk_root, False)


def test_with_touch_mode_off_a_drag_does_not_scroll(scroller, tk_root) -> None:
    s = scroller
    theme.set_touch_mode(tk_root, True)  # the handlers are bound, as after a session that used touch mode
    theme.set_touch_mode(tk_root, False)

    _finger(s.label, 500, 480, 400)

    assert s.canvas.yview()[0] == 0.0
    assert theme._drag_scroll.target is None


def test_a_text_field_keeps_its_own_drag(scroller, touch) -> None:
    s = scroller

    _finger(s.field, 500, 480, 400)

    assert s.canvas.yview()[0] == 0.0

    _finger(s.label, 500, 480, 400)  # the same drag on a label beside it does scroll

    assert s.canvas.yview()[0] > 0.0


def test_a_widget_with_its_own_drag_handler_keeps_it(scroller, touch) -> None:
    s = scroller
    s.label.bind("<B1-Motion>", lambda _event: None)

    _finger(s.label, 500, 480, 400)

    assert s.canvas.yview()[0] == 0.0


@pytest.mark.parametrize("cls", ["Entry", "TEntry", "Text", "Listbox", "Scrollbar", "TScrollbar", "Panedwindow"])
def test_classes_that_own_their_drag(cls) -> None:
    assert cls in theme._DRAG_OWNERS


def test_an_area_with_everything_in_view_does_not_start_a_drag(scroller, touch) -> None:
    s = scroller
    s.rows.configure(height=100)
    touch.update()
    s.canvas.configure(scrollregion=s.canvas.bbox("all"))
    touch.update()

    _finger(s.label, 500, 400)

    assert theme._drag_scroll.dragging is False
    assert theme._drag_scroll.target is None


def _real_press(widget, x_root: int, y_root: int) -> None:
    widget.event_generate("<Enter>", x=5, y=5, rootx=x_root, rooty=y_root)
    widget.event_generate("<ButtonPress-1>", x=5, y=5, rootx=x_root, rooty=y_root)


@pytest.mark.parametrize("kind", ["ttk_button", "tk_button"])
def test_a_drag_that_scrolls_does_not_click_the_button_it_started_on(scroller, touch, kind) -> None:
    s = scroller
    button = getattr(s, kind)

    _real_press(button, 100, 500)
    button.event_generate("<B1-Motion>", x=5, y=-25, rootx=100, rooty=470)
    button.event_generate("<ButtonRelease-1>", x=5, y=-25, rootx=100, rooty=470)
    touch.update()

    assert s.clicks == []
    assert s.canvas.yview()[0] == 0.0  # the first step past the slip is where scrolling starts from

    _real_press(button, 100, 500)
    button.event_generate("<B1-Motion>", x=5, y=-25, rootx=100, rooty=470)
    button.event_generate("<B1-Motion>", x=5, y=-55, rootx=100, rooty=440)
    button.event_generate("<ButtonRelease-1>", x=5, y=-55, rootx=100, rooty=440)
    touch.update()

    assert s.clicks == []
    assert s.canvas.yview()[0] > 0.0


@pytest.mark.parametrize("kind", ["ttk_button", "tk_button"])
def test_a_press_and_release_in_place_still_clicks(scroller, touch, kind) -> None:
    s = scroller
    button = getattr(s, kind)

    _real_press(button, 100, 500)
    button.event_generate("<B1-Motion>", x=5, y=9, rootx=100, rooty=504)  # a 4 px slip
    button.event_generate("<ButtonRelease-1>", x=5, y=9, rootx=100, rooty=504)
    touch.update()

    assert s.clicks == [kind.split("_")[0]]


BUTTON_1_HELD = 0x100  # event_generate takes the held button for Enter and Leave only as a state


@pytest.mark.parametrize("kind", ["ttk_button", "tk_button"])
def test_coming_back_onto_the_button_during_a_drag_does_not_arm_it_again(scroller, touch, kind) -> None:
    s = scroller
    button = getattr(s, kind)

    _real_press(button, 100, 500)
    button.event_generate("<B1-Motion>", x=5, y=-25, rootx=100, rooty=470)
    button.event_generate("<Leave>", x=5, y=-25, rootx=100, rooty=470, state=BUTTON_1_HELD)
    button.event_generate("<Enter>", x=5, y=5, rootx=100, rooty=500, state=BUTTON_1_HELD)
    button.event_generate("<ButtonRelease-1>", x=5, y=5, rootx=100, rooty=500)
    touch.update()

    assert s.clicks == []


@pytest.mark.parametrize("kind", ["ttk_button", "tk_button"])
def test_without_a_drag_leaving_and_coming_back_still_clicks(scroller, touch, kind) -> None:
    # What Tk does on its own, and what the test above would do without the drag.
    s = scroller
    button = getattr(s, kind)

    _real_press(button, 100, 500)
    button.event_generate("<Leave>", x=5, y=5, rootx=100, rooty=500, state=BUTTON_1_HELD)
    button.event_generate("<Enter>", x=5, y=5, rootx=100, rooty=500, state=BUTTON_1_HELD)
    button.event_generate("<ButtonRelease-1>", x=5, y=5, rootx=100, rooty=500)
    touch.update()

    assert s.clicks == [kind.split("_")[0]]


def test_a_drop_down_tooltip_does_not_force_a_layout(stage, tk_root, monkeypatch) -> None:
    # Forcing one laid out the whole half-built dashboard, five times per build (0.8 s).
    drop = ttk.Combobox(stage, values=["a"], state="readonly")
    drop.pack()
    forced: list[str] = []
    monkeypatch.setattr(drop, "update_idletasks", lambda: forced.append("idle"))
    monkeypatch.setattr(drop, "update", lambda: forced.append("update"))

    tips = theme.attach_combobox_tooltip(drop, "Pick one")

    assert forced == []
    assert len(tips) == 1 and tips[0].widget is drop
