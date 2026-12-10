"""Resize scheduler: deadlines hold the queue, Thompson fill, per-kind hitch."""

from __future__ import annotations

import random

import pytest

from hive_planner.lavd_resize import SENSITIVITY, UNIT_KINDS, ResizeScheduler, SliceChooser


def test_slice_chooser_success_and_miss_move_only_the_observed_arm() -> None:
    chooser = SliceChooser(arms=(2, 4, 8), min_reference=1, rng=random.Random(1))
    chooser.observe(8, 200.0)  # first gap only sets the reference: no update
    chooser.observe(8, 300.0)  # reference 200: slower, so a miss for arm 8
    chooser.observe(2, 100.0)  # reference median(200, 300) = 250: faster, so a success for arm 2
    assert chooser.posterior(8) == (1.0, 2.0)
    assert chooser.posterior(2) == (2.0, 1.0)
    assert chooser.posterior(4) == (1.0, 1.0)


def test_slice_chooser_learns_nothing_until_it_has_a_reference() -> None:
    chooser = SliceChooser(arms=(2, 4, 8), min_reference=3, rng=random.Random(1))
    chooser.observe(8, 100.0)
    chooser.observe(8, 900.0)
    assert chooser.reference_ms() is None
    assert chooser.posterior(8) == (1.0, 1.0)
    chooser.observe(4, 500.0)
    assert chooser.reference_ms() == 500.0


def test_slice_chooser_reference_is_relative_so_a_slow_machine_still_learns() -> None:
    # Every gap is above any fixed fast-machine target, yet arm 8 is faster than arm 4.
    chooser = SliceChooser(arms=(4, 8), min_reference=1, rng=random.Random(3))
    for _ in range(30):
        chooser.observe(4, 460.0)
        chooser.observe(8, 300.0)
    alpha_4, beta_4 = chooser.posterior(4)
    alpha_8, beta_8 = chooser.posterior(8)
    assert alpha_8 / (alpha_8 + beta_8) > alpha_4 / (alpha_4 + beta_4)
    assert alpha_8 > 1.0 and beta_4 > 1.0


def test_slice_chooser_choice_is_one_of_its_arms_and_follows_the_posterior() -> None:
    chooser = SliceChooser(arms=(2, 4, 8), rng=random.Random(7))
    for _ in range(200):
        chooser.observe(8, 100.0)
        chooser.observe(2, 900.0)
    picks = [chooser.choose() for _ in range(50)]
    assert set(picks) <= {2, 4, 8}
    assert picks.count(8) > 45


def test_slice_chooser_rejects_bad_arms() -> None:
    with pytest.raises(ValueError):
        SliceChooser(arms=())
    with pytest.raises(ValueError):
        SliceChooser(arms=(0, 4))
    with pytest.raises(ValueError):
        SliceChooser(arms=(2, 4)).observe(3, 10.0)


def test_empty_plan_returns_nothing() -> None:
    scheduler = ResizeScheduler(rng=random.Random(0))
    assert scheduler.plan_chunk(0) == []
    before = scheduler.posterior("canvas_redraw")
    scheduler.observe({})
    assert scheduler.posterior("canvas_redraw") == before


def test_unknown_kind_rejected() -> None:
    scheduler = ResizeScheduler()
    with pytest.raises(ValueError):
        scheduler.enqueue("not-a-unit", now_ms=0)


def test_repeat_enqueue_keeps_earlier_deadline() -> None:
    scheduler = ResizeScheduler()
    scheduler.enqueue("label_rewrap", "first", now_ms=0)
    first = scheduler.deadline("label_rewrap")
    scheduler.enqueue("label_rewrap", "second", now_ms=100)
    assert scheduler.deadline("label_rewrap") == first
    assert first == pytest.approx(16.0 * (1.0 - SENSITIVITY["label_rewrap"]))
    assert scheduler.plan_chunk(first) == ["label_rewrap"]
    assert scheduler.ran_payload("label_rewrap") == "second"


def test_default_budget_holds_work_until_its_deadline() -> None:
    """Shipped defaults: one unit per chunk. The other three stay queued."""
    scheduler = ResizeScheduler(rng=random.Random(0))
    for kind in UNIT_KINDS:
        scheduler.enqueue(kind, kind, now_ms=0)
    assert scheduler.budget_ms == scheduler.unit_cost_ms
    assert scheduler.plan_chunk(0) == ["canvas_redraw"]
    assert scheduler.ran_payload("canvas_redraw") == "canvas_redraw"
    assert scheduler.deadline("split_reposition") == pytest.approx(16.0 * (1.0 - SENSITIVITY["split_reposition"]))
    assert scheduler.deadline("label_rewrap") is not None
    assert scheduler.deadline("scrollbar_pack") is not None
    # drag_interlace (sensitivity 0.90) is due at 1.6 ms, before split_reposition at 7.2 ms.
    assert scheduler.plan_chunk(1.6) == ["drag_interlace"]
    assert scheduler.plan_chunk(7.2) == ["split_reposition"]
    assert scheduler.plan_chunk(100) == ["label_rewrap"]
    assert scheduler.deadline("scrollbar_pack") is not None


