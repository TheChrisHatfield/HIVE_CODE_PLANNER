"""PersonaPlex duplex real-time bench (SC-PP11 / PP-T9 gate).

Mirrors the live path in code-improvements/personaplex-migrate/moshi/moshi/server.py
opus_loop: mic PCM -> mimi.encode -> LMGen.step -> mimi.decode(tokens[:, 1:9]).
No STT, no RAG, no other_mimi (PP21 / G10).

Input is paced at real time: one 80 ms frame becomes available every 80 ms, the
same way the websocket delivers mic audio. A frame that finishes after its
deadline is late; if the backlog keeps growing the model cannot keep up.

Modes:
  sequential (default)  encode, LM step, decode run one after another on --device.
  pipeline              --mimi-device differs from --device. Mimi encode/decode run
                        on --mimi-device in worker threads and overlap the LM step.

Usage (repo root, Python 3.11, set NO_TORCH_COMPILE=1 on Windows):
  py -3.11 scripts/personaplex_realtime_bench.py --frames 200
  py -3.11 scripts/personaplex_realtime_bench.py --mimi-device cuda:1 --frames 200
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np
import torch

REPO = Path(__file__).resolve().parents[1]
MOSHI_ROOT = REPO / "code-improvements" / "personaplex-migrate" / "moshi"
DEFAULT_Q8 = REPO / "models" / "personaplex" / "q8-export-2026-11-23" / "model.q8.safetensors"
DEFAULT_MIMI = REPO / "models" / "personaplex" / "tokenizer-e351c8d8-checkpoint125.safetensors"
FRAME_S = 0.080  # 12.5 Hz
_STOP = object()


def _import_working_moshi():
    for key in [k for k in sys.modules if k == "moshi" or k.startswith("moshi.")]:
        del sys.modules[key]
    sys.path.insert(0, str(MOSHI_ROOT))
    from moshi.models import loaders  # noqa: E402
    from moshi.models.lm import LMGen  # noqa: E402
    return loaders, LMGen


def _sync(dev: torch.device) -> None:
    if dev.type == "cuda":
        torch.cuda.synchronize(dev)


def main() -> int:
    torch.set_grad_enabled(False)  # inference only, as the server runs it
    ap = argparse.ArgumentParser()
    ap.add_argument("--q8", default=str(DEFAULT_Q8))
    ap.add_argument("--mimi", default=str(DEFAULT_MIMI))
    ap.add_argument("--device", default="cuda:0", help="LM device")
    ap.add_argument("--mimi-device", default="", help="Mimi device; empty = same as --device")
    ap.add_argument("--mimi-stream", action="store_true",
                    help="Same GPU: run Mimi encode/decode on a side CUDA stream in worker threads")
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--warmup", type=int, default=8)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    assert torch.cuda.is_available(), "CUDA required"
    dev = torch.device(args.device)
    mdev = torch.device(args.mimi_device or args.device)
    mimi_stream = bool(args.mimi_stream)
    cross_device = mdev != dev
    pipelined = cross_device or mimi_stream
    torch.cuda.set_device(dev)
    graphs = os.environ.get("NO_CUDA_GRAPH", "0") != "1"
    print(f"[bench] lm={dev} ({torch.cuda.get_device_name(dev)}) mimi={mdev} "
          f"mode={'pipeline' if pipelined else 'sequential'} "
          f"cuda_graphs={'on' if graphs else 'off'}", flush=True)

    loaders, LMGen = _import_working_moshi()
    t0 = time.perf_counter()
    mimi = loaders.get_mimi(args.mimi, str(mdev))
    lm = loaders.get_moshi_lm(args.q8, device=str(dev), cpu_offload=False)
    lm.eval()
    print(f"[bench] loaded q8 LM + mimi in {time.perf_counter() - t0:.1f}s; "
          f"vram lm={torch.cuda.memory_allocated(dev) / 2**30:.2f} GiB", flush=True)

    frame_size = int(mimi.sample_rate / mimi.frame_rate)
    lm_gen = LMGen(lm, audio_silence_frame_cnt=int(0.5 * mimi.frame_rate),
                   sample_rate=mimi.sample_rate, device=dev, frame_rate=mimi.frame_rate,
                   save_voice_prompt_embeddings=False, prefill_system_prompt=False,
                   pin_system_prompt=False, max_pinned_frames=512)
    mimi.streaming_forever(1)
    lm_gen.streaming_forever(1)
    if cross_device:
        # Mimi's CUDA graphs are captured on the *current* device. With Mimi on another
        # GPU the capture is empty and returns stale output, so run Mimi eagerly.
        st = mimi._streaming_state
        for g in (st.graphed_tr_enc, st.graphed_tr_dec):
            if g is not None:
                g.disable = True
        print("[bench] pipeline: Mimi transformer CUDA graphs disabled (eager on mimi device)",
              flush=True)

    # Stand-in mic audio: noise at conversational level (RMS ~0.03), not speech.
    rng = np.random.default_rng(0)
    total = args.warmup + args.frames
    audio = (rng.standard_normal(total * frame_size) * 0.03).astype(np.float32)

    rms_log: list[float] = []

    def encode(i: int) -> torch.Tensor:
        chunk = torch.from_numpy(audio[i * frame_size:(i + 1) * frame_size].copy())
        with torch.cuda.device(mdev):  # Mimi's CUDA graphs capture on the current device
            chunk = chunk.to(device=mdev)[None, None]
            codes = mimi.encode(chunk)
        return codes.to(dev) if pipelined else codes

    def lm_step(codes: torch.Tensor):
        """Returns list of token tensors (one per emitted column) from LMGen.step."""
        out = []
        for c in range(codes.shape[-1]):
            tokens = lm_gen.step(codes[:, :, c:c + 1])
            if tokens is not None:
                out.append(tokens)
        return out

    def decode(token_list) -> np.ndarray | None:
        pcm = None
        for tokens in token_list:
            with torch.cuda.device(mdev):
                t = tokens[:, 1:9].to(mdev)
                pcm = mimi.decode(t).cpu()
        if pcm is None:
            return None
        out = pcm[0, 0].numpy()
        rms_log.append(float(np.sqrt(np.mean(out.astype(np.float64) ** 2))))
        return out

    print(f"[bench] warmup {args.warmup} frames", flush=True)
    for i in range(args.warmup):
        decode(lm_step(encode(i)))
    _sync(dev)
    _sync(mdev)
    torch.cuda.reset_peak_memory_stats(dev)

    done_t = [0.0] * args.frames
    emitted = [False] * args.frames
    step_ms = [0.0] * args.frames
    enc_ms = [0.0] * args.frames
    dec_ms = [0.0] * args.frames
    start = time.perf_counter()

    if not pipelined:
        for k in range(args.frames):
            deadline = start + (k + 1) * FRAME_S
            now = time.perf_counter()
            if now < deadline:
                time.sleep(deadline - now)
            t = time.perf_counter()
            codes = encode(args.warmup + k)
            _sync(dev)
            t1 = time.perf_counter()
            toks = lm_step(codes)
            _sync(dev)
            t2 = time.perf_counter()
            pcm = decode(toks)
            _sync(dev)
            t3 = time.perf_counter()
            enc_ms[k], step_ms[k], dec_ms[k] = (t1 - t) * 1e3, (t2 - t1) * 1e3, (t3 - t2) * 1e3
            emitted[k] = pcm is not None
            done_t[k] = time.perf_counter()
    else:
        q_in: queue.Queue = queue.Queue()     # (k, audio index) -> encoder thread
        q_codes: queue.Queue = queue.Queue()  # (k, codes on lm dev) -> lm thread (main)
        q_tok: queue.Queue = queue.Queue()    # (k, tokens on mimi dev) -> decoder thread
        errors: list[BaseException] = []

        side = torch.cuda.Stream(device=mdev) if mimi_stream else None

        def enc_worker():
            torch.set_grad_enabled(False)  # grad mode is thread-local
            try:
                with torch.cuda.device(mdev), torch.cuda.stream(side):
                    while True:
                        item = q_in.get()
                        if item is _STOP:
                            q_codes.put(_STOP)
                            return
                        k = item
                        t = time.perf_counter()
                        codes = encode(args.warmup + k)
                        _sync(mdev)
                        enc_ms[k] = (time.perf_counter() - t) * 1e3
                        q_codes.put((k, codes))
            except BaseException as e:  # noqa: BLE001
                errors.append(e)
                q_codes.put(_STOP)

        def dec_worker():
            torch.set_grad_enabled(False)  # grad mode is thread-local
            try:
                with torch.cuda.device(mdev), torch.cuda.stream(side):
                    while True:
                        item = q_tok.get()
                        if item is _STOP:
                            return
                        k, toks = item
                        t = time.perf_counter()
                        pcm = decode(toks)
                        _sync(mdev)
                        dec_ms[k] = (time.perf_counter() - t) * 1e3
                        emitted[k] = pcm is not None
                        done_t[k] = time.perf_counter()
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

        def feeder():
            # Mic audio for frame k is complete at start + (k+1)*80 ms.
            for k in range(args.frames):
                wait = start + (k + 1) * FRAME_S - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                q_in.put(k)
            q_in.put(_STOP)

        threads = [threading.Thread(target=enc_worker, daemon=True),
                   threading.Thread(target=dec_worker, daemon=True),
                   threading.Thread(target=feeder, daemon=True)]
        for th in threads:
            th.start()
        # LM stage runs on the main thread: CUDA graphs were captured here.
        with torch.cuda.device(dev):
            while True:
                item = q_codes.get()
                if item is _STOP:
                    break
                k, codes = item
                t = time.perf_counter()
                toks = lm_step(codes)
                _sync(dev)
                step_ms[k] = (time.perf_counter() - t) * 1e3
                q_tok.put((k, [tk.to(mdev) for tk in toks]))
        q_tok.put(_STOP)
        for th in threads:
            th.join(timeout=60)
        if errors:
            raise errors[0]

    wall = time.perf_counter() - start
    s = np.array(step_ms)
    lag = np.array([(done_t[k] - (start + (k + 1) * FRAME_S)) * 1e3 for k in range(args.frames)])
    q = max(1, args.frames // 4)
    result = {
        "lm_device": torch.cuda.get_device_name(dev),
        "mode": ("pipeline-side-stream" if mimi_stream and not cross_device
                 else "pipeline" if pipelined else "sequential"),
        "mimi_device": str(mdev),
        "cuda_graphs": graphs,
        "frames": args.frames,
        "audio_s": round(args.frames * FRAME_S, 2),
        "wall_s": round(wall, 2),
        "lm_step_ms_p50": round(float(np.percentile(s, 50)), 1),
        "lm_step_ms_p95": round(float(np.percentile(s, 95)), 1),
        "lm_step_ms_max": round(float(s.max()), 1),
        "ms_mean_encode": round(float(np.mean(enc_ms)), 1),
        "ms_mean_lm_step": round(float(np.mean(step_ms)), 1),
        "ms_mean_decode": round(float(np.mean(dec_ms)), 1),
        "lag_ms_first_quarter_mean": round(float(lag[:q].mean()), 1),
        "lag_ms_last_quarter_mean": round(float(lag[-q:].mean()), 1),
        "lag_ms_final": round(float(lag[-1]), 1),
        "emitted_frames": int(sum(emitted)),
        "decoded_rms_median": round(float(np.median(rms_log[-args.frames:])), 5) if rms_log else None,
        "peak_vram_lm_GiB": round(torch.cuda.max_memory_allocated(dev) / 2**30, 2),
        # Keeps up = backlog does not grow (last-quarter lag not >40 ms above first quarter)
        # and mean LM step per frame fits the 80 ms budget.
        "keeps_up_12_5hz": bool(
            (lag[-q:].mean() - lag[:q].mean()) <= 40.0 and float(s.mean()) <= 80.0
        ),
    }
    print(json.dumps(result, indent=2), flush=True)
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
