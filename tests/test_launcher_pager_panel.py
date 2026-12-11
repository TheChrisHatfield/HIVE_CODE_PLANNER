"""pager_system R110: the pager in the launcher (src/hive_planner/launcher/pager_panel.py)."""

from __future__ import annotations

import inspect
import json
import math
import time
import tkinter as tk
from tkinter import ttk
from pathlib import Path

import pytest

from hive_planner import pager
from hive_planner import pager_clusters as clusters
from hive_planner import pager_nests as nests
from hive_planner.launcher import pager_panel as pp
from hive_planner.launcher import theme
from hive_planner.launcher.home_groups import HOME_ACTIONS, default_home_groups, normalize_home_groups


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


def _beat(root: Path, slot: str) -> None:
    """Make a slot look active: its listener wrote a heartbeat just now."""
    store = pager.store_paths(root)["store"]
    store.mkdir(parents=True, exist_ok=True)
    (store / f"listen-{slot}.beat").write_text(json.dumps({"at": time.time()}), encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "planner"
    root.mkdir()
    (root / pager.CONFIG_NAME).write_text(
        '[nest]\nname = "planner"\nenabled = true\n[slots.main]\n[slots.dev]\n[slots.qa]\n', encoding="utf-8")
    clusters.create(root, "core", members=["main", "dev"], silo=True, gateway="main")
    clusters.create(root, "outer", members=["qa", "core"])
    _beat(root, "dev")
    return root


# --- geometry ----------------------------------------------------------------------------------------------


def test_the_first_six_sit_on_the_logo_ring_top_first():
    spots = pp.ring_positions(6, 100, 100, 20)
    radius = pp.RING_RATIO * 20
    assert spots[0] == pytest.approx((100, 100 - radius))
    assert all(math.dist(s, (100, 100)) == pytest.approx(radius) for s in spots)


def test_more_than_six_fill_a_second_ring_without_overlap():
    spots = pp.ring_positions(18, 0, 0, 20)
    assert len(spots) == 18 and pp.rings_for(18) == 2 and pp.rings_for(19) == 3 and pp.rings_for(0) == 1
    closest = min(math.dist(a, b) for i, a in enumerate(spots) for b in spots[i + 1:])
    assert closest >= math.sqrt(3) * 20 * 0.93  # a drawn hex (0.93 r) is sqrt(3)*r wide: no two touch


def test_clusters_flow_and_wrap():
    small = {"members": [{}] * 3}
    spots, height = pp.layout_clusters([small] * 5, 400)
    assert spots[0][1] == spots[1][1] and spots[-1][1] > spots[0][1] and height > spots[-1][1]


def test_hexagon_is_pointy_top():
    flat = pp.hexagon_points(0, 0, 10)
    ys = flat[1::2]
    assert min(ys) == pytest.approx(-10) and max(ys) == pytest.approx(10)


# --- snapshot ----------------------------------------------------------------------------------------------


def test_snapshot_marks_active_agents_gateways_silos_and_nested_clusters(repo: Path):
    snap = pp.snapshot(repo)
    agents = {a["slot"]: a for a in snap["agents"]}
    assert agents["dev"]["active"] and not agents["main"]["active"]
    core = next(c for c in snap["clusters"] if c["name"] == "core")
    assert core["silo"] and core["active"] == 1 and core["size"] == 2
    assert {m["name"]: m["gateway"] for m in core["members"]} == {"main": True, "dev": False}
    outer = next(c for c in snap["clusters"] if c["name"] == "outer")
    kinds = {m["name"]: m["kind"] for m in outer["members"]}
    assert kinds == {"qa": "slot", "core": "cluster"}
    assert next(m for m in outer["members"] if m["name"] == "core")["active"]  # active through nesting
    assert snap["nest"] == {"name": "planner", "enabled": True, "gateway": None, "named": True}
    assert snap["settings"] == {"self_join": "request", "prune_auto": "safe"}


def test_snapshot_peers_carry_the_handshake_gap(repo: Path, tmp_path: Path):
    other = tmp_path / "voice"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text('[nest]\nname = "voice"\n[slots.bot]\n', encoding="utf-8")
    nests.link(repo, "voice", other, both=True)
    peer = pp.snapshot(repo)["peers"][0]
    assert not peer["handshake"] and peer["gap"] == "switched off there"
    nests.configure(other, enabled=True)
    assert pp.snapshot(repo)["peers"][0]["handshake"]


def test_snapshot_reports_an_unreadable_config(tmp_path: Path):
    (tmp_path / pager.CONFIG_NAME).write_text("[slots\n", encoding="utf-8")
    assert "error" in pp.snapshot(tmp_path)


def test_set_options_writes_onboard_and_prune(repo: Path):
    from hive_planner import pager_onboard

    pager_onboard.set_options(repo, "onboard", {"self_join": "auto"})
    pager_onboard.set_options(repo, "prune", {"auto": "off"})
    assert pp.snapshot(repo)["settings"] == {"self_join": "auto", "prune_auto": "off"}
    with pytest.raises(pager.PagerError):
        pager_onboard.set_options(repo, "onboard", {"self_join": "sometimes"})
    assert pp.snapshot(repo)["settings"]["self_join"] == "auto"  # a bad value never reaches the file


# --- Home wiring -------------------------------------------------------------------------------------------


def test_home_has_the_pager_button_after_codespec():
    assert HOME_ACTIONS["pager"]["label"] == "Pager & clusters"
    loops = next(g for g in default_home_groups() if g["id"] == "loops")
    assert loops["actions"] == ["loop_controls", "codespec", "pager"]
    saved = [{"id": "loops", "title": "Loops", "actions": ["loop_controls", "codespec"]}]
    assert normalize_home_groups(saved)[0]["actions"][:3] == ["loop_controls", "codespec", "pager"]
    assert "messages" not in HOME_ACTIONS  # R111: Messages opens only from the Controls pager card


def test_app_wires_home_controls_and_settings():
    from hive_planner.launcher import app as appmod

    command = inspect.getsource(appmod.HivePlannerApp._home_action_command)
    assert '"pager": self._on_open_pager' in command and "messages" not in command
    assert "PagerPanel(self._pager_root, self._on_open_messages)" in inspect.getsource(
        appmod.HivePlannerApp._pager_panel_for)
    assert "build_controls(body)" in inspect.getsource(appmod.HivePlannerApp._build_controls_tab)
    assert "build_settings(pager_page)" in inspect.getsource(appmod.HivePlannerApp._build_settings_tab)


# --- the panel (Tk) ----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def tk_root():
    from hive_planner.portable_runtime import clear_stale_tk_library_env

    clear_stale_tk_library_env()
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no Tk: {exc}")
    try:
        root.attributes("-alpha", 0)
    except tk.TclError:
        pass
    theme.apply_ttk_style(root)
    yield root
    root.destroy()


@pytest.fixture
def panel(tk_root, repo: Path, monkeypatch):
    warnings: list[str] = []
    monkeypatch.setattr(pp.messagebox, "showwarning", lambda title, text, **k: warnings.append(text))
    monkeypatch.setattr(pp.messagebox, "askyesno", lambda *a, **k: True)
    host = tk.Frame(tk_root, width=800)
    host.pack(fill="both", expand=True)
    panel = pp.PagerPanel(lambda: repo)
    monkeypatch.setattr(panel, "refresh", lambda force=False: panel._apply(pp.snapshot(repo), force))
    panel.build_controls(host)
    panel.build_settings(host)
    panel.warnings = warnings
    yield panel
    host.destroy()


def _fills(canvas: tk.Canvas, colour: str) -> int:
    return sum(1 for item in canvas.find_all()
               if canvas.type(item) == "polygon" and canvas.itemcget(item, "fill") == colour)


def test_clusters_draw_as_logo_rings_with_active_agents_lit(panel):
    canvas = panel.canvas
    # core: main (idle gateway), dev (active) + 4 empty seats; outer: qa (idle), core (active through dev)
    assert _fills(canvas, theme.COLORS["primary"]) == 2
    seats = [i for i in canvas.find_all() if canvas.type(i) == "polygon" and canvas.itemcget(i, "dash")]
    assert len(seats) == 8  # empty seats keep the six-hex logo ring
    gateway = [i for i in canvas.find_withtag("name:main") if canvas.type(i) == "polygon"]
    assert float(canvas.itemcget(gateway[0], "width")) == 3
    assert panel.summary.get().startswith("3 agents, 1 active · 2 clusters · Nest planner: communication on")
    assert _fills(panel.agents_canvas, theme.COLORS["primary"]) == 1


def test_clicking_a_member_picks_it_and_add_puts_it_in(panel, repo: Path):
    canvas = panel.canvas
    item = [i for i in canvas.find_withtag("name:qa") if canvas.type(i) == "polygon"][0]
    canvas.gettags = lambda which, _i=item, _c=canvas: tk.Canvas.gettags(_c, _i)
    panel._on_pick(canvas)
    assert panel.pick.get() == "qa" and panel.into.get() == "outer"
    panel.into.set("core")
    panel.on_add()
    assert "qa" in pager.load_config(repo)["clusters"]["core"]["members"]
    panel.on_gateway()
    assert pager.load_config(repo)["clusters"]["core"]["gateway"] == "qa"
    panel.on_remove()
    assert "qa" not in pager.load_config(repo)["clusters"]["core"]["members"]


def test_create_and_delete_a_cluster(panel, repo: Path):
    panel.new_name.set("crew")
    panel.new_mode.set("any")
    panel.on_create()
    assert pager.load_config(repo)["clusters"]["crew"]["mode"] == "any" and panel.into.get() == "crew"
    panel.on_delete()
    assert "crew" not in pager.load_config(repo)["clusters"]
    panel.new_name.set("Bad Name!")
    panel.on_create()
    assert panel.warnings  # refused, shown, not raised


def test_settings_load_and_save(panel, repo: Path):
    assert panel.self_join.get() == "request" and panel.nest_on.get() is True
    panel.self_join.set("auto")
    panel.prune_auto.set("full")
    panel.nest_on.set(False)
    panel.nest_name.set("hive")
    panel.on_save_settings()
    config = pager.load_config(repo)
    assert config["onboard"]["self_join"] == "auto" and config["prune"]["auto"] == "full"
    assert config["nest"] == {"name": "hive", "gateway": None, "enabled": False}


def test_settings_save_is_all_or_nothing_and_a_cleared_name_goes_back_to_the_folder(panel, repo: Path):
    """Review B7, B8."""
    before = (repo / pager.CONFIG_NAME).read_bytes()
    panel.self_join.set("auto")
    panel.nest_name.set("Bad Name!")
    panel.on_save_settings()
    assert panel.warnings and (repo / pager.CONFIG_NAME).read_bytes() == before  # nothing half-saved
    panel.nest_name.set("")
    panel.on_save_settings()
    config = pager.load_config(repo)
    assert config["nest"]["name"] is None and config["onboard"]["self_join"] == "auto"
    assert nests.nest_name(repo) == "planner"  # the fixture folder's own name


def test_link_both_ways_and_the_nest_map_shows_the_handshake(panel, repo: Path, tmp_path: Path):
    other = tmp_path / "voice"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text('[nest]\nname = "voice"\nenabled = true\n[slots.bot]\n',
                                           encoding="utf-8")
    panel.peer_folder.set(str(other))
    panel.peer_name.set("voice")
    panel.on_link()
    lines = [i for i in panel.nest_canvas.find_all() if panel.nest_canvas.type(i) == "line"]
    assert len(lines) == 1 and panel.nest_canvas.itemcget(lines[0], "fill") == theme.COLORS["primary"]
    assert "voice: handshake" in panel._peers_label.cget("text")
    nests.configure(other, enabled=False)
    panel.refresh(force=True)
    line = [i for i in panel.nest_canvas.find_all() if panel.nest_canvas.type(i) == "line"][0]
    assert panel.nest_canvas.itemcget(line, "dash") and panel.nest_canvas.itemcget(line, "fill") == \
        theme.COLORS["muted"]
    panel.peer_pick.set("voice")
    panel.on_unlink()
    assert pp.snapshot(repo)["peers"] == []


def test_a_rebuilt_controls_tab_stops_the_old_timer(panel, tk_root):
    old = panel.controls_card
    calls: list[int] = []
    panel.refresh = lambda force=False: calls.append(1)
    host = tk.Frame(tk_root)
    panel.build_controls(host)
    calls.clear()
    panel._tick(old)  # the old card's timer: no refresh, no new timer
    assert calls == []
    host.destroy()


def test_the_messages_button_opens_the_picked_clusters_chat(tk_root, repo: Path, monkeypatch):
    opened: list = []
    host = tk.Frame(tk_root)
    panel = pp.PagerPanel(lambda: repo, opened.append)
    monkeypatch.setattr(panel, "refresh", lambda force=False: panel._apply(pp.snapshot(repo), force))
    panel.build_controls(host)
    labels = [w.cget("text") for row in panel.controls_card.winfo_children() for w in row.winfo_children()
              if isinstance(w, ttk.Button)]
    assert "Messages…" in labels
    panel.on_messages()
    panel.into.set("core")
    panel.on_messages()
    assert opened == [None, "cluster:core"]
    host.destroy()


def test_touch_mode_draws_finger_sized_hexes_and_a_drag_picks_nothing(panel, tk_root):
    """R112: the pager card follows the launcher's touch mode."""

    def hex_width(canvas: tk.Canvas, tag: str) -> float:
        item = [i for i in canvas.find_withtag(tag) if canvas.type(i) == "polygon"][0]
        x1, _, x2, _ = canvas.bbox(item)
        return x2 - x1

    normal = hex_width(panel.canvas, "name:dev")
    theme.set_touch_mode(tk_root, True)
    try:
        panel.draw()
        assert hex_width(panel.canvas, "name:dev") > normal and hex_width(panel.canvas, "name:dev") >= 44
        assert hex_width(panel.agents_canvas, "name:dev") >= 40
        panel.pick.set("")
        theme._drag_scroll.dragging = True
        binding = panel.canvas.tag_bind("pick", "<ButtonRelease-1>")
        assert binding  # picking is on release
        panel.canvas.event_generate("<ButtonRelease-1>", x=1, y=1)
        assert panel.pick.get() == ""
    finally:
        theme._drag_scroll.reset()
        theme.set_touch_mode(tk_root, False)
        panel.draw()


def test_a_refresh_asked_for_mid_read_reads_again(tk_root, repo: Path):
    """Review B6: the read in flight began before the change; its result must not be the one that sticks."""
    host = tk.Frame(tk_root)
    panel = pp.PagerPanel(lambda: repo)
    panel.controls_card = tk.Frame(host)  # a host for the poll timer, without building the whole card
    stale = pp.snapshot(repo)
    clusters.create(repo, "fresh")
    panel._busy, panel._result = True, None
    panel.refresh(force=True)  # asked while busy: remembered, not dropped
    assert panel._again == "force"
    panel._result = stale  # the old read lands
    panel._poll(False)
    deadline = time.time() + 5
    while (panel._busy or not panel.snap) and time.time() < deadline:
        tk_root.update()
        time.sleep(0.02)
    assert any(c["name"] == "fresh" for c in panel.snap["clusters"])  # the newer read won
    host.destroy()


def test_a_failed_create_leaves_the_picker_alone(panel):
    panel.into.set("core")
    panel.new_name.set("Bad Name!")
    panel.on_create()
    assert panel.into.get() == "core" and panel.new_name.get() == "Bad Name!" and panel.warnings


def test_no_project_shows_a_hint(tk_root):
    host = tk.Frame(tk_root)
    panel = pp.PagerPanel(lambda: None)
    panel.build_controls(host)
    assert "No project linked" in panel.summary.get()
    host.destroy()


def test_nest_map_keeps_peers_inside_a_narrow_canvas():
    """Review: the Nest ring shrinks with the canvas, so a peer hex is never drawn past its edge."""
    root = tk.Tk()
    root.withdraw()
    try:
        canvas = tk.Canvas(root, width=320, height=300)
        for count in (1, 2, 3, 5):
            canvas.delete("all")
            peers = [{"nest": f"p{i}", "handshake": True, "gap": None} for i in range(count)]
            snap = {"peers": peers, "nest": {"name": "here", "enabled": True}}
            pp.draw_nests(canvas, snap, 320)
            for item in canvas.find_all():
                if canvas.type(item) == "polygon":
                    x1, _, x2, _ = canvas.bbox(item)
                    assert x1 >= 0 and x2 <= 320
    finally:
        root.destroy()


def test_settings_alone_follows_a_project_switch(tk_root, repo: Path, tmp_path: Path):
    """Known limit fixed: with the Controls tab never built, the Settings card has its own timer and reads the
    new project's settings after a switch."""
    other = tmp_path / "other"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text('[onboard]\nself_join = "off"\n[slots.ops]\n', encoding="utf-8")
    roots = [repo]
    host = tk.Frame(tk_root)
    host.pack()
    panel = pp.PagerPanel(lambda: roots[0])
    try:
        card = panel.build_settings(host)
        deadline = time.time() + 5
        while panel.snap.get("settings") is None and time.time() < deadline:
            tk_root.update()
        assert panel.self_join.get() == "request"
        roots[0] = other
        panel._tick(card, "settings")  # what the card's timer does every REFRESH_MS
        deadline = time.time() + 5
        while panel.self_join.get() != "off" and time.time() < deadline:
            tk_root.update()
        assert panel.self_join.get() == "off"
    finally:
        host.destroy()


def test_tapping_a_linked_nest_opens_its_chat(panel, repo: Path, tmp_path: Path, monkeypatch):
    """R114: the Nest map's peer hex opens that Nest's chat in Messages."""
    other = tmp_path / "voice"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text('[nest]\nname = "voice"\nenabled = true\n[slots.bot]\n',
                                           encoding="utf-8")
    nests.link(repo, "voice", other, both=True)
    opened: list = []
    panel.open_messages = opened.append
    panel.refresh(force=True)
    hexes = panel.nest_canvas.find_withtag("peer:voice")
    assert hexes
    monkeypatch.setattr(panel.nest_canvas, "gettags", lambda item: ("nestpick", "peer:voice", "current"))
    panel._on_nest_pick()
    assert opened == ["nest:voice"] and panel.peer_pick.get() == "voice"


def test_no_button_acts_on_a_project_the_cards_are_not_showing(panel, repo: Path, tmp_path: Path):
    """Delete pressed just after a project switch once removed the same-named cluster in the new project."""
    other = tmp_path / "other"
    other.mkdir()
    (other / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    clusters.create(other, "core", members=["dev"])
    before = (other / pager.CONFIG_NAME).read_bytes()
    panel.into.set("core")
    panel.pick.set("dev")
    panel.root_of = lambda: other
    for press in (panel.on_delete, panel.on_remove, panel.on_gateway, panel.on_add):
        panel.snap = {**panel.snap, "root": str(repo)}  # each press arrives before the new snapshot
        press()
    assert (other / pager.CONFIG_NAME).read_bytes() == before
    panel.snap = {**panel.snap, "root": str(repo)}
    panel._apply(pp.snapshot(other), force=True)
    assert panel.into.get() == "" and panel.pick.get() == ""  # nothing carries over


def test_save_waits_while_a_switched_project_is_still_loading(panel, repo: Path):
    """The fields still hold the last project's values until its snapshot lands: Save must not write them here."""
    before = (repo / pager.CONFIG_NAME).read_bytes()
    panel.snap = {**panel.snap, "root": str(repo.parent / "another")}
    panel.self_join.set("auto")
    panel.on_save_settings()
    assert panel.warnings and "still loading" in str(panel.warnings[-1])
    assert (repo / pager.CONFIG_NAME).read_bytes() == before


def _overlaps(boxes: list[tuple]) -> list[tuple]:
    return [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]]


def test_long_names_never_overlap_in_the_drawings(tk_root):
    """Seen on screen: agent names ran together, and long cluster names were cut off and crossed each other."""
    canvas = tk.Canvas(tk_root, width=700, height=600)
    scaling = float(tk_root.tk.call("tk", "scaling"))
    tk_root.tk.call("tk", "scaling", scaling * 1.5)  # a screen at 150%
    try:
        agents = [{"slot": s, "active": True, "unread": 0}
                  for s in ("documentation", "orchestrator", "reviewers", "mmmmmmmm", "wwwwwww")]
        pp.draw_agents(canvas, agents, 700)
        names = [canvas.bbox(i) for i in canvas.find_all() if canvas.type(i) == "text"]
        assert len(names) == 5 and _overlaps(names) == []
        canvas.delete("all")
        drawn = [{"name": n, "members": [], "silo": silo, "mode": "all", "active": 0, "size": 0}
                 for n, silo in (("a-cluster-with-a-very-long-name", False),
                                 ("another-quite-long-cluster-name", True), ("qa", False))]
        spots, _ = pp.layout_clusters(drawn, 700, label_width=lambda text: pp.text_width(canvas, text, pp.FONT_BOLD))
        for cluster, (x, y) in zip(drawn, spots):
            pp.draw_cluster(canvas, x, y, cluster)
        labels = [canvas.bbox(i) for i in canvas.find_all()
                  if canvas.type(i) == "text" and "· all" in canvas.itemcget(i, "text")]
        assert len(labels) == 3 and _overlaps(labels) == [] and min(box[0] for box in labels) >= 0
    finally:
        tk_root.tk.call("tk", "scaling", scaling)
        canvas.destroy()


def test_a_timer_outlives_the_widget_that_asked_for_it(tk_root):
    """A widget's own timer loses its callback with the widget, and the name can pass to another handler."""
    frame, ran = tk.Frame(tk_root), []
    pp._later(frame, 10, lambda: ran.append(True))
    frame.destroy()
    deadline = time.time() + 2
    while not ran and time.time() < deadline:
        tk_root.update()
        time.sleep(0.01)
    assert ran == [True]


def test_a_choice_does_not_carry_over_through_having_no_project(tk_root, repo: Path, tmp_path_factory):
    other = tmp_path_factory.mktemp("later")
    (other / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    panel = pp.PagerPanel(lambda: repo)
    panel._apply(pp.snapshot(repo), force=True)
    panel.into.set("core")
    panel._apply({"error": "No project linked."}, True)
    panel._apply(pp.snapshot(other), force=True)
    assert panel.into.get() == ""


def test_delete_does_nothing_when_the_project_switches_during_the_question(tk_root, repo: Path, tmp_path_factory,
                                                                           monkeypatch):
    other = tmp_path_factory.mktemp("during")
    (other / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    clusters.create(other, "core", members=["dev"])
    active = [repo]
    panel = pp.PagerPanel(lambda: active[0])
    panel._apply(pp.snapshot(repo), force=True)
    panel.into.set("core")

    def switch_then_yes(*args, **kwargs):
        active[0] = other
        panel._apply(pp.snapshot(other), force=True)
        return True

    monkeypatch.setattr(pp.messagebox, "askyesno", switch_then_yes)
    monkeypatch.setattr(pp.messagebox, "showwarning", lambda *a, **k: None)
    panel.on_delete()
    assert "core" in pager.load_config(other)["clusters"]


def test_a_forced_refresh_keeps_unsaved_settings(tk_root, repo: Path):
    """Seen live: typing a Nest name, then pressing Link, put the old values back."""
    panel = pp.PagerPanel(lambda: repo)
    panel._apply(pp.snapshot(repo), force=True)
    panel.self_join.set("off")
    panel.nest_name.set("half-typed")
    panel._apply(pp.snapshot(repo), force=True)
    assert (panel.self_join.get(), panel.nest_name.get()) == ("off", "half-typed")


def test_create_with_no_name_asks_for_one(panel, repo: Path):
    before = pager.load_config(repo)["clusters"].keys()
    panel.new_name.set("   ")
    panel.on_create()
    assert "Type a name" in str(panel.warnings[-1])
    assert pager.load_config(repo)["clusters"].keys() == before