def test_seeded_thompson_order_is_stable() -> None:
    def picked() -> list[str]:
        scheduler = ResizeScheduler(rng=random.Random(7))
        for kind in UNIT_KINDS:
            scheduler.enqueue(kind, now_ms=0)
        return scheduler.plan_chunk(-1)

    assert picked() == picked()
    assert len(picked()) == 1


def test_thompson_fill_stops_before_the_queue_is_empty() -> None:
    def picked() -> list[str]:
        scheduler = ResizeScheduler(budget_ms=8, unit_cost_ms=4, rng=random.Random(7))
        for kind in ("split_reposition", "label_rewrap", "scrollbar_pack"):
            scheduler.enqueue(kind, now_ms=0)
        return scheduler.plan_chunk(-1)

    first = picked()
    assert first == picked()
    assert len(first) == 2


def test_hitch_updates_only_kinds_that_ran() -> None:
    scheduler = ResizeScheduler(rng=random.Random(0))
    for kind in UNIT_KINDS:
        scheduler.enqueue(kind, now_ms=0)
    ran = scheduler.plan_chunk(0)
    assert ran == ["canvas_redraw"]
    scheduler.observe({"canvas_redraw": 9, "scrollbar_pack": 0})
    assert scheduler.posterior("canvas_redraw") == (1.0, 2.0)
    assert scheduler.posterior("scrollbar_pack") == (1.0, 1.0)
    scheduler.observe({"canvas_redraw": 0})
    assert scheduler.posterior("canvas_redraw") == (1.0, 2.0)


def test_kinds_in_one_chunk_learn_different_hitches() -> None:
    scheduler = ResizeScheduler(budget_ms=8, unit_cost_ms=4, rng=random.Random(0))
    scheduler.enqueue("label_rewrap", now_ms=0)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    ran = scheduler.plan_chunk(-1)
    assert set(ran) == {"label_rewrap", "scrollbar_pack"}
    scheduler.observe({"label_rewrap": 1, "scrollbar_pack": 30})
    assert scheduler.posterior("label_rewrap") == (2.0, 1.0)
    assert scheduler.posterior("scrollbar_pack") == (1.0, 2.0)


def test_a_hitchy_kind_loses_the_next_draw() -> None:
    scheduler = ResizeScheduler(rng=random.Random(1))
    for _ in range(12):
        scheduler.enqueue("scrollbar_pack", now_ms=0)
        assert scheduler.plan_chunk(-1) == ["scrollbar_pack"]
        scheduler.observe({"scrollbar_pack": 40})
    for _ in range(12):
        scheduler.enqueue("label_rewrap", now_ms=0)
        assert scheduler.plan_chunk(-1) == ["label_rewrap"]
        scheduler.observe({"label_rewrap": 1})
    scheduler.enqueue("label_rewrap", now_ms=0)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    assert scheduler.plan_chunk(-1) == ["label_rewrap"]
    assert scheduler.deadline("scrollbar_pack") is not None


def test_fractional_budget_runs_each_unit_that_sums_to_the_budget() -> None:
    scheduler = ResizeScheduler(budget_ms=0.3, unit_cost_ms=0.1, rng=random.Random(0))
    kinds = ("split_reposition", "label_rewrap", "scrollbar_pack")
    for kind in kinds:
        scheduler.enqueue(kind, now_ms=0)
    assert set(scheduler.plan_chunk(-1)) == set(kinds)


def test_optional_unit_stops_when_its_cost_does_not_fit() -> None:
    scheduler = ResizeScheduler(rng=random.Random(0))
    scheduler.enqueue("label_rewrap", now_ms=0)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    ran = scheduler.plan_chunk(-1)
    assert len(ran) == 1
    left = next(kind for kind in ("label_rewrap", "scrollbar_pack") if kind not in ran)
    assert scheduler.deadline(left) is not None


