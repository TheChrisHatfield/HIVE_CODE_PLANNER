"""hive-pager in the launcher (pager_system R110): clusters drawn as the Hive Planner logo, the Nest map,
the Controls card that adds agents to clusters, and the Settings card for the active project's pager.

The pure parts (snapshot, logo-ring geometry) carry no Tk state and are tested on their own; the panel only
draws what `snapshot` returns and calls the same pager functions the CLI and MCP use."""

from __future__ import annotations

import json
import math
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from hive_planner.launcher import responsive
from hive_planner.launcher import settings_layout as settings_ui
from hive_planner.launcher.theme import (
    COLORS,
    ENTRY_LOOK,
    FONT,
    FONT_BOLD,
    attach_hover_tooltip,
    card,
    card_title,
    primary_button,
    secondary_button,
    touch_dragging,
    touch_mode,
)

# The logo (scripts/assets/build_icon.py): six pointy-top hexes of radius 0.145 on a ring of radius 0.27.
RING_RATIO = 0.27 / 0.145
HEX_R = 24  # one member hex on the Controls canvas
TOUCH_HEX_R = 28  # touch mode (launcher-shell-style R12): a hex at least 48 px across, a finger's width
AGENT_R, TOUCH_AGENT_R = 18, 25
LABEL_NAME = 28  # a longer cluster name is shortened in its drawing; the pickers show it whole
NEST_HEX_R = 30
NEST_RING = 128
REFRESH_MS = 5000
POLL_MS = 150
FONT_SMALL = ("Segoe UI", 8)
FONT_SMALL_BOLD = ("Segoe UI", 8, "bold")


# --- pure parts -------------------------------------------------------------------------------------------


def hexagon_points(cx: float, cy: float, radius: float) -> list[float]:
    """A pointy-top regular hexagon, flat for Canvas.create_polygon (the logo's own shape)."""
    flat: list[float] = []
    for i in range(6):
        angle = math.radians(60 * i - 30)
        flat += [cx + radius * math.cos(angle), cy + radius * math.sin(angle)]
    return flat


def ring_positions(count: int, cx: float, cy: float, hex_r: float) -> list[tuple[float, float]]:
    """Centres for `count` hexes around (cx, cy), as in the logo: the first six on its ring (top first,
    clockwise), then 12 on a second ring, 18 on a third, and so on."""
    spots: list[tuple[float, float]] = []
    ring = 1
    while len(spots) < count:
        radius = ring * RING_RATIO * hex_r
        for i in range(6 * ring):
            angle = math.radians(-90 + i * 60 / ring)
            spots.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
        ring += 1
    return spots[:count]


def rings_for(count: int) -> int:
    """How many rings `count` hexes fill (at least one, so an empty cluster still looks like the logo)."""
    rings, room = 1, 6
    while room < count:
        rings += 1
        room += 6 * rings
    return rings


def cluster_extent(count: int, hex_r: float = HEX_R) -> float:
    """Half the width a cluster drawing needs: its outer ring plus one hex."""
    return rings_for(count) * RING_RATIO * hex_r + hex_r


def cluster_box(cluster: dict, r: float = HEX_R) -> tuple[float, float, float]:
    """(half width, top, bottom) of a cluster drawing around its centre, from the seats it really uses: a
    partly filled outer ring takes only its own height. A silo's outline encloses its whole outer ring."""
    if cluster.get("silo"):
        extent = cluster_extent(len(cluster["members"]), r) + 6
        return extent, -extent, extent
    seats = ring_positions(max(6, len(cluster["members"])), 0, 0, r)
    return (max(abs(x) for x, _ in seats) + r, min(y for _, y in seats) - r, max(y for _, y in seats) + r)


def even_positions(count: int, cx: float, cy: float, radius: float) -> list[tuple[float, float]]:
    """`count` points spread evenly round a circle (the Nest map): one or two side by side, so no line runs
    through a name beneath a hex; three or more starting at the top."""
    start = 0 if count <= 2 else -90
    return [(cx + radius * math.cos(math.radians(start + i * 360 / count)),
             cy + radius * math.sin(math.radians(start + i * 360 / count))) for i in range(count)]


def hex_r() -> float:
    """A member hex's radius in the mode in use: larger in touch mode so each hex is a finger-sized target."""
    return TOUCH_HEX_R if touch_mode() else HEX_R


def agent_r() -> float:
    return TOUCH_AGENT_R if touch_mode() else AGENT_R


def _later(widget: tk.Misc, ms: int, action: Callable[[], None]) -> None:
    """A timer kept on the application root. A widget's own timer stays queued after the widget is destroyed,
    but its callback is deleted and the name (made from a memory address) can be reused: the old timer then
    runs whatever new handler got that name. Each action checks that its widget still exists."""
    widget._root().after(ms, action)


