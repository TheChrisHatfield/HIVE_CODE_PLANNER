"""Offline q8 probe for the Voice_Bot garbling root-cause ladder (R50).

Runs moshi's offline run_inference on a folder of WAVs with the local q8 Moshi build.

Modes:
  int8_act     unmodified runtime (bitsandbytes int8 weights AND int8 activations). Control.
  weight_only  same int8 weights, but dequantized to fp16 at each matmul, so activations stay fp16.
               Only the activation rounding differs from int8_act.

Usage:
  py -3.11 scripts/q8_probe_offline.py --mode int8_act --seed 0 --input-dir <wav dir> --output-dir <out>

Environment it expects (same as the live q8 launcher):
  REFERENCE_ENCODER_URL, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL_NAME, PYTHONPATH (moshi-rag source).
"""
import argparse
import sys
from pathlib import Path

Q8 = r"D:\DRIVE_DOWNLOADS\POD_BACKUPS\irfh4yaasw-q8\model.q8.safetensors"
MIMI = r"D:\DRIVE_DOWNLOADS\MOSHI_RAG_WEIGHTS\moshika-rag-pytorch-bf16\tokenizer-e351c8d8-checkpoint125.safetensors"
TOKENIZER = r"D:\DRIVE_DOWNLOADS\MOSHI_RAG_WEIGHTS\moshika-rag-pytorch-bf16\tokenizer_spm_32k_3.model"
CONFIG = r"D:\DRIVE_DOWNLOADS\moshi-q8-spike\config.local.json"


def patch_weight_only():
    """Replace QLinear.forward: dequantize int8 weights to fp16, keep activations in fp16."""
    import torch
    import torch.nn.functional as F
    from moshi.utils import quantize

    def forward(self, x):
        # no_grad: without it autograd keeps each dequantized weight alive, and the 16 GB card runs out.
        # fp16 temporaries only: fp32 dequant also ran out of memory.
        with torch.no_grad():
            scale = (self.weight_scb.half() / 127.0).unsqueeze(1)
            w = self.weight.half() * scale
            return F.linear(x.half(), w)

    quantize.QLinear.forward = forward


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["int8_act", "weight_only"], required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--input-dir", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--device", default="cuda:0")
    args = ap.parse_args()

    import torch

    torch.manual_seed(args.seed)
    if args.mode == "weight_only":
        patch_weight_only()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    sys.argv = [
        "moshi.run_inference",
        "--input-dir", str(args.input_dir),
        "--output-dir", str(args.output_dir),
        "--moshi-weight", Q8,
        "--mimi-weight", MIMI,
        "--tokenizer", TOKENIZER,
        "--config", CONFIG,
        "--device", args.device,
        "--max-consecutive-silence-frames", "40",
        "--stop-on-end-of-input",
    ]
    from moshi import run_inference
    from moshi.inference_utils import utils as _mu

    # run_inference.main() calls seed_all(42424242) itself, which would make every --seed identical.
    # Pin it to the requested seed so seed 0 and seed 1 are different runs.
    _seed = args.seed
    run_inference.seed_all = lambda _ignored: _mu.seed_all(_seed)

    run_inference.main()


if __name__ == "__main__":
    main()