def test_equal_deadline_runs_the_more_sensitive_kind() -> None:
    scheduler = ResizeScheduler()
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    split_slack = 16.0 * (1.0 - SENSITIVITY["split_reposition"])
    scheduler.enqueue("split_reposition", now_ms=scheduler.deadline("scrollbar_pack") - split_slack)
    assert scheduler.deadline("split_reposition") == pytest.approx(scheduler.deadline("scrollbar_pack"))
    assert scheduler.plan_chunk(scheduler.deadline("split_reposition")) == ["split_reposition"]
    assert scheduler.deadline("scrollbar_pack") is not None


def test_due_unit_over_a_short_budget_blocks_later_units() -> None:
    scheduler = ResizeScheduler(budget_ms=0.05, unit_cost_ms=0.1)
    scheduler.enqueue("canvas_redraw", now_ms=0)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    assert scheduler.plan_chunk(0) == ["canvas_redraw"]
    assert scheduler.deadline("scrollbar_pack") is not None
    scheduler.enqueue("split_reposition", now_ms=0)
    assert scheduler.plan_chunk(100) == ["split_reposition"]
    assert scheduler.deadline("scrollbar_pack") is not None


def test_clean_hitch_increments_alpha() -> None:
    scheduler = ResizeScheduler(budget_ms=8, unit_cost_ms=4, rng=random.Random(0))
    scheduler.enqueue("split_reposition", now_ms=0)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    ran = scheduler.plan_chunk(-1)
    assert set(ran) == {"split_reposition", "scrollbar_pack"}
    scheduler.observe({kind: 8 for kind in ran})
    for kind in ran:
        assert scheduler.posterior(kind) == (2.0, 1.0)
    assert scheduler.posterior("canvas_redraw") == (1.0, 1.0)


def test_hold_debounces_a_burst_until_events_stop() -> None:
    scheduler = ResizeScheduler()
    scheduler.enqueue("canvas_redraw", "a", now_ms=0, hold_ms=80)
    assert scheduler.deadline("canvas_redraw") == pytest.approx(80.0)
    scheduler.enqueue("canvas_redraw", "b", now_ms=30, hold_ms=80)
    scheduler.enqueue("canvas_redraw", "c", now_ms=60, hold_ms=80)
    assert scheduler.deadline("canvas_redraw") == pytest.approx(140.0)
    assert scheduler.plan_chunk(120) == []
    assert scheduler.plan_chunk(140) == ["canvas_redraw"]
    assert scheduler.ran_payload("canvas_redraw") == "c"


def test_zero_hold_keeps_the_earlier_deadline() -> None:
    scheduler = ResizeScheduler()
    scheduler.enqueue("canvas_redraw", now_ms=0)
    scheduler.enqueue("canvas_redraw", now_ms=50, hold_ms=0)
    assert scheduler.deadline("canvas_redraw") == pytest.approx(0.0)


def test_held_unit_is_not_run_early_as_filler() -> None:
    scheduler = ResizeScheduler(rng=random.Random(0))
    scheduler.enqueue("canvas_redraw", now_ms=0, hold_ms=80)
    scheduler.enqueue("scrollbar_pack", now_ms=0)
    assert scheduler.plan_chunk(-1) == ["scrollbar_pack"]
    assert scheduler.plan_chunk(40) == []
    assert scheduler.plan_chunk(80) == ["canvas_redraw"]


def test_drag_interlace_is_a_non_held_unit_with_its_own_deadline() -> None:
    """R5: each drag event enqueues one interlace step. It is not debounced."""
    assert "drag_interlace" in UNIT_KINDS
    assert SENSITIVITY["drag_interlace"] == pytest.approx(0.90)
    scheduler = ResizeScheduler(rng=random.Random(0))
    scheduler.enqueue("drag_interlace", "first", now_ms=0)
    assert scheduler.deadline("drag_interlace") == pytest.approx(16.0 * (1.0 - 0.90))
    scheduler.enqueue("drag_interlace", "second", now_ms=5)
    assert scheduler.deadline("drag_interlace") == pytest.approx(16.0 * (1.0 - 0.90))
    assert scheduler.plan_chunk(1.6) == ["drag_interlace"]
    assert scheduler.ran_payload("drag_interlace") == "second"


def test_interlace_slices_rotate_and_cover_every_section() -> None:
    from hive_planner.launcher.app import HivePlannerApp

    count, slices = 7, 4
    seen: list[set[int]] = []
    for step in range(slices):
        shown = set(HivePlannerApp.interlace_visible_indices(count, step, slices))
        seen.append(shown)
        assert shown, "every step shows at least one section"
        assert all(index % slices == step % slices for index in shown)
    assert set().union(*seen) == set(range(count))
    assert HivePlannerApp.interlace_visible_indices(0, 0, slices) == []
    assert HivePlannerApp.interlace_visible_indices(3, 5, 1) == [0, 1, 2]
