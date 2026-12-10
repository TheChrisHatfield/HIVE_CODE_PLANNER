# Impact: R6c agent runtime inspector (spec only)

**Date:** 2026-11-17  
**Hook:** `runtime.inspect`, `workflow.tools`  
**Code:** none this pass

## Primary

- `docs/specs/hive-desktop-v1/spec.md` R6c
- `docs/specs/hive-desktop-v1/plan.md`, `tasks.md` (HD-I001–I005)
- `docs/specs/Voice_Bot/spec.md` R39 inspector bullet; `tasks.md` T058; `plan.md`

## Secondary

- Delta micros hive-desktop-v1, Voice_Bot
- `docs/planning-rosetta-stone.md` hook `runtime.inspect`

## Tertiary

- Implementation is not started. T042 / HD-I005 remain open or blocked.
- Portable rebuild still required for T057 live control.

## Review 2026-11-17 (gaps closed in spec)

- Mic click must record at `apply_mic`, not only `dispatch_app_action`.
- Trace is spans + `wait_ms`; talk returns before the gate.
- T058 must not require `src/` until HD-I002.
- Two rings; GUI mints invoke ids; compare does not run pytest.

## Review 2 (2026-11-17)

- Per-root control sidecar; global temp file would steal the experimental GUI.
- Exclude ping/inspect from the ring.
- Durable `.hive/launcher/traces/` so compare survives rebuild.
- Span `parent_id` + panel notice on talk traces.

## Risk

- Spec-drift on Voice_Bot specseed: R6c text is in the curated spec only; specseed unchanged.
- T057 source still writes one global temp sidecar; HD-I001 must change that before two-instance live pin.
