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
    shown = nests.configure(a, gateway="dev", operator_confirm=True)  # dev is sealed (R115)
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


# --- R114: the person writes to another Nest from Messages --------------------------------------------------


def test_the_person_writes_to_another_nest_and_its_agent_answers_back(two):
    from hive_planner import pager_chat as chat

    a, b = two
    sent = chat.send(a, "nest:voice", "status of the bots?")
    assert sent["conv"] == "nest:voice" and [r["to"] for r in sent["records"]] == ["bot1"]  # a silo: its gateway
    mine = chat.conversation(a, "nest:voice")["messages"]
    assert [m["mine"] for m in mine] == [True] and mine[0]["receipt"] == "Delivered"
    # over there it is a page from planner's person, in the cluster chat it went to, never an alert of theirs
    there = [m for m in chat.messages(b) if m["from_nest"] == "planner"]
    assert there and all(m["conv"] == "cluster:bots" for m in there)
    assert not chat.conversation(b, "cluster:bots")["messages"][0]["mine"]
    # bot1 answers the person: allowed, the outbox proves planner's person wrote the page
    copy = next(r for r in sent["records"] if r["to"] == "bot1")
    nests.send(b, "planner:operator", "bot1", "all green", reply_to=copy["id"])
    row = next(c for c in chat.conversations(a) if c["key"] == "nest:voice")
    assert row["waiting"] == 1 and row["preview"].endswith("all green")
    # the person's next message answers bot1 directly, and settles the page it answered
    back = chat.send(a, "nest:voice", "thanks")
    assert [r["to"] for r in back["records"]] == ["bot1"] and back["records"][0]["kind"] == "reply"
    assert next(c for c in chat.conversations(a) if c["key"] == "nest:voice")["waiting"] == 0


def test_a_nest_chat_can_write_to_one_of_its_clusters_but_never_a_single_agent(two):
    from hive_planner import pager_chat as chat

    a, b = two
    opened = chat.conversation(a, "new:voice:bots")
    assert opened["key"] == "nest:voice:bots" and opened["target"] == "voice:bots" and opened["readonly"] is None
    assert chat.send(a, "new:voice:bots", "hi bots")["conv"] == "nest:voice:bots"
    with pytest.raises(pager.PagerError, match="not single agents"):
        chat.send(a, "new:voice:bot2", "psst")  # the Nest seal holds for the person too
    with pytest.raises(pager.PagerError, match="can only be answered"):
        nests.send(b, "planner:operator", "bot1", "unasked")  # only an answer may reach the person


def test_a_nest_chat_is_read_only_while_communication_is_off(two):
    from hive_planner import pager_chat as chat

    a, _ = two
    nests.configure(a, enabled=False)
    view = chat.conversation(a, "nest:voice")
    assert view["target"] is None and "Turn it on in Settings" in view["readonly"]
    with pytest.raises(pager.PagerError, match="Turn it on"):
        chat.send(a, "nest:voice", "hello?")


def test_a_page_from_the_other_nests_person_is_not_shown_as_mine(two):
    from hive_planner import pager_chat as chat

    a, b = two
    nests.send(b, "planner", pager.OPERATOR_SLOT, "from their person", trust="human", operator_confirm=True)
    rows = chat.messages(a)
    assert rows and all(m["conv"] == "cluster:core" for m in rows)
    assert not chat.conversation(a, "cluster:core")["messages"][0]["mine"]


def test_an_answer_sent_across_stays_in_the_chat_of_the_page_it_answers(two):
    """R114 review: a page from another Nest to a local cluster, and the local answer, are one conversation."""
    from hive_planner import pager_chat as chat

    a, b = two
    incoming = nests.send(b, "planner", "bot1", "need the build status", as_cluster="bots")
    nests.send(a, "voice:bot1", "main", "build is green", reply_to=incoming["records"][0]["id"])
    convs = {m["body"]: m["conv"] for m in chat.all_messages(a)}
    assert convs["need the build status"] == convs["build is green"] == "cluster:core"


