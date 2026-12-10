# Plan: browser-extension

1. Vendor the unpacked extension folder into `src/hive_planner/browser_extension/`.
2. Add `hive_planner/browser_ext.py`: bundle lookup, zip packaging, safe install, browser detection and set-up (one module).
3. Register the `browser-ext` subcommand in `cli.py`.
4. Add the bundle to `[tool.setuptools.package-data]` in `pyproject.toml`.
5. Tests in `tests/test_browser_ext.py` (packaging, install safety, detection, set-up, CLI, home button).
6. Home button in the Project group (`launcher/home_groups.py`, `launcher/app.py`).

Status: steps 1–5 done. Feature is not yet listed in AGENTS.md "Active feature"; listing it is the owner's decision.
