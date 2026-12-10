"""Live stdio probe of hive-planner mcp-serve (newline JSON-RPC, like voice_mcp_client).

Does not send Moshi 0x00. Does not write G8 pass. Does not close T042.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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


def main() -> int:
    issues: list[str] = []
    rows: list[dict] = []
    proc = subprocess.Popen(
        [sys.executable, "-m", "hive_planner", "mcp-serve"],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    t0 = time.monotonic()
    try:
        init = _line(
            proc,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "live-mcp-probe", "version": "1"},
                },
            },
        )
        listed = _line(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = [item["name"] for item in (listed.get("result") or {}).get("tools") or []]
        for need in (
            "hive_ping",
            "hive_voice_status",
            "hive_agent_live",
            "hive_inspect_runtime",
            "hive_inspect_dap",
            "hive_inspect_debug",
            "hive_inspect_debug_run",
        ):
            if need not in names:
                issues.append(f"missing tool {need}")

        ping = _call(proc, "hive_ping", {"root": str(ROOT)}, rid=3)
        if ping.get("ok") is not True:
            issues.append(f"hive_ping failed: {ping}")

        runtime = _call(proc, "hive_inspect_runtime", {"root": str(ROOT)}, rid=4)
        if runtime.get("ok") is not True:
            issues.append(f"hive_inspect_runtime failed: {runtime}")
        debug = _call(proc, "hive_inspect_debug", {"command": "status", "wait_ms": 0}, rid=5)
        if time.monotonic() - t0 > 5:
            issues.append("status/runtime took >5s (idle wait leak?)")
        if debug.get("status") != "idle":
            issues.append(f"debug status expected idle, got {debug.get('status')}")

        dap_off = _call(proc, "hive_inspect_dap", {"enable": False}, rid=6)
        if dap_off.get("error") != "dap_stop_unsupported":
            issues.append(f"dap stop error lost: {dap_off}")

        live = _call(proc, "hive_agent_live", {"root": str(ROOT)}, rid=7)
        if live.get("ok") is True:
            rows.append({"hive_agent_live": "gui_up"})
        elif live.get("error") not in {"launcher_not_running", "ambiguous_launcher"}:
            issues.append(f"hive_agent_live unexpected: {live}")

        voice = _call(proc, "hive_voice_status", {"root": str(ROOT)}, rid=8)
        if "ok" not in voice:
            issues.append(f"hive_voice_status shapeless: {voice}")

        probe = _call(
            proc,
            "hive_inspect_debug_run",
            {"tool": "probe", "left": 2, "right": 3, "wait_ms": 2000},
            rid=9,
        )
        if probe.get("status") != "complete" or (probe.get("tool_result") or {}).get("total") != 5:
            issues.append(f"probe run expected complete total 5, got {probe}")

        assert proc.stdin is not None
        proc.stdin.write(b"{not-json\n")
        proc.stdin.flush()
        assert proc.stdout is not None
        bad_line = proc.stdout.readline().decode("utf-8")
        if bad_line.startswith("Content-Length"):
            issues.append("bad newline JSON got Content-Length reply")
        else:
            bad = json.loads(bad_line)
            if (bad.get("error") or {}).get("code") != -32700:
                issues.append(f"bad JSON error code: {bad}")
        ping2 = _call(proc, "hive_ping", {"root": str(ROOT)}, rid=10)
        if ping2.get("ok") is not True:
            issues.append(f"ping after bad frame failed: {ping2}")

        rows.append(
            {
                "tool_count": len(names),
                "ping": ping.get("ok"),
                "runtime_ok": runtime.get("ok"),
                "debug_status": debug.get("status"),
                "dap_stop": dap_off.get("error"),
                "agent_live_error": live.get("error"),
                "voice_ok": voice.get("ok"),
                "probe_status": probe.get("status"),
                "elapsed_s": round(time.monotonic() - t0, 3),
            }
        )
    finally:
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()

    report = {"ok": not issues, "issues": issues, "rows": rows}
    print(json.dumps(report, indent=2))
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
