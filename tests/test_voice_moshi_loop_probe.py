"""install_loop_probe: read-only per-pass logging for ServerState.run_one_step (q8 child)."""

from __future__ import annotations

import asyncio

import pytest

from hive_planner.voice_moshi_generation import install_loop_probe


class _Queue:
    def __init__(self, n: int) -> None:
        self._n = n

    def qsize(self) -> int:
        return self._n


class _Occupant:
    def __init__(self, depth: int) -> None:
        self.input_queue = _Queue(depth)


class _State:
    def __init__(self, slots: list) -> None:
        self.slots = slots
        self.results = [True, False, True]

    async def run_one_step(self) -> bool:
        return self.results.pop(0)


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _run(state: _State, passes: int) -> None:
    async def go() -> None:
        for _ in range(passes):
            await state.run_one_step()

    asyncio.run(go())


def test_probe_passes_return_value_through_and_logs_window() -> None:
    clock = _Clock()
    lines: list[str] = []

    class _Cls(_State):
        pass

    install_loop_probe(_Cls, log_every_s=2.0, emit=lines.append, clock=clock)

    async def drive() -> list[bool]:
        st = _Cls([_Occupant(2), None, _Occupant(1)])
        st.results = [True, False, True, False]
        out: list[bool] = []
        for step_t in (0.0, 0.5, 1.0):
            clock.t = step_t
            out.append(await st.run_one_step())
        clock.t = 2.5
        out.append(await st.run_one_step())
        return out

    results = asyncio.run(drive())
    assert results == [True, False, True, False]
    assert len(lines) == 1
    assert lines[0].startswith("q8 loop passes=4 ran=2 idle=2 ")
    assert "depth_max=3" in lines[0]


def test_probe_does_not_log_before_window_elapses() -> None:
    clock = _Clock()
    lines: list[str] = []

    class _Cls(_State):
        pass

    install_loop_probe(_Cls, log_every_s=5.0, emit=lines.append, clock=clock)
    st = _Cls([None])
    st.results = [True]
    clock.t = 1.0

    async def one() -> bool:
        return await st.run_one_step()

    assert asyncio.run(one()) is True
    assert lines == []


def test_probe_refuses_double_install() -> None:
    class _Cls(_State):
        pass

    install_loop_probe(_Cls, emit=lambda _line: None, clock=_Clock())
    with pytest.raises(RuntimeError):
        install_loop_probe(_Cls, emit=lambda _line: None, clock=_Clock())


def test_probe_rejects_non_positive_window() -> None:
    class _Cls(_State):
        pass

    with pytest.raises(ValueError):
        install_loop_probe(_Cls, log_every_s=0, emit=lambda _line: None, clock=_Clock())
