<!-- AUTO-SYNC: from docs/delta/20_micro/PersonaPlex_migrate.md -->

# Research Summary

**Feature:** `PersonaPlex_migrate`

## Problem statement

Cartridge context pack for `PersonaPlex_migrate`.

## Key findings

See Delta holistic context.

## Constraints

Replace Voice_Bot Moshi-RAG speech with PersonaPlex after **Kyutai-level RAG port** and **proper q8** (PP11 follow-up: QLinear, loader dtype, graphs, bf16 vs q8). Forced text is not RAG close-out. Hive panel. Cutover PP13.

## Risks

- Draft cartridge files require human review before Delta promotion.

## Open questions

Run pytest and feature validation commands.
