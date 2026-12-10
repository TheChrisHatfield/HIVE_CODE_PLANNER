"""T1 transport test for the Voice_Bot garbling root-cause ladder (R51).

Question: does the websocket client's Opus round trip (sphn, 1920-sample frames at 24 kHz, the same
codec the live server reads) garble the speech the q8 model hears?

Design (pre-registered, written to manifest.json BEFORE any run):
  inputs  : the three live turns that came out garbled (turn101/102/103, 24 kHz originals) and
            turn01 (a clean earlier input, control).
  modes   : orig     the original 24 kHz WAV (control).
            opus     the same audio after an Opus encode and decode with sphn (the transport under test).
            drop     the original audio with every 10th 1920-sample frame removed (positive control:
                     an 80 ms gap every 800 ms, a packet-loss-like transport defect that the model
                     should hear). Replaces an earlier 16 kHz-label control, which sphn.read resamples
                     back to correct speed and so cannot garble.
  seeds   : 0 and 1. scripts/q8_probe_offline.py pins run_inference's seed to --seed.
Each run calls the unmodified q8 runtime (mode int8_act) through scripts/q8_probe_offline.py.
Each run gets a 900 s timeout. The reference is ON (HIVE_REF_DISABLE removed from the child env),
matching the live server. Recorded in the manifest.

Parallel workers: --shard K/N gives this process every N-th run of the blind order (index % N == K).
--device picks the GPU for the probe. Each worker writes its own runs-wK/ and results-wK.jsonl, so two
workers (one per GPU) never touch each other's files. The plan, blind key and prepared inputs are the
same for every worker.

Outputs (under .hive/voice-bot/q8-transport/):
  manifest.json      criteria, env, file hashes (written first)
  inputs/            prepared inputs, opaque names (p01.wav ...); never inside a blinded run folder
  blind_key.json     maps blinded ids to (input, mode, seed); used only after rating
  runs-wK/<id>/      per-run input (in.wav), output (in.wav / in.json), stdout log; neutral names
  results-wK.jsonl   one line per run for worker K: model text, ASR metrics, exit code, codec SNR
  results.jsonl      merged by the caller after all workers finish (not written here)

Coherence is judged two ways, and both are recorded:
  1. Blind human rubric on the model's own text (0 garbled, 1 partly, 2 coherent). Ratings are
     written to ratings.json by hand after blinding. model_text joins logger-stripped tokens, so
     word spacing may be missing; the rubric reads the token stream.
  2. Objective: faster-whisper base.en on the model's reply audio. Coherent if avg_logprob > -0.8 and
     at least 3 words. This threshold is fixed here, before any run. This ASR result is the
     primary judge.

A run with a non-zero exit code, a timeout, or no output audio is INVALID. It is recorded and
excluded from the criteria, never scored as garbled.

Usage:
  py -3.11 scripts/q8_transport_test.py --dry-run                       # inputs and manifest only
  py -3.11 scripts/q8_transport_test.py --shard 0/2 --device cuda:0     # worker 0
  py -3.11 scripts/q8_transport_test.py --shard 1/2 --device cuda:1     # worker 1
"""
import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import sphn

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".hive" / "voice-bot" / "q8-transport"
LIVE = ROOT / ".hive" / "voice-bot" / "live-transcribe"
PROBE = ROOT / "scripts" / "q8_probe_offline.py"
ASR_SNAPSHOT = (
    Path.home() / ".cache" / "huggingface" / "hub"
    / "models--Systran--faster-whisper-base.en" / "snapshots"
    / "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
)
MOSHI_SRC = Path(r"D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi")

