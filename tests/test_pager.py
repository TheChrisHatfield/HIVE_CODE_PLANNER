"""hive-pager T1: config loader, store layout, and slot resolution (spec agents-cm-pager)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hive_planner import pager

CONFIG = """
[timing]
ack_within_s = 120
repage_every_s = 180
escalate_after = 3

[slots.b9]
aliases = ["stableprojectorz-b9"]
display = "B9 (StableProjectorz)"

[slots.w5]
aliases = ["wave5"]

[slots.v9]
display = "V9 review"
"""


def _write(root: Path, text: str) -> Path:
    (root / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    return root


def test_defaults_table_is_the_single_source():
    assert pager.DEFAULTS["ack_within_s"] == 120
    assert pager.DEFAULTS["repage_every_s"] == 180
    assert pager.DEFAULTS["escalate_after"] == 3
    assert pager.DEFAULTS["hop_limit"] == 20
    assert pager.DEFAULTS["depth_limit"] == 50
    assert pager.DEFAULTS["body_cap_bytes"] == 8192


def test_missing_config_gives_defaults_and_operator_only(tmp_path):
    config = pager.load_config(tmp_path)
    assert config["timing"] == pager.DEFAULTS
    assert list(config["slots"]) == [pager.OPERATOR_SLOT]


def test_loader_reads_timing_and_slots(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert config["timing"]["repage_every_s"] == 180
    assert config["timing"]["hop_limit"] == 20  # untouched keys keep the default
    assert config["slots"]["b9"]["display"] == "B9 (StableProjectorz)"


def test_alias_resolves_to_canonical_slot(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert pager.resolve_slot(config, "wave5") == "w5"
    assert pager.resolve_slot(config, "stableprojectorz-b9") == "b9"
    assert pager.resolve_slot(config, "w5") == "w5"


def test_operator_slot_resolves_and_cannot_be_configured(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    assert pager.resolve_slot(config, "operator") == "operator"
    with pytest.raises(pager.PagerError, match="reserved"):
        pager.parse_config({"slots": {"operator": {}}})


def test_unknown_slot_is_refused(tmp_path):
    config = pager.load_config(_write(tmp_path, CONFIG))
    with pytest.raises(pager.PagerError, match="unknown slot 'nobody'"):
        pager.resolve_slot(config, "nobody")


@pytest.mark.parametrize(
    "text, message",
    [
        ('[slots.a]\naliases=["x"]\n[slots.b]\naliases=["x"]\n', "already used by slot 'a'"),
        ('[timing]\nack_within_s = "soon"\n', "must be a positive integer"),
        ("[timing]\nack_within_s = 0\n", "must be a positive integer"),
        ("[timing]\nnot_a_key = 1\n", "unknown timing key"),
        ('[slots."Bad Name"]\n', "must match"),
        ("[slots.a]\naliases = 5\n", "list of strings"),
    ],
)
def test_invalid_config_is_refused(tmp_path, text, message):
    with pytest.raises(pager.PagerError, match=message):
        pager.load_config(_write(tmp_path, text))


def test_broken_toml_is_refused(tmp_path):
    with pytest.raises(pager.PagerError, match="cannot read"):
        pager.load_config(_write(tmp_path, "[slots.a\n"))


def test_store_layout_is_under_dot_hive_pager(tmp_path):
    paths = pager.store_paths(tmp_path)
    assert paths["slots"] == tmp_path / ".hive" / "pager" / "slots"
    assert paths["pager_log"] == tmp_path / ".hive" / "pager" / "pager.log"
    assert paths["archive"] == tmp_path / ".hive" / "pager" / "archive" / "AGENTS_CM.md"


def test_ensure_store_creates_directories_only(tmp_path):
    paths = pager.ensure_store(tmp_path)
    assert paths["slots"].is_dir()
    assert paths["archive"].parent.is_dir()
    assert not paths["pager_log"].exists()  # the log is written by later tasks


def test_cli_resolve_json_and_refusal_exit_codes(tmp_path, capsys):
    _write(tmp_path, CONFIG)
    assert pager.main(["--root", str(tmp_path), "--json", "resolve", "wave5"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "slot": "w5"}
    assert pager.main(["--root", str(tmp_path), "--json", "resolve", "nobody"]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
