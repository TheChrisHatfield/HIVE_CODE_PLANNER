---
description: Mine Rosetta stones, cartridges, and PDF sources as a temporary ground-truth distribution (okay runner ground truth on mine).
---

Execute one ground-truth mine on the active question. Treat the Rosetta stones, the cartridges, and the PDF sources as a training distribution you condition on for this inference. They are a sounding board and a temporary ground truth. They are not a single deterministic label, and they do not authorize edits by themselves.

Bootstrap from what you already know about this repo, then pin that prior against the sources. Search when the sources disagree or stop. Report the temporary reading and stop. Do not write the result into `AGENTS.md`, the spec, the cartridges, or code unless the same user message asked you to record it.

## Call

The user starts this by saying **okay runner ground truth on mine**, or a close form of that phrase. The rest of their message is the question to mine. If they name no question, mine the open unknowns on the active feature.

## Stance

A trained network fits a distribution. Read the stones and cartridges the same way. A claim can be a real sample from the sources and still not be the only valid reading. Keep derived information provisional. Do not finish a truncated hook, a missing stone, or a cut-off sentence from guesswork.

## Sources, in this order

1. **Prior (bootstrap, not evidence).** `docs/planning-rosetta-stone.md`, `AGENTS.md`, the active feature named there or in `.hive/project.json`, `docs/delta/20_micro/<feature>.md`, and `docs/specs/<feature>/spec.md`. Use only the slices the question needs.
2. **Stones (index, not the body).** Search `context-library/sources/imported/` and organized sources under `context-library/sources/github/` for the note that maps each cartridge file to its own Rosetta Stone. A cut-off at the end of a file is an export boundary.
3. **Cartridges (the conversation).** The file the stone names, at the span the stone names. Do not treat a stage banner as the hook map.
4. **PDFs and staged repositories (paper distribution).** `context-library/indexes/document-index.json` and the files under `context-library/sources/`, including `context-library/sources/github/`. Start with the source the question is about. A staged repository is indexed evidence; it does not raise empirical fidelity by itself.

Repo-specific pins, when this project has them, are appended below. Edit `.hive/ground-truth-on-mine/repo-overlay.md` and refresh with `py -3.11 -m hive_planner ground-truth-on-mine`.

## Temporary feedback loop

Run this loop until the temporary ground truth is stable for this turn, or until two searches add nothing the sources already said.

1. State the question in one sentence.
2. Write the prior in a few lines. Label it prior.
3. Pin it with the stone that indexes the relevant span, then with the cartridge lines that stone points at.
4. Pin it with the PDF passage that speaks to the same claim. A cartridge line the PDF does not support stays provisional.
5. Write the **temporary ground truth**: the overlap of prior, stone, cartridge, and PDF for this inference only. Name what would falsify it.
6. Where they disagree, or where a stone is cut off, search the indexed sources. A new hit updates the temporary reading. It does not overwrite the PDF or the cartridges.
7. Stop when the next search would only repeat a source you already used.

## Report

- **Temporary ground truth** — the conditioned reading for this turn, with the file and the spot that pins it.
- **Distribution** — other readings the same sources still allow.
- **Hypothesis** — what you derived. Mark it as derived.
- **Unresolved** — truncated hooks, missing stone text, unpublished steps, or PDF silence.
- **Searches** — what you opened after the first pin, and whether it moved the reading.

Leave the repo unchanged. The live spec remains the build authorization. The stones do not authorize implementation.
