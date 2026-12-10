=== PASTE INTO NEXT CURSOR CHAT ===

Voice_Bot — q8 recv↔step stall: STT cost confirmed live; local fix via `HIVE_STT_WORKER` needs rebuild + live A/B. Repo: `D:\DRIVE_DOWNLOADS\HIVE_CODE_PLANNER`. Python: `py -3.11`.

Verdict: read-only=READY full-agent=READY (MCP ok when connected; operator live call required for fix validation)

**How to work:** Normal multi-step flow. Commits only if asked. Do **not** close T042 from timing evidence alone. Cloud STT / `--gradium-stt` is **out of scope** (operator: must stay local).

### Confirmed stall model (live, 2026-11-19 afternoon)
- **Rates:** recv ~12.3–12.8/s vs step ~6.2–6.6/s → input queue grows (`depth_max` 113→579 in one session).
- **Loop (busy window, `ran=passes`, `idle=0`):** `step_ms_mean` ~74–77, `gap_ms_mean` ~74–88.
- **STT timer (`q8 stt`):** `mean_ms` ~38–40 per frame, ~64 frames / 5 s → ~2 STT frames per loop pass → gap ≈ 2× STT mean (attribution **confirmed**, still not a profiler).
- **Pass budget:** ~76 ms step + ~78 ms STT ≈ **154 ms** vs **80 ms**/frame at 12.5 Hz → backlog + playback starvation.
- **Playback:** `hive_inspect_audio`: `underruns=282`, `max_play_gap_ms=984`, tags `q8_loop_backlog`, `q8_loop_gap_scheduling`, `speaker_underrun_while_moshi_realtime`.
- **GPU:** dual Tesla T10 16 GiB. GPU0 ~47–72% util during talk (not saturated). GPU1 ~13 GiB used by `llama-server.exe`; **no room** for STT LM there.
- **Shared Mimi:** upstream `server.py` already `deepcopy(mimi)` per channel — STT worker uses its **own** Mimi; safe vs batch model.

### Done prior sessions + this chat (do not redo)
- `install_stt_timer`, loop/recv/step probes in `scripts/moshi_q8_server.py`; portable rebuild had timer through ~13:24 call.
- `voice_audio_inspect.py` parses `q8 loop` / `q8 stt`; classifier tags above.
- Evidence register rows: Q8 loop gap (inference), **Q8 STT live windows**, **hive_inspect_audio**, **GPU util during talk** → `docs/specs/Voice_Bot/evidence-register.md` (tail).
- Live measurement captured: portable `dist\HivePlannerPortable\.hive\voice-bot\moshi-server.log` + MCP `hive_inspect_audio` with `root=dist\HivePlannerPortable`.

### Done this chat — STT worker prototype (off by default, **not in portable dist yet**)
- **Module:** `src/hive_planner/voice_moshi_stt_worker.py` — spawn worker, `SttWorkerClient` proxy, `run_worker_loop`, `worker_entry` (loads own Mimi + `LocalSpeechToText` in child).
- **Launcher:** `scripts/moshi_q8_server.py` — if `HIVE_STT_WORKER=1`, `start_stt_worker` + `install_stt_worker` on `moshi.inference_utils.channel` **before** `server.main()`; log `q8 stt worker ready`.
- **Tests:** `tests/test_moshi_stt_worker.py` (6 protocol tests, fake STT). **`py -3.11 -m pytest tests -q -k moshi`** → 277 passed (includes new tests).
- **Note:** With worker on, in-process `install_stt_timer` no longer measures STT; use loop probe + `gap_ms_mean` / queue depth for A/B.

### Open checklist (in order)
1. **Rebuild portable** so `_internal` includes `voice_moshi_stt_worker.py` + updated `moshi_q8_server.py` (`scripts\RebuildPortable.bat`). Close Hive + q8 first.
2. **Enable worker for child env** (pick one):
   - Set `HIVE_STT_WORKER=1` in voice config `moshi_rag_env` (merged by `voice_moshi_server.moshi_child_env`), **or**
   - Export in shell before starting Hive, **or**
   - Temporarily add to Hive’s child spawn env in code if operator wants a UI toggle later (not done).
3. **Restart:** `dist\HivePlannerPortable\HivePlanner.exe` → wait ~40s model load → grep child log for `q8 stt worker ready` (and still `q8 loop probe installed`).
4. **A/B talk ~30s each:** (A) default in-process STT vs (B) `HIVE_STT_WORKER=1`. Compare same-window lines: `q8 loop` (`gap_ms_mean`, `depth_max`, `depth_mean`), `q8 recv` rate, `q8 step` rate, underruns via `hive_inspect_audio`.
5. **Success criteria (proposal, not T042 close):** `gap_ms_mean` drops toward step-only (~75 ms), queue depth stable or falling, underruns down vs baseline inspector row. If OOM or worker never ready (240s timeout), document GPU0 free memory (~2.7 GiB reported pre-worker) and consider smaller STT checkpoint / encoder GPU move — still local-only.
6. If worker helps: wire doc in spec (env flag + tradeoffs); optional config default — **no T042 close without subjective stutter fix + acceptance crosswalk**.

### Paths & tools
- Log: `dist\HivePlannerPortable\.hive\voice-bot\moshi-server.log`
- MCP: `hive_ping`, `hive_inspect_audio` (`root` = portable dist), `hive_voice_status`
- Upstream refs (read-only): `D:\DRIVE_DOWNLOADS\moshi-rag-src\moshi\moshi\inference_utils\channel.py` `_recv_loop`; `stt/local_stt.py` `send_audio`; `server.py` `deepcopy(mimi)` per channel.
- GPU check: `nvidia-smi --query-gpu=index,utilization.gpu,memory.used,memory.total --format=csv` during talk.

### Blocked / watch
- Portable bundle running during this chat **does not** include STT worker code until rebuild.
- Worker loads **second** STT stack in child — watch GPU0 VRAM; dual T10, LLM on GPU1.
- MCP was intermittently disconnected; retry `hive_ping` before inspect.
- Commits: none requested this session (worker + evidence docs are local/uncommitted unless operator committed elsewhere).

```
CONTINUE Voice_Bot
Last chat: 2026-11-19 (live STT ~38ms confirms gap; GPU sample; HIVE_STT_WORKER prototype + tests; evidence register extended)
Budget left: unknown
Verdict: read-only=READY full-agent=READY
G0–G6: not evaluated
Done: live q8 stt + inspect + GPU rows; voice_moshi_stt_worker.py; launcher gate HIVE_STT_WORKER=1; test_moshi_stt_worker.py; moshi pytest 277 green.
Open: RebuildPortable → set HIVE_STT_WORKER=1 → A/B gap/depth/underruns vs baseline; document if win.
Do not redo: STT timer wiring; loop/recv/step probes; prior evidence rows; gradium/cloud path (rejected).
Do not close: T042 from timing alone.
Files changed (uncommitted unless operator committed): src/hive_planner/voice_moshi_stt_worker.py, scripts/moshi_q8_server.py, tests/test_moshi_stt_worker.py, docs/specs/Voice_Bot/evidence-register.md
Blocked: live worker validation needs rebuild + env flag + operator talk.
First: RebuildPortable.bat → moshi_rag_env HIVE_STT_WORKER=1 → HivePlanner.exe → grep q8 stt worker ready → talk → hive_inspect_audio vs evidence-register baseline.
```

=== END PASTE ===