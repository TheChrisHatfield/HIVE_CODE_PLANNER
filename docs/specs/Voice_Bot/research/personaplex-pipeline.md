<!--
meta:title: PersonaPlex pipeline vs Hive Moshi stack
meta:hook_id: voice.llamacpp_rag
meta:document_type: research
meta:last_updated: 2026-11-17
meta:trust_level: medium
meta:diagrams: monochrome printable short labels
-->
# PersonaPlex pipeline vs Hive (feedback loop)

**Copy:** `code-improvements/personaplex` (NVIDIA, Moshi speech-to-speech 7B). Not Moshi-RAG. Not a Hive pin. Do not edit `moshi-rag-src`. Copy **workflow**, not flags.

**PersonaPlex migrate (2026-11-21):** feature [`PersonaPlex_migrate`](../../PersonaPlex_migrate/spec.md) **replaces** Moshi-RAG **speech** after Kyutai-class RAG port + PP11 q8. Listing does not start CodeSpec. This note stays the Hive q8 vs NVIDIA **pipeline scan**. “Do not port” below applies to the **Hive q8 wrap**, not to the migrate working copy.

## Their pipeline (one process)

```text
HF/local weights
    -> load Mimi (x2) + tokenizer + LM
    -> warmup 4 silent frames + cuda sync
    -> bind :8998
    -> WS accept
    -> asyncio.Lock (one session)
    -> reset_streaming
    -> prefill voice+text prompt (or step frame-by-frame)
    -> pin KV prefix (optional)
    -> send 0x00
    -> recv 0x01 Opus / send 0x01 audio + 0x02 text
```

Client: WS **open** = `connecting`. First `0x00` = `connected`. Audio worklet + Opus decoder worker **prewarm** while the mic prompt is on screen. After connected, **10 s with no WS message closes** the socket.

## How their code is built (construction)

Layout: `moshi/` is an installable package `moshi-personaplex` (`python -m moshi.server`). `client/` is a Vite/React UI. `docker-compose.yaml` is one GPU service, port 8998, `NO_TORCH_COMPILE=1`. Kyutai Moshi bones are still there (SEANet, RVQ, `StreamingModule`). NVIDIA layers persona, prefill, and pin-KV on top.

**Load (`models/loaders.py`).** `get_mimi` builds encoder/decoder/quantizer with hardcoded kwargs, `eval()`, loads safetensors, `set_num_codebooks(8)`, 24 kHz / 12.5 Hz. `get_moshi_lm` builds `LMModel` on the **meta** device (no dummy weights in RAM), loads the 7B safetensors, `dep_q=16`. `--cpu-offload` is a separate path (`accelerate` `device_map=auto`), not the default.

**Weights vs generate (`models/lm.py`).** `LMModel(StreamingContainer)` is the transformer + depformer + embeddings. `LMGen(StreamingModule)` is the **frame stepper**: a delay-ring cache (`max_delay+3`), a `provided` mask, and CUDA graphs of `forward_codes` / `forward_embeddings` / `depformer_step` (graphs off on CPU). `step()` takes **one** user-audio codebook column per call. Offset 0 only seeds the delay buffer and returns None (that is why warmup and the first real frames can look empty). `reset()` on `_LMGenState` zeros offset and `provided`; it does not free the graphs.

**Streaming API (`modules/streaming.py`).** Every streamable module holds `_streaming_state`. `streaming_forever(1)` starts state and **never** context-exits. `reset_streaming()` calls `state.reset()` on the tree. `_stop_streaming` sets state to None (Hive’s q8 share cache uses this on a cache hit so the next session is not “already streaming”).

**Server object (`server.py` `ServerState`).** Holds **two** `MimiModel`s (`mimi`, `other_mimi`), tokenizer, `LMGen`, and one `asyncio.Lock`. Both Mimis and `LMGen` are `streaming_forever(1)` at init. `warmup()` runs four zero PCM frames: encode both Mimis, `lm_gen.step`, decode both; then `cuda.synchronize()`. `main()` is under `torch.no_grad()`. Bind happens **after** warmup.

**One session.** `handle_chat`: aiohttp WS → read `text_prompt` / `voice_prompt` / `seed` from the **query string** → load `.pt` embeddings or wav → `async with lock` → `reset_streaming` all three → `step_system_prompts_async` (batched prefill if flag on; `is_alive` can abort) → `pin_kv_prefix` → **then** `send 0x00`. Three tasks: `recv_loop` (only **kind 1** audio), `opus_loop` (PCM → Mimi encode → `LMGen.step` → decode → text `0x02`), `send_loop` (Opus bytes as `0x01`). First completed task cancels the rest. `other_mimi.encode/decode` runs every frame; the return is discarded (second codebook path for voice, not Hive RAG).

