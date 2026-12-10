"""Messages (pager_system R111): the pager's traffic as a text-message chat for the person at the launcher.

A list of conversations on the left, the chat on the right: your messages (the operator's) in blue bubbles on
the right, everyone else's in grey on the left with the sender's name on the first of a run and a hex avatar on
the last, a time line where 15 minutes pass, and Delivered / Read under your newest message. The data comes
from hive_planner.pager_chat; this module only draws it and hands typed text to pager_chat.send."""

from __future__ import annotations

import datetime as dt
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Callable

from hive_planner.launcher.pager_panel import hexagon_points, ring_positions
from hive_planner.launcher.theme import (
    COLORS,
    FONT,
    FONT_BOLD,
    FONT_SECTION,
    FONT_SUBTITLE,
    apply_app_icon,
    bind_mousewheel,
    secondary_button,
    touch_dragging,
    touch_mode,
)

# The launcher's own palette (theme.COLORS), so Messages looks like the rest of Hive Planner.
MINE = COLORS["primary"]  # your bubbles, the send button, the selected row
THEIRS = COLORS["secondary"]  # everyone else's bubbles
ON_MINE = COLORS["card"]
AVATAR = COLORS["muted"]
SIDEBAR = COLORS["bg"]
SURFACE = COLORS["card"]
LINE = COLORS["border"]
INK = COLORS["fg"]
SUBTLE = COLORS["muted"]
FONT_BUBBLE = FONT
FONT_NAME = FONT_SUBTITLE
FONT_META = ("Segoe UI", 8, "bold")
FONT_ROW_TITLE = FONT_BOLD
FONT_HEADER = FONT_SECTION
FONT_BIG = FONT_SECTION
BUBBLE_R = 16
PAD_X, PAD_Y = 12, 7
RUN_GAP, GROUP_GAP = 3, 12
SEPARATE_AFTER = dt.timedelta(minutes=15)
REFRESH_MS = 2500
CHIP_ROWS = 3  # member chips shown before the row scrolls
CHAT_PAGE = 120  # messages drawn per page; older ones wait behind a tap on "Show earlier"
RESIZE_SETTLE_MS = 120  # a window drag's last <Configure> is followed by this pause before the chat re-wraps


# --- pure helpers -----------------------------------------------------------------------------------------


SHORT_WINDOW = 480  # window height under which the header and chips give their room to the chat


