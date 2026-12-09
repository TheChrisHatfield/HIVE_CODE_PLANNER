"""Voice_Bot R53f: the depformer skips the caller's books when they are already known.

A tiny model on the CPU, sampling off. No weights are read and no GPU is used. The claim is
exact: what the model says (its text token and its own eight books) is the same with and
without the skip, and the skip is not taken when a caller book is still unknown.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")

_MOSHI_ROOT = Path(__file__).resolve().parents[1] / "code-improvements" / "personaplex-migrate" / "moshi"
DELAYS = [0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1]
OWN = 8
BOOKS = 16


@contextmanager
def _working_moshi():
    import importlib

    root = str(_MOSHI_ROOT)
    saved = {key: sys.modules[key] for key in list(sys.modules) if key == "moshi" or key.startswith("moshi.")}
    for key in saved:
        del sys.modules[key]
    saved_path = list(sys.path)
    while root in sys.path:
        sys.path.remove(root)
    sys.path.insert(0, root)
    importlib.invalidate_caches()
    try:
        yield
    finally:
        for key in list(sys.modules):
            if key == "moshi" or key.startswith("moshi."):
                del sys.modules[key]
        sys.modules.update(saved)
        sys.path[:] = saved_path


def _tiny_generator():
    from moshi.models.lm import LMGen, LMModel

    torch.manual_seed(0)
    model = LMModel(
        delays=DELAYS,
        n_q=BOOKS,
        dep_q=BOOKS,
        card=24,
        text_card=40,
        existing_text_padding_id=3,
        dim=32,
        num_heads=2,
        num_layers=1,
        hidden_scale=2,
        causal=True,
        context=64,
        max_period=10000,
        gating="silu",
        norm="rms_norm_f32",
        positional_embedding="rope",
        depformer_dim=16,
        depformer_dim_feedforward=32,
        depformer_num_heads=2,
        depformer_num_layers=1,
        depformer_causal=True,
        depformer_multi_linear=True,
        depformer_context=8,
        depformer_max_period=10000,
        depformer_gating="silu",
        depformer_pos_emb="none",
        depformer_weights_per_step=True,
        device="cpu",
        dtype=torch.float32,
    ).eval()
    gen = LMGen(model, device="cpu", use_sampling=False, sample_rate=24000, frame_rate=12.5)
    return model, gen


def _run(gen, model, frames, *, skip: bool, give_input: bool = True):
    """`(rows of [text, own books], depformer passes per frame, skip answers)` for one session."""
    gen.streaming_forever(1)
    gen.reset_streaming()
    state = gen._streaming_state
    assert state.graphed_depth_own is not None
    if not skip:
        state.graphed_depth_own = None
    passes: list[int] = []
    answers: list[bool] = []
    forward = model.forward_depformer
    asked = gen.other_stream_is_given

    def counted_forward(*args, **kwargs):
        passes[-1] += 1
        return forward(*args, **kwargs)

    def counted_answer(provided):
        answers.append(asked(provided))
        return answers[-1]

    model.forward_depformer = counted_forward
    gen.other_stream_is_given = counted_answer
    rows = []
    try:
        with torch.no_grad():
            for frame in frames:
                passes.append(0)
                out = gen.step(frame if give_input else None)
                if out is not None:
                    assert out.shape == (1, BOOKS + 1, 1)
                    rows.append(out[0, : OWN + 1, 0].tolist())
    finally:
        del model.forward_depformer
        del gen.other_stream_is_given
        gen._stop_streaming()
    return rows, passes, answers


def _frames(count: int):
    maker = torch.Generator().manual_seed(3)
    return [torch.randint(0, 24, (1, OWN, 1), generator=maker) for _ in range(count)]


def test_skipping_the_callers_books_does_not_change_what_the_model_says() -> None:
    with _working_moshi():
        model, gen = _tiny_generator()
        frames = _frames(14)
        full_rows, full_passes, _ = _run(gen, model, frames, skip=False)
        own_rows, own_passes, answers = _run(gen, model, frames, skip=True)
    assert full_rows and own_rows == full_rows
    assert len({tuple(row) for row in own_rows}) > 1  # the rows are real output, not one constant
    # Step 0 only fills the first tokens; every later step runs the depformer once.
    assert full_passes[1:] == [BOOKS] * (len(frames) - 1)
    assert own_passes[1:] == [OWN] * (len(frames) - 1)
    assert answers and all(answers)


def test_a_caller_book_that_is_not_known_keeps_the_full_depformer() -> None:
    with _working_moshi():
        model, gen = _tiny_generator()
        _rows, passes, answers = _run(gen, model, _frames(6), skip=True, give_input=False)
    # Past the first frames nothing provides the caller's books, so nothing may be skipped.
    assert answers[-1] is False
    assert passes[-1] == BOOKS


def test_logit_runs_never_skip() -> None:
    source = (_MOSHI_ROOT / "moshi" / "models" / "lm.py").read_text(encoding="utf-8")
    start = source.index("def process_transformer_output")
    body = source[start : source.index("state.provided[:, :, model_input_position] = False", start)]
    assert body.index("if self.return_logits:") < body.index("elif self.other_stream_is_given(")
    assert "state.graphed_depth_own(" in body


def _server_source() -> str:
    return (_MOSHI_ROOT / "moshi" / "server.py").read_text(encoding="utf-8")


def _function(source: str, name: str) -> str:
    import ast

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"{name} missing")


def test_frame_loop_does_not_wait_when_a_frame_is_already_in_hand() -> None:
    source = _server_source()
    loop = _function(source, "opus_loop")
    assert "behind = all_pcm_data is not None and all_pcm_data.shape[-1] >= self.frame_size" in loop
    assert "await asyncio.sleep(0 if behind else 0.001)" in loop
    assert loop.index("await asyncio.sleep(0 if behind else 0.001)") < loop.index("opus_reader.read_pcm()")


def test_frame_loop_stays_on_one_thread() -> None:
    """Two worker-thread designs were measured on 2026-12-08 and dropped (spec R53f).

    `CUDAGraphed` keeps "inside a graph" in one process-wide flag. A second thread that calls a
    graphed function makes the other thread's call run without its graph: the LM step then takes
    200 ms and more, and the live rate fell from 11 to under 1 frame a second.
    """
    source = _server_source()
    assert "run_in_executor" not in source
    assert "ThreadPoolExecutor" not in source
    loop = _function(source, "opus_loop")
    assert "codes = self.mimi.encode(chunk)" in loop
    assert "main_pcm = self.mimi.decode(tokens[:, 1:9])" in loop
    compile_source = (_MOSHI_ROOT / "moshi" / "utils" / "compile.py").read_text(encoding="utf-8")
    assert "_in_cuda_graph = False" in compile_source  # still one flag for the whole process


# --- pinned prompt: re-encode only the blocks in use -----------------------------------


def test_pinned_span_is_whole_blocks_and_never_past_the_limit() -> None:
    with _working_moshi():
        from moshi.modules.transformer import PIN_BLOCK, pin_span_for

        assert PIN_BLOCK == 64
        assert [pin_span_for(n, 512) for n in (0, 1, 37, 64, 65, 128, 129, 500, 512)] == [
            64, 64, 64, 64, 128, 128, 192, 512, 512,
        ]
        assert pin_span_for(5, 8) == 8  # a limit under one block


def _pinned_cache(max_pinned: int = 16, capacity: int = 24):
    from moshi.modules.transformer import PinnedRingKVCache

    return PinnedRingKVCache(
        1, 2, 4, capacity=capacity, max_pinned=max_pinned, max_period=10000.0,
        device=torch.device("cpu"), dtype=torch.float32,
    )


def test_reencoding_the_used_blocks_equals_reencoding_every_slot() -> None:
    with _working_moshi():
        from moshi.modules import transformer
        from moshi.utils.compile import no_compile

        transformer.PIN_BLOCK = 4
        short, whole = _pinned_cache(), _pinned_cache()
        assert short.pin_span == 4 and whole.pin_span == 4
        maker = torch.Generator().manual_seed(11)
        frames = [(torch.randn(1, 2, 1, 4, generator=maker), torch.randn(1, 2, 1, 4, generator=maker)) for _ in range(70)]
        moved = 0
        with no_compile(), torch.no_grad():  # no C compiler is needed, as in the server (NO_TORCH_COMPILE)
            for step, (key, value) in enumerate(frames):
                if step == 5:  # the prompt is the first five frames
                    short.pin(5)
                    whole.pin(5)
                    whole.pin_span = whole.max_pinned  # the old behaviour: every slot, every step
                    assert short.pin_span == 8 and whole.pin_span == 16
                before = short.cache[0, :, :, :5].clone()
                a = short.complete(key, value)
                b = whole.complete(key, value)
                moved += int(step > 5 and not torch.equal(before, short.cache[0, :, :, :5]))
                assert torch.equal(a.positions, b.positions), step
                assert torch.equal(a.keys, b.keys), step
                assert torch.equal(a.values, b.values), step
        assert int(short.end_offset.item()) == 70 > short.capacity
        assert moved > 30  # after the ring wrapped the pinned keys were really re-encoded each step


def test_pin_updates_the_span_and_reset_keeps_it() -> None:
    with _working_moshi():
        from moshi.modules import transformer
        from moshi.utils.compile import no_compile

        transformer.PIN_BLOCK = 4
        cache = _pinned_cache()
        with no_compile(), torch.no_grad():
            for _ in range(10):
                cache.complete(torch.zeros(1, 2, 1, 4), torch.zeros(1, 2, 1, 4))
        cache.pin(9)
        assert cache.pin_span == 12
        cache.reset()
        assert int(cache.pinned_n.item()) == 0
        assert cache.pin_span == 12  # a new session with the same prompt needs no new graph
        with pytest.raises(ValueError):
            cache.pin(17)  # past max_pinned: refused as before


def test_generator_captures_its_graphs_again_only_when_the_span_changes() -> None:
    with _working_moshi():
        from moshi.models.lm import LMGen, LMModel
        from moshi.modules import transformer
        from moshi.utils.compile import no_compile

        transformer.PIN_BLOCK = 2
        torch.manual_seed(0)
        model, _ = _tiny_generator()
        gen = LMGen(
            model, device="cpu", use_sampling=False, sample_rate=24000, frame_rate=12.5,
            pin_system_prompt=True, max_pinned_frames=8,
        )
        assert isinstance(model, LMModel)
        gen.streaming_forever(1)
        with no_compile(), torch.no_grad():
            for frame in _frames(5):
                gen.step(frame)
        state = gen._streaming_state

        class _Graph:
            def __init__(self) -> None:
                self.resets = 0

            def reset(self, warmup_steps: int = 0) -> None:
                self.resets += 1

        state.graphed_main, state.graphed_embeddings = _Graph(), _Graph()
        assert transformer.kv_pin_span(model.transformer) == 2
        gen._finish_system_prompts(2)  # still one block
        assert (state.graphed_main.resets, state.graphed_embeddings.resets) == (0, 0)
        gen._finish_system_prompts(3)  # two blocks: the graphs hold the old shape
        assert transformer.kv_pin_span(model.transformer) == 4
        assert (state.graphed_main.resets, state.graphed_embeddings.resets) == (1, 1)
        gen._finish_system_prompts(4)  # same two blocks
        assert (state.graphed_main.resets, state.graphed_embeddings.resets) == (1, 1)
        gen._stop_streaming()