INPUTS = {
    "turn101": LIVE / "turn101-fresh1.wav",
    "turn102": LIVE / "turn102-fresh2.wav",
    "turn103": LIVE / "turn103-fresh3.wav",
    "turn01": LIVE / "turn01-conn1.wav",
}
MODES = ["orig", "opus", "drop"]
SEEDS = [0, 1]
FRAME = 1920
SR = 24000
DROP_EVERY = 10          # drop frames with index % 10 == 9
RUN_TIMEOUT_S = 900
ASR_LOGPROB_MIN = -0.8
ASR_MIN_WORDS = 3
# Set explicitly for every run and recorded in the manifest. The reference is ON (HIVE_REF_DISABLE is
# removed from the child environment), matching the live server. With the reference disabled, the
# RAG-token path hangs the output loop (see spec R51 notes), so the disabled path is not used here.
RUN_ENV = {
    "NO_TORCH_COMPILE": "1",
    "NO_CUDA_GRAPH": "1",
    "PYTHONUTF8": "1",
}
REMOVE_ENV = ["HIVE_REF_DISABLE"]
ENV_KEYS = ["REFERENCE_ENCODER_URL", "LLM_BASE_URL", "LLM_MODEL_NAME", "PYTHONPATH"]
CHANGED_FILES = [
    "moshi/server_conditioner.py", "moshi/conditioners/arc_encoder.py",
    "moshi/inference_utils/channel.py", "moshi/inference_utils/rag_manager.py",
    "moshi/inference_utils/turn_manager.py", "moshi/reference/llm_reference_generator.py",
    "moshi/utils/quantize.py",
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_wav(path: Path):
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1, f"{path} must be 16-bit mono"
        assert w.getframerate() == SR, f"{path} must be 24 kHz"
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).copy()


def write_wav(path: Path, pcm_i16: np.ndarray, rate: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm_i16.astype(np.int16).tobytes())


def opus_roundtrip(pcm_i16: np.ndarray) -> np.ndarray:
    """Encode and decode exactly as the client and server do: 1920-sample frames through sphn."""
    x = pcm_i16.astype(np.float32) / 32768.0
    pad = (-len(x)) % FRAME
    x = np.concatenate([x, np.zeros(pad, np.float32)])
    wr = sphn.OpusStreamWriter(SR)
    rd = sphn.OpusStreamReader(SR)
    chunks = []
    for i in range(0, len(x), FRAME):
        b = wr.append_pcm(x[i:i + FRAME])
        if b is not None and len(b):
            dec = rd.append_bytes(bytes(b))
            if dec is not None and len(dec):
                chunks.append(np.asarray(dec, dtype=np.float32).ravel())
    dec = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    return np.clip(dec * 32768.0, -32768, 32767).astype(np.int16)


def drop_frames(pcm_i16: np.ndarray) -> np.ndarray:
    """Positive control: remove every DROP_EVERY-th 1920-sample frame (index % DROP_EVERY == DROP_EVERY-1)."""
    pad = (-len(pcm_i16)) % FRAME
    x = np.concatenate([pcm_i16, np.zeros(pad, np.int16)]).reshape(-1, FRAME)
    keep = [f for i, f in enumerate(x) if i % DROP_EVERY != DROP_EVERY - 1]
    return np.concatenate(keep).astype(np.int16)


def snr_db(ref_i16: np.ndarray, dec_i16: np.ndarray) -> float:
    """Codec fidelity: SNR of the decoded signal against the original, at the best lag.

    Lag is searched in +/-2000 samples (about 83 ms) on the first 4 s. For lag L, the decoded sample
    at i + L is compared with the original sample at i. Returns dB; higher is more faithful.
    Context only: Opus is perceptual, so this does not decide coherence.
    """
    ref = ref_i16.astype(np.float64)
    dec = dec_i16.astype(np.float64)
    seg = min(len(ref), SR * 4)
    best_db = -1e9
    for lag in range(-2000, 2001):
        i0 = max(0, -lag)          # original index
        j0 = i0 + lag              # decoded index, always >= 0
        n = min(seg, len(ref) - i0, len(dec) - j0)
        if n < SR:
            continue
        a = ref[i0:i0 + n]
        b = dec[j0:j0 + n]
        sig = float(np.sum(a * a)) + 1e-9
        err = float(np.sum((a - b) ** 2)) + 1e-9
        best_db = max(best_db, 10.0 * np.log10(sig / err))
    return float(best_db)


