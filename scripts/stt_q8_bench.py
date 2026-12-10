"""Benchmark one STT LM step: bf16 vs int8 (bitsandbytes), Voice_Bot Q8 STT decision (2026-11-19).

Times only `LMGen.step_with_extra_heads` on the kyutai/stt-1b-en_fr-candle LM, which is the work the
q8 STT worker repeats every frame. Mimi encode is unchanged by quantization and is not timed here.

Inputs are fixed random audio codes (timing only). Accuracy is checked as token agreement between
bf16 and int8 on the same codes, with greedy decoding (temp 0) so the two runs are comparable.

Requires the moshi-rag source (`--moshi-src`) and the xformers stub (`--stubs`), like the launcher.
Run with Hive stopped (GPU0 must be free):
    py -3.11 scripts/stt_q8_bench.py --device cuda:0 --steps 300 --warmup 30
Writes JSON to `dist/stt_q8_bench.json` unless `--out` is given.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path


def _parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="stt_q8_bench")
    p.add_argument("--moshi-src", type=Path, default=Path(r"D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi"))
    p.add_argument("--stubs", type=Path, default=Path(r"D:\DRIVE_DOWNLOADS\moshi-q8-spike\stubs"))
    p.add_argument("--hf-repo", default="kyutai/stt-1b-en_fr-candle")
    p.add_argument("--device", default="cuda:0")
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--warmup", type=int, default=30)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--dtypes", default="bf16,int8", help="comma list from: bf16,int8")
    p.add_argument("--out", type=Path, default=Path("dist/stt_q8_bench.json"))
    return p.parse_args(argv)


def _setup_path(args: argparse.Namespace) -> None:
    for p in (args.stubs, args.moshi_src):
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))


def _load_lm(hf_repo: str, device: str, quantize: bool):
    """Load the STT LM the same way LocalSpeechToText does, optionally with int8 Linear layers."""
    import torch
    from moshi.models import loaders
    from moshi.models.lm import LMGen

    # Moshi's QLinear path runs in fp16: its KV cache is fp16 when a QLinear is the in_proj
    # (transformer.py _init_streaming_state). So the int8 variant loads the LM in fp16, then quantizes.
    dtype = torch.float16 if quantize else torch.bfloat16
    info = loaders.CheckpointInfo.from_hf_repo(hf_repo)
    lm = info.get_moshi(device=device, dtype=dtype)
    lm.eval()
    for param in lm.parameters():
        param.requires_grad_(False)
    if quantize:
        from moshi.utils.quantize import replace_linear_with_qlinear

        replace_linear_with_qlinear(lm)
    gen = LMGen(lm, cfg_coef=1.0, **info.lm_gen_config)
    return gen


def _dev_index(device: str) -> int:
    import torch

    return torch.device(device).index or 0


def _run(gen, codes_seq, steps: int, warmup: int, device: str) -> dict:
    import torch

    gen.set_exec_mask(torch.ones(1, device=device, dtype=torch.bool))
    times_ms: list[float] = []
    tokens: list[int] = []
    total = warmup + steps
    with torch.inference_mode():
        for i in range(total):
            codes = codes_seq[i % len(codes_seq)]
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            result = gen.step_with_extra_heads(codes)
            torch.cuda.synchronize()
            dt = (time.perf_counter() - t0) * 1000.0
            if i >= warmup:
                times_ms.append(dt)
                if result is not None:
                    tokens.append(int(result[0][0, 0].cpu().item()))
    return {
        "steps": steps,
        "mean_ms": round(statistics.fmean(times_ms), 2),
        "median_ms": round(statistics.median(times_ms), 2),
        "p95_ms": round(sorted(times_ms)[int(0.95 * (len(times_ms) - 1))], 2),
        "tokens": tokens,
    }


def main(argv: list[str] | None = None) -> None:
    args = _parse(sys.argv[1:] if argv is None else argv)
    _setup_path(args)

    import torch

    torch.cuda.init()
    torch.manual_seed(args.seed)
    results: dict = {"device": args.device, "hf_repo": args.hf_repo, "steps": args.steps, "warmup": args.warmup}

    dtypes = [d.strip() for d in args.dtypes.split(",") if d.strip()]
    codes_seq = None
    for name in dtypes:
        if name not in ("bf16", "int8"):
            raise SystemExit(f"unknown dtype {name}")
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats(_dev_index(args.device))
        t_load = time.perf_counter()
        gen = _load_lm(args.hf_repo, args.device, quantize=(name == "int8"))
        load_s = round(time.perf_counter() - t_load, 1)
        if codes_seq is None:
            # One fixed code stream, shared by both dtypes so tokens are comparable.
            n_cb = gen.needed_tokens
            g = torch.Generator(device="cpu").manual_seed(args.seed)
            codes_seq = [
                torch.randint(0, 2048, (1, n_cb, 1), generator=g).to(args.device)
                for _ in range(args.steps + args.warmup)
            ]
        gen.streaming_forever(1)
        gen.reset_streaming(torch.ones(1, device=args.device, dtype=torch.bool))
        run = _run(gen, codes_seq, args.steps, args.warmup, args.device)
        run["load_s"] = load_s
        run["peak_mem_gib"] = round(torch.cuda.max_memory_allocated(_dev_index(args.device)) / 2**30, 2)
        results[name] = run
        print(f"{name}: mean {run['mean_ms']} ms, median {run['median_ms']} ms, p95 {run['p95_ms']} ms, "
              f"peak {run['peak_mem_gib']} GiB, load {load_s} s", flush=True)
        del gen
        torch.cuda.empty_cache()

    if "bf16" in results and "int8" in results:
        a, b = results["bf16"]["tokens"], results["int8"]["tokens"]
        n = min(len(a), len(b))
        agree = sum(1 for x, y in zip(a[:n], b[:n]) if x == y) / n if n else 0.0
        results["token_agreement"] = round(agree, 4)
        results["int8_speedup_vs_bf16"] = round(results["bf16"]["mean_ms"] / results["int8"]["mean_ms"], 3)
        print(f"token agreement bf16 vs int8: {results['token_agreement']}; "
              f"int8 speedup: {results['int8_speedup_vs_bf16']}x", flush=True)

    for k in ("bf16", "int8"):
        if k in results:
            results[k].pop("tokens", None)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {args.out}", flush=True)


if __name__ == "__main__":
    main()


