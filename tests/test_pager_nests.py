"""hive-pager R108: Nests, one per repo, paging each other (src/hive_planner/pager_nests.py)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from hive_planner import mcp_server, pager
from hive_planner import pager_clusters as clusters
from hive_planner import pager_nests as nests
from hive_planner import pager_prune
from hive_planner.pager_listen import listen

PLANNER = ('[nest]\nname = "planner"\ngateway = "core"\nenabled = true\n'
           '[slots.main]\nsession = "s-main"\n[slots.dev]\n[slots.solo]\n')
VOICE = ('[nest]\nname = "voice"\ngateway = "bots"\nenabled = true\n'
         '[slots.main]\n[slots.bot1]\nsession = "s-bot1"\n[slots.bot2]\n[slots.lone]\n')


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def two(tmp_path: Path) -> tuple[Path, Path]:
    """Two repos, linked both ways: planner (cluster core = main, dev; gateway main) and voice (bots)."""
    a, b = tmp_path / "planner-repo", tmp_path / "voice-repo"
    a.mkdir()
    b.mkdir()
    (a / pager.CONFIG_NAME).write_text(PLANNER, encoding="utf-8")
    (b / pager.CONFIG_NAME).write_text(VOICE, encoding="utf-8")
    clusters.create(a, "core", members=["main", "dev"], silo=True, gateway="main")
    clusters.create(b, "bots", members=["bot1", "bot2"], silo=True, gateway="bot1")
    nests.link(a, "voice", b, both=True)
    return a, b


def test_the_nest_name_defaults_to_the_folder(tmp_path: Path):
    repo = tmp_path / "HIVE_CODE_PLANNER"
    repo.mkdir()
    (repo / pager.CONFIG_NAME).write_text("", encoding="utf-8")
    assert nests.nest_name(repo) == "hive_code_planner"


def test_link_both_writes_each_side_and_show_reports_it(two):
    a, b = two
    assert '[nests.voice]\nroot = "' in (a / pager.CONFIG_NAME).read_text(encoding="utf-8")
    assert '[nests.planner]\nroot = "' in (b / pager.CONFIG_NAME).read_text(encoding="utf-8")
    peer = nests.show(a)["peers"][0]
    assert peer["nest"] == "voice" and peer["reachable"] and peer["name_matches"] and peer["links_back"]


def test_link_checks_the_other_nests_name_and_refuses_itself(two):
    a, b = two
    with pytest.raises(pager.PagerError, match="is called 'voice'"):
        nests.link(a, "wrong", b)
    with pytest.raises(pager.PagerError, match="itself"):
        nests.link(a, "planner", a)


def test_a_page_to_a_cluster_in_another_nest_reaches_its_gateway_and_is_noted(two):
    a, b = two
    sent = nests.send(a, "voice:bots", "dev", "need a voice line")
    rec = sent["records"][0]
    assert sent["kind"] == "cluster" and rec["to"] == "bot1" and rec["from_nest"] == "planner"
    assert pager.unread_count(b, "bot1") == 1
    assert nests._sent_by(a, rec["id"])["from"] == "dev"


def test_the_bare_nest_address_reaches_its_gateway(two):
    a, b = two
    assert nests.send(a, "voice", "dev", "hello Nest")["records"][0]["to"] == "bot1"


def test_a_single_agent_in_another_nest_is_sealed(two):
    a, b = two
    with pytest.raises(pager.PagerError, match="not single agents"):
        nests.send(a, "voice:bot2", "dev", "direct")
    with pytest.raises(pager.PagerError, match="no cluster or slot"):
        nests.send(a, "voice:nobody", "dev", "x")


def test_a_nest_that_does_not_link_back_refuses(two):
    a, b = two
    nests.unlink(b, "planner")
    with pytest.raises(pager.PagerError, match="does not take pages from 'planner'"):
        nests.send(a, "voice:bots", "dev", "x")
    with pytest.raises(pager.PagerError, match="no linked Nest 'other'"):
        nests.send(a, "other:bots", "dev", "x")


def test_a_link_back_to_another_folder_is_not_trusted(two, tmp_path: Path):
    """A Nest that names us but points at a different folder cannot be posed as."""
    a, b = two
    fake = tmp_path / "impostor"
    fake.mkdir()
    (fake / pager.CONFIG_NAME).write_text(
        f'[nest]\nname = "planner"\nenabled = true\n[slots.x]\n[nests.voice]\nroot = "{b.as_posix()}"\n', encoding="utf-8")
    with pytest.raises(pager.PagerError, match="does not take pages"):
        nests.send(fake, "voice:bots", "x", "pretending")


def test_the_answer_goes_back_to_the_sending_agent_and_wait_reply_sees_it(two, capsys):
    a, b = two
    rec = nests.send(a, "voice:bots", "dev", "question")["records"][0]
    assert pager.main(["--root", str(b), "wait", "bot1", "--timeout", "1"]) == 0
    card = capsys.readouterr().out
    assert "from_nest=planner" in card and f"page planner:dev --from bot1 --reply-to {rec['id']}" in card
    back = nests.send(b, "planner:dev", "bot1", "answer", reply_to=rec["id"])
    assert back["records"][0]["to"] == "dev" and back["records"][0]["thread"] == rec["thread"]
    assert [r["body"] for r in pager.wait_reply(a, "dev", rec["id"], 1)] == ["answer"]
    with pytest.raises(pager.PagerError, match="not single agents"):  # only the agent that asked
        nests.send(b, "planner:solo", "bot1", "sneak", reply_to=rec["id"])


def test_cluster_to_cluster_across_nests_answers_as_a_cluster(two, capsys):
    a, b = two
    rec = nests.send(a, "voice:bots", "dev", "from the core team", as_cluster="core")["records"][0]
    assert rec["from_cluster"] == "core" and rec["cluster"].startswith("bots/")
    assert pager.main(["--root", str(b), "wait", "bot1", "--timeout", "1"]) == 0
    assert f"page planner:core --from bot1 --as bots --reply-to {rec['id']}" in capsys.readouterr().out
    back = nests.send(b, "planner:core", "bot1", "from bots", as_cluster="bots", reply_to=rec["id"])
    got = back["records"][0]
    assert got["to"] == "main" and got["from_cluster"] == "bots" and got["thread"] == rec["thread"]


def test_reply_to_must_name_a_page_from_that_nest(two):
    a, b = two
    local = pager.page(a, "dev", "main", "inside")
    with pytest.raises(pager.PagerError, match="did not come from Nest 'voice'"):
        nests.send(a, "voice:bots", "main", "x", reply_to=local["id"])


def test_a_foreign_page_wakes_the_other_nests_agent(two):
    a, b = two
    nests.send(a, "voice:bots", "dev", "wake up")
    out = io.StringIO()
    assert listen(b, "bot1", "s-bot1", seconds=2, out=out, poll=0.05) == 2


def test_cli_nest_show_link_and_page(two, capsys):
    a, b = two
    assert pager.main(["--root", str(a), "nest", "show"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("nest planner  gateway=core  clusters=core") and "-> voice" in out and " ok " in out
    assert pager.main(["--root", str(a), "--json", "page", "voice:bots", "--from", "dev", "--body", "hi"]) == 0
    assert json.loads(capsys.readouterr().out)["records"][0]["to"] == "bot1"
    assert pager.main(["--root", str(a), "--json", "page", "voice", "--from", "dev", "--body", "bare"]) == 0
    assert json.loads(capsys.readouterr().out)["records"][0]["to"] == "bot1"  # a bare linked Nest's name
    assert pager.main(["--root", str(a), "--json", "page", "core", "--from", "dev", "--body", "local"]) == 0
    assert "from_nest" not in json.loads(capsys.readouterr().out)["records"][0]  # a local name stays local
    assert pager.main(["--root", str(a), "page", "voice:bots", "--from", "dev", "--body", "x", "--after",
                       "abc"]) == 1


def test_mcp_nest_tool_and_page(two):
    a, b = two
    (a / "pyproject.toml").write_text('[project]\nname = "scratch"\n', encoding="utf-8")
    assert mcp_server._tool_pager_nest({"root": str(a), "action": "show"})["nest"] == "planner"
    sent = mcp_server._tool_pager_page({"root": str(a), "to": "voice:bots", "from": "dev", "body": "hi"})
    assert sent["ok"] and sent["records"][0]["to"] == "bot1"
    bare = mcp_server._tool_pager_page({"root": str(a), "to": "voice", "from": "dev", "body": "bare"})
    assert bare["records"][0]["from_nest"] == "planner"


def test_nest_set_name_and_gateway(two):
    a, b = two
    shown = nests.configure(a, gateway="dev")
    assert shown["gateway"] == "dev"
    assert nests.configure(a, clear_gateway=True)["gateway"] is None
    with pytest.raises(pager.PagerError, match="has no gateway"):
        nests.send(b, "planner", "bot1", "x")


def test_prune_reports_unreachable_nests_and_trims_the_outbox(two):
    a, b = two
    nests.send(a, "voice:bots", "dev", "old")
    later = __import__("time").time() + 200 * 86400
    steps = pager_prune.plan(a, now=later, scope="safe")
    assert steps["outbox"] == 1 and steps["unreachable_nests"] == []
    pager_prune.apply(a, now=later, scope="safe")
    assert nests._outbox(a).read_text(encoding="utf-8") == ""
    (b / pager.CONFIG_NAME).unlink()
    assert pager_prune.plan(a, scope="safe")["unreachable_nests"] == ["voice"]


def test_the_communication_switch_must_be_on_at_both_ends(two, capsys):
    a, b = two
    assert nests.show(a)["enabled"] and nests.show(a)["peers"][0]["handshake"]
    nests.configure(b, enabled=False)
    peer = nests.show(a)["peers"][0]
    assert not peer["handshake"] and nests.handshake_gap(peer) == "switched off there"
    with pytest.raises(pager.PagerError, match="switched off"):
        nests.send(a, "voice:bots", "dev", "x")
    assert pager.main(["--root", str(b), "nest", "set", "--on"]) == 0
    capsys.readouterr()
    nests.configure(a, enabled=False)
    assert "enabled = false" in (a / pager.CONFIG_NAME).read_text(encoding="utf-8")
    with pytest.raises(pager.PagerError, match="communication is off in this repo"):
        nests.send(a, "voice:bots", "dev", "x")
    (a / "pyproject.toml").write_text('[project]\nname = "scratch"\n', encoding="utf-8")
    assert mcp_server._tool_pager_nest({"root": str(a), "action": "set", "enabled": True})["enabled"] is True
    assert nests.send(a, "voice:bots", "dev", "back on")["records"][0]["to"] == "bot1"


def test_a_local_alias_named_like_a_nest_stays_local(two):
    """Review B9: an alias is a local name, and a local name wins over a linked Nest's name."""
    a, b = two
    text = (a / pager.CONFIG_NAME).read_text(encoding="utf-8").replace(
        "[slots.solo]\n", '[slots.solo]\naliases = ["voice"]\n')
    (a / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    assert not nests.is_address(a, "voice") and nests.is_address(a, "voice:bots")


def test_linking_does_not_switch_communication_on(tmp_path: Path):
    a, b = tmp_path / "one", tmp_path / "two"
    for folder, name in ((a, "one"), (b, "two")):
        folder.mkdir()
        (folder / pager.CONFIG_NAME).write_text(f'[nest]\nname = "{name}"\n[slots.x]\n', encoding="utf-8")
    nests.link(a, "two", b, both=True)
    assert nests.show(a)["enabled"] is False
    with pytest.raises(pager.PagerError, match="off in this repo"):
        nests.send(a, "two", "x", "hi")