def snapshot(root: Path) -> dict:
    """Everything the panel draws, read once: agents, clusters, this Nest and its peers, and the settings.
    A config that cannot be read comes back as {"error": ...} so the panel can say so instead of failing."""
    from hive_planner import pager, pager_nests, pager_onboard

    try:
        config = pager.load_config(root)
        rows = pager_onboard.roster(root)
        nest = pager_nests.show(root)
        # without `busy`: the card does not show it, and it flips with every reply, which would redraw the card
        chats = [{k: v for k, v in c.items() if k != "busy"} for c in pager_onboard.open_chats(root)]
        chats += pager_onboard.other_ide_agents(root)  # not running chats, but listed so they can be removed
    except (pager.PagerError, OSError) as exc:
        return {"error": str(exc), "root": str(root)}
    agents = {r["slot"]: {"slot": r["slot"], "id": r["id"], "display": r["display"], "bound": r["bound"],
                          "active": bool(r["running"] or r["listener"]), "unread": r["unread"]} for r in rows}
    clusters = []
    for name in sorted(config["clusters"]):
        body = config["clusters"][name]
        members = [{"name": slot, "kind": "slot", "active": agents.get(slot, {}).get("active", False),
                    "gateway": slot == body["gateway"], "unread": agents.get(slot, {}).get("unread", 0)}
                   for slot in body["members"]]
        for child in body["children"]:
            inside = config["clusters"].get(child, {}).get("expanded", [])
            members.append({"name": child, "kind": "cluster", "gateway": False, "unread": 0,
                            "active": any(agents.get(s, {}).get("active") for s in inside)})
        clusters.append({"name": name, "mode": body["mode"], "silo": body["silo"], "gateway": body["gateway"],
                         "members": members, "active": sum(1 for s in body["expanded"]
                                                           if agents.get(s, {}).get("active")),
                         "size": len(body["expanded"])})
    peers = [{**p, "gap": pager_nests.handshake_gap(p)} for p in nest["peers"]]
    return {"root": str(root), "agents": list(agents.values()), "clusters": clusters, "chats": chats,
            "nest": {"name": nest["nest"], "enabled": nest["enabled"], "gateway": nest["gateway"],
                     "named": bool(config["nest"]["name"])},
            "peers": peers,
            "settings": {"self_join": config["onboard"]["self_join"], "prune_auto": config["prune"]["auto"]}}


def chat_label(chat: dict) -> str:
    """One open chat in the picker: its title, its agent id (titles can repeat), and whether it has joined."""
    where = f"joined as {chat['slot']}" if chat["slot"] else "not joined"
    if chat.get("other_ide"):
        where = "another IDE"
    title = chat.get("title") or chat["name"] or "chat"
    return f"{_short(title, LABEL_NAME)}  ({chat['id']})  · {where}"


def signature(snap: dict) -> str:
    return json.dumps(snap, sort_keys=True, default=str)


# --- drawing ----------------------------------------------------------------------------------------------


def _short(text: str, limit: int = 8) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def draw_member(canvas: tk.Canvas, x: float, y: float, r: float, member: dict | None, owner: str) -> None:
    """One hex of a cluster ring: active green, idle muted, an empty seat as a faint outline."""
    if member is None:
        canvas.create_polygon(hexagon_points(x, y, r * 0.93), fill="", outline=COLORS["border"], dash=(3, 3))
        return
    active = member["active"]
    tags = ("pick", f"name:{member['name']}", f"owner:{owner}")
    canvas.create_polygon(
        hexagon_points(x, y, r * 0.93),
        fill=COLORS["primary"] if active else COLORS["secondary"],
        outline=COLORS["fg"] if member["gateway"] else (COLORS["primary"] if active else COLORS["border"]),
        width=3 if member["gateway"] else 1,
        tags=tags,
    )
    if member["kind"] == "cluster":  # a member cluster: a smaller ring inside the hex
        canvas.create_polygon(hexagon_points(x, y, r * 0.62), fill="", outline=COLORS["card"] if active
                              else COLORS["muted"], width=1, tags=tags)
    canvas.create_text(x, y, text=_short(member["name"]), font=FONT_SMALL_BOLD if active else FONT_SMALL,
                       fill=COLORS["card"] if active else COLORS["fg"], tags=tags)
    if member.get("unread"):
        canvas.create_oval(x + r * 0.45, y - r * 0.8, x + r * 0.45 + 9, y - r * 0.8 + 9,
                           fill=COLORS["warning"], outline=COLORS["card"], tags=tags)


def text_width(canvas: tk.Canvas, text: str, font) -> int:
    """How wide `text` draws on this screen: display scaling changes it, so it is measured, not guessed."""
    probe = canvas.create_text(0, 0, text=text, font=font)
    box = canvas.bbox(probe)
    canvas.delete(probe)
    return box[2] - box[0]


def cluster_label(cluster: dict) -> str:
    """The line under a cluster drawing: its name, whether it is sealed, and its mode."""
    silo = "  · silo" if cluster.get("silo") else ""
    return _short(cluster.get("name", ""), LABEL_NAME) + silo + f"  · {cluster.get('mode', 'all')}"


def draw_cluster(canvas: tk.Canvas, cx: float, cy: float, cluster: dict, r: float = HEX_R) -> None:
    """A cluster as the logo: member hexes around a centre that holds active/size, the name beneath."""
    members = cluster["members"]
    seats = max(6, len(members))
    extent = cluster_extent(len(members), r)
    if cluster["silo"]:  # sealed: a dark hexagon around the whole ring
        canvas.create_polygon(hexagon_points(cx, cy, extent + 6), fill="", outline=COLORS["fg"], width=2)
    for i, (x, y) in enumerate(ring_positions(seats, cx, cy, r)):
        draw_member(canvas, x, y, r, members[i] if i < len(members) else None, cluster["name"])
    canvas.create_text(cx, cy, text=f"{cluster['active']}/{cluster['size']}", font=FONT_BOLD,
                       fill=COLORS["primary"] if cluster["active"] else COLORS["muted"],
                       tags=("pick", f"cluster:{cluster['name']}"))
    label = cluster_label(cluster)
    canvas.create_text(cx, cy + cluster_box(cluster, r)[2] + 12, text=label, font=FONT_BOLD, fill=COLORS["fg"],
                       tags=("pick", f"cluster:{cluster['name']}"))


def layout_clusters(clusters: list[dict], width: int, r: float = HEX_R,
                    label_width: Callable[[str], float] = lambda text: 0) -> tuple[list[tuple[float, float]], int]:
    """Flow the cluster drawings left to right, wrapping at `width`, each as wide as its ring or its name
    (`label_width` measures one). Returns their centres and the height."""
    spots: list[tuple[float, float]] = []
    x = y = 12.0
    row_h = 0.0
    for cluster in clusters:
        half, top, bottom = cluster_box(cluster, r)
        half = max(half, 48, label_width(cluster_label(cluster)) / 2 + 2)  # room for the name beneath
        box_w, box_h = 2 * half, bottom - top + 28
        if x > 12 and x + box_w > width:
            x, y, row_h = 12.0, y + row_h + 8, 0.0
        spots.append((x + half, y - top))
        x += box_w + 16
        row_h = max(row_h, box_h)
    return spots, int(y + row_h + 12)