def local_time(ts: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(ts).astimezone() if ts else None
    except ValueError:
        return None


def _clock(when: dt.datetime) -> str:
    return when.strftime("%I:%M %p").lstrip("0")


def separator_text(when: dt.datetime, now: dt.datetime | None = None) -> str:
    """The centred time line: Today 3:41 PM, Yesterday 9:10 AM, Monday 8:02 AM, or Dec 7, 2026 at 3:41 PM."""
    now = now or dt.datetime.now().astimezone()
    days = (now.date() - when.date()).days
    if days == 0:
        return f"Today {_clock(when)}"
    if days == 1:
        return f"Yesterday {_clock(when)}"
    if 1 < days < 7:
        return f"{when.strftime('%A')} {_clock(when)}"
    return f"{when.strftime('%b')} {when.day}, {when.year} at {_clock(when)}"


def list_time(when: dt.datetime | None, now: dt.datetime | None = None) -> str:
    """The time on a conversation row: 3:41 PM today, Yesterday, a weekday, or 12/7/26."""
    if when is None:
        return ""
    now = now or dt.datetime.now().astimezone()
    days = (now.date() - when.date()).days
    if days == 0:
        return _clock(when)
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return when.strftime("%A")
    return f"{when.month}/{when.day}/{when.strftime('%y')}"


def initials(name: str) -> str:
    parts = [p for p in name.replace("-", " ").replace("_", " ").replace("&", " ").split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return name[:2].upper()


def layout_runs(rows: list[dict]) -> list[dict]:
    """Per message: whether a time line goes above it, whether it starts or ends a run from one sender."""
    # Who wrote it is the slot and its Nest: `main@voice` and this repo's own `main` are two agents, and another
    # repo's person is not you, so neither may join the other's run (and lose its name and avatar).
    who = [(m["from"], m.get("from_nest"), bool(m.get("mine"))) for m in rows]
    whens = [local_time(m.get("ts")) for m in rows]  # each time parsed once (long chats: hundreds of rows)
    marks = []
    for i, m in enumerate(rows):
        when = whens[i]
        prev = rows[i - 1] if i else None
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        prev_when = whens[i - 1] if prev else None
        next_when = whens[i + 1] if nxt else None
        separated = prev is None or (when and prev_when and when - prev_when > SEPARATE_AFTER)
        next_separated = nxt is not None and when and next_when and next_when - when > SEPARATE_AFTER
        marks.append({"time_line": bool(separated) and when is not None,
                      "first": bool(separated) or who[i - 1] != who[i] or bool(prev.get("system")),
                      "last": nxt is None or who[i + 1] != who[i] or bool(next_separated)
                      or bool(nxt.get("system"))})
    return marks


def rounded_rect(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    """Points for a smooth Canvas polygon with rounded corners (a message bubble)."""
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    return [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y1 + r, x2, y2 - r,
            x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
            x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]


# --- drawing ----------------------------------------------------------------------------------------------


def draw_avatar(canvas: tk.Canvas, x: float, y: float, r: float, name: str, kind: str,
                on_green: bool = False, tags: tuple = ()) -> None:
    """A hex avatar: a cluster as a tiny Hive logo ring (white on a selected green row), You and a Nest in the
    primary green, an agent in muted grey with initials."""
    if kind == "cluster":
        for hx, hy in ring_positions(6, x, y, r * 0.3):
            canvas.create_polygon(hexagon_points(hx, hy, r * 0.29), fill=ON_MINE if on_green else MINE,
                                  outline="", tags=tags)
        return
    fill = MINE if name == "You" or kind == "nest" else AVATAR
    ink = ON_MINE
    if on_green and fill == MINE:  # a green hex would vanish into the selected row: turned inside out
        fill, ink = ON_MINE, MINE
    canvas.create_polygon(hexagon_points(x, y, r), fill=fill, outline="", tags=tags)
    canvas.create_text(x, y, text=initials(name), fill=ink, font=("Segoe UI", max(7, int(r * 0.5)), "bold"),
                       tags=tags)


def draw_bubble(canvas: tk.Canvas, edge: float, y: float, text: str, mine: bool, max_w: float,
                tail: bool) -> tuple[float, float, float]:
    """One bubble whose outer side touches `edge` (right edge for yours, left edge for theirs).
    Returns (x1, x2, bottom)."""
    fg = ON_MINE if mine else INK
    item = canvas.create_text(0, 0, text=text, font=FONT_BUBBLE, fill=fg, anchor="nw", width=max_w - 2 * PAD_X)
    x1, y1, x2, y2 = canvas.bbox(item)
    w, h = x2 - x1, y2 - y1
    if mine:
        bx2, bx1 = edge, edge - w - 2 * PAD_X
    else:
        bx1, bx2 = edge, edge + w + 2 * PAD_X
    by1, by2 = y, y + h + 2 * PAD_Y
    canvas.coords(item, bx1 + PAD_X, by1 + PAD_Y)
    fill = MINE if mine else THEIRS
    shape = canvas.create_polygon(rounded_rect(bx1, by1, bx2, by2, BUBBLE_R), smooth=True, fill=fill, outline="")
    if tail:  # the little curl at the bottom corner on the last bubble of a run
        if mine:
            pts = [bx2 - 10, by2 - 14, bx2 - 2, by2 - 6, bx2 + 5, by2, bx2 - 9, by2 - 1, bx2 - 16, by2 - 3]
        else:
            pts = [bx1 + 10, by2 - 14, bx1 + 2, by2 - 6, bx1 - 5, by2, bx1 + 9, by2 - 1, bx1 + 16, by2 - 3]
        canvas.tag_lower(canvas.create_polygon(pts, smooth=True, fill=fill, outline=""), item)
    canvas.tag_lower(shape, item)
    return bx1, bx2, by2


def draw_chat(canvas: tk.Canvas, chat: dict, width: int, now: dt.datetime | None = None,
              limit: int | None = None) -> int:
    """The conversation onto `canvas` (only the newest `limit` messages when given, under a tappable
    "earlier" line); returns the height used. Each message is several canvas items, so a long chat drawn
    whole cost a quarter second on every tap and resize."""
    canvas.delete("all")
    rows = chat["messages"]
    hidden = max(0, len(rows) - limit) if limit else 0
    # a Nest chat is a group too: any of that repo's agents may write, so each message says who (R114)
    group = chat["kind"] in ("cluster", "nest") or len({m["from"] for m in rows if not m["mine"]}) > 1
    max_w = max(160, min(420, int(width * 0.66)))
    avatar_r = 18 if touch_mode() else 14  # R112: a finger-sized avatar to tap (R113)
    left = 14 + ((2 * avatar_r + 6) if group else 0)
    y = 14.0
    if not rows:
        hello = "No messages yet." if chat.get("readonly") else "No messages yet. Say hello below."
        canvas.create_text(width / 2, 60, text=hello, font=FONT_NAME, fill=SUBTLE)
        return 120
    if hidden:
        canvas.create_text(width / 2, y, text=f"Show earlier messages ({hidden})", font=FONT_NAME,
                           fill=COLORS["primary"], anchor="n", tags=("earlier",))
        y += 22
        rows = rows[hidden:]
    for m, mark in zip(rows, layout_runs(rows)):
        when = local_time(m.get("ts"))
        if mark["time_line"]:
            y += 6
            canvas.create_text(width / 2, y, text=separator_text(when, now), font=FONT_META, fill=SUBTLE,
                               anchor="n")
            y += 22
        elif mark["first"]:
            y += GROUP_GAP - RUN_GAP
        if m.get("system"):
            item = canvas.create_text(width / 2, y, text=m["body"], font=FONT_NAME, fill=SUBTLE, anchor="n",
                                      width=max_w)
            y = canvas.bbox(item)[3] + 10
            continue
        member_tags = ("member", f"slot:{m['from']}") if not m.get("from_nest") else ()
        if not m["mine"] and mark["first"] and group:
            canvas.create_text(left + 10, y, text=m["sender"], font=FONT_NAME, fill=SUBTLE, anchor="nw",
                               tags=member_tags)
            y += 15
        edge = width - 14 if m["mine"] else left
        _, _, bottom = draw_bubble(canvas, edge, y, m["body"], m["mine"], max_w, mark["last"])
        if not m["mine"] and group and mark["last"]:
            draw_avatar(canvas, 14 + avatar_r, bottom - avatar_r, avatar_r, m["sender"], "agent",
                        tags=member_tags)
        y = bottom + RUN_GAP
        if m["mine"] and m.get("show_receipt"):
            colour = COLORS["error"] if m["receipt"] == "Not delivered" else SUBTLE
            canvas.create_text(width - 18, y + 1, text=m["receipt"], font=FONT_META, fill=colour, anchor="ne")
            y += 16
    return int(y + 16)


# --- the window -------------------------------------------------------------------------------------------


class MessagesWindow:
    """One Messages window per launcher; `root_of` gives the active project folder (or None)."""

    def __init__(self, master: tk.Misc, root_of: Callable[[], Path | None]) -> None:
        self.root_of = root_of
        self.win = tk.Toplevel(master)
        self.win.title("Pager Messages")
        try:
            self.win.transient(master.winfo_toplevel())  # a popup of the launcher: above it, gone with it
        except tk.TclError:
            pass
        self.win.geometry("940x640")
        self.win.minsize(640, 420)
        self.win.configure(bg=SURFACE)
        apply_app_icon(self.win)
        self.convs: list[dict] = []
        self.current: str | None = None
        self.chat: dict | None = None
        self.chat_limit = CHAT_PAGE  # how many of the newest messages the open chat draws
        self.member: str | None = None  # R113: the one member a cluster chat is narrowed to, or None for all
        self._sig: tuple | None = None
        self._new_target = tk.StringVar(value="")
        self._draft = tk.StringVar(value="")
        self._drafts: dict[tuple[str, str], str] = {}  # unsent text, per (project, chat)
        self._draft_for: tuple[str, str] | None = None  # the chat the compose box belongs to now
        self._shown: tuple | None = None  # (which chat and member, how many messages) at the last draw
        self._error = tk.StringVar(value="")
        self._read_failed = False
        self._drawn_width = -1  # the chat canvas width the bubbles were last wrapped for
        self._resize_job: str | None = None
        self._short = False  # a short window gives the chat room: one row of chips, no member line
        self._build()
        self.win.bind("<Configure>", self._on_window_resize)
        self.reload(force=True)
        self.win._root().after(REFRESH_MS, self._tick)  # on the root: see pager_panel._later

    # -- layout -------------------------------------------------------------------------------------------

    def _build(self) -> None:
        side = tk.Frame(self.win, bg=SIDEBAR, width=290)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        top = tk.Frame(side, bg=SIDEBAR)
        top.pack(fill="x", padx=14, pady=(14, 6))
        tk.Label(top, text="Messages", font=FONT_BIG, bg=SIDEBAR, fg=INK).pack(side="left")
        new = secondary_button(top, "New message", self._toggle_new,
                               tooltip="Start a chat with an agent or a whole cluster.")
        new.pack_configure(side="right", padx=0)
        self.new_row = tk.Frame(side, bg=SIDEBAR)
        tk.Label(self.new_row, text="To:", bg=SIDEBAR, fg=SUBTLE, font=FONT_BUBBLE).pack(side="left")
        self.new_combo = ttk.Combobox(self.new_row, textvariable=self._new_target, state="readonly", width=18)
        self.new_combo.pack(side="left", padx=6)
        self.new_combo.bind("<<ComboboxSelected>>", lambda e: self._start_new())
        self.list_canvas = tk.Canvas(side, bg=SIDEBAR, highlightthickness=0, bd=0)
        self.list_canvas.pack(fill="both", expand=True)
        self.list_canvas.bind("<ButtonRelease-1>", self._on_list_click)  # a tap, not the end of a drag
        self.list_canvas.bind("<Configure>", lambda e: self._draw_list())
        self._wheel(self.list_canvas)

        tk.Frame(self.win, bg=LINE, width=1).pack(side="left", fill="y")
        main = tk.Frame(self.win, bg=SURFACE)
        main.pack(side="left", fill="both", expand=True)
        self.header = tk.Canvas(main, bg=SURFACE, height=86, highlightthickness=0, bd=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", lambda e: self._draw_header())
        self.chips = tk.Canvas(main, bg=SURFACE, height=36, highlightthickness=0, bd=0)
        self.chips.tag_bind("chip", "<ButtonRelease-1>", self._on_chip)
        self._wheel(self.chips)  # a big cluster's chips scroll past CHIP_ROWS rows
        self.chips.bind("<Configure>", lambda e: self._draw_chips() if self.chat else None)
        self._chips_line = tk.Frame(main, bg=LINE, height=1)
        self._chips_line.pack(fill="x")
        # packed before the chat, so a short window shrinks the chat and never cuts off the compose box
        self.compose = tk.Frame(main, bg=SURFACE)
        self.compose.pack(side="bottom", fill="x", padx=12, pady=(4, 10))
        # the notices above the box wrap to its width: cut off, "you are writing to the whole cluster" is lost
        self.compose.bind("<Configure>", lambda e: [w.configure(wraplength=max(160, e.width - 24))
                                                    for w in (self.readonly_label, self.error_label)])
        body = tk.Frame(main, bg=SURFACE)
        body.pack(fill="both", expand=True)
        self.chat_canvas = tk.Canvas(body, bg=SURFACE, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(body, orient="vertical", command=self.chat_canvas.yview)
        self.chat_canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.chat_canvas.pack(side="left", fill="both", expand=True)
        self.chat_canvas.bind("<Configure>", self._on_chat_resize)
        self.chat_canvas.tag_bind("member", "<ButtonRelease-1>", self._on_member_tap)
        self.chat_canvas.tag_bind("earlier", "<ButtonRelease-1>", self._on_earlier)
        self._wheel(self.chat_canvas)

        self.readonly_label = tk.Label(self.compose, text="", bg=SURFACE, fg=SUBTLE, font=FONT_NAME)
        self.pill = tk.Canvas(self.compose, height=38, bg=SURFACE, highlightthickness=0, bd=0)
        self.entry = tk.Entry(self.pill, textvariable=self._draft, relief="flat", bd=0, font=FONT_BUBBLE,
                              bg=SURFACE, fg=INK, insertbackground=INK, highlightthickness=0)
        self.entry.bind("<Return>", lambda e: self.on_send())
        self.entry.bind("<KP_Enter>", lambda e: self.on_send())  # the keypad's Enter sends too
        self.pill.bind("<Configure>", lambda e: self._draw_pill())
        self.pill.tag_bind("send", "<ButtonRelease-1>", lambda e: None if touch_dragging() else self.on_send())
        self.error_label = tk.Label(self.compose, textvariable=self._error, bg=SURFACE, fg=COLORS["error"],
                                    font=FONT_NAME, anchor="w")

    def _wheel(self, canvas: tk.Canvas) -> None:
        bind_mousewheel(canvas)  # the launcher's wheel, and its drag to scroll in touch mode (R112)

    def _draw_pill(self) -> None:
        c = self.pill
        c.delete("all")
        touch = touch_mode()
        h, send_r, field_h = (52, 21, 32) if touch else (38, 13, 24)  # a finger-sized send button in touch mode
        if int(c.cget("height")) != h:
            c.configure(height=h)
        w = max(c.winfo_width(), 200)
        c.create_polygon(rounded_rect(1, 2, w - 1, h - 2, 17), smooth=True, fill=SURFACE, outline=LINE)
        c.create_window(16, h / 2, window=self.entry, anchor="w", width=max(60, w - 2 * send_r - 40),
                        height=field_h)
        cx = w - send_r - 7
        c.create_oval(cx - send_r, h / 2 - send_r, cx + send_r, h / 2 + send_r, fill=MINE, outline="",
                      tags=("send",))
        c.create_text(cx, h / 2, text="↑", fill=ON_MINE, font=("Segoe UI", 12, "bold"), tags=("send",))

    # -- data ---------------------------------------------------------------------------------------------

    def reload(self, force: bool = False) -> None:
        """Read the conversations again when a mailbox changed (or when forced)."""
        from hive_planner import pager, pager_chat

        root = self.root_of()
        if root is None:
            # forget what was read, so the project coming back is read again even though no mailbox changed
            self.convs, self.chat, self.current, self.member, self._sig = [], None, None, None, None
            self.chat_limit = CHAT_PAGE
            self._read_failed = True  # the message below goes away with the next good read
            self._error.set("No project linked. Open Projects and set an active folder.")
            self._draw_list()
            self._draw_header()
            self._draw_chips()
            self._draw_chat()
            self._show_compose(None)
            return
        try:
            sig = (str(root), pager_chat.signature(root), touch_mode())  # touch switched: redraw at its sizes
            if sig == self._sig and not force:
                return
            if self._sig is not None and self._sig[0] != sig[0]:
                self.current, self.member = None, None  # another project: its own chats, not the last one's
                self.chat_limit = CHAT_PAGE
            config = pager.load_config(root)
            msgs = pager_chat.all_messages(root, config)  # read once: the list and the open chat share it
            self.convs = pager_chat.conversations(root, msgs)
            names = [a for a in sorted(config["slots"]) if a not in pager.RESERVED]
            self.new_combo.configure(values=sorted(config["clusters"]) + names + _nest_targets(config))
            if self.current is None and self.convs:
                self.current = self.convs[0]["key"]
            self.chat = pager_chat.conversation(root, self.current, msgs) if self.current else None
            self._sig = sig  # only once read: a failed read is tried again on the next tick
        except (pager.PagerError, OSError) as exc:
            self._error.set(str(exc))
            self._read_failed = True
            return
        if self._read_failed:  # the read works again: its error no longer applies
            self._read_failed = False
            self._error.set("")
        if self.chat:
            # "new:<name>" becomes the chat's own key: if that agent leaves, its history still opens, read-only
            self.current = self.chat["key"]
            self._keep_draft((str(root), self.chat["key"]))
        self._draw_list()
        self._draw_header()
        self._draw_chat(keep_bottom=True)
        self._show_compose(self.chat)
        self._draw_pill()

    def _keep_draft(self, chat_id: tuple[str, str]) -> None:
        """Each chat keeps its own unsent text: switching chats must never carry words to someone else."""
        if chat_id == self._draft_for:
            return
        if self._draft_for is not None:
            self._drafts[self._draft_for] = self._draft.get()
            self._draft.set(self._drafts.pop(chat_id, ""))
        self._draft_for = chat_id

    def _tick(self) -> None:
        if not self.win.winfo_exists():
            return
        # the next tick is booked first: one reload that fails unexpectedly must not freeze the window for good
        self.win._root().after(REFRESH_MS, self._tick)  # on the root: see pager_panel._later
        self.reload()

    def select(self, key: str) -> None:
        root = self.root_of()
        if self._sig is not None and root is not None and str(root) != self._sig[0]:
            # asked for just after a project switch: open it there, not the new project's first chat
            self._sig, self.current = None, None
        if key != self.current:
            self.member = None
            self.chat_limit = CHAT_PAGE
        self.current = key
        self._error.set("")
        self.reload(force=True)  # draws the chat once; a second full draw here doubled the cost of every tap
        self.chat_canvas.yview_moveto(1.0)

    # -- conversation list --------------------------------------------------------------------------------

    def _draw_list(self) -> None:
        c = self.list_canvas
        c.delete("all")
        width = max(c.winfo_width(), 260)
        y = 4
        now = dt.datetime.now().astimezone()
        current = self.chat["key"] if self.chat else self.current
        for conv in self.convs:
            # a Nest chat opened at one of its clusters (nest:<peer>:<cluster>) is still that Nest's row
            chosen = conv["key"] == current or (current or "").startswith(conv["key"] + ":")
            if chosen:
                c.create_polygon(rounded_rect(8, y, width - 8, y + 64, 10), smooth=True, fill=MINE, outline="")
            ink, sub = (ON_MINE, ON_MINE) if chosen else (INK, SUBTLE)
            draw_avatar(c, 34, y + 32, 20, conv["title"], conv["kind"], on_green=chosen)
            when = c.create_text(width - 16, y + 15, text=list_time(local_time(conv["last_ts"]), now),
                                 font=FONT_NAME, fill=sub, anchor="ne")
            stop = c.bbox(when)[0] - 8 if c.itemcget(when, "text") else width - 16
            title = conv["title"]
            name = c.create_text(64, y + 14, text=title, font=FONT_ROW_TITLE, fill=ink, anchor="nw")
            while c.bbox(name)[2] > stop and len(title) > 1:  # a long name is shortened short of the time
                title = title[:-1]
                c.itemconfigure(name, text=title.rstrip() + "…")
            preview = conv["preview"] or conv["subtitle"]
            limit = max(10, int((width - 110) / 6.2))
            preview = preview if len(preview) <= limit else preview[: limit - 1] + "…"
            c.create_text(64, y + 35, text=preview.replace("\n", " "), font=FONT_NAME, fill=sub, anchor="nw")
            if conv["waiting"]:
                c.create_oval(width - 36, y + 34, width - 16, y + 54, fill=ON_MINE if chosen else MINE, outline="")
                count = str(conv["waiting"]) if conv["waiting"] < 100 else "99+"  # three digits overflow the badge
                c.create_text(width - 26, y + 44, text=count, font=FONT_META,
                              fill=MINE if chosen else ON_MINE)
            c.create_rectangle(0, y, width, y + 64, outline="", fill="", tags=(f"row:{conv['key']}",))
            y += 68
        if not self.convs:
            c.create_text(width / 2, 40, text="No conversations yet.\nStart one with New message.", font=FONT_NAME,
                          fill=SUBTLE, justify="center")
        # never shorter than the view: Tk lets a short scroll area be wheeled down, leaving a gap above the list
        c.configure(scrollregion=(0, 0, width, max(y + 8, c.winfo_height())))

    def _on_list_click(self, event) -> None:
        if touch_dragging():
            return  # the finger scrolled the list: no row is picked
        y = self.list_canvas.canvasy(event.y)
        index = int((y - 4) // 68)
        if 0 <= index < len(self.convs):
            self.select(self.convs[index]["key"])

    def _toggle_new(self) -> None:
        if self.new_row.winfo_ismapped():
            self.new_row.pack_forget()
        else:
            self.new_row.pack(fill="x", padx=14, pady=(0, 6), before=self.list_canvas)

    def _start_new(self) -> None:
        target = self._new_target.get().strip()
        if not target:
            return
        self.new_row.pack_forget()
        if target.endswith(NEST_MARK):  # a Nest sharing a local name: only its Nest key reaches it
            self.select("nest:" + target[: -len(NEST_MARK)])
            self.entry.focus_set()
            return
        existing = [c["key"] for c in self.convs if c["key"] in (f"cluster:{target}", f"dm:{target}|operator",
                                                                  f"dm:operator|{target}")]
        self.select(existing[0] if existing else f"new:{target}")
        self.entry.focus_set()

    # -- chat ---------------------------------------------------------------------------------------------

    def _draw_header(self) -> None:
        c = self.header
        c.delete("all")
        if not self.chat:
            return
        width = max(c.winfo_width(), 300)
        draw_avatar(c, width / 2, 30, 20, self.chat["title"], self.chat["kind"])
        c.create_text(width / 2, 58, text=self.chat["title"], font=FONT_HEADER, fill=INK)
        # a big cluster's member list wraps: anchored from its top, with the header grown to hold every line
        if self._short and self.chat["kind"] == "cluster" and self.chat["members"]:
            height = 74  # the chips below name the members already
        else:
            sub = c.create_text(width / 2, 67, text=self.chat["subtitle"], font=FONT_NAME, fill=SUBTLE,
                                width=width - 40, anchor="n", justify="center")
            height = max(86, int(c.bbox(sub)[3]) + 8)
        if int(c.cget("height")) != height:
            c.configure(height=height)
        self._draw_chips()

    # -- one member of a cluster (R113) --------------------------------------------------------------------

    def _draw_chips(self) -> None:
        """All, then one chip per member; with a member picked, a green chip to message them privately."""
        c = self.chips
        c.delete("all")
        members = self.chat["members"] if self.chat and self.chat["kind"] == "cluster" else []
        if self.member not in members:
            self.member = None
        if not members:
            c.pack_forget()
            return
        if not c.winfo_ismapped():
            c.pack(fill="x", before=self._chips_line)
        touch = touch_mode()
        chip_h, pad, gap = (44, 18, 8) if touch else (28, 12, 6)
        font = FONT if touch else FONT_NAME
        width = max(c.winfo_width(), 300)
        x, y = 12.0, 6.0
        names = self.chat.get("names") or {}
        chips = [("", "All")] + [(s, names.get(s, s)) for s in members]
        if self.member:
            chips.append(("private", f"Message {names.get(self.member, self.member)} privately"))
        for value, label in chips:
            probe = c.create_text(0, 0, text=label, font=font, anchor="nw")
            text_w = c.bbox(probe)[2] - c.bbox(probe)[0]
            c.delete(probe)
            chip_w = text_w + 2 * pad
            if x > 12 and x + chip_w > width - 12:
                x, y = 12.0, y + chip_h + gap
            chosen = (value == (self.member or "")) and value != "private"
            if value == "private":
                fill, ink, line = SURFACE, MINE, MINE
            else:
                fill, ink, line = (MINE, ON_MINE, MINE) if chosen else (THEIRS, INK, THEIRS)
            # the private chip has its own tag: a member slot named "private" stays a member chip
            tags = ("chip", "chip-private") if value == "private" else ("chip", f"chip:{value}")
            c.create_polygon(rounded_rect(x, y, x + chip_w, y + chip_h, chip_h / 2), smooth=True, fill=fill,
                             outline=line, tags=tags)
            c.create_text(x + chip_w / 2, y + chip_h / 2, text=label, font=font, fill=ink, tags=tags)
            x += chip_w + gap
        # at most CHIP_ROWS rows show; a big cluster's other chips scroll (wheel or drag), so the chat keeps room
        total = int(y + chip_h + 6)
        shown = min(total, int((1 if self._short else CHIP_ROWS) * (chip_h + gap) + 6))
        c.configure(height=shown, scrollregion=(0, 0, width, total))
        if total <= shown:
            c.yview_moveto(0)

    def _on_chip(self, _event=None) -> None:
        if touch_dragging():
            return
        tags = self.chips.gettags("current")
        if "chip-private" in tags:
            self.open_private(self.member)
            return
        value = next((t[5:] for t in tags if t.startswith("chip:")), None)
        if value is not None:
            self.set_member(value or None)

    def set_member(self, member: str | None) -> None:
        """Narrow the cluster chat to one member (None: everyone). Writing still goes to the whole cluster."""
        self.member = member
        self._draw_header()
        box = self.chips.bbox("chip-private")
        if box:  # "Message … privately" is the last chip: bring its row into view, the notice points to it
            self.chips.yview_moveto((box[1] - 6) / float(self.chips.cget("scrollregion").split()[3]))
        self._draw_chat(keep_bottom=False, to_bottom=True)
        self._show_compose(self.chat)

    def _on_earlier(self, _event=None) -> None:
        """Draw one more page of older messages, keeping the message that was at the top in view."""
        if touch_dragging():
            return
        c = self.chat_canvas
        before = float(c.cget("scrollregion").split()[3]) if c.cget("scrollregion") else 0.0
        self.chat_limit += CHAT_PAGE
        self._draw_chat(keep_bottom=False)
        after = float(c.cget("scrollregion").split()[3]) if c.cget("scrollregion") else 0.0
        if after > 0:
            c.yview_moveto(max(0.0, (after - before) / after))

    def _on_member_tap(self, _event=None) -> None:
        if touch_dragging():
            return
        slot = next((t[5:] for t in self.chat_canvas.gettags("current") if t.startswith("slot:")), None)
        if slot:
            self.open_private(slot)

    def open_private(self, slot: str | None) -> None:
        """Your private chat with one agent: the existing one, or a new one (R113)."""
        from hive_planner import pager, pager_chat

        if not slot or slot == pager.OPERATOR_SLOT:
            return
        key = pager_chat.dm_key(slot)
        if not any(c["key"] == key for c in self.convs):
            root = self.root_of()
            try:
                known = root is not None and slot in pager.load_config(root)["slots"]
            except (pager.PagerError, OSError):
                known = False
            if not known:  # an agent that has left: its old messages stay, but there is no one to write to
                self._error.set(f"{slot} is no longer on the pager.")
                return
            key = f"new:{slot}"
        self.select(key)
        self.entry.focus_set()

    def _on_window_resize(self, event) -> None:
        if event.widget is not self.win:
            return  # every child's resize reaches the window's binding too
        short = event.height < SHORT_WINDOW
        if short != self._short:
            self._short = short
            self._draw_header()

    def _on_chat_resize(self, event) -> None:
        """A long chat takes a while to lay out (hundreds of ms for hundreds of messages), and a window drag sends
        a <Configure> per step. Only a new width changes how bubbles wrap: a height change just resizes the
        scroll area, and a width change redraws once, after the drag pauses."""
        c = self.chat_canvas
        if event.width == self._drawn_width:
            region = c.cget("scrollregion").split()
            if len(region) == 4:
                c.configure(scrollregion=(0, 0, region[2], max(float(region[3]), event.height)))
            return
        if self._resize_job is not None:
            c._root().after_cancel(self._resize_job)
        self._resize_job = c._root().after(RESIZE_SETTLE_MS, self._redraw_after_resize)

    def _redraw_after_resize(self) -> None:
        self._resize_job = None
        if self.chat_canvas.winfo_exists():  # the window may have closed during the pause
            self._draw_chat(keep_bottom=True)

    def _draw_chat(self, keep_bottom: bool = True, to_bottom: bool = False) -> None:
        c = self.chat_canvas
        at_bottom = c.yview()[1] >= 0.999
        if not self.chat:
            c.delete("all")
            return
        from hive_planner import pager_chat

        width = max(c.winfo_width(), 320)
        self._drawn_width = c.winfo_width()
        shown = pager_chat.only_member(self.chat, self.member) if self.member else self.chat
        view, count = (self._draft_for, self.member), len(shown["messages"])
        if keep_bottom and not at_bottom and self._shown and self._shown[0] == view:
            # reading older messages while new ones arrive: draw that many more, so none drops off the top
            self.chat_limit += max(0, count - self._shown[1])
        self._shown = (view, count)
        height = draw_chat(c, shown, width, limit=self.chat_limit)
        c.configure(scrollregion=(0, 0, width, max(height, c.winfo_height())))
        if to_bottom or (keep_bottom and at_bottom):
            c.yview_moveto(1.0)

    def _show_compose(self, chat: dict | None) -> None:
        for child in (self.readonly_label, self.pill, self.error_label):
            child.pack_forget()
        if chat is None:
            self.error_label.pack(fill="x")
            return
        if chat["readonly"]:
            self.readonly_label.configure(text=chat["readonly"])
            self.readonly_label.pack(pady=8)
        else:
            if self.member:
                who = (chat.get("names") or {}).get(self.member, self.member)
                self.readonly_label.configure(text=f"Showing {who} only. You are writing to the whole "
                                                   f"cluster; tap Message {who} privately to write to "
                                                   f"{who} alone.")
                self.readonly_label.pack(pady=(0, 4))
            self.pill.pack(fill="x")
            self.error_label.pack(fill="x", padx=14)

    def on_send(self) -> None:
        from hive_planner import pager, pager_chat

        root = self.root_of()
        text = self._draft.get()
        if root is None or not self.chat or not text.strip():
            return
        if self._draft_for is not None and self._draft_for[0] != str(root):
            # the active project changed since this chat was drawn: the same chat name may exist there
            self.reload()
            self._error.set("The active project changed, so nothing was sent. Check the chat and send again.")
            return
        try:
            out = pager_chat.send(root, self.chat["key"], text)  # the chat on screen, which the text was typed in
        except (pager.PagerError, OSError) as exc:
            self._error.set(str(exc))
            return
        self._draft.set("")
        self.select(out["conv"])  # clears the old error, so the note on this send is set after it
        if out["skipped"]:
            self._error.set(f"Not delivered to: {', '.join(s['slot'] for s in out['skipped'])}")


NEST_MARK = " (Nest)"  # a name cannot hold a space, so no agent or cluster can end this way


def _nest_targets(config: dict) -> list[str]:
    """New message targets in linked Nests (R114): each Nest (its gateway), then each of its clusters."""
    from hive_planner import pager

    out = []
    for peer, row in sorted(config["nests"].items()):
        # a bare name means the local agent or cluster when there is one (R114), so the Nest is marked
        out.append(peer + NEST_MARK if peer in config["_names"] or peer in config["clusters"] else peer)
        try:
            remote = pager.load_config(Path(row["root"]))
        except (pager.PagerError, OSError):
            continue  # unreachable: its name still opens the chat, which says why it cannot be written to
        out += [f"{peer}:{name}" for name in sorted(remote["clusters"])]
    return out


def open_messages(app, key: str | None = None) -> MessagesWindow:
    """Open (or raise) the launcher's Messages window, optionally at one conversation."""
    window = getattr(app, "_messages_window", None)
    if window is None or not window.win.winfo_exists():
        window = MessagesWindow(app.root, app._pager_root)
        app._messages_window = window
    else:
        window.win.deiconify()
        window.win.lift()
    if key:
        window.select(key)
    return window
