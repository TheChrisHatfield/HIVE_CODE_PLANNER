"""Exploratory re-score of R51 T1 outputs with faster-whisper medium.en.

Post-hoc and exploratory: the pre-registered verdict in manifest.json uses base.en.
This script only reads existing run outputs; it does not re-run the probe and does not
modify results.jsonl. Writes rescore-medium.json next to the results.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q8_transport_test as t  # reuses asr_model and the coherence thresholds

MEDIUM = Path.home() / (
    r".cache\huggingface\hub\models--Systran--faster-whisper-medium.en"
    r"\snapshots\a29b04bd15381511a9af671baec01072039215e3"
)
OUT = t.OUT


def main():
    from faster_whisper import WhisperModel

    model = WhisperModel(str(MEDIUM), device="cpu", compute_type="int8")
    rows = [json.loads(x) for x in (OUT / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    out = []
    for r in rows:
        if not r.get("valid"):
            continue
        wav = Path(r["out_wav"])
        if not wav.exists():  # B02 was moved from runs-w1 to runs-w0 during the resume
            wav = Path(str(wav).replace("runs-w1", "runs-w0"))
        res = t.asr_model(model, wav)
        coherent = bool(
            res["avg_logprob"] is not None
            and res["avg_logprob"] > t.ASR_LOGPROB_MIN
            and res["words"] >= t.ASR_MIN_WORDS
        )
        out.append({
            "run_id": r["run_id"], "input": r["input"], "mode": r["mode"], "seed": r["seed"],
            "base_avg_logprob": r["asr"]["avg_logprob"], "medium_avg_logprob": res["avg_logprob"],
            "medium_words": res["words"], "medium_text": res["text"], "medium_coherent": coherent,
        })
        print(r["run_id"], r["mode"], r["input"], r["seed"], round(res["avg_logprob"] or 0, 3), coherent, flush=True)
    (OUT / "rescore-medium.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("wrote", len(out), "rows")


if __name__ == "__main__":
    main()
