"""Right-hand "HIVE Voice bot" panel for the launcher (visual shell).

Layout follows the reference mock: a header (back arrow, title, menu), a soft
green/grey orb with an assistant label and greeting, and a footer with a small
side button, a large green mic toggle, a speaker-mute button, and an end-call button.

This module is presentation only. The mic, mute, and end-call buttons flip the visible
state and fire optional callbacks. Decisions (what a refusal says, which bridge
route ends a call) live in `voice_panel_controller.py`. This module starts no
audio and calls no bridge itself.
"""

from __future__ import annotations

import math
import tkinter as tk

from hive_planner.launcher import voice_art
from hive_planner.launcher.theme import COLORS, FONT_BOLD, FONT_SUBTITLE
from hive_planner.voice_connect_progress import format_connecting_greeting

PANEL_WIDTH = 230  # the default and the narrowest (launcher-shell-style R8, R16)
PANEL_MAX_WIDTH = 520
PANEL_HEIGHT = 380
ORB_SIZE = 150
FRAME_MS = 40
LEVEL_DECAY = 0.8  # per frame; a level falls to about 1/5 in 8 frames (~0.3 s) after speech stops
SPEAK_THRESHOLD = 0.05  # a level at or under this counts as not speaking

GREETING = "Hey, What can I do for you today?"
LISTENING_GREETING = "Listening..."
# UX-1: shown from the mic click until the Moshi gate answers, so a dead server is never a false "Listening...".
CONNECTING_GREETING = "Connecting..."


# Kept under this name for the vector fallback and existing tests; the shape math lives in voice_art.
_blob_points = voice_art.blob_points


