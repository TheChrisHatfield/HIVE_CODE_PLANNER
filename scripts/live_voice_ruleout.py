"""MCP-driven live Voice_Bot rule-out. Does not send Moshi 0x00. Does not start llama.cpp.

Needs HivePlanner GUI up. Talks through hive_inspect_scenario / hive_agent_invoke so the
call gate owns the handshake. Reads hive_inspect_audio after Moshi has had time to speak.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _popen_kwargs() -> dict[str, Any]:
    kw: dict[str, Any] = {
        "cwd": str(ROOT),
        "stdin": subprocess.PIPE,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    if sys.platform == "win32":
        kw["creationflags"] = subprocess.CREATE_NO_WINDOW
    return kw


def _line(proc: subprocess.Popen, payload: dict) -> dict:
    raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    assert proc.stdin is not None
    proc.stdin.write(raw)
    proc.stdin.flush()
    assert proc.stdout is not None
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("mcp-serve closed stdout")
    text = line.decode("utf-8")
    if text.startswith("Content-Length"):
        raise RuntimeError(f"expected newline reply, got Content-Length: {text[:80]!r}")
    return json.loads(text)


def _call(proc: subprocess.Popen, name: str, arguments: dict | None = None, rid: int = 1) -> dict:
    reply = _line(
        proc,
        {
            "jsonrpc": "2.0",
            "id": rid,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        },
    )
    if "error" in reply:
        return {"ok": False, "rpc_error": reply["error"]}
    content = (reply.get("result") or {}).get("content") or []
    text = content[0].get("text") if content else "{}"
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"ok": False, "parse_error": text[:500]}


def _speaker(audio: dict) -> dict:
    return dict(audio.get("speaker") or {})


def _verdict(audio_a: dict, audio_b: dict, live: dict, started_talk: bool) -> list[dict[str, str]]:
    sp_a = _speaker(audio_a)
    sp_b = _speaker(audio_b)
    hop_ok = audio_b.get("ok") is True and audio_b.get("speaker_source") == "gui"
    mic = int(sp_b.get("mic_sr") or 0)
    play = int(sp_b.get("play_sr") or 0)
    ratio = sp_b.get("resample_ratio")
    play_n = int(sp_b.get("play_chunks") or 0) - int(sp_a.get("play_chunks") or 0)
    play_samp = int(sp_b.get("play_samples") or 0) - int(sp_a.get("play_samples") or 0)
    und = int(sp_b.get("underruns") or 0)
    pa = int(sp_b.get("pa_underflows") or 0)
    steps = audio_b.get("moshi_steps") or {}
    median = steps.get("median_ms")
    likely = list((audio_b.get("classify") or {}).get("likely") or [])
    rows: list[dict[str, str]] = []

    def add(name: str, status: str, note: str) -> None:
        rows.append({"test": name, "status": status, "note": note})

    add(
        "mcp_gui_hop",
        "pass" if hop_ok else "fail",
        f"speaker_source={audio_b.get('speaker_source')} hop={audio_b.get('hop')}",
    )
    add(
        "talk_path",
        "pass" if live.get("ok") is not False and (live.get("listening") or live.get("connecting") or started_talk) else "fail",
        f"listening={live.get('listening')} connecting={live.get('connecting')} notice={live.get('notice')!r} started_talk={started_talk}",
    )
    if not sp_b.get("open"):
        add("speaker_open", "fail", "GUI speaker stream not open; later acoustic tests are incomplete")
        return rows
    add("speaker_open", "pass", f"mic_sr={mic} play_sr={play} ratio={ratio}")

    if mic == 24000 and play in {44100, 48000} and ratio and abs(float(ratio) - (play / 24000.0)) < 0.02:
        add(
            "raw_24k_played_as_mixrate",
            "ruled_out",
            "Hive opened the mix rate and reports resample; not playing 24 kHz PCM as 48 kHz",
        )
    elif mic == 24000 and play == 24000:
        add(
            "raw_24k_played_as_mixrate",
            "still_possible",
            "Speaker fell back to 24 kHz; Windows may pitch-shift",
        )
    else:
        add("raw_24k_played_as_mixrate", "inconclusive", f"mic_sr={mic} play_sr={play} ratio={ratio}")

    if play_samp > 24000:
        add("moshi_emitted_pcm", "pass", f"play_samples +{play_samp} chunks +{play_n} over the wait")
    else:
        add("moshi_emitted_pcm", "fail", f"play_samples delta {play_samp}; Moshi may not have spoken yet")

    if "resample_active" in likely and play != mic:
        add("resample_active", "observed", "classify tagged resample_active (expected on mix-rate speaker)")
    if und > 0 or pa > 0:
        tag = "speaker_underrun" if median is not None and float(median) <= 80 else "underrun_or_slow_gpu"
        add("underrun", "observed", f"underruns={und} pa_underflows={pa} median_ms={median} likely={likely}")
    else:
        add("underrun", "not_seen", f"underruns=0 pa_underflows=0 median_ms={median}")

    if median is not None and float(median) > 85:
        add("q8_step_over_frame", "observed", f"median_ms={median}")
    elif median is not None:
        add("q8_step_over_frame", "ruled_out_this_window", f"median_ms={median} <= 85")

    add(
        "q8_depth_metal_voice",
        "not_ruled_out",
        "Inspect has no pre-resample WAV; 200 depformer I8 tensors still need a 24 kHz dump",
    )
    add(
        "int16_endian_on_ws",
        "ruled_out_by_design",
        "Client is Opus 0x01 + sphn float32, not raw PCM bytes (not an ear test)",
    )
    return rows


def main() -> int:
    report: dict[str, Any] = {"ok": False, "tests": []}
    proc = subprocess.Popen(
        [sys.executable, "-m", "hive_planner", "mcp-serve"],
        **_popen_kwargs(),
    )
    rid = 1
    started_talk = False
    try:
        _line(
            proc,
            {
                "jsonrpc": "2.0",
                "id": rid,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "live-voice-ruleout", "version": "1"},
                },
            },
        )
        rid += 1
        listed = _line(proc, {"jsonrpc": "2.0", "id": rid, "method": "tools/list", "params": {}})
        names = [item["name"] for item in (listed.get("result") or {}).get("tools") or []]
        for need in (
            "hive_ping",
            "hive_agent_live",
            "hive_agent_invoke",
            "hive_inspect_audio",
            "hive_inspect_scenario",
            "hive_inspect_runtime",
        ):
            if need not in names:
                report["tests"] = [{"test": "mcp_tools", "status": "fail", "note": f"missing {need} in {names}"}]
                print(json.dumps(report, indent=2))
                return 2

        ping = _call(proc, "hive_ping", {"root": str(ROOT)}, rid := rid + 1)
        live = _call(proc, "hive_agent_live", {"root": str(ROOT)}, rid := rid + 1)
        runtime = _call(proc, "hive_inspect_runtime", {"root": str(ROOT)}, rid := rid + 1)
        report["ping"] = {"ok": ping.get("ok")}
        report["live_before"] = {
            "ok": live.get("ok"),
            "error": live.get("error"),
            "listening": live.get("listening"),
            "connecting": live.get("connecting"),
            "notice": live.get("notice"),
            "pid": live.get("pid") or runtime.get("pid"),
        }
        if live.get("ok") is not True:
            report["tests"] = [
                {
                    "test": "mcp_gui_hop",
                    "status": "fail",
                    "note": f"hive_agent_live={live.get('error') or live}",
                }
            ]
            print(json.dumps(report, indent=2))
            return 3

        if not live.get("listening") and not live.get("connecting"):
            started_talk = True
            talk = _call(
                proc,
                "hive_inspect_scenario",
                {"root": str(ROOT), "action": "voice.talk", "wait_ms": 25000, "name": "ruleout-talk"},
                rid := rid + 1,
            )
            report["talk"] = {
                "ok": talk.get("ok"),
                "error": talk.get("error"),
                "listening": talk.get("listening"),
                "connecting": talk.get("connecting"),
                "notice": talk.get("notice"),
                "correlation_id": talk.get("correlation_id"),
                "status": talk.get("status"),
            }
            live = talk
        else:
            report["talk"] = {"skipped": True, "reason": "already_listening_or_connecting"}

        audio_a = _call(proc, "hive_inspect_audio", {"root": str(ROOT)}, rid := rid + 1)
        time.sleep(3.0)
        audio_b = _call(proc, "hive_inspect_audio", {"root": str(ROOT)}, rid := rid + 1)
        live_after = _call(proc, "hive_agent_live", {"root": str(ROOT)}, rid := rid + 1)
        report["audio_a"] = audio_a
        report["audio_b"] = audio_b
        report["live_after"] = {
            "listening": live_after.get("listening"),
            "connecting": live_after.get("connecting"),
            "notice": live_after.get("notice"),
            "speak_now": live_after.get("speak_now"),
        }
        report["tests"] = _verdict(audio_a, audio_b, live_after, started_talk)
        report["ok"] = all(row["status"] != "fail" for row in report["tests"] if row["test"] in {"mcp_gui_hop", "talk_path", "speaker_open"})
        print(json.dumps(report, indent=2, default=str))
        return 0 if report["ok"] else 4
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