def test_answering_across_a_thread_closed_over_there_starts_a_new_text(two):
    """R114 review: as in a local chat (R111), a spent thread is not answered on; the message goes as a new text
    to the Nest's gateway instead of being refused (or escalated in the other repo)."""
    from hive_planner import pager_chat as chat

    a, b = two
    sent = chat.send(a, "nest:voice", "status?")
    nests.send(b, "planner:operator", "bot1", "green", reply_to=sent["records"][0]["id"])
    pager.close_thread(b, sent["records"][0]["thread"])
    again = chat.send(a, "nest:voice", "and now?")
    assert again["records"][0]["kind"] == "page" and again["records"][0]["thread"] != sent["records"][0]["thread"]


def test_a_new_message_to_an_unlinked_nest_is_refused_plainly(two):
    from hive_planner import pager_chat as chat

    a, _ = two
    with pytest.raises(pager.PagerError, match="no linked Nest called 'typo'"):
        chat.conversation(a, "new:typo:bots")
    assert chat.conversation(a, "new:voice:")["key"] == "nest:voice"  # a stray colon is just the Nest


def test_a_nest_chat_says_when_the_other_repo_is_gone(two):
    from hive_planner import pager_chat as chat

    a, b = two
    (b / pager.CONFIG_NAME).rename(b / "moved.toml")
    view = chat.conversation(a, "nest:voice")
    assert view["target"] is None and "not reachable" in view["readonly"]


def test_a_record_the_other_store_merely_claims_is_from_here_is_not_shown(two):
    """R114 review: outgoing pages are read from the other repo's store, so only those this repo's outbox shows
    it sent appear; a forged one never shows as this repo's agent, or as you."""
    from hive_planner import pager_chat as chat

    a, b = two
    chat.send(a, "nest:voice", "real one")
    pager.page(b, "bot1", pager.OPERATOR_SLOT, "forged", from_nest="planner", cluster="bots/x",
               trust="human", operator_confirm=True)
    bodies = [m["body"] for m in chat.conversation(a, "nest:voice")["messages"]]
    assert bodies == ["real one"]


def test_a_repo_in_a_folder_with_an_emoji_can_be_linked(tmp_path: Path):
    """Review: values reach the config as TOML strings (pager_onboard.toml_str); json.dumps's surrogate pairs for
    an emoji are not valid TOML, so such a folder could never be linked."""
    a, b = tmp_path / "plain", tmp_path / "voice-\U0001F680-repo"
    for root, name in ((a, "planner"), (b, "voice")):
        root.mkdir()
        (root / pager.CONFIG_NAME).write_text(f'[nest]\nname = "{name}"\nenabled = true\n[slots.x]\n',
                                              encoding="utf-8")
    nests.link(a, "voice", b, both=True)
    assert pager.load_config(a)["nests"]["voice"]["root"] == b.as_posix()
    assert nests.show(a)["peers"][0]["handshake"]


def test_link_refuses_a_blank_folder_and_reads_a_relative_one_from_this_repo(two, tmp_path: Path, monkeypatch):
    """Review: Path("") is the working folder, so a blank folder (an MCP call without one) linked, and with
    --both wrote into, whatever repo the process ran in."""
    a, b = two
    nests.unlink(a, "voice")
    monkeypatch.chdir(b)  # the process runs inside the voice repo
    with pytest.raises(pager.PagerError, match="blank folder"):
        nests.link(a, "voice", "  ", both=True)
    out = nests.link(a, "voice", "../voice-repo", both=True)  # relative to planner-repo, not to the cwd
    assert out["root"] == b.resolve().as_posix()


@pytest.mark.parametrize("root", ["", "  ", "../voice-repo", "voice"])
def test_a_linked_nest_root_must_be_a_full_path(tmp_path: Path, root: str):
    """Review: a blank or relative root resolves against each reader's own working folder."""
    (tmp_path / pager.CONFIG_NAME).write_text(f'[nests.voice]\nroot = "{root}"\n', encoding="utf-8")
    with pytest.raises(pager.PagerError, match="full folder path"):
        pager.load_config(tmp_path)