def build_manifest() -> dict:
    return {
        "design": "R51 T1 transport test",
        "inputs": {k: str(v) for k, v in INPUTS.items()},
        "input_sha256": {k: sha256(v) for k, v in INPUTS.items()},
        "modes": MODES,
        "seeds": SEEDS,
        "run_timeout_s": RUN_TIMEOUT_S,
        "criteria": {
            "primary_judge": "ASR: a run is coherent when asr_coherent is true (automatic). The blind rubric is recorded and checked for agreement, but does not decide.",
            "invalid_run": "non-zero exit, timeout, or no output audio. Invalid runs are excluded and reported, never counted as garbled.",
            "asr_coherent": f"avg_logprob > {ASR_LOGPROB_MIN} and words >= {ASR_MIN_WORDS}",
            "positive_control_valid": "drop is not asr_coherent in at least 1 of its 2 seeds on at least 2 of 4 inputs (the bad transport must garble, or the test cannot detect garbling)",
            "transport_cleared": "orig and opus are both asr_coherent in both seeds on at least 3 of 4 inputs",
            "transport_implicated": "orig is asr_coherent in both seeds, and opus is not asr_coherent in at least 1 of 2 seeds, on 2 or more inputs",
            "inconclusive": "positive control invalid, or orig is not coherent on most inputs, or the result matches neither clause",
            "not_a_criterion": "Opus waveform SNR (logged per input) is context only. Opus is perceptual, so low waveform SNR does not by itself mean garbled speech.",
        },
        "env": {**RUN_ENV,
                **{k: "unset (removed for child runs)" for k in REMOVE_ENV},
                **{k: os.environ.get(k, "") for k in ENV_KEYS}},
        "moshi_src_sha256": {f: sha256(MOSHI_SRC / f) for f in CHANGED_FILES},
        "q8_probe_script_sha256": sha256(PROBE),
        "asr_snapshot": str(ASR_SNAPSHOT),
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def model_text(log_path: Path) -> str:
    parts = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"\[(?:Display|Buffered) Model\] '(.*)'$", line)
        if m:
            parts.append(m.group(1))
    return "".join(parts).replace("▁", " ").strip()


def load_asr():
    from faster_whisper import WhisperModel
    if not ASR_SNAPSHOT.exists():
        raise SystemExit(f"ASR snapshot missing: {ASR_SNAPSHOT}")
    return WhisperModel(str(ASR_SNAPSHOT), device="cpu", compute_type="int8")


def asr_model(model, wav_path: Path):
    segs, _ = model.transcribe(str(wav_path), language="en", beam_size=5, vad_filter=False)
    segs = list(segs)
    text = " ".join(s.text.strip() for s in segs).strip()
    lp = float(np.mean([s.avg_logprob for s in segs])) if segs else None
    words = len(re.findall(r"[A-Za-z']+", text))
    return {"avg_logprob": lp, "words": words, "text": text}


def run_one(wav: Path, run_dir: Path, seed: int, device: str) -> dict:
    """Run the probe on one input on one device. The input is copied under a neutral name (in.wav),
    so the run folder never reveals the input or mode. Output is in.wav / in.json."""
    in_dir = run_dir / "input"
    out_dir = run_dir / "output"
    in_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(wav, in_dir / "in.wav")  # run_inference reads every WAV in the input folder
    log = run_dir / "stdout.log"
    env = {**os.environ, **RUN_ENV}
    for k in REMOVE_ENV:
        env.pop(k, None)  # inherited shell value must not disable the reference
    cmd = [sys.executable, str(PROBE), "--mode", "int8_act", "--seed", str(seed),
           "--input-dir", str(in_dir), "--output-dir", str(out_dir), "--device", device]
    t0 = time.time()
    rc = None
    with open(log, "w", encoding="utf-8") as fh:
        try:
            rc = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, cwd=str(ROOT),
                                env=env, timeout=RUN_TIMEOUT_S).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    out_wav = out_dir / "in.wav"
    return {"exit": rc, "seconds": round(time.time() - t0, 1), "log": str(log),
            "out_wav": str(out_wav) if out_wav.exists() else None}


