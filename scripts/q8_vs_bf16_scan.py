"""Read-only scan: per-tensor int8 round-trip error of the q8 Moshi build vs the bf16 checkpoint.

Reads safetensors headers and raw bytes with numpy (torch cannot load the I8 tensors on this machine;
it crashes with an access violation). Writes nothing except the report path given on the command line.

Usage:
  py -3.11 scripts/q8_vs_bf16_scan.py <bf16.safetensors> <q8.safetensors> [report.json]
"""
import json
import struct
import sys
import time

import numpy as np


class Safetensors:
    def __init__(self, path):
        self.f = open(path, "rb")
        n = struct.unpack("<Q", self.f.read(8))[0]
        self.h = json.loads(self.f.read(n))
        self.h.pop("__metadata__", None)
        self.base = 8 + n

    def keys(self):
        return list(self.h.keys())

    def get(self, name):
        m = self.h[name]
        a, b = m["data_offsets"]
        self.f.seek(self.base + a)
        raw = self.f.read(b - a)
        shape = tuple(m["shape"])
        dt = m["dtype"]
        if dt == "I8":
            return np.frombuffer(raw, dtype=np.int8).reshape(shape).astype(np.float32)
        if dt == "F32":
            return np.frombuffer(raw, dtype=np.float32).reshape(shape).copy()
        if dt == "BF16":
            u = np.frombuffer(raw, dtype=np.uint16).astype(np.uint32) << 16
            return u.view(np.float32).reshape(shape)
        raise ValueError(f"unsupported dtype {dt} for {name}")


def rel_err(ref, approx):
    return float(np.linalg.norm(ref - approx) / max(np.linalg.norm(ref), 1e-12))


def bf16_name_for(q_name):
    """Map a q8 quantized weight name to the bf16 name it came from. Returns (name, mode)."""
    base = q_name[: -len(".weight")] if q_name.endswith(".weight") else q_name
    if ".self_attn.in_projs." in base:
        return base.split(".self_attn.in_projs.")[0] + ".self_attn.in_proj_weight", "in_projs"
    if ".self_attn.out_projs." in base:
        return base.split(".self_attn.out_projs.")[0] + ".self_attn.out_proj.weight", "out_projs"
    return q_name, "direct"


def main():
    bf16_path, q8_path = sys.argv[1], sys.argv[2]
    report_path = sys.argv[3] if len(sys.argv) > 3 else None
    B = Safetensors(bf16_path)
    Q = Safetensors(q8_path)
    bf16_keys = set(B.keys())

    rows = []
    skipped = []
    t0 = time.time()
    for qk in Q.keys():
        if Q.h[qk]["dtype"] != "I8":
            continue
        scb_name = qk.replace(".weight", ".weight_scb")
        if scb_name not in Q.h:
            skipped.append((qk, "no weight_scb"))
            continue
        bk, mode = bf16_name_for(qk)
        if bk not in bf16_keys:
            skipped.append((qk, f"no bf16 key {bk}"))
            continue
        ref = B.get(bk)
        wi = Q.get(qk)
        scb = Q.get(scb_name)
        if mode == "direct":
            approx = wi * scb[:, None] / 127.0
            ref_part = ref
        else:
            # in_projs/out_projs pieces are row slices of the bf16 tensor; compare the matching slice.
            idx = int(qk.split(f".{mode}.")[1].split(".")[0])
            approx = wi * scb[:, None] / 127.0
            rows_per = approx.shape[0]
            start = idx * rows_per
            ref_part = ref[start : start + rows_per]
            if ref_part.shape != approx.shape:
                skipped.append((qk, f"slice shape {ref_part.shape} vs {approx.shape}"))
                continue
        rows.append({"q8": qk, "bf16": bk, "err": rel_err(ref_part, approx), "shape": list(approx.shape)})

    rows.sort(key=lambda r: r["err"], reverse=True)
    errs = np.array([r["err"] for r in rows]) if rows else np.array([])
    summary = {
        "compared": len(rows),
        "skipped": len(skipped),
        "median_err": float(np.median(errs)) if errs.size else None,
        "p95_err": float(np.percentile(errs, 95)) if errs.size else None,
        "max_err": float(errs.max()) if errs.size else None,
        "seconds": round(time.time() - t0, 1),
    }
    print(json.dumps(summary, indent=2))
    print("worst 10:")
    for r in rows[:10]:
        print(f"  {r['err']:.4f}  {r['q8']}  shape={r['shape']}")
    if skipped:
        print("skipped sample:", skipped[:5])
    if report_path:
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump({"summary": summary, "rows": rows, "skipped": skipped}, fh, indent=2)


if __name__ == "__main__":
    main()
