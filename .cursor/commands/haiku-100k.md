---
description: Formulate a paste-ready Claude Haiku prompt (~100k budget) or the next-chat prompt from Haiku Continue feedback (haiku handoff).
---

# Haiku 100k (trigger: **haiku handoff**)

This chat (Cursor) does **not** implement Voice_Bot. It **formulates** a compact prompt for a **Claude Haiku** chat. Source: `docs/specs/Voice_Bot/haiku-100k-handoff.md`. If that file is missing, stop.

## Call

User starts with **haiku handoff**, or close forms: `haiku 100k`, `formulate haiku prompt`, `haiku continue`, `/haiku-100k`.

- A **question** about the command (what it is, where the file is) is not a start signal.
- If the message includes a Haiku **Continue block** (`CONTINUE Voice_Bot` …) or says **haiku continue** / **next haiku prompt** plus Haiku’s last reply, this is **continue**.
- Otherwise it is **start**.

## Start

1. Read `docs/specs/Voice_Bot/haiku-100k-handoff.md` (that file only unless § Prompt is stale vs `evidence-register.md` first 40 lines).
2. Output **one** paste-ready Haiku prompt: the current § Prompt, plus an explicit order that **every Haiku turn must end with a filled Continue block** (required for the next chat).
3. Wrap it in:

```
=== PASTE INTO HAIKU ===
<prompt>
=== END PASTE ===
```

4. After the fence: one line for the operator (open a new Haiku chat, paste only that block). Do not implement Voice_Bot. Do not dump spec.md.

## Continue (feedback → next prompt)

1. Read the handoff markdown.
2. Take the user’s pasted **Continue block** (and any extra feedback). If missing, ask for it and stop.
3. **Update** the handoff file § Prompt: fold Continue’s `Done this chat` into **Done**, set **Next** to Continue’s `Open next` / `First action`, refresh verdict if it changed. Keep § Prompt one paragraph.
4. Output a **new** `=== PASTE INTO HAIKU ===` block: § Prompt (updated) + the Continue block + “Do First action only; emit Continue block again at end of turn.”
5. Tell the operator: new Haiku chat; paste that block; when Haiku answers, run **haiku continue** again with the new Continue block.

## Script (preferred for Continue)

Write the pasted Continue block to a temp file, then run:

```
py -3.11 scripts/haiku_handoff.py --continue-file <temp file>
```

- Uses Claude Haiku over the API when `ANTHROPIC_API_KEY` is set (model from `HAIKU_MODEL`, default `claude-haiku-4-5`). Otherwise it uses the built-in template.
- Rejects model output that lacks the Continue fields and falls back to the template.
- Updates § Prompt in the handoff file and writes `docs/specs/Voice_Bot/next-haiku-prompt.md`. Flags: `--no-llm`, `--no-update-handoff`.
- Exit 2 means the pasted text has no valid `CONTINUE Voice_Bot` block.

## Near ~100k context (automatic)

When this Cursor chat is close to ~100k context, finish the current micro-task only, write its Continue block to a temp file, run the script, and paste its output as the closing `=== PASTE INTO HAIKU ===` block. Cursor cannot read its exact token count, so treat a long chat (many large reads or tool calls) as the signal.

## Haiku must always emit (put this in every formulated prompt)

End every turn with a filled block. Without it the next chat cannot be generated:

```
CONTINUE Voice_Bot
Last chat: <date>
Budget left: <low|unknown>
Verdict: read-only=<READY|NOT> full-agent=<NOT READY until R33>
G0–G6: <one-liners if changed>
Done this chat: <1–3 bullets>
Open next: <exactly one micro-task>
Do not redo: <commands that passed>
Files changed: <paths>
Blocked: <or none>
First action: <one line>
```

## Do not

- Set `edits_enabled: true`.
- Write product rules into `AGENTS.md`.
- Commit unless asked.
- Paste whole spec/src into the Haiku prompt (the formulated prompt must stay small).
