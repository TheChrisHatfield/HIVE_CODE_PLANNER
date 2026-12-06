"""hive-pager: one program for agent-to-agent paging (spec agents-cm-pager, T1).

T1 scope: the defaults table, the hive-pager.toml loader, the store layout, and
slot resolution (unknown slots refused, aliases resolve to the canonical slot).
Paging commands arrive in T3. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

# Single source of defaults (plan section 2, spec Defaults table).
DEFAULTS: dict[str, int] = {
    "ack_within_s": 120,
    "repage_every_s": 180,
    "escalate_after": 3,
    "hop_limit": 20,
    "wake_rate": 10,
    "depth_limit": 50,
    "body_cap_bytes": 8192,
    "daily_wake_budget": 200,
    "archive_review_mb": 50,
}

CONFIG_NAME = "hive-pager.toml"
STORE_SUBDIR = Path(".hive") / "pager"
OPERATOR_SLOT = "operator"  # reserved; always present (R46, R56)
_SLOT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


class PagerError(Exception):
    """A refusal with a message for the operator. Maps to exit code 1."""


def store_paths(root: Path) -> dict[str, Path]:
    """Paths of the data directory (plan section 1). Nothing is created here."""
    store = root / STORE_SUBDIR
    return {
        "store": store,
        "slots": store / "slots",
        "pager_log": store / "pager.log",
        "archive": store / "archive" / "AGENTS_CM.md",
    }


def ensure_store(root: Path) -> dict[str, Path]:
    paths = store_paths(root)
    paths["slots"].mkdir(parents=True, exist_ok=True)
    paths["archive"].parent.mkdir(parents=True, exist_ok=True)
    return paths


def _check_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PagerError(f"timing.{name} must be a positive integer, got {value!r}")
    return value


def _check_slot_name(name: str) -> str:
    if not _SLOT_RE.match(name):
        raise PagerError(f"slot name {name!r} must match {_SLOT_RE.pattern}")
    return name


def parse_config(data: dict) -> dict:
    """Validate a parsed TOML document. Returns timing (merged with defaults) and slots."""
    timing = dict(DEFAULTS)
    for key, value in (data.get("timing") or {}).items():
        if key not in DEFAULTS:
            raise PagerError(f"unknown timing key {key!r}")
        timing[key] = _check_int(key, value)

    slots: dict[str, dict] = {OPERATOR_SLOT: {"aliases": [], "display": "Operator"}}
    seen_names: dict[str, str] = {OPERATOR_SLOT: OPERATOR_SLOT}  # alias or name -> canonical slot
    for name, body in (data.get("slots") or {}).items():
        _check_slot_name(name)
        if name == OPERATOR_SLOT:
            raise PagerError("the operator slot is reserved and cannot be configured")
        if not isinstance(body, dict):
            raise PagerError(f"slots.{name} must be a table")
        aliases = body.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise PagerError(f"slots.{name}.aliases must be a list of strings")
        display = body.get("display", name)
        if not isinstance(display, str):
            raise PagerError(f"slots.{name}.display must be a string")
        for key in [name, *aliases]:
            owner = seen_names.get(key)
            if owner is not None:
                raise PagerError(f"{key!r} is already used by slot {owner!r}")
            seen_names[key] = name
        slots[name] = {"aliases": list(aliases), "display": display}
    return {"timing": timing, "slots": slots, "_names": seen_names}


def load_config(root: Path) -> dict:
    """Load hive-pager.toml from the project root. Missing file means defaults and the reserved slot."""
    path = root / CONFIG_NAME
    if not path.exists():
        return parse_config({})
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PagerError(f"cannot read {CONFIG_NAME}: {exc}") from exc
    return parse_config(data)


def resolve_slot(config: dict, name: str) -> str:
    """Canonical slot for a name or alias. Unknown names are refused (R11)."""
    canonical = config["_names"].get(name)
    if canonical is None:
        raise PagerError(f"unknown slot {name!r}; configure it in {CONFIG_NAME}")
    return canonical


def _public(config: dict) -> dict:
    return {"timing": config["timing"], "slots": config["slots"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hive-pager", description="Agent-to-agent paging.")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="project root (default: cwd)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("slots", help="list configured slots and aliases")
    resolve = sub.add_parser("resolve", help="resolve a slot name or alias")
    resolve.add_argument("name")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.root)
        if args.command == "slots":
            payload = _public(config)
        else:
            payload = {"slot": resolve_slot(config, args.name)}
    except PagerError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"refused: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"ok": True, **payload}))
    else:
        print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