def parse_shard(text: str):
    k, n = text.split("/")
    k, n = int(k), int(n)
    if not (0 <= k < n):
        raise SystemExit(f"bad --shard {text}: need 0 <= K < N")
    return k, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--shard", default="0/1", help="K/N: run every N-th item of the blind order, index % N == K")
    ap.add_argument("--device", default="cuda:0", help="GPU for the probe, e.g. cuda:0 or cuda:1")
    ap.add_argument("--resume", action="store_true", help="keep valid rows in results-wK.jsonl; rerun only the rest")
    args = ap.parse_args()
    shard_k, shard_n = parse_shard(args.shard)

    OUT.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest()
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("manifest written", flush=True)

    plan = []
    for name, src in INPUTS.items():
        pcm = read_wav(src)
        for mode in MODES:
            for seed in SEEDS:
                plan.append((name, mode, seed, pcm))

    # Build every input up front. Written once: a second worker must not rewrite a file another is reading.
    prepared = {}
    k = 0
    for name, mode, seed, pcm in plan:
        key = (name, mode)
        if key in prepared:
            continue
        k += 1
        wav = OUT / "inputs" / f"p{k:02d}.wav"
        prepared[key] = wav
        if wav.exists():
            continue
        if mode == "orig":
            audio = pcm
        elif mode == "opus":
            audio = opus_roundtrip(pcm)
        else:
            audio = drop_frames(pcm)
        write_wav(wav, audio, SR)
        if mode == "opus":
            print(f"{name}: opus SNR {snr_db(pcm, audio):.1f} dB, samples {len(pcm)} -> {len(audio)}", flush=True)
        if mode == "drop":
            print(f"{name}: drop control, samples {len(pcm)} -> {len(audio)}", flush=True)

    blind = list(plan)
    random.Random(51).shuffle(blind)
    blind_key = {f"B{i + 1:02d}": {"input": n, "mode": m, "seed": s}
                 for i, (n, m, s, _) in enumerate(blind)}
    (OUT / "blind_key.json").write_text(json.dumps(blind_key, indent=2), encoding="utf-8")
    if args.dry_run:
        print(f"dry run: {len(plan)} runs planned, inputs in {OUT / 'inputs'}", flush=True)
        return

    mine = [(i, item) for i, item in enumerate(blind) if i % shard_n == shard_k]
    runs_dir = OUT / f"runs-w{shard_k}"
    results_path = OUT / f"results-w{shard_k}.jsonl"
    if args.resume:
        # Keep valid rows from earlier attempts; rerun only the missing or invalid run IDs.
        kept = []
        if results_path.exists():
            for line in results_path.read_text(encoding="utf-8").splitlines():
                if line.strip() and json.loads(line).get("valid"):
                    kept.append(line)
        kept_ids = {json.loads(line)["run_id"] for line in kept}
        results_path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
        mine = [(i, item) for i, item in mine if f"B{i + 1:02d}" not in kept_ids]
        for i, _ in mine:
            stale = runs_dir / f"B{i + 1:02d}"
            if stale.exists():
                shutil.rmtree(stale)  # only the rerun run's own folder
        print(f"resume: keeping {len(kept_ids)} valid runs, rerunning {len(mine)}", flush=True)
    else:
        if results_path.exists():
            results_path.unlink()  # this worker's file only
        if runs_dir.exists():
            # run_inference reads every WAV in the input folder, so stale inputs would be processed too.
            shutil.rmtree(runs_dir)  # this worker's folder only

    asr = load_asr()  # fail now, not after the batch
    print(f"worker {shard_k}/{shard_n} on {args.device}: {len(mine)} runs", flush=True)
    for i, (name, mode, seed, _) in mine:
        bid = f"B{i + 1:02d}"
        run_dir = runs_dir / bid
        print(f"[{bid}] ({len(mine)} for this worker)", flush=True)
        info = run_one(prepared[(name, mode)], run_dir, seed, args.device)
        info.update({"run_id": bid, "input": name, "mode": mode, "seed": seed,
                     "device": args.device, "worker": f"{shard_k}/{shard_n}"})
        valid = info["exit"] == 0 and info["out_wav"] is not None
        info["valid"] = valid
        if valid:
            info["model_text"] = model_text(Path(info["log"]))
            info["asr"] = asr_model(asr, Path(info["out_wav"]))
            info["asr_coherent"] = bool(
                info["asr"]["avg_logprob"] is not None
                and info["asr"]["avg_logprob"] > ASR_LOGPROB_MIN
                and info["asr"]["words"] >= ASR_MIN_WORDS
            )
        else:
            info["model_text"] = None
            info["asr"] = None
            info["asr_coherent"] = None
        with open(results_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(info) + "\n")
    print("done", flush=True)


if __name__ == "__main__":
    main()
