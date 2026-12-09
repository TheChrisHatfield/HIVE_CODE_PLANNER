"""Resize-chunk scheduler: virtual deadlines plus Thompson sampling.

Each resize job is one unit kind. A tighter latency sensitivity gets an
earlier virtual deadline. The earliest due unit runs even when it overruns
the chunk. Further due units, then not-yet-due units in Thompson order, run
only while their cost still fits. The default budget is one unit, so a queue
of all four kinds is not cleared by the first chunk.

Hitch updates are per kind. A chunk that ran canvas and a scrollbar reports
two measurements; each posterior moves on its own.

``DragGovernor`` picks how one window drag is painted (live, interlace, or still)
from the layout cost this host measured. Spec: R8.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import deque
from dataclasses import dataclass

UNIT_KINDS: tuple[str, ...] = (
    "canvas_redraw",
    "split_reposition",
    "label_rewrap",
    "scrollbar_pack",
    "drag_interlace",
)

SENSITIVITY: dict[str, float] = {
    "canvas_redraw": 1.00,
    "split_reposition": 0.55,
    "label_rewrap": 0.35,
    "scrollbar_pack": 0.15,
    "drag_interlace": 0.90,
}

DEFAULT_BUDGET_MS = 4.0
DEFAULT_UNIT_COST_MS = 4.0


@dataclass
class _Pending:
    kind: str
    deadline_ms: float
    payload: object
    held: bool = False


@dataclass
class _Posterior:
    alpha: float = 1.0
    beta: float = 1.0


class ResizeScheduler:
    """Plan which resize units run in one short chunk."""

    def __init__(
        self,
        *,
        base_window_ms: float = 16.0,
        budget_ms: float = DEFAULT_BUDGET_MS,
        unit_cost_ms: float = DEFAULT_UNIT_COST_MS,
        hitch_limit_ms: float = 8.0,
        rng: random.Random | None = None,
    ) -> None:
        self.base_window_ms = float(base_window_ms)
        self.budget_ms = float(budget_ms)
        self.unit_cost_ms = float(unit_cost_ms)
        self.hitch_limit_ms = float(hitch_limit_ms)
        self._rng = rng if rng is not None else random.Random()
        self._pending: dict[str, _Pending] = {}
        self._posterior = {kind: _Posterior() for kind in UNIT_KINDS}
        self._last_ran: list[str] | None = None
        self._last_payloads: dict[str, object] = {}

    def enqueue(
        self,
        kind: str,
        payload: object = None,
        *,
        now_ms: float,
        hold_ms: float = 0.0,
    ) -> None:
        """Queue one unit. A repeat of a pending kind keeps the earlier deadline.

        ``hold_ms`` > 0 makes the kind a trailing debounce: the deadline is
        ``now + max(slack, hold_ms)`` and every later enqueue restarts it, so a
        drag burst runs once after the events stop.
        """
        if kind not in SENSITIVITY:
            raise ValueError(f"unknown unit kind: {kind}")
        hold = max(0.0, float(hold_ms))
        slack = self.base_window_ms * (1.0 - SENSITIVITY[kind])
        wait = max(slack, hold)
        existing = self._pending.get(kind)
        if existing is not None:
            existing.payload = payload
            if hold > 0.0:
                existing.deadline_ms = float(now_ms) + wait
                existing.held = True
            return
        self._pending[kind] = _Pending(kind, float(now_ms) + wait, payload, held=hold > 0.0)

    def cancel(self, kind: str) -> None:
        """Drop a pending kind. Unknown kinds are rejected."""
        if kind not in SENSITIVITY:
            raise ValueError(f"unknown unit kind: {kind}")
        self._pending.pop(kind, None)

    def deadline(self, kind: str) -> float | None:
        pending = self._pending.get(kind)
        if pending is None:
            return None
        return pending.deadline_ms

    def next_deadline_ms(self) -> float | None:
        """Earliest pending deadline, or None when the queue is empty."""
        if not self._pending:
            return None
        return min(unit.deadline_ms for unit in self._pending.values())

    def posterior(self, kind: str) -> tuple[float, float]:
        if kind not in self._posterior:
            raise ValueError(f"unknown unit kind: {kind}")
        post = self._posterior[kind]
        return post.alpha, post.beta

    def ran_payload(self, kind: str) -> object:
        """Payload captured for a kind the last plan actually ran."""
        return self._last_payloads[kind]

    def plan_chunk(self, now_ms: float) -> list[str]:
        """Return kinds that run now.

        The earliest due unit runs even when it overruns the budget. Any
        further due unit, and then not-yet-due units in Thompson order, run
        only while another unit still fits. Not-yet-due units stay queued
        when the default one-unit budget is already spent.
        """
        now = float(now_ms)
        if not self._pending:
            self._last_ran = []
            self._last_payloads = {}
            return []

        due = [unit for unit in self._pending.values() if unit.deadline_ms <= now]
        due.sort(key=lambda unit: (unit.deadline_ms, -SENSITIVITY[unit.kind], unit.kind))
        # A held (debounced) unit waits for its own deadline. It is not filler.
        optional = [
            unit
            for unit in self._pending.values()
            if unit.deadline_ms > now and not unit.held
        ]
        draws: list[tuple[float, _Pending]] = []
        for unit in sorted(optional, key=lambda item: item.kind):
            post = self._posterior[unit.kind]
            draw = self._rng.betavariate(post.alpha, post.beta)
            draws.append((draw, unit))
        draws.sort(key=lambda item: (-item[0], item[1].deadline_ms, item[1].kind))

        ran_units: list[_Pending] = []
        remaining = self.budget_ms
        if due:
            ran_units.append(due[0])
            remaining -= self.unit_cost_ms
            for unit in due[1:]:
                if not self._cost_fits(remaining):
                    break
                ran_units.append(unit)
                remaining -= self.unit_cost_ms
        if self._cost_fits(remaining):
            for _draw, unit in draws:
                if not self._cost_fits(remaining):
                    break
                ran_units.append(unit)
                remaining -= self.unit_cost_ms

        ran = [unit.kind for unit in ran_units]
        self._last_payloads = {unit.kind: unit.payload for unit in ran_units}
        for kind in ran:
            self._pending.pop(kind, None)
        self._last_ran = list(ran)
        return ran

    def _cost_fits(self, remaining: float) -> bool:
        """True when one more unit still fits in the leftover budget.

        Repeated subtraction of values such as 0.1 leaves a remainder that
        is a few ulps under the cost even though the sum still fits.
        """
        cost = self.unit_cost_ms
        if remaining >= cost:
            return True
        return math.isclose(remaining, cost, rel_tol=1e-9, abs_tol=0.0)

    def observe(self, hitches: dict[str, float]) -> None:
        """Update each kind that ran from its own hitch, then consume the plan.

        Kinds that ran but are omitted keep their posterior. Kinds that did
        not run are ignored. A second call without a new plan changes nothing.
        """
        if not self._last_ran:
            return
        if not isinstance(hitches, dict):
            raise TypeError("observe expects one hitch measurement per kind")
        for kind in self._last_ran:
            if kind not in hitches:
                continue
            post = self._posterior[kind]
            if float(hitches[kind]) <= self.hitch_limit_ms:
                post.alpha += 1.0
            else:
                post.beta += 1.0
        self._last_ran = None


INTERLACE_SLICE_ARMS: tuple[int, ...] = (2, 4, 8)
INTERLACE_REFERENCE_WINDOW = 60
INTERLACE_MIN_REFERENCE = 5


class SliceChooser:
    """Thompson choice of how many interlace groups a drag uses (R5).

    Each arm is a slice count. The reference is the median of the recent step
    gaps across all arms (last ``window`` gaps). An interlace step succeeds when
    its gap is at or under that reference, which adds to the arm's alpha; a slower
    step adds to beta. The reference is relative, so a fixed fast-machine target
    cannot leave every arm failing. Until ``min_reference`` gaps exist, a step
    teaches nothing. A new drag draws one sample per arm and uses the highest.
    The posterior persists across drags.
    """

    def __init__(
        self,
        *,
        arms: tuple[int, ...] = INTERLACE_SLICE_ARMS,
        window: int = INTERLACE_REFERENCE_WINDOW,
        min_reference: int = INTERLACE_MIN_REFERENCE,
        rng: random.Random | None = None,
    ) -> None:
        cleaned = tuple(int(arm) for arm in arms)
        if not cleaned or any(arm < 1 for arm in cleaned):
            raise ValueError("slice arms must be positive integers")
        if window < 1 or min_reference < 1:
            raise ValueError("window and min_reference must be at least 1")
        self.arms = cleaned
        self.min_reference = int(min_reference)
        self._recent: deque[float] = deque(maxlen=int(window))
        self._rng = rng if rng is not None else random.Random()
        self._posterior = {arm: _Posterior() for arm in cleaned}

    def reference_ms(self) -> float | None:
        """Median of the recent gaps, or None until ``min_reference`` gaps exist."""
        if len(self._recent) < self.min_reference:
            return None
        return float(statistics.median(self._recent))

    def choose(self) -> int:
        best_arm = self.arms[0]
        best_draw = -1.0
        for arm in self.arms:
            post = self._posterior[arm]
            draw = self._rng.betavariate(post.alpha, post.beta)
            if draw > best_draw:
                best_arm, best_draw = arm, draw
        return best_arm

    def observe(self, arm: int, step_ms: float) -> None:
        if arm not in self._posterior:
            raise ValueError(f"unknown slice arm: {arm}")
        gap = float(step_ms)
        reference = self.reference_ms()
        if reference is not None:
            post = self._posterior[arm]
            if gap <= reference:
                post.alpha += 1.0
            else:
                post.beta += 1.0
        self._recent.append(gap)

    def posterior(self, arm: int) -> tuple[float, float]:
        if arm not in self._posterior:
            raise ValueError(f"unknown slice arm: {arm}")
        post = self._posterior[arm]
        return post.alpha, post.beta


DRAG_MODES: tuple[str, ...] = ("live", "interlace", "still")
DRAG_TARGET_MS = 50.0
DRAG_SAMPLE_WINDOW = 5
DRAG_MIN_GAPS = 4


class DragGovernor:
    """Picks the paint mode for one window drag from measured layout cost (R8).

    ``live`` lays out and paints the real content on every step. ``interlace``
    paints Home in rotating groups (R5). ``still`` shows one picture of the
    window until the release (R7).

    The cost of one full layout is kept per view, as the median of the last
    ``window`` samples. A view at or under ``target_ms`` is dragged live. A view
    with no sample yet, or a slower one, uses ``still`` when the caller says it
    is available, else ``interlace``, else ``live``. The governor does not
    import Tk and holds no clock: the launcher measures and reports.
    """

    def __init__(
        self,
        *,
        target_ms: float = DRAG_TARGET_MS,
        window: int = DRAG_SAMPLE_WINDOW,
        min_gaps: int = DRAG_MIN_GAPS,
    ) -> None:
        if not math.isfinite(float(target_ms)) or float(target_ms) <= 0:
            raise ValueError("target_ms must be a positive number")
        if int(window) < 1 or int(min_gaps) < 1:
            raise ValueError("window and min_gaps must be at least 1")
        self.target_ms = float(target_ms)
        self.min_gaps = int(min_gaps)
        self._window = int(window)
        self._samples: dict[str, deque[float]] = {}

    def layout_ms(self, view: str) -> float | None:
        """Median of the view's recent layout samples, or None before the first one."""
        samples = self._samples.get(view)
        if not samples:
            return None
        return float(statistics.median(samples))

    def is_fast(self, view: str) -> bool:
        """True when the view has been measured at or under the target."""
        cost = self.layout_ms(view)
        return cost is not None and cost <= self.target_ms

    def observe_layout(self, view: str, layout_ms: float) -> None:
        """One full layout of the view took ``layout_ms``. A value that is not a real duration is dropped."""
        try:
            value = float(layout_ms)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value) or value < 0:
            return
        self._samples.setdefault(view, deque(maxlen=self._window)).append(value)

    def observe_live_gaps(self, view: str, gaps_ms: list[float]) -> None:
        """A live drag had these gaps between steps. Its sample is their lower quartile.

        A gap is also long when the hand moves slowly, so the short gaps are the
        ones closest to what a step costs. Fewer than ``min_gaps`` gaps teach nothing.
        """
        values: list[float] = []
        for gap in gaps_ms:
            try:
                value = float(gap)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value) and value >= 0:
                values.append(value)
        if len(values) < self.min_gaps:
            return
        values.sort()
        self.observe_layout(view, values[(len(values) - 1) // 4])

    def choose(self, view: str, *, interlace: bool, still: bool) -> str:
        """Mode for a drag that starts now on ``view``."""
        if self.is_fast(view):
            return "live"
        if still:
            return "still"
        if interlace:
            return "interlace"
        return "live"

    def snapshot(self) -> dict[str, float]:
        """Layout estimate per view that has one. For logs and benchmarks."""
        return {view: float(statistics.median(samples)) for view, samples in self._samples.items() if samples}