def test_outbox_prune_leaves_a_held_outbox_for_next_time(two, monkeypatch):
    """Review: a reader holding the outbox (Windows) made prune_outbox raise and cut the rest of a prune short."""
    import datetime as dt

    a, _ = two
    nests.send(a, "voice", "main", "old")
    outbox = nests._outbox(a)
    before = outbox.read_bytes()
    monkeypatch.setattr(nests.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError(5, "denied")))
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    assert nests.prune_outbox(a, future) == 0
    assert outbox.read_bytes() == before and not list(outbox.parent.glob("*.tmp"))


def test_a_torn_outbox_line_that_parses_as_a_number_is_skipped(two):
    """A torn line can still be valid JSON: answering and pruning read past it instead of failing."""
    import datetime as dt

    a, _ = two
    sent = nests.send(a, "voice", "main", "hello")["records"][0]
    with open(nests._outbox(a), "a", encoding="utf-8") as fh:
        fh.write("1234\n")
    assert nests._sent_by(a, sent["id"])["from"] == "main"
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    assert nests.prune_outbox(a, future) == 1  # the real row goes; the torn line is kept, never misread


def test_damaged_bytes_in_the_outbox_spoil_only_their_own_row(two):
    import datetime as dt

    a, _ = two
    sent = nests.send(a, "voice", "main", "hello")["records"][0]
    with open(nests._outbox(a), "ab") as fh:
        fh.write(b"\xff\xfe junk\n")
    assert nests._sent_by(a, sent["id"])["from"] == "main"
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    assert nests.prune_outbox(a, future) == 1


def test_a_nest_gateway_must_name_a_cluster_or_agent_here(two):
    a, _ = two
    before = (a / pager.CONFIG_NAME).read_bytes()
    for bad in ("nobody", "operator", "Bad Name!"):
        with pytest.raises(pager.PagerError, match="is not a cluster or agent in this repo"):
            nests.configure(a, gateway=bad)
    assert (a / pager.CONFIG_NAME).read_bytes() == before
    assert nests.configure(a, gateway="core")["gateway"] == "core"
    assert nests.configure(a, gateway="dev", operator_confirm=True)["gateway"] == "dev"


