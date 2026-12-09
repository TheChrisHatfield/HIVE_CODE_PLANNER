"""hive-pager R106: clusters, named groups of agents paged by one name (src/hive_planner/pager_clusters.py)."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pytest

from hive_planner import mcp_server, pager
from hive_planner import pager_clusters as clusters
from hive_planner import pager_onboard as onboard
from hive_planner import pager_prune
from hive_planner.pager_listen import listen

BASE = "# team\n[slots.lead]\n[slots.qa]\n[slots.dev]\n[slots.ops]\n"


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(BASE, encoding="utf-8")
    return tmp_path


def _text(root: Path) -> str:
    return (root / pager.CONFIG_NAME).read_text(encoding="utf-8")


# --- config and management ---

def test_create_writes_a_cluster_table_and_keeps_the_rest(root: Path):
    result = clusters.create(root, "backend", members=["qa", "dev"])
    assert result["members"] == ["qa", "dev"] and result["mode"] == "all"
    assert _text(root).startswith(BASE) and '[clusters.backend]\nmembers = ["qa", "dev"]\nmode = "all"\n' in _text(root)


def test_members_may_be_named_by_alias_or_agent_id(root: Path):
    onboard.join(root, "qa", "s-qa")
    clusters.create(root, "team", members=[pager.agent_id("s-qa"), "dev"])
    assert pager.load_config(root)["clusters"]["team"]["members"] == ["qa", "dev"]


@pytest.mark.parametrize("text, match", [
    ("[clusters.qa]\n", "already used by slot"),
    ('[clusters.c]\nmode = "some"\n', "mode must be"),
    ("[clusters.c]\ncolour = 1\n", "unknown key"),
    ('[clusters.c]\nmembers = "qa"\n', "list of strings")])
def test_bad_cluster_tables_are_refused(root: Path, text: str, match: str):
    (root / pager.CONFIG_NAME).write_text(BASE + text, encoding="utf-8")
    with pytest.raises(pager.PagerError, match=match):
        pager.load_config(root)


def test_a_member_that_names_no_slot_is_dangling_not_an_error(root: Path):
    (root / pager.CONFIG_NAME).write_text(BASE + '[clusters.c]\nmembers = ["qa", "gone", "operator"]\n',
                                          encoding="utf-8")
    cluster = pager.load_config(root)["clusters"]["c"]
    assert cluster["members"] == ["qa"] and cluster["dangling"] == ["gone", "operator"]


def test_add_remove_delete_and_unknown_slots(root: Path):
    clusters.create(root, "c", members=["qa"])
    assert clusters.add(root, "c", ["dev", "qa"])["members"] == ["qa", "dev"]
    with pytest.raises(pager.PagerError, match="not a slot"):
        clusters.add(root, "c", ["nobody"])
    assert clusters.remove(root, "c", ["qa"])["members"] == ["dev"]
    clusters.delete(root, "c")
    assert "clusters.c" not in _text(root) and _text(root) == BASE
    with pytest.raises(pager.PagerError, match="no cluster"):
        clusters.add(root, "c", ["qa"])


def test_a_multi_line_member_list_is_rewritten_whole(root: Path):
    (root / pager.CONFIG_NAME).write_text(BASE + '[clusters.c]\nmembers = [\n  "qa",\n  "dev",\n]\nmode = "any"\n',
                                          encoding="utf-8")
    clusters.add(root, "c", ["ops"])
    config = pager.load_config(root)["clusters"]["c"]
    assert config["members"] == ["qa", "dev", "ops"] and config["mode"] == "any"


def test_join_creates_the_cluster_with_this_chats_slot_and_leave_takes_it_out(root: Path):
    onboard.join(root, "qa", "s-qa")
    onboard.join(root, "dev", "s-dev")
    assert clusters.join(root, "backend", "s-qa", mode="any")["members"] == ["qa"]
    assert clusters.join(root, "backend", "s-dev")["members"] == ["qa", "dev"]
    assert pager.load_config(root)["clusters"]["backend"]["mode"] == "any"  # set once, at creation
    assert clusters.leave(root, "backend", "s-qa")["members"] == ["dev"]
    with pytest.raises(pager.PagerError, match="join the pager first"):
        clusters.join(root, "backend", "no-slot")


def test_roster_and_whoami_show_clusters(root: Path):
    onboard.join(root, "qa", "s-qa")
    clusters.create(root, "backend", members=["qa", "dev"])
    rows = {r["slot"]: r for r in onboard.roster(root)}
    assert rows["qa"]["clusters"] == ["backend"] and rows["ops"]["clusters"] == []
    assert onboard.whoami(root, "s-qa")["clusters"] == ["backend"]


# --- sending ---

def test_mode_all_gives_every_member_a_copy_and_skips_the_sender(root: Path):
    clusters.create(root, "backend", members=["lead", "qa", "dev"])
    sent = clusters.page_cluster(root, "backend", "lead", "standup in 5")
    assert sorted(r["to"] for r in sent["records"]) == ["dev", "qa"]
    tags = {r["cluster"] for r in sent["records"]}
    threads = {r["thread"] for r in sent["records"]}
    assert len(tags) == 1 and next(iter(tags)).startswith("backend/") and len(threads) == 1
    assert pager.unread_count(root, "qa") == pager.unread_count(root, "dev") == 1
    assert pager.unread_count(root, "lead") == 0


def test_a_group_send_is_one_hop_and_replies_join_its_thread(root: Path):
    clusters.create(root, "backend", members=["qa", "dev", "ops"])
    sent = clusters.page_cluster(root, "backend", "lead", "q")
    thread = sent["records"][0]["thread"]
    assert pager._hops(root, thread) == 1
    reply = pager.page(root, "lead", "qa", "a", reply_to=sent["records"][0]["id"])
    assert reply["thread"] == thread and pager._hops(root, thread) == 2


def test_mode_any_prefers_a_live_listener_then_spreads_in_turn(root: Path):
    clusters.create(root, "pool", mode="any", members=["qa", "dev", "ops"])
    beat = pager.ensure_store(root)["store"] / "listen-ops.beat"
    beat.write_text(json.dumps({"pid": 1, "at": time.time()}), encoding="utf-8")
    first = clusters.page_cluster(root, "pool", "lead", "job 1")
    assert [r["to"] for r in first["records"]] == ["ops"]  # the idle, wakeable one
    beat.unlink()
    picks = [clusters.page_cluster(root, "pool", "lead", f"job {i}")["records"][0]["to"] for i in range(3)]
    assert sorted(picks) == ["dev", "ops", "qa"]  # the rest in turn, fewest unread first


def test_a_member_at_its_limit_is_skipped_and_the_rest_still_get_the_page(tmp_path: Path):
    (tmp_path / pager.CONFIG_NAME).write_text(BASE.replace("# team\n", "[timing]\ndepth_limit = 1\n"),
                                              encoding="utf-8")
    clusters.create(tmp_path, "c", members=["qa", "dev"])
    pager.page(tmp_path, "qa", "lead", "fills qa")
    sent = clusters.page_cluster(tmp_path, "c", "lead", "x")
    assert [r["to"] for r in sent["records"]] == ["dev"] and sent["skipped"][0]["slot"] == "qa"


def test_an_empty_cluster_refuses(root: Path):
    clusters.create(root, "solo", members=["lead"])
    with pytest.raises(pager.PagerError, match="no member to page"):
        clusters.page_cluster(root, "solo", "lead", "x")


def test_each_member_is_woken_by_its_own_listener_with_its_own_card(root: Path, capsys):
    onboard.join(root, "qa", "s-qa")
    clusters.create(root, "backend", members=["qa", "dev"])
    clusters.page_cluster(root, "backend", "lead", "deploy?")
    out = io.StringIO()
    assert listen(root, "qa", "s-qa", seconds=2, out=out, poll=0.05) == 2
    assert pager.main(["--root", str(root), "wait", "qa", "--timeout", "1"]) == 0
    assert "cluster=backend/" in capsys.readouterr().out


# --- CLI, MCP, prune ---

def test_cli_cluster_commands_and_group_page(root: Path, capsys, monkeypatch):
    assert pager.main(["--root", str(root), "--json", "cluster", "create", "backend", "--members", "qa", "dev"]) == 0
    capsys.readouterr()
    assert pager.main(["--root", str(root), "cluster", "list"]) == 0
    assert capsys.readouterr().out.startswith("backend          all  qa, dev")
    assert pager.main(["--root", str(root), "--json", "page", "backend", "--from", "lead", "--body", "hi"]) == 0
    sent = json.loads(capsys.readouterr().out)
    assert sent["cluster"] == "backend" and len(sent["records"]) == 2
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-ops")
    assert pager.main(["--root", str(root), "join", "ops"]) == 0
    assert pager.main(["--root", str(root), "--json", "cluster", "join", "backend"]) == 0
    capsys.readouterr()
    assert pager.main(["--root", str(root), "--json", "cluster", "add", "backend", "nobody"]) == 1


def test_mcp_cluster_tool_and_group_page(root: Path):
    (root / "pyproject.toml").write_text('[project]\nname = "scratch"\n', encoding="utf-8")
    base = {"root": str(root)}
    assert mcp_server._tool_pager_cluster({**base, "action": "create", "name": "c", "slots": ["qa", "dev"]})["ok"]
    sent = mcp_server._tool_pager_page({**base, "to": "c", "from": "lead", "body": "hi"})
    assert sent["ok"] and len(sent["records"]) == 2
    assert mcp_server._tool_pager_cluster({**base, "action": "list"})["clusters"][0]["members"] == ["qa", "dev"]
    assert mcp_server._tool_pager_cluster({**base, "action": "bogus"})["ok"] is False


def test_prune_drops_members_that_name_no_slot(root: Path):
    (root / pager.CONFIG_NAME).write_text(BASE + '[clusters.c]\nmembers = ["qa", "gone"]\n', encoding="utf-8")
    steps = pager_prune.plan(root, scope="safe")
    assert steps["dangling"] == [{"cluster": "c", "members": ["gone"]}]
    pager_prune.apply(root, scope="safe")
    assert pager.load_config(root)["clusters"]["c"] == {"members": ["qa"], "mode": "all", "display": "c",
                                                       "dangling": []}