def draw_agents(canvas: tk.Canvas, agents: list[dict], width: int, r: float = AGENT_R) -> int:
    """Every agent on the pager as a row of hexes (wrapping), so one can be picked and added to a cluster."""
    # a name is often wider than a small hex: hexes stand as far apart as the widest name needs
    widest = max((text_width(canvas, _short(a["slot"]), FONT_SMALL_BOLD) for a in agents), default=0)
    step = max(math.sqrt(3) * r + 6, widest + 6)
    per_row = max(1, int((width - 24) // step))
    for i, agent in enumerate(agents):
        x = 12 + step / 2 + (i % per_row) * step
        y = 12 + r + (i // per_row) * (2 * r + 18)
        draw_member(canvas, x, y, r, {"name": agent["slot"], "kind": "slot", "active": agent["active"],
                                      "gateway": False, "unread": agent["unread"]}, "")
    rows = (len(agents) + per_row - 1) // per_row
    return int(12 + rows * (2 * r + 18) + 4)


def draw_nests(canvas: tk.Canvas, snap: dict, width: int) -> int:
    """This Nest in the middle, each linked Nest around it as in the logo, joined by a solid green line when
    the handshake holds and a dashed grey line, with the reason, when it does not."""
    peers = snap["peers"]
    ring = (NEST_RING * 1.4 if len(peers) <= 2 else NEST_RING) if peers else 0
    # A narrow canvas shrinks the ring so every peer hex and its name stays inside it (never below two hexes).
    ring = min(ring, max(NEST_HEX_R * 2.2, width / 2 - NEST_HEX_R - 40)) if peers else 0
    cx = width / 2
    cy = (NEST_HEX_R + 16) if len(peers) <= 2 else ring + NEST_HEX_R + 16
    spots = even_positions(len(peers), cx, cy, ring) if peers else []
    for peer, (x, y) in zip(peers, spots):
        ok = peer["handshake"] and snap["nest"]["enabled"]
        canvas.create_line(cx, cy, x, y, fill=COLORS["primary"] if ok else COLORS["muted"],
                           width=3 if ok else 1, dash=() if ok else (4, 4))
    me_on = snap["nest"]["enabled"]
    canvas.create_polygon(hexagon_points(cx, cy, NEST_HEX_R), fill=COLORS["primary"] if me_on
                          else COLORS["secondary"], outline=COLORS["fg"], width=2)
    canvas.create_text(cx, cy, text="this", font=FONT_SMALL_BOLD, fill=COLORS["card"] if me_on else COLORS["fg"])
    name = canvas.create_text(cx, cy + NEST_HEX_R + 12, text=snap["nest"]["name"], font=FONT_BOLD,
                              fill=COLORS["fg"])
    for peer, (x, y) in zip(peers, spots):
        lit = peer["handshake"]
        tags = ("nestpick", f"peer:{peer['nest']}")  # a tap opens that Nest's chat in Messages (R114)
        canvas.create_polygon(hexagon_points(x, y, NEST_HEX_R * 0.85), fill=COLORS["primary"] if lit
                              else COLORS["secondary"], outline=COLORS["primary"] if lit else COLORS["border"],
                              width=2, tags=tags)
        canvas.create_text(x, y + NEST_HEX_R + 8, text=peer["nest"], font=FONT_BOLD, fill=COLORS["fg"], tags=tags)
        if not (lit and snap["nest"]["enabled"]):  # why, under its own name: on the lines they ran together
            canvas.create_text(x, y + NEST_HEX_R + 24, text=peer["gap"] or "switched off here", font=FONT_SMALL,
                               fill=COLORS["muted"], tags=tags)
    if not peers:
        # placed under the name as drawn: zoomed text is taller, and a fixed offset ran into it
        top = canvas.bbox(name)[3] + 4
        note = canvas.create_text(cx, top, anchor="n", text="No linked Nests. Link another repo in Settings.",
                                  font=FONT, fill=COLORS["muted"], width=max(120, width - 24), justify="center")
        return int(canvas.bbox(note)[3] + 8)
    lowest = max(max(y for _, y in spots), cy)
    return int(lowest + NEST_HEX_R + 40)


# --- the panel --------------------------------------------------------------------------------------------


class PagerPanel:
    """The pager cards for one launcher window. `root_of` gives the active project folder (or None)."""

    def __init__(self, root_of: Callable[[], Path | None],
                 open_messages: Callable[[str | None], object] | None = None) -> None:
        self.root_of = root_of
        self.open_messages = open_messages  # R111: the Messages window, at a cluster's chat when one is picked
        self.snap: dict = {}
        self._sig = ""
        self._project: str | None = None  # the last project shown, remembered while none is linked
        self._width = 0
        self._busy = False
        self._again = ""  # "", "yes" or "force": another read was asked for while one was in flight
        self._result: dict | None = None
        self.controls_card: ttk.Frame | None = None
        self.settings_card: ttk.Frame | None = None
        self.canvas: tk.Canvas | None = None
        self.agents_canvas: tk.Canvas | None = None
        self.nest_canvas: tk.Canvas | None = None
        self.summary = tk.StringVar(value="")
        self.settings_note = tk.StringVar(value="")
        self.pick = tk.StringVar(value="")
        self.into = tk.StringVar(value="")
        self.new_name = tk.StringVar(value="")
        self.new_mode = tk.StringVar(value="all")
        self.new_silo = tk.BooleanVar(value=False)
        self.chat_pick = tk.StringVar(value="")
        self.join_name = tk.StringVar(value="")
        self._chats: dict[str, dict] = {}  # picker label -> chat
        self._chat_combo: ttk.Combobox | None = None
        self.self_join = tk.StringVar(value="request")
        self.prune_auto = tk.StringVar(value="safe")
        self.nest_on = tk.BooleanVar(value=False)
        self.nest_name = tk.StringVar(value="")
        self.peer_name = tk.StringVar(value="")
        self.peer_folder = tk.StringVar(value="")
        self.peer_pick = tk.StringVar(value="")
        self._combos: list[ttk.Combobox] = []
        self._peer_combo: ttk.Combobox | None = None
        self._peers_label: tk.Label | None = None

    # -- Controls ---------------------------------------------------------------------------------------

    def build_controls(self, parent: tk.Misc) -> ttk.Frame:
        panel = card(parent)
        self.controls_card = panel
        card_title(panel, "Pager — clusters and Nests")
        top_row = tk.Frame(panel, bg=COLORS["card"])
        top_row.pack(fill="x", padx=12, pady=(0, 6))
        secondary_button(top_row, "Refresh", lambda: self.refresh(force=True), tooltip="Read the pager again.")
        if self.open_messages is not None:
            primary_button(top_row, "Messages…", self.on_messages,
                           tooltip="Read and write the pager's traffic as text messages. Opens the picked "
                                   "cluster's group chat when one is picked.")
        summary = tk.Label(top_row, textvariable=self.summary, bg=COLORS["card"], fg=COLORS["muted"], font=FONT,
                           anchor="w", justify="left", wraplength=640)
        summary.pack(side="left", fill="x", expand=True)
        # wraps to the room it really has: a fixed wrap was cut off at the launcher's narrowest
        summary.bind("<Configure>", lambda e: summary.configure(wraplength=max(120, e.width - 8)))
        responsive.Flow(top_row, stretch=[summary])

        chat_row = tk.Frame(panel, bg=COLORS["card"])
        chat_row.pack(fill="x", padx=12, pady=2)
        tk.Label(chat_row, text="Open chat", width=12, anchor="w", bg=COLORS["card"], fg=COLORS["fg"],
                 font=FONT).pack(side="left")
        self._chat_combo = ttk.Combobox(chat_row, textvariable=self.chat_pick, state="readonly", width=46)
        self._chat_combo.pack(side="left", fill="x", expand=True)
        attach_hover_tooltip(self._chat_combo, "Chats running in this project right now, and agents added from other IDEs.")
        responsive.Flow(chat_row, stretch=[self._chat_combo])
        join_row = tk.Frame(panel, bg=COLORS["card"])
        join_row.pack(fill="x", padx=12, pady=(2, 8))
        name_label = tk.Label(join_row, text="Name it", width=12, anchor="w", bg=COLORS["card"], fg=COLORS["fg"],
                              font=FONT)
        name_label.pack(side="left")
        name_box = tk.Entry(join_row, textvariable=self.join_name, width=16, font=FONT, **ENTRY_LOOK)
        name_box.pack(side="left", padx=(0, 6))
        attach_hover_tooltip(name_box, "Optional, e.g. builder. Blank uses the chat's agent id.")
        primary_button(join_row, "Join pager", self.on_join,
                       tooltip="Sign the picked chat up to the pager, the same as asking it to join.")
        secondary_button(join_row, "Leave pager", self.on_leave,
                         tooltip="Take the picked chat off the pager. Its mail stays.")
        secondary_button(join_row, "Add other IDE agent", self.on_add_other_ide,
                         tooltip="For Cursor, VS Code or any IDE besides Claude Code: type a name, press this, "
                                 "and paste the copied instructions into that agent's chat.")
        responsive.Flow(join_row, together=[(name_label, name_box)])

        new_row = tk.Frame(panel, bg=COLORS["card"])
        new_row.pack(fill="x", padx=12, pady=2)
        new_label = tk.Label(new_row, text="New cluster", width=12, anchor="w", bg=COLORS["card"], fg=COLORS["fg"],
                             font=FONT)
        new_label.pack(side="left")
        new_box = tk.Entry(new_row, textvariable=self.new_name, width=16, font=FONT, **ENTRY_LOOK)
        new_box.pack(side="left", padx=(0, 6))
        mode = ttk.Combobox(new_row, textvariable=self.new_mode, values=["all", "any"], state="readonly", width=5)
        mode.pack(side="left", padx=(0, 6))
        attach_hover_tooltip(mode, "all: every member gets a copy. any: one ready member takes it.")
        silo = tk.Checkbutton(new_row, text="Silo", variable=self.new_silo, bg=COLORS["card"], fg=COLORS["fg"],
                              activebackground=COLORS["card"], font=FONT)
        silo.pack(side="left", padx=(0, 6))
        attach_hover_tooltip(silo, "A silo is sealed: members page each other freely; outside, only whole clusters.")
        primary_button(new_row, "Create cluster", self.on_create,
                       tooltip="Add an empty cluster. Then add agents to it below.")
        responsive.Flow(new_row, together=[(new_label, new_box)])

        member_row = tk.Frame(panel, bg=COLORS["card"])
        member_row.pack(fill="x", padx=12, pady=2)
        agent_label = tk.Label(member_row, text="Agent", width=12, anchor="w", bg=COLORS["card"], fg=COLORS["fg"],
                               font=FONT)
        agent_label.pack(side="left")
        pick = ttk.Combobox(member_row, textvariable=self.pick, width=16)
        pick.pack(side="left", padx=(0, 6))
        attach_hover_tooltip(pick, "An agent (or a cluster, to nest it). Click a hex below to pick it.")
        into_label = tk.Label(member_row, text="into", bg=COLORS["card"], fg=COLORS["muted"], font=FONT)
        into_label.pack(side="left")
        into = ttk.Combobox(member_row, textvariable=self.into, state="readonly", width=14)
        into.pack(side="left", padx=6)
        self._combos = [pick, into]
        responsive.Flow(member_row, together=[(agent_label, pick), (into_label, into)])
        # their own row: beside the pickers the last button was cut off at the launcher's narrowest
        action_row = tk.Frame(panel, bg=COLORS["card"])
        action_row.pack(fill="x", padx=12)
        tk.Label(action_row, text="", width=12, bg=COLORS["card"], font=FONT).pack(side="left")
        secondary_button(action_row, "Add", self.on_add, tooltip="Add the agent or cluster to the cluster.")
        secondary_button(action_row, "Remove", self.on_remove, tooltip="Take it out of the cluster.")
        secondary_button(action_row, "Gateway", self.on_gateway,
                         tooltip="Make this agent the cluster's gateway: it takes every page from outside.")
        secondary_button(action_row, "Delete cluster", self.on_delete,
                         tooltip="Remove the cluster. Its agents and their mail stay.")
        responsive.Flow(action_row)

        tk.Label(panel, text="Agents  (green = active: chat running or listening)", bg=COLORS["card"],
                 fg=COLORS["fg"], font=FONT_BOLD, anchor="w", wraplength=640).pack(fill="x", padx=12, pady=(8, 0))
        self.agents_canvas = self._canvas(panel, 60)
        tk.Label(panel, text="Clusters", bg=COLORS["card"], fg=COLORS["fg"], font=FONT_BOLD,
                 anchor="w").pack(fill="x", padx=12, pady=(6, 0))
        self.canvas = self._canvas(panel, 180)
        tk.Label(panel, text="Nests  (solid green = handshake: linked both ways and switched on; tap one to message it)",
                 bg=COLORS["card"], fg=COLORS["fg"], font=FONT_BOLD, anchor="w",
                 wraplength=640).pack(fill="x", padx=12, pady=(6, 0))
        self.nest_canvas = self._canvas(panel, 120)
        self.nest_canvas.tag_bind("nestpick", "<ButtonRelease-1>",
                                  lambda e: None if touch_dragging() else self._on_nest_pick())
        self.refresh(force=True)
        _later(panel, REFRESH_MS, lambda: self._tick(panel))
        return panel

    def _canvas(self, parent: tk.Misc, height: int) -> tk.Canvas:
        canvas = tk.Canvas(parent, height=height, bg=COLORS["card"], highlightthickness=0, bd=0)
        canvas.pack(fill="x", padx=12, pady=(2, 6))
        # A pick happens on release, and not after a finger drag that scrolled the page (touch, R112).
        canvas.tag_bind("pick", "<ButtonRelease-1>", lambda e, c=canvas: None if touch_dragging() else self._on_pick(c))
        canvas.bind("<Configure>", lambda e: self._on_resize(e.width))
        return canvas

    def _on_pick(self, canvas: tk.Canvas) -> None:
        for tag in canvas.gettags("current"):
            if tag.startswith("name:"):
                self.pick.set(tag[5:])
            elif tag.startswith("owner:") and tag[6:]:
                self.into.set(tag[6:])
            elif tag.startswith("cluster:"):
                self.into.set(tag[8:])

    def _on_nest_pick(self) -> None:
        """A linked Nest's hex was tapped: open its chat in Messages (R114), and pick it for Unlink in Settings."""
        peer = next((t[5:] for t in self.nest_canvas.gettags("current") if t.startswith("peer:")), None)
        if not peer:
            return
        self.peer_pick.set(peer)
        if self.open_messages is not None:
            self.open_messages(f"nest:{peer}")

    def on_messages(self) -> None:
        cluster = self.into.get().strip()
        known = {c["name"] for c in self.snap.get("clusters", [])}
        if self.open_messages is not None:
            self.open_messages(f"cluster:{cluster}" if cluster in known else None)

    def _on_resize(self, width: int) -> None:
        if abs(width - self._width) > 4:
            self._width = width
            self.draw()

    def _tick(self, card_: ttk.Frame, kind: str = "controls") -> None:
        """One timer per card (Controls, Settings): a rebuilt tab starts its own, and the old one stops here. The
        Settings card reads only while Controls is not showing, so the two never read twice."""
        current = self.controls_card if kind == "controls" else self.settings_card
        if card_ is not current or not card_.winfo_exists():
            return
        # booked first: one refresh that fails unexpectedly must not stop the card updating for good
        _later(card_, REFRESH_MS, lambda: self._tick(card_, kind))
        if card_.winfo_ismapped():
            controls_showing = (self.controls_card is not None and self.controls_card.winfo_exists()
                                and self.controls_card.winfo_ismapped())
            if kind == "controls" or not controls_showing:
                self.refresh()

    # -- reading ----------------------------------------------------------------------------------------

    def refresh(self, force: bool = False) -> None:
        """Read the pager off the Tk thread; redraw only when something changed (or when forced)."""
        root = self.root_of()
        if root is None:
            self._apply({"error": "No project linked. Open Projects and set an active folder."}, force)
            return
        if self._busy:
            # A read is in flight, begun before whatever asked for this one (an Add, a Save): read again
            # once it lands, so the card never settles on the state from before the change.
            self._again = self._again or "yes"
            if force:
                self._again = "force"
            return
        self._busy = True
        self._again = ""
        self._result = None

        def work() -> None:
            try:
                self._result = snapshot(root)
            except Exception as exc:  # noqa: BLE001 — shown in the card, never raised into Tk
                self._result = {"error": str(exc)}

        threading.Thread(target=work, daemon=True).start()
        self._poll(force)

    def _poll(self, force: bool) -> None:
        host = next((w for w in (self.controls_card, self.settings_card)
                     if w is not None and w.winfo_exists()), None)
        if self._result is None:
            if host is not None and host.winfo_exists():
                _later(host, POLL_MS, lambda: self._poll(force))
            else:
                self._busy = False
            return
        snap, self._result, self._busy = self._result, None, False
        again, self._again = self._again, ""
        if again:
            self.refresh(force=force or again == "force")  # the newer read replaces this one
            return
        self._apply(snap, force)

    def _apply(self, snap: dict, force: bool = False) -> None:
        sig = signature(snap)
        if sig == self._sig and not force:
            return
        # the saved settings, or whose they are: only then do the fields reload, so a forced refresh (any
        # button, "Link both ways" included) does not wipe what was typed and not yet saved
        settings_changed = any(snap.get(k) != self.snap.get(k) for k in ("root", "settings", "nest"))
        if snap.get("root"):
            if self._project and snap["root"] != self._project:
                for var in (self.pick, self.into, self.peer_pick, self.peer_name, self.peer_folder, self.new_name,
                            self.chat_pick, self.join_name):
                    var.set("")  # another project: nothing chosen in the last one carries over
            self._project = snap["root"]
        self._sig, self.snap = sig, snap
        if "error" in snap:
            self.summary.set(snap["error"])
            self.settings_note.set(snap["error"])
        else:
            active = sum(1 for a in snap["agents"] if a["active"])
            shakes = sum(1 for p in snap["peers"] if p["handshake"])
            self.summary.set(f"{len(snap['agents'])} agents, {active} active · {len(snap['clusters'])} clusters · "
                             f"Nest {snap['nest']['name']}: communication {'on' if snap['nest']['enabled'] else 'off'}"
                             f", {shakes}/{len(snap['peers'])} handshakes")
            names = [a["slot"] for a in snap["agents"]] + [c["name"] for c in snap["clusters"]]
            if self._combos and self._combos[0].winfo_exists():  # gone while the tabs are being rebuilt
                self._combos[0].configure(values=names)
                self._combos[1].configure(values=[c["name"] for c in snap["clusters"]])
            self._load_settings(snap, fields=settings_changed)
        self._load_chats(snap.get("chats", []))
        self.draw()

    def _load_chats(self, chats: list[dict]) -> None:
        """Fill the open-chat picker, keeping the same chat picked when its label changes (it just joined)."""
        picked = self._chats.get(self.chat_pick.get(), {}).get("session")
        self._chats = {chat_label(c): c for c in chats}
        self.chat_pick.set(next((label for label, c in self._chats.items() if c["session"] == picked), ""))
        if self._chat_combo is not None and self._chat_combo.winfo_exists():
            self._chat_combo.configure(values=list(self._chats))

    # -- drawing ----------------------------------------------------------------------------------------

    def draw(self) -> None:
        snap = self.snap
        for canvas in (self.agents_canvas, self.canvas, self.nest_canvas):
            if canvas is not None and canvas.winfo_exists():
                canvas.delete("all")
        if not snap or "error" in snap or self.canvas is None or not self.canvas.winfo_exists():
            return
        width = max(self._width, self.canvas.winfo_width(), 360)
        if snap["agents"]:
            self.agents_canvas.configure(height=draw_agents(self.agents_canvas, snap["agents"], width, agent_r()))
        else:
            self.agents_canvas.create_text(12, 20, anchor="w", font=FONT, fill=COLORS["muted"],
                                           text="No agents yet. Join an open chat, or add an agent from another IDE.")
            self.agents_canvas.configure(height=40)
        if snap["clusters"]:
            spots, height = layout_clusters(snap["clusters"], width, hex_r(),
                                            lambda text: text_width(self.canvas, text, FONT_BOLD))
            for cluster, (x, y) in zip(snap["clusters"], spots):
                draw_cluster(self.canvas, x, y, cluster, hex_r())
            self.canvas.configure(height=height)
        else:
            self.canvas.create_text(12, 20, anchor="w", font=FONT, fill=COLORS["muted"],
                                    text="No clusters yet. Name one above and press Create cluster.")
            self.canvas.configure(height=40)
        self.nest_canvas.configure(height=draw_nests(self.nest_canvas, snap, width))

    # -- Controls actions -------------------------------------------------------------------------------

    def _run(self, action: Callable[[Path], object]) -> bool:
        """Run one pager change for the active project; a refusal is shown, never raised. True when done."""
        from hive_planner import pager

        root = self.root_of()
        if root is None:
            messagebox.showwarning("Pager", "Link a project first (Projects tab).")
            return False
        if self._stale(root):
            return False
        try:
            action(root)
        except (pager.PagerError, OSError) as exc:
            messagebox.showwarning("Pager", str(exc))
            return False
        self.refresh(force=True)
        return True

    def _stale(self, root: Path) -> bool:
        """True (and says so) while the cards still show another project: what is selected and typed there must
        not act on this one, where the same cluster or agent names may exist."""
        if self.snap.get("root") == str(root):
            return False
        messagebox.showwarning("Pager", "The active project changed and is still loading. Nothing was done; "
                                        "try again in a moment.")
        self.refresh(force=True)
        return True

    def _picked_chat(self) -> dict | None:
        chat = self._chats.get(self.chat_pick.get())
        if chat is None:
            messagebox.showwarning("Pager", "Pick an open chat first. If the list is empty, open a Claude Code chat "
                                            "in this project and press Refresh.\n\nFor an agent in another IDE, "
                                            "type a name and press Add other IDE agent.")
        return chat

    def on_join(self) -> None:
        from hive_planner import pager, pager_onboard

        chat = self._picked_chat()
        if chat is None:
            return
        name = self.join_name.get().strip() or None
        done: dict = {}

        def sign_up(root: Path) -> None:
            config = pager.load_config(root)  # read now: the list on screen may be a few seconds old
            mine = pager_onboard.bound_slot_for(config, chat["session"])
            if mine:
                raise pager.PagerError(f"That chat is already on the pager as {mine!r}. To rename it, press "
                                       "Leave pager first.")
            holder = config["slots"].get(name or "", {}).get("session")
            if holder and holder != chat["session"]:  # in window words: there is no --force to pass here
                raise pager.PagerError(f"The name {name!r} belongs to another chat. Pick a different name.")
            done.update(pager_onboard.join(root, name, chat["session"], by_operator=True,
                                           operator_confirm=True), root=root)  # the user pressed it (R115)

        if not self._run(sign_up):
            return
        self.join_name.set("")
        self.pick.set(done["slot"])  # ready to Add to a cluster
        joined = f"Joined as {done['slot']!r}."
        if pager_onboard.hooks_installed(done["root"]):
            messagebox.showinfo("Pager", f"{joined} Send that chat any message once; after it replies, pages can "
                                         "wake it.")
        elif messagebox.askyesno("Pager", f"{joined}\n\nPages cannot wake it yet: this project has no pager hooks. "
                                          "Install them now? (adds them to .claude/settings.local.json)"):
            if self.root_of() != done["root"]:  # the project switched while the question was open
                messagebox.showwarning("Pager", "The active project changed, so no hooks were installed.")
            elif self._run(pager_onboard.install_hooks):
                messagebox.showinfo("Pager", "Hooks installed. Restart that chat and approve them in /hooks.")

    def on_add_other_ide(self) -> None:
        """R120: put an agent from another IDE on the pager, and copy what it needs to know."""
        from hive_planner import pager, pager_onboard

        name = self.join_name.get().strip()
        if not name:
            messagebox.showwarning("Pager", "Type a name for the agent first, for example cursor-builder.")
            return
        done: dict = {}

        def sign_up(root: Path) -> None:
            session = pager_onboard.other_ide_session(name)
            holder = pager.load_config(root)["slots"].get(name, {}).get("session")
            if holder and holder != session:
                raise pager.PagerError(f"The name {name!r} belongs to another chat. Pick a different name.")
            pager_onboard.join(root, name, session, by_operator=True,
                               operator_confirm=True)  # the user pressed it (R115)
            done["brief"] = pager_onboard.other_ide_brief(root, name)

        if not self._run(sign_up):
            return
        self.join_name.set("")
        self.pick.set(name)
        self.controls_card.clipboard_clear()
        self.controls_card.clipboard_append(done["brief"])
        messagebox.showinfo("Pager", f"Added {name!r}.\n\nIts instructions are copied. Paste them into that "
                                     "agent's chat.\n\nPages cannot wake it: it reads them when it checks.")

    def on_leave(self) -> None:
        from hive_planner import pager, pager_onboard

        chat = self._picked_chat()
        if chat is None:
            return

        def sign_off(root: Path) -> None:
            if not pager_onboard.leave(root, chat["session"], operator_confirm=True):
                raise pager.PagerError("That chat is not on the pager.")

        self._run(sign_off)

    def on_create(self) -> None:
        from hive_planner import pager_clusters

        name = self.new_name.get().strip()
        if not name:
            messagebox.showwarning("Pager", "Type a name for the new cluster first.")
            return
        if self._run(lambda root: pager_clusters.create(root, name, mode=self.new_mode.get(),
                                                        silo=bool(self.new_silo.get()),
                                                        operator_confirm=True)):  # the user pressed it (R115)
            self.into.set(name)
            self.new_name.set("")

    def _member_and_cluster(self) -> tuple[str, str] | None:
        member, cluster = self.pick.get().strip(), self.into.get().strip()
        if not member or not cluster:
            messagebox.showwarning("Pager", "Pick an agent (or click its hex) and a cluster first.")
            return None
        return member, cluster

    def on_add(self) -> None:
        from hive_planner import pager_clusters

        pair = self._member_and_cluster()
        if pair:
            self._run(lambda root: pager_clusters.add(root, pair[1], [pair[0]], operator_confirm=True))

    def on_remove(self) -> None:
        from hive_planner import pager, pager_clusters

        pair = self._member_and_cluster()
        if not pair:
            return
        member, cluster = pair

        def take_out(root: Path) -> None:
            config = pager.load_config(root)
            body = config["clusters"].get(cluster)
            name = config["_names"].get(member, member)
            # removing what is not there would succeed and change nothing: say so instead
            if body is not None and name not in body["members"] + body["children"]:
                raise pager.PagerError(f"{member!r} is not in cluster {cluster!r}, so nothing was removed.")
            pager_clusters.remove(root, cluster, [member], operator_confirm=True)

        self._run(take_out)

    def on_gateway(self) -> None:
        from hive_planner import pager_clusters

        pair = self._member_and_cluster()
        if pair:
            self._run(lambda root: pager_clusters.configure(root, pair[1], gateway=pair[0]))

    def on_delete(self) -> None:
        from hive_planner import pager_clusters

        cluster = self.into.get().strip()
        if not cluster:
            messagebox.showwarning("Pager", "Pick the cluster to delete.")
            return
        shown = self.snap.get("root")
        if not messagebox.askyesno("Pager", f"Delete cluster {cluster!r}? Its agents and their mail stay."):
            return
        if self.snap.get("root") != shown:  # the project switched while the question was open
            messagebox.showwarning("Pager", "The active project changed, so nothing was deleted.")
            return
        if self._run(lambda root: pager_clusters.delete(root, cluster, operator_confirm=True)):
            self.into.set("")  # the deleted cluster must not stay picked for the next Add

    # -- Settings ---------------------------------------------------------------------------------------

    def build_settings(self, parent: tk.Misc) -> tk.Frame:
        """The Settings page for the pager: this project's options, then its links to other repos."""
        from hive_planner import pager

        panel = settings_ui.section(parent, "This project")
        settings_ui.text(panel, textvariable=self.settings_note).pack(fill="x", pady=(0, 6))
        form = settings_ui.Form(panel)
        self._combo_row(form, "Self-join", self.self_join, list(pager.SELF_JOIN_MODES),
                        "request: a chat joins only when asked.  auto: every new chat joins.  off: never.")
        self._combo_row(form, "Auto prune", self.prune_auto, list(pager.PRUNE_MODES),
                        "safe: trim old mail and files.  full: also drop idle agents.  off: never.")
        _name, controls = form.field("Other repos")
        settings_ui.option(controls, tk.Checkbutton, "Nest communication with other repos", variable=self.nest_on)
        form.help("Linked repos whose Nest is also on can page this repo's clusters.")
        _name, controls = form.field("Nest name")
        tk.Entry(controls, textvariable=self.nest_name, width=24, font=FONT, **ENTRY_LOOK).pack(side="left")
        form.help("How other repos address this one. Blank uses the folder name. "
                  "Renaming breaks links until the other repos link again.")
        buttons = settings_ui.actions(panel)
        primary_button(buttons, "Save pager settings", self.on_save_settings,
                       tooltip="Write these options into the project's hive-pager.toml.")

        links = settings_ui.section(parent, "Link another repo's Nest",
                                    "Lets two repos page each other. Both need communication switched on.")
        form = settings_ui.Form(links)
        _name, controls = form.field("Folder")
        secondary_button(controls, "Browse…", self.on_browse_peer,
                         tooltip="Pick the other repo's folder.").pack_configure(side="right", padx=(8, 0))
        tk.Entry(controls, textvariable=self.peer_folder, font=FONT, **ENTRY_LOOK).pack(side="left", fill="x",
                                                                                      expand=True)
        form.help("The other repo's folder on this computer.")
        _name, controls = form.field("Its Nest name")
        tk.Entry(controls, textvariable=self.peer_name, width=24, font=FONT, **ENTRY_LOOK).pack(side="left",
                                                                                              padx=(0, 8))
        primary_button(controls, "Link both ways", self.on_link,
                       tooltip="Write the link here and in the other repo. Both must switch communication on.")
        settings_ui.wrap_when_narrow(controls)
        form.heading("Linked repos")
        _name, controls = form.field("Linked")
        self._peer_combo = ttk.Combobox(controls, textvariable=self.peer_pick, state="readonly", width=24)
        self._peer_combo.pack(side="left", padx=(0, 8))
        secondary_button(controls, "Unlink", self.on_unlink, tooltip="Remove the link on this side.")
        # folder paths are long: the label wraps to the card, or their ends are cut off
        self._peers_label = settings_ui.text(links, "")
        self._peers_label.pack(fill="x", pady=(8, 0))

        self.settings_card = panel
        if self.controls_card is None:
            self.refresh(force=True)
        else:
            self._load_settings(self.snap)  # a rebuilt card: fill it from what was last read
        # Its own timer: with the Controls tab never opened, Settings still follows a project switch.
        _later(panel, REFRESH_MS, lambda: self._tick(panel, "settings"))
        return panel

    def _combo_row(self, form, label: str, var: tk.StringVar, values: list[str], help_text: str) -> None:
        _name, controls = form.field(label)
        ttk.Combobox(controls, textvariable=var, values=values, state="readonly", width=18).pack(side="left")
        form.help(help_text)

    def _load_settings(self, snap: dict, fields: bool = True) -> None:
        """Show the linked Nests; with `fields`, also put the saved settings into the editable fields."""
        if not snap or "error" in snap:
            return
        self.settings_note.set(f"Nest {snap['nest']['name']} · {len(snap['peers'])} linked")
        if fields:
            self.self_join.set(snap["settings"]["self_join"])
            self.prune_auto.set(snap["settings"]["prune_auto"])
            self.nest_on.set(bool(snap["nest"]["enabled"]))
            self.nest_name.set(snap["nest"]["name"] if snap["nest"]["named"] else "")
        if self._peer_combo is not None and self._peer_combo.winfo_exists():
            self._peer_combo.configure(values=[p["nest"] for p in snap["peers"]])
        if self._peers_label is not None and self._peers_label.winfo_exists():
            lines = [f"{p['nest']}: {'handshake' if p['handshake'] else p['gap']}  ({p['root']})"
                     for p in snap["peers"]]
            self._peers_label.configure(text="\n".join(lines) or "No linked Nests.")

    def on_save_settings(self) -> None:
        from hive_planner import pager_onboard

        root = self.root_of()
        if root is not None and self._stale(root):  # before the fields, which are the last project's, are read
            return
        name = self.nest_name.get().strip()
        current = self.snap.get("nest", {})
        if name:
            wanted = name if name != current.get("name") or not current.get("named") else None
        else:
            wanted = "" if current.get("named") else None  # cleared: back to the folder's name

        self._run(lambda root: pager_onboard.save_settings(
            root, self_join=self.self_join.get(), prune_auto=self.prune_auto.get(),
            nest_enabled=bool(self.nest_on.get()), nest_name=wanted))

    def on_browse_peer(self) -> None:
        from hive_planner import pager, pager_nests

        folder = filedialog.askdirectory(title="The other repo's folder")
        if not folder:
            return
        self.peer_folder.set(folder)
        if (Path(folder) / pager.CONFIG_NAME).is_file():
            try:
                self.peer_name.set(pager_nests.nest_name(Path(folder)))
            except pager.PagerError:
                pass

    def on_link(self) -> None:
        from hive_planner import pager_nests

        name, folder = self.peer_name.get().strip(), self.peer_folder.get().strip()
        if not name or not folder:
            messagebox.showwarning("Pager", "Pick the other repo's folder and its Nest name first.")
            return
        self._run(lambda root: pager_nests.link(root, name, folder, both=True))

    def on_unlink(self) -> None:
        from hive_planner import pager_nests

        peer = self.peer_pick.get().strip()
        if peer:
            self._run(lambda root: pager_nests.unlink(root, peer))
