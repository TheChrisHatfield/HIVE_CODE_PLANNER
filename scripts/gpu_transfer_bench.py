"""Benchmark GPU1 -> GPU0 (and back) copy speed for the Voice_Bot STT overflow question (2026-11-19).

Measures device-to-device tensor copies at the sizes that matter:
- one 80 ms audio frame of float32 PCM (1920 samples, about 7.7 KB)
- one Mimi code frame (int64, 8 codebooks)
- a backlog batch of 16 frames
- larger sizes (1, 16, 64 MB) to find the bandwidth ceiling

Usage: py -3.11 scripts/gpu_transfer_bench.py [--iters 200] [--out dist/gpu_transfer_bench.json]

It only allocates small test buffers. It does not load any model. Results are
affected by whatever else is running on the GPUs, so record that in the evidence register.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="gpu_transfer_bench")
    p.add_argument("--src", default="cuda:1")
    p.add_argument("--dst", default="cuda:0")
    p.add_argument("--iters", type=int, default=200)
    p.add_argument("--warmup", type=int, default=20)
    p.add_argument("--out", type=Path, default=Path("dist/gpu_transfer_bench.json"))
    return p.parse_args(argv)


CASES = [
    ("pcm_frame_80ms_f32", (1, 1920), "float32"),
    ("mimi_codes_frame_i64", (1, 8, 1), "int64"),
    ("backlog_16_frames_f32", (16, 1920), "float32"),
    ("block_1MB_f32", (256 * 1024,), "float32"),
    ("block_16MB_f32", (4 * 1024 * 1024,), "float32"),
    ("block_64MB_f32", (16 * 1024 * 1024,), "float32"),
]


def _time_copy(torch, src_t, dst_dev, iters: int, warmup: int, src_dev) -> dict:
    times_ms: list[float] = []
    total = warmup + iters
    for i in range(total):
        torch.cuda.synchronize(src_dev)
        torch.cuda.synchronize(dst_dev)
        t0 = time.perf_counter()
        out = src_t.to(dst_dev, non_blocking=False)
        torch.cuda.synchronize(dst_dev)
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            times_ms.append(dt)
        del out
    times_ms.sort()
    return {
        "iters": iters,
        "mean_ms": round(statistics.fmean(times_ms), 4),
        "median_ms": round(statistics.median(times_ms), 4),
        "p95_ms": round(times_ms[int(0.95 * (len(times_ms) - 1))], 4),
        "min_ms": round(times_ms[0], 4),
    }


def main(argv: list[str] | None = None) -> dict:
    args = _parse(argv)
    import torch

    if not torch.cuda.is_available() or torch.cuda.device_count() < 2:
        raise SystemExit("need at least two CUDA devices")

    src = torch.device(args.src)
    dst = torch.device(args.dst)
    result: dict = {
        "src": args.src,
        "dst": args.dst,
        "torch": torch.__version__,
        "gpu_names": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
        "peer_access_src_to_dst": bool(torch.cuda.can_device_access_peer(src.index, dst.index)),
        "peer_access_dst_to_src": bool(torch.cuda.can_device_access_peer(dst.index, src.index)),
        "cases": {},
    }

    for name, shape, dtype_name in CASES:
        dtype = getattr(torch, dtype_name)
        src_t = torch.zeros(shape, dtype=dtype, device=src)
        nbytes = src_t.numel() * src_t.element_size()
        fwd = _time_copy(torch, src_t, dst, args.iters, args.warmup, src)
        back_t = torch.zeros(shape, dtype=dtype, device=dst)
        rev = _time_copy(torch, back_t, src, args.iters, args.warmup, dst)
        gbps = round((nbytes / 1e9) / (fwd["median_ms"] / 1000.0), 3) if fwd["median_ms"] > 0 else None
        result["cases"][name] = {
            "bytes": nbytes,
            f"{args.src}_to_{args.dst}": fwd,
            f"{args.dst}_to_{args.src}": rev,
            "median_GBps_src_to_dst": gbps,
        }
        del src_t, back_t
        torch.cuda.empty_cache()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    for name, c in result["cases"].items():
        print(f"{name:24s} bytes={c['bytes']:>10d} "
              f"{args.src}->{args.dst} median_ms={c[f'{args.src}_to_{args.dst}']['median_ms']} "
              f"p95_ms={c[f'{args.src}_to_{args.dst}']['p95_ms']} GBps={c['median_GBps_src_to_dst']}", flush=True)
    print(f"peer access {args.src}->{args.dst}={result['peer_access_src_to_dst']}", flush=True)
    return result


if __name__ == "__main__":
    main()