class VoicePanel(tk.Frame):
    def __init__(
        self, master: tk.Misc, *, on_back=None, on_menu=None, on_end=None, on_mic=None, on_mute=None, on_side=None,
        task_text=None, notice_feed=None, mic_connecting=None, connecting_percent=None, activity=None,
    ) -> None:
        super().__init__(master, bg=COLORS["card"], width=PANEL_WIDTH, highlightbackground=COLORS["border"], highlightthickness=1)
        self._width = PANEL_WIDTH  # drawn width; the user may change it (launcher-shell-style R16)
        self._on_back = on_back
        self._on_menu = on_menu
        self._on_end = on_end
        # on_side() -> None. Opens the typed-instruction flow (slice 5b); the panel holds no logic.
        self._on_side = on_side
        # on_mic(start: bool) -> str | None. None = accepted; a string = refused and shown.
        self._on_mic = on_mic
        # on_mute(muted: bool) -> None. Speaker silence; the call stays up.
        self._on_mute = on_mute
        # task_text() -> str | None (slice 5e): label for the greeting slot while a typed task runs.
        self._task_text = task_text
        # D17: notice_feed() -> (seq, latest notice, mic live). Polled on the UI thread each frame.
        self._notice_feed = notice_feed
        self._notice_seen = 0
        self._shown_task: str | None = None
        # UX-1: mic_connecting() -> bool. True while the Moshi gate runs; the listening label waits for it.
        self._mic_connecting = mic_connecting
        # connecting_percent() -> int | None. 0–99 next to Connecting... so a long gate is not a freeze.
        self._connecting_percent = connecting_percent
        # activity() -> (model, user) audio levels 0..1 (voice_audio_inspect.audio_levels). Polled each frame.
        self._activity = activity
        self._model_level = 0.0
        self._user_level = 0.0
        self._shown_connecting = False
        self._listening = False
        self._muted = False
        self._was_mic_live = False
        self._ending = False
        self._phase = 0.0
        self._paint_paused = False
        self._after_id: str | None = None
        # Antialiased art (voice_art): name -> (PIL image, PhotoImage). Held here so Tk keeps the photo alive.
        self._art: dict[str, tuple[object, object]] = {}

        self._build_header()
        self._build_footer()
        self._build_body()
        self._lock_size()
        self._swallow_wheel()
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._animate()

    # --- construction -------------------------------------------------

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=COLORS["card"])
        header.pack(fill="x", padx=10, pady=(10, 4))
        back = tk.Label(header, text="\u2190", font=("Segoe UI", 12), bg=COLORS["card"], fg=COLORS["fg"])
        back.pack(side="left")
        self._bind_optional(back, self._on_back)
        menu = tk.Label(header, text="\u22ef", font=("Segoe UI", 12), bg=COLORS["card"], fg=COLORS["fg"])
        menu.pack(side="right")
        self._bind_optional(menu, self._on_menu)
        title = tk.Label(header, text="HIVE Voice bot", font=FONT_BOLD, bg=COLORS["card"], fg=COLORS["fg"])
        title.pack(side="left", padx=(8, 0))

    def _build_body(self) -> None:
        """Orb and copy sit in the cavity between header and footer (fill=y stretches this)."""
        body = tk.Frame(self, bg=COLORS["card"])
        body.pack(fill="both", expand=True)
        tk.Frame(body, bg=COLORS["card"]).pack(expand=True)
        self._orb = tk.Canvas(body, width=ORB_SIZE, height=ORB_SIZE, bg=COLORS["card"], highlightthickness=0)
        self._orb.pack(pady=(14, 0))
        self._sub = tk.Label(body, text="Your Assistant", font=FONT_SUBTITLE, bg=COLORS["card"], fg=COLORS["muted"])
        self._sub.pack(pady=(10, 2))
        self._greeting = tk.Label(
            body,
            text=GREETING,
            font=("Segoe UI", 12),
            bg=COLORS["card"],
            fg=COLORS["fg"],
            wraplength=self._width - 40,
            justify="center",
        )
        self._greeting.pack(pady=(0, 10))
        tk.Frame(body, bg=COLORS["card"]).pack(expand=True)

    def _build_footer(self) -> None:
        footer = tk.Frame(self, bg=COLORS["card"])
        footer.pack(side="bottom", fill="x", pady=(0, 16))

        side = tk.Canvas(footer, width=34, height=34, bg=COLORS["card"], highlightthickness=0)
        side.pack(side="left", padx=(14, 0))
        self._side = side
        self._bind_optional(side, self._on_side)
        if voice_art.AVAILABLE:
            self._paint_art(side, "side", voice_art.side_image(), 34)
        else:
            side.create_rectangle(9, 9, 25, 25, outline=COLORS["muted"], width=2)
            side.create_line(13, 15, 21, 15, fill=COLORS["muted"], width=2)
            side.create_line(13, 19, 19, 19, fill=COLORS["muted"], width=2)

        end = tk.Canvas(footer, width=34, height=34, bg=COLORS["card"], highlightthickness=0, cursor="hand2")
        end.pack(side="right", padx=(0, 14))
        if voice_art.AVAILABLE:
            self._paint_art(end, "hangup", voice_art.hangup_image(), 34)
        else:
            end.create_oval(2, 2, 32, 32, fill=COLORS["error"], outline="", tags="bg")
            end.create_line(12, 12, 22, 22, fill="white", width=2, tags="glyph")
            end.create_line(22, 12, 12, 22, fill="white", width=2, tags="glyph")
        end.bind("<Button-1>", lambda _e: self._end_call())
        self._hangup = end

        mute = tk.Canvas(footer, width=34, height=34, bg=COLORS["card"], highlightthickness=0, cursor="hand2")
        mute.pack(side="right", padx=(0, 8))
        mute.bind("<Button-1>", lambda _e: self._toggle_mute())
        self._mute = mute
        self._draw_mute()

        # Pack hang-up before the expanding mic so Tk does not give the mic the
        # whole leftover cavity and clip the right-hand control.
        self._mic = tk.Canvas(footer, width=56, height=56, bg=COLORS["card"], highlightthickness=0, cursor="hand2")
        self._mic.pack(side="left", expand=True)
        self._mic.bind("<Button-1>", lambda _e: self._toggle_listening())
        self._draw_mic()

    def _paint_art(self, canvas: tk.Canvas, name: str, pil_image, size: int) -> None:
        """Replace the canvas contents with one antialiased image, centred on the canvas."""
        canvas.delete("all")
        photo = voice_art.to_photo(pil_image, self)
        self._art[name] = (pil_image, photo)
        canvas.create_image(size / 2, size / 2, image=photo, anchor="center", tags="art")

    def _swallow_wheel(self) -> None:
        """Stop the launcher's bind-all wheel from scrolling the dashboard through this column."""

        def stop(_event=None) -> str:
            return "break"

        def bind_tree(widget: tk.Misc) -> None:
            widget.bind("<MouseWheel>", stop, add="+")
            widget.bind("<Button-4>", stop, add="+")
            widget.bind("<Button-5>", stop, add="+")
            for child in widget.winfo_children():
                bind_tree(child)

        bind_tree(self)

    def _lock_size(self) -> None:
        """Keep a fixed width and a content-sized height; fill=y may still stretch."""
        try:
            self.update_idletasks()
            height = max(int(self.winfo_reqheight()), PANEL_HEIGHT)
        except tk.TclError:
            height = PANEL_HEIGHT
        try:
            self.configure(width=self._width, height=height)
            self.pack_propagate(False)
        except tk.TclError:
            pass

    def panel_width(self) -> int:
        """The width the panel is drawn at now, in pixels."""
        return int(self._width)

    def set_panel_width(self, px: int) -> int:
        """Draw the panel ``px`` wide, kept between PANEL_WIDTH and PANEL_MAX_WIDTH. Returns the width used."""
        self._width = max(PANEL_WIDTH, min(PANEL_MAX_WIDTH, int(px)))
        greeting = getattr(self, "_greeting", None)
        if greeting is not None:
            try:
                greeting.configure(wraplength=self._width - 40)
            except tk.TclError:
                pass
        self._lock_size()
        return self._width

    # --- state ---------------------------------------------------------

    def _alive(self) -> bool:
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def apply_mic(self, start: bool) -> str | None:
        """Same path as the mic button, with an explicit on/off (agent control / R6b)."""
        from hive_planner.launcher import inspect_ring as ring

        cid = ring.ensure_correlation_id()
        span = ring.GUI_RING.start(cid, "apply_mic", source="ui")
        child = ring.GUI_RING.start(cid, "on_mic", source="ui", parent_id=span["span_id"])
        try:
            if self._ending or not self._alive():
                msg = "The voice panel is not available."
                ring.GUI_RING.set_notice(cid, msg)
                ring.GUI_RING.finish(cid, child, ok=False, error=msg)
                ring.GUI_RING.finish(cid, span, ok=False, error=msg)
                return msg
            want = bool(start)
            if self._listening == want:
                ring.GUI_RING.finish(cid, child, ok=True)
                ring.GUI_RING.finish(cid, span, ok=True)
                return None
            previous = self._listening
            self._listening = want
            if want and self._muted:
                # Flag must be set before on_mic so _start_moshi_call mutes the new IO
                # at factory time. A fast gate can play() before a post-start re-push.
                self.apply_mute(True)
            refusal = None
            if callable(self._on_mic):
                refusal = self._on_mic(self._listening)
                if refusal:
                    # Refused start: keep the previous (off) state. A refused stop still means the
                    # recorder is off, so it must not flip back to "listening". Show why either way.
                    # Do not unmute on a refused stop: the Moshi call may still be playing.
                    if self._listening:
                        self._listening = previous
                    self._refresh_visible_state()
                    self.show_message(str(refusal))
                    ring.GUI_RING.set_notice(cid, str(refusal))
                    ring.GUI_RING.finish(cid, child, ok=False, error=str(refusal))
                    ring.GUI_RING.finish(cid, span, ok=False, error=str(refusal))
                    return str(refusal)
            if not want:
                self.apply_mute(False)
            else:
                self._was_mic_live = True
                if self._muted:
                    # IO exists now; push again if worker finally cleared the flag during start.
                    self.apply_mute(True)
            ring.GUI_RING.finish(cid, child, ok=True)
            if not self._refresh_visible_state():
                self._listening = previous
                self._refresh_visible_state()
                msg = "The voice panel could not refresh."
                ring.GUI_RING.set_notice(cid, msg)
                ring.GUI_RING.finish(cid, span, ok=False, error=msg)
                return msg
            ring.GUI_RING.finish(cid, span, ok=True)
            return None
        except Exception as exc:
            ring.GUI_RING.record_exception(cid, exc)
            ring.GUI_RING.finish(cid, child, ok=False, error=str(exc))
            ring.GUI_RING.finish(cid, span, ok=False, error=str(exc))
            raise
        finally:
            ring.persist_gui_trace(cid)

    def apply_mute(self, muted: bool) -> None:
        """Same path as the mute button (agent control / R6b). Does not end the call."""
        want = bool(muted)
        self._muted = want
        if callable(self._on_mute):
            self._on_mute(want)
        try:
            if self._alive():
                self._draw_mute()
        except tk.TclError:
            pass

    def _toggle_mute(self) -> None:
        self.apply_mute(not self._muted)

    def _toggle_listening(self) -> None:
        if self._listening:
            self.apply_mic(False)
            return
        mic_live = False
        if callable(self._notice_feed):
            try:
                mic_live = bool(self._notice_feed()[2])
            except Exception:  # noqa: BLE001 - a feed fault must not start a second call
                self.show_message("The voice panel could not check the call state.")
                return
        if mic_live:
            # Hang-up join timeout: Listening is off, worker still live. Retry stop, do not start.
            if callable(self._on_mic):
                refusal = self._on_mic(False)
                if refusal:
                    self.show_message(str(refusal))
                    return
            self.apply_mute(False)
            return
        self.apply_mic(True)

    def show_message(self, text: str) -> None:
        """Show a one-line status in the greeting slot. The next state change restores the greeting."""
        try:
            if self._alive():
                self._greeting.configure(text=text)
        except tk.TclError:
            pass

    def _end_call(self) -> None:
        if self._ending:
            return
        self._ending = True
        try:
            self._listening = False
            if not self._alive():
                return
            self._refresh_visible_state()
            try:
                self._fire(self._on_end)
            except tk.TclError:
                pass
            self._listening = False
            if self._alive():
                self._refresh_visible_state()
        finally:
            self._ending = False

    def _connecting_now(self) -> bool:
        return bool(callable(self._mic_connecting) and self._mic_connecting())

    def _connecting_label(self) -> str:
        if not callable(self._connecting_percent):
            return CONNECTING_GREETING
        try:
            pct = self._connecting_percent()
        except Exception:  # noqa: BLE001 - a progress fault must not blank the greeting
            return CONNECTING_GREETING
        if pct is None:
            return CONNECTING_GREETING
        return format_connecting_greeting(int(pct), prefix=CONNECTING_GREETING)

    def _refresh_visible_state(self) -> bool:
        try:
            if not self._alive():
                return False
            self._shown_connecting = self._listening and self._connecting_now()
            if not self._listening:
                text = self._shown_task or GREETING
            else:
                text = self._connecting_label() if self._shown_connecting else LISTENING_GREETING
            self._greeting.configure(text=text)
            self._draw_mic()
            self._draw_mute()
            return True
        except tk.TclError:
            return False

    def _sync_connecting(self) -> None:
        """UX-1: roll Connecting percent each frame; full refresh only when that state flips."""
        if not self._listening or not callable(self._mic_connecting):
            return
        connecting = self._connecting_now()
        if connecting:
            self._shown_connecting = True
            try:
                current = str(self._greeting.cget("text") or "")
                # A notice in this slot must not be overwritten every frame by the percent.
                if (
                    current.startswith(CONNECTING_GREETING)
                    or "did not start at launch" in current
                    or current in {LISTENING_GREETING, GREETING, ""}
                ):
                    self._greeting.configure(text=self._connecting_label())
            except tk.TclError:
                pass
            return
        if self._shown_connecting:
            self._refresh_visible_state()

    def _sync_notices(self) -> None:
        """D17: show each new controller notice; a notice while the mic is off also clears "listening"."""
        if not callable(self._notice_feed):
            return
        seq, text, mic_live = self._notice_feed()
        seq_changed = seq != self._notice_seen
        if seq_changed:
            self._notice_seen = seq
        live = bool(mic_live)
        # Hang-up can turn listening off while the worker is still joining. When that
        # worker later exits, seq may not bump (stop was already set), so watch mic_live.
        if self._was_mic_live and not live:
            self._listening = False
            if self._muted:
                self.apply_mute(False)
            self._refresh_visible_state()
        self._was_mic_live = live
        if seq_changed and text:
            self.show_message(text)

    def _sync_task_text(self) -> None:
        """Slice 5e: follow the task label. It changes only on a real change, so a refusal message stays up."""
        if self._listening or not callable(self._task_text):
            return
        text = self._task_text()
        if text == self._shown_task:
            return
        self._shown_task = text
        try:
            self._greeting.configure(text=text or GREETING)
        except tk.TclError:
            pass

    @property
    def listening(self) -> bool:
        return self._listening

    @property
    def muted(self) -> bool:
        return self._muted

    def _draw_mic(self) -> None:
        c = self._mic
        if voice_art.AVAILABLE:
            self._paint_art(c, "mic", voice_art.mic_image(self._listening), voice_art.MIC_SIZE)
            return
        c.delete("all")
        fill = COLORS["primary_light"] if self._listening else COLORS["primary"]
        c.create_oval(2, 2, 54, 54, fill=fill, outline="", tags="bg")
        if self._listening:
            c.create_oval(5, 5, 51, 51, outline="white", width=2, tags="listen-ring")
        # Narrow capsule + U cradle + stem (a block+shallow-arc reads as a chair).
        c.create_oval(24, 11, 32, 19, fill="white", outline="white", tags="capsule")
        c.create_rectangle(24, 15, 32, 27, fill="white", outline="white", tags="capsule")
        c.create_oval(24, 23, 32, 31, fill="white", outline="white", tags="capsule")
        c.create_arc(18, 16, 38, 38, start=180, extent=180, style="arc", outline="white", width=2, tags="cradle")
        c.create_line(28, 38, 28, 43, fill="white", width=2, tags="stem")
        c.create_line(22, 43, 34, 43, fill="white", width=2, tags="stem")

    def _draw_mute(self) -> None:
        c = getattr(self, "_mute", None)
        if c is None:
            return
        if voice_art.AVAILABLE:
            self._paint_art(c, "mute", voice_art.mute_image(self._muted), voice_art.HANGUP_SIZE)
            return
        c.delete("all")
        fill = COLORS["error"] if self._muted else COLORS["muted"]
        c.create_oval(2, 2, 32, 32, fill=fill, outline="", tags="bg")
        c.create_rectangle(9, 13, 14, 21, fill="white", outline="white", tags="glyph")
        c.create_polygon(14, 13, 22, 9, 22, 25, 14, 21, fill="white", outline="white", tags="glyph")
        if self._muted:
            c.create_line(10, 10, 24, 24, fill="white", width=2, tags="slash")

    @staticmethod
    def _fire(callback) -> None:
        if callable(callback):
            callback()

    @staticmethod
    def _bind_optional(widget: tk.Misc, callback) -> None:
        if not callable(callback):
            return
        widget.configure(cursor="hand2")
        widget.bind("<Button-1>", lambda _e: callback())

    # --- animation -----------------------------------------------------

    def _cancel_animation(self) -> None:
        if self._after_id is None:
            return
        try:
            self.after_cancel(self._after_id)
        except tk.TclError:
            pass
        self._after_id = None

    def _schedule_frame(self) -> None:
        self._cancel_animation()
        try:
            self._after_id = self.after(FRAME_MS, self._animate)
        except tk.TclError:
            self._after_id = None

    @property
    def speaking_state(self) -> str:
        """'model' while the assistant is the louder speaker, 'user' for the mic, else 'idle'."""
        if self._model_level >= self._user_level and self._model_level > SPEAK_THRESHOLD:
            return "model"
        if self._user_level > SPEAK_THRESHOLD:
            return "user"
        return "idle"

    def _sync_activity(self) -> None:
        """Smooth the audio levels for the orb: jump up at once, decay over several frames."""
        levels = (0.0, 0.0)
        if callable(self._activity):
            try:
                levels = self._activity()
            except Exception:  # noqa: BLE001 - a meter fault must not stop the animation
                levels = (0.0, 0.0)
        model, user = (float(levels[0]), float(levels[1]))
        self._model_level = max(model, self._model_level * LEVEL_DECAY)
        self._user_level = max(user, self._user_level * LEVEL_DECAY)

    def _animate(self) -> None:
        if not self._alive():
            self._cancel_animation()
            return
        self._sync_activity()
        # Model speech speeds the undulation; the mic adds a little. Idle keeps the old speeds.
        self._phase += (0.22 if self._listening else 0.08) + 0.20 * self._model_level + 0.05 * self._user_level
        try:
            self._sync_task_text()
        except tk.TclError:
            pass
        try:
            self._sync_notices()
        except tk.TclError:
            pass
        try:
            self._sync_connecting()
        except tk.TclError:
            pass
        try:
            if self.winfo_viewable() and not self._paint_paused:
                self._draw_orb()
        except tk.TclError:
            pass
        self._schedule_frame()

    def set_paint_paused(self, paused: bool) -> None:
        """Skip the orb redraw while True (used during a window drag). State still advances."""
        self._paint_paused = bool(paused)

    def _draw_orb(self) -> None:
        if voice_art.AVAILABLE:
            # Antialiased frame at the current phase; each frame is a fresh image (phase never repeats exactly).
            frame = voice_art.orb_image(
                self._listening, self._phase, ORB_SIZE,
                model_level=self._model_level, user_level=self._user_level,
            )
            self._paint_art(self._orb, "orb", frame, ORB_SIZE)
            return
        self._draw_orb_vector()

    def _draw_orb_vector(self) -> None:
        c = self._orb
        c.delete("all")
        cx = cy = ORB_SIZE / 2
        amp = voice_art.orb_amp(self._listening, self._model_level, self._user_level)
        accent = voice_art.orb_accent(self._model_level, self._user_level)
        breathe = 1 + 0.04 * math.sin(self._phase)

        base = ORB_SIZE * 0.40 * breathe
        c.create_polygon(
            _blob_points(cx, cy, base, self._phase, amp),
            smooth=True, fill="#c9ccd2", outline="",
        )
        c.create_polygon(
            _blob_points(cx - 10, cy - 8, base * 0.78, self._phase * 1.3 + 1.0, amp),
            smooth=True, fill=accent, outline="",
        )
        c.create_polygon(
            _blob_points(cx + 8, cy + 6, base * 0.52, self._phase * 0.9 + 2.0, amp),
            smooth=True, fill="#9ca3af", outline="",
        )
        c.create_polygon(
            _blob_points(cx - 14, cy - 14, base * 0.26, self._phase * 1.1, amp),
            smooth=True, fill="#eef2f0", outline="",
        )

    def _on_destroy(self, event=None) -> None:
        if event is not None:
            try:
                widget = event.widget
                if widget is not None and str(widget) != str(self):
                    return
            except tk.TclError:
                pass
        self._listening = False
        self._muted = False
        self._cancel_animation()