**Wire (`client/src/protocol/encoder.ts`).** Kinds: `0x00` handshake (+ unused version/model bytes on encode), `0x01` audio, `0x02` text, `0x03` control (start/endTurn/pause/restart), `0x04` metadata JSON, `0x05` error, `0x06` ping. **Server recv only handles 0x01.** Client sampling knobs (`text_temperature`, …) are put on the URL; the matching assignments in `handle_chat` are **commented out**. Dead client config.

**Client (`Conversation.tsx`, `useSocket.ts`).** URL is `ws(s)://host/api/chat?...`. Open → status `connecting`. First decoded `handshake` → `connected`. AudioWorklet `moshi-processor` + decoder worker prewarm. 10 s silence on the socket closes it.

**Persona vs Hive config.** They pass role+voice **per WebSocket**. Hive passes Moshi URL and RAG env in `config.json`; q8 argv is weights/device; retrieval is a wrap on `generate_reference_text`, not a query string.

## Ours (three processes)

```text
Operator: encoder :8011 HTTP ready, llama.cpp :8002 /v1/models ready
Hive:     q8 child load (share one LM) -> poll until 0x00 (READY_TIMEOUT 240 s)
Call:     gate holds one handshaken socket (30 s) -> talk()
Client:   0x01 mic  |  server 0x00 / 0x01 / 0x02
RAG:      1.0 s collect_lines then 1.5 s llm.generate (nested, not shared)
```

Hive never imports the 7B. GPU 0 = q8, GPU 1 = encoder, CPU = llama.cpp.

## Feedback loop (known issues)

| Known Hive issue | What they do | What we do | Verdict |
|---|---|---|---|
| False "Started" | Bind only after warmup | q8 waits `0x00`; LLM/encoder scripts now wait HTTP | Keep the 2026-11-17 ready-before-advertise tweak |
| Handshake ~4.9 s / old 3 s refuse | `0x00` **after** prompt prefill; client stays `connecting` | `CONNECT_TIMEOUT_S` 15 s; panel `_mic_connecting` until gate | Keep. Do not treat TCP as ready |
| Back-to-back OOM / "already streaming" | One lock; `reset_streaming` each session | Share `get_moshi` + `_stop_streaming`; slot 1; handshake handover | Keep ours. Do not add a second Mimi |
| Slot held 2 s on close | `is_alive` during prefill; cancel tasks on first complete | Fast STT shutdown in q8 launcher | Keep launcher wrap. Do not edit moshi-rag |
| WS 1011 under GPU stall | Client idle-close at **10 s** | `ping_timeout` **60 s** (server loop can stall 20+ s) | **Reject** their 10 s idle close |
| Compile / graphs on Windows | Docker `NO_TORCH_COMPILE=1` | Child `NO_TORCH_COMPILE` + `NO_CUDA_GRAPH` | Keep |
| First-call delay | Decoder worker prewarm + server warmup | `prestart_moshi` now uses **`moshi_call_gate`** (hold `0x00`) so the first mic within 30 s does not handshake twice | Was listen-gate throw-away; 2026-11-17 |
| RAG nested clocks 1.0+1.5 s | No RAG; prompt is voice+text in-model | Retrieval out of `llm.prompt`; caps 3/8/4000 | Keep. Do not pin KV in Hive wrap |
| 16 GiB card | `--cpu-offload` for 7B | q8 + share LM, not 7B | **Reject** cpu-offload on 1.5B / q8 |
| HTTPS / mkcert | Browser demo | `ws://127.0.0.1` | **Reject** |

## Workflow they have that we already mapped

- **Connecting ≠ connected** — Hive `_mic_connecting` / `0x00` gate. Same principle, different UI.
- **Warm the audio path off the critical click** — their decoder worker; our `prestart_moshi`.
- **One session owns the GPU** — their lock; our slot 1 + hold.
- **Prefill then handshake** — explains our 4.9 s measurement. Timeout is the fix, not a faster fake handshake.

## Do not port (into Hive q8 wrap / `moshi_q8_server.py`)

Pin-system-prompt / 2048-frame window, dual Mimi, HF download-on-start, control opcodes (`endTurn` / `pause`), 10 s idle disconnect, PersonaPlex torch/hub pins. The **PersonaPlex_migrate working copy** may pin persona and keep dual Mimi until measured. The 10 s idle close is the **Vite client**; Hive panel ping stays 60 s (PP10). Inherit Voice_Bot **R46** (one streaming-sum frame per step) and **`cfg_coef` 1** on the sum-update path; both trees’ kwargs **dim is 4096** (live tensor still required). Do not treat R47 hold as migrate close-out.

## Next measured extras (not close-out)

1. Operator start order: encoder + llama **HTTP-ready**, then Hive q8 (preflight already requires both URLs).
2. If a client drops during the 4.9 s wait, server-side abort is an upstream/launcher wrap later — not a moshi-rag edit.
3. Do not lower `CONNECT_TIMEOUT_S` or `MOSHI_PING_TIMEOUT_S` from this scan.