def test_prune_never_takes_the_outbox_lock_for_an_orphan(tmp_path: Path):
    """Deleting a lock file that is held lets a second writer in (outside Windows)."""
    from hive_planner import pager_prune

    (tmp_path / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    with pager._slot_lock(tmp_path, nests._NEST_LOCK):
        pass
    assert pager_prune.plan(tmp_path)["orphans"] == []


def test_a_link_name_in_use_is_not_taken_over_but_a_moved_repo_relinks(tmp_path: Path):
    def repo(path: str) -> Path:
        folder = tmp_path / path
        folder.mkdir(parents=True)
        (folder / pager.CONFIG_NAME).write_text("[slots.main]\n", encoding="utf-8")
        return folder

    hub, first, second = repo("hub"), repo("x/web"), repo("y/web")
    nests.link(hub, "web", first, both=True)
    with pytest.raises(pager.PagerError, match="already has a Nest called 'web'"):
        nests.link(hub, "web", second, both=True)
    assert Path(pager.load_config(hub)["nests"]["web"]["root"]) == first.resolve()
    assert "hub" not in pager.load_config(second)["nests"]  # nothing was half written
    with pytest.raises(pager.PagerError, match="already has a Nest called 'web'"):
        nests.link(second, "hub", hub, both=True)  # the way back would take the name over too
    assert "hub" not in pager.load_config(second)["nests"]
    (first / pager.CONFIG_NAME).unlink()  # the first repo is gone
    nests.link(hub, "web", second, both=True)
    assert Path(pager.load_config(hub)["nests"]["web"]["root"]) == second.resolve()


def test_a_delivered_page_is_not_reported_as_failed_when_the_outbox_cannot_be_written(tmp_path: Path):
    for name in ("home", "away"):
        (tmp_path / name).mkdir()
        (tmp_path / name / pager.CONFIG_NAME).write_text(
            '[slots.main]\n[nest]\nenabled = true\ngateway = "main"\n', encoding="utf-8")
    home, away = tmp_path / "home", tmp_path / "away"
    nests.link(home, "away", away, both=True)
    nests._outbox(home).mkdir(parents=True)  # a folder where the file should be: every write fails
    assert len(nests.send(home, "away", "main", "hello")["records"]) == 1
    assert "nest_outbox_failed" in pager.store_paths(home)["pager_log"].read_text(encoding="utf-8")


def _two_repos(tmp_path: Path, hop_limit: int = 20) -> tuple[Path, Path]:
    for name, slot in (("alpha", "a1"), ("beta", "b1")):
        (tmp_path / name).mkdir()
        (tmp_path / name / pager.CONFIG_NAME).write_text(
            f'[timing]\nhop_limit = {hop_limit}\n[nest]\nenabled = true\ngateway = "{slot}"\n[slots.{slot}]\n',
            encoding="utf-8")
    alpha, beta = tmp_path / "alpha", tmp_path / "beta"
    nests.link(alpha, "beta", beta, both=True)
    return alpha, beta


def test_the_hop_limit_counts_a_conversation_across_both_repos(tmp_path: Path):
    alpha, beta = _two_repos(tmp_path, hop_limit=4)
    last = nests.send(alpha, "beta", "a1", "1")["records"][0]
    for turn, (root, to, sender) in enumerate([(beta, "alpha:a1", "b1"), (alpha, "beta:b1", "a1")] * 3, start=2):
        if turn > 4:
            with pytest.raises(pager.PagerError, match="hop limit"):
                nests.send(root, to, sender, str(turn), reply_to=last["id"])
            break
        last = nests.send(root, to, sender, str(turn), reply_to=last["id"])["records"][0]
    assert turn == 5  # four were taken, the fifth refused


def test_a_thread_closed_here_takes_no_more_replies_from_here(tmp_path: Path):
    alpha, beta = _two_repos(tmp_path)
    asked = nests.send(beta, "alpha", "b1", "hello")["records"][0]
    assert pager.main(["--root", str(alpha), "close", asked["thread"]]) == 0
    with pytest.raises(pager.PagerError, match="is closed"):
        nests.send(alpha, "beta:b1", "a1", "still talking", reply_to=asked["id"])


def test_the_person_can_keep_chatting_with_a_nest_that_has_no_gateway(tmp_path: Path):
    from hive_planner import pager_chat

    for name, slot in (("alpha", "a1"), ("beta", "b1")):
        (tmp_path / name).mkdir()
        (tmp_path / name / pager.CONFIG_NAME).write_text(
            f'[timing]\nhop_limit = 6\n[nest]\nenabled = true\n[slots.{slot}]\n[clusters.team]\nmembers = ["{slot}"]\n',
            encoding="utf-8")
    alpha, beta = tmp_path / "alpha", tmp_path / "beta"
    nests.link(alpha, "beta", beta, both=True)
    first = pager_chat.send(alpha, "nest:beta:team", "hello")["records"][0]
    nests.send(beta, "alpha:operator", "b1", "hi", reply_to=first["id"])
    for n in range(12):  # past one follow-up, and past the hop limit
        assert [r["to"] for r in pager_chat.send(alpha, "nest:beta", f"more {n}")["records"]] == ["b1"]


def test_a_ping_is_not_an_empty_bubble_in_messages(tmp_path: Path):
    from hive_planner import pager_chat

    (tmp_path / pager.CONFIG_NAME).write_text("[slots.a1]\n", encoding="utf-8")
    pager.page(tmp_path, "operator", "a1", "", kind="ping")
    assert [m["body"] for m in pager_chat.conversation(tmp_path, pager_chat.dm_key("a1"))["messages"]] == ["(ping)"]
