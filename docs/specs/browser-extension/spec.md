# Spec: browser-extension (bundled ChatGPT Share to Markdown)

**Hook:** `workflow.tools`, `repo.starter_files`

## Goal

Ship the ChatGPT Share to Markdown Chrome extension inside hive_planner so an operator can package it or prepare it for any Chromium browser (Chrome, Edge, Opera, Brave, Vivaldi) from the HIVE CLI.

## Behavior

- `hive-planner browser-ext path` prints the bundled unpacked extension folder.
- `hive-planner browser-ext package --out <zip>` writes the extension as a zip with `manifest.json` at the root.
- `hive-planner browser-ext install --to <folder>` copies the unpacked extension to a folder for Load unpacked. It replaces only an earlier copy of this same extension and refuses any other folder or a target inside the bundle.
- Home **Project** button "Install browser extension…": detects installed Chromium browsers, copies the extension to `%LOCALAPPDATA%\HivePlanner\browser-extension\`, opens the chosen browser on its extensions page, and opens the folder. Load unpacked stays a manual step.

## Non-goals

- Silent or forced installation into a browser. Unpacked extensions need Developer mode and a manual Load unpacked step, and Chromium does not allow a script to add them without the user.
- Firefox. Its extension loading and manifest rules differ; not verified here.
- Chrome Web Store publishing or enterprise force-install policy.

## Constraints

- The bundle lives at `src/hive_planner/browser_extension/chatgpt-share-to-markdown/` and is shipped as package data.
- Content and popup code are unchanged from the source extension (v1.1.3).
