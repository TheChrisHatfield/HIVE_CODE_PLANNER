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
        clusters.leave(root, "backend", "no-slot")


def test_cluster_join_from_a_chat_not_on_the_pager_does_both(root: Path):
    result = clusters.join(root, "backend", "new-chat")
    slot = pager.agent_id("new-chat")
    assert result["slot"] == slot and result["joined_pager"] is True and result["members"] == [slot]
    assert pager.load_config(root)["slots"][slot]["session"] == "new-chat"
    assert "joined_pager" not in clusters.join(root, "frontend", "new-chat")  # already on it


def test_cluster_create_does_not_add_or_onboard_the_caller(root: Path):
    before = set(pager.load_config(root)["slots"])
    assert clusters.create(root, "backend")["members"] == []
    assert set(pager.load_config(root)["slots"]) == before


@pytest.mark.parametrize("name, why", [("Bad Name", "not allowed"), ("qa", "already used by slot")])
def test_a_bad_cluster_name_joins_nothing(root: Path, name: str, why: str):
    before = set(pager.load_config(root)["slots"])
    with pytest.raises(pager.PagerError, match=why):
        clusters.join(root, name, "new-chat")
    assert set(pager.load_config(root)["slots"]) == before


def test_a_refused_sealed_join_says_the_pager_join_happened(root: Path):
    clusters.create(root, "vault", members=["qa"], silo=True)
    with pytest.raises(pager.PagerError, match="permission needed.*did join the pager"):
        clusters.join(root, "vault", "new-chat")
    assert clusters.join(root, "vault", "new-chat", operator_confirm=True)["slot"] == pager.agent_id("new-chat")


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
    # one slot as a plain string is that slot, not its letters
    assert mcp_server._tool_pager_cluster({**base, "action": "remove", "name": "c", "slots": "dev"})["ok"]
    assert mcp_server._tool_pager_cluster({**base, "action": "list"})["clusters"][0]["members"] == ["qa"]


def test_prune_drops_members_that_name_no_slot(root: Path):
    (root / pager.CONFIG_NAME).write_text(BASE + '[clusters.c]\nmembers = ["qa", "gone"]\n', encoding="utf-8")
    steps = pager_prune.plan(root, scope="safe")
    assert steps["dangling"] == [{"cluster": "c", "members": ["gone"]}]
    pager_prune.apply(root, scope="safe")
    cluster = pager.load_config(root)["clusters"]["c"]
    assert cluster["members"] == ["qa"] and cluster["dangling"] == []


# --- R107: silos, gateways, cluster-to-cluster, nesting ---

HIVE = BASE + "[slots.ui]\n[slots.web]\n[slots.solo]\n"


@pytest.fixture
def hive(tmp_path: Path) -> Path:
    """backend (silo, gateway qa) = qa, dev; frontend (silo, gateway ui) = ui, web; solo is in no cluster."""
    (tmp_path / pager.CONFIG_NAME).write_text(HIVE, encoding="utf-8")
    clusters.create(tmp_path, "backend", members=["qa", "dev"], silo=True, gateway="qa")
    clusters.create(tmp_path, "frontend", members=["ui", "web"], silo=True, gateway="ui")
    return tmp_path


def test_a_silo_member_pages_inside_but_not_a_single_slot_outside(hive: Path):
    assert pager.page(hive, "dev", "qa", "inside")["to"] == "dev"
    with pytest.raises(pager.PagerError, match="sealed in silo frontend"):
        pager.page(hive, "ui", "qa", "across")
    with pytest.raises(pager.PagerError, match="sealed in silo backend and 'solo' is outside"):
        pager.page(hive, "solo", "qa", "out")


def test_an_outsider_cannot_page_a_sealed_member_directly_only_the_cluster(hive: Path):
    with pytest.raises(pager.PagerError, match="page that cluster as a whole"):
        pager.page(hive, "dev", "solo", "hi")
    sent = clusters.page_cluster(hive, "backend", "solo", "hi")
    assert [r["to"] for r in sent["records"]] == ["qa"]  # the gateway takes outside pages


def test_a_reply_to_a_received_page_crosses_the_wall(hive: Path):
    sent = clusters.page_cluster(hive, "backend", "solo", "question")
    reply = pager.page(hive, "solo", "qa", "answer", reply_to=sent["records"][0]["id"])
    assert reply["to"] == "solo"
    with pytest.raises(pager.PagerError, match="sealed"):  # reply_to cannot be used to reach someone else
        pager.page(hive, "web", "qa", "sneak", reply_to=sent["records"][0]["id"])


def test_the_operator_always_passes(hive: Path):
    assert pager.page(hive, "qa", "operator", "report")["to"] == "qa"


def test_inside_a_cluster_the_gateway_is_skipped_and_every_member_is_paged(hive: Path):
    sent = clusters.page_cluster(hive, "backend", "dev", "team note")
    assert [r["to"] for r in sent["records"]] == ["qa"]  # the only other member
    clusters.add(hive, "backend", ["ops"], operator_confirm=True)
    assert sorted(r["to"] for r in clusters.page_cluster(hive, "backend", "dev", "x")["records"]) == ["ops", "qa"]


def test_cluster_to_cluster_goes_gateway_to_gateway_and_the_card_answers_as_a_cluster(hive: Path, capsys):
    clusters.open_gate(hive, "backend", "frontend", operator_confirm=True)  # R117; the answer needs no gate
    sent = clusters.page_cluster(hive, "frontend", "dev", "need an API", as_cluster="backend")
    rec = sent["records"][0]
    assert rec["to"] == "ui" and rec["from_cluster"] == "backend" and rec["cluster"].startswith("frontend/")
    assert pager.main(["--root", str(hive), "wait", "ui", "--timeout", "1"]) == 0
    card = capsys.readouterr().out
    assert "from_cluster=backend" in card
    assert f"page backend --from ui --as frontend --reply-to {rec['id']}" in card
    back = clusters.page_cluster(hive, "backend", "ui", "here it is", as_cluster="frontend", reply_to=rec["id"])
    assert [r["to"] for r in back["records"]] == ["qa"] and back["records"][0]["thread"] == rec["thread"]


def test_sending_as_a_cluster_you_are_not_in_is_refused(hive: Path):
    with pytest.raises(pager.PagerError, match="not inside cluster 'frontend'"):
        clusters.page_cluster(hive, "backend", "solo", "x", as_cluster="frontend")
    with pytest.raises(pager.PagerError, match="without --as"):
        clusters.page_cluster(hive, "backend", "dev", "x", as_cluster="backend")


def test_nested_clusters_route_through_each_childs_gateway(hive: Path):
    clusters.create(hive, "hive", members=["backend", "frontend", "lead"])
    assert pager.load_config(hive)["clusters"]["hive"]["expanded"] == ["dev", "lead", "qa", "ui", "web"]
    sent = clusters.page_cluster(hive, "hive", "solo", "all hands")
    assert sorted(r["to"] for r in sent["records"]) == ["lead", "qa", "ui"]
    clusters.configure(hive, "hive", silo=True, operator_confirm=True)
    assert pager.page(hive, "web", "qa", "sibling inside the parent silo")["to"] == "web"  # share silo hive


def test_a_cluster_cycle_is_refused(hive: Path):
    clusters.create(hive, "outer", members=["backend"])
    with pytest.raises(pager.PagerError, match="cluster cycle"):
        clusters.add(hive, "backend", ["outer"])
    with pytest.raises(pager.PagerError, match="not a slot or another cluster"):
        clusters.add(hive, "backend", ["backend"])


def test_gateway_must_be_inside_and_a_lost_gateway_is_pruned(hive: Path):
    with pytest.raises(pager.PagerError, match="not a slot inside"):
        clusters.configure(hive, "backend", gateway="ui")
    clusters.remove(hive, "backend", ["qa"], operator_confirm=True)  # the gateway left the cluster
    cluster = pager.load_config(hive)["clusters"]["backend"]
    assert cluster["gateway"] is None and cluster["dangling"] == ["gateway:qa"]
    pager_prune.apply(hive, scope="safe")
    assert "gateway" not in _text(hive).split("[clusters.backend]")[1].split("[")[0]


def test_deleting_a_child_leaves_it_dangling_in_the_parent_until_prune(hive: Path):
    clusters.create(hive, "hive", members=["backend", "frontend"])
    clusters.delete(hive, "frontend", operator_confirm=True)
    assert pager.load_config(hive)["clusters"]["hive"]["dangling"] == ["frontend"]
    pager_prune.apply(hive, scope="safe")
    hive_cluster = pager.load_config(hive)["clusters"]["hive"]
    assert hive_cluster["children"] == ["backend"] and hive_cluster["dangling"] == []


def test_roster_shows_silos_and_cli_set(hive: Path, capsys):
    rows = {r["slot"]: r for r in onboard.roster(hive)}
    assert rows["qa"]["silos"] == ["backend"] and rows["solo"]["silos"] == []
    assert pager.main(["--root", str(hive), "--json", "cluster", "set", "backend", "--silo", "off", "--no-gateway",
                       "--operator-confirm"]) == 0
    capsys.readouterr()
    assert pager.main(["--root", str(hive), "cluster", "list"]) == 0
    out = capsys.readouterr().out
    assert "backend          all  qa, dev\n" in out and "frontend         all  ui, web silo gateway=ui" in out
    assert pager.main(["--root", str(hive), "--json", "page", "solo", "--from", "qa", "--body", "x", "--as",
                       "backend"]) == 1


def _hop_repo(tmp_path):
    from hive_planner import pager_clusters as clusters

    (tmp_path / pager.CONFIG_NAME).write_text(
        "[timing]\nhop_limit = 3\n[slots.a]\n[slots.b]\n[slots.c]\n[slots.d]\n", encoding="utf-8")
    clusters.create(tmp_path, "crew", members=["b", "c", "d"])
    first = pager.page(tmp_path, "b", "a", "one")
    second = pager.page(tmp_path, "a", "b", "two", reply_to=first["id"])
    return clusters, first, second


def _escalations(root):
    records, _ = pager.read_slot(pager.slot_mailbox(root, pager.OPERATOR_SLOT))
    return sum(1 for r in records if r["kind"] == "escalation")


def test_a_group_send_on_the_last_allowed_hop_reaches_every_member(tmp_path):
    """Review: one group send is one hop (R106); its later copies must not count the first copy as a hop."""
    clusters, first, _ = _hop_repo(tmp_path)
    out = clusters.page_cluster(tmp_path, "crew", "a", "to all", thread=first["thread"])
    assert sorted(r["to"] for r in out["records"]) == ["b", "c", "d"] and not out["skipped"]
    assert _escalations(tmp_path) == 0


def test_a_group_send_past_the_hop_limit_escalates_once(tmp_path):
    """Review: refused once for the whole send, with one escalation, not one per member."""
    clusters, first, second = _hop_repo(tmp_path)
    pager.page(tmp_path, "b", "a", "three", reply_to=second["id"])
    with pytest.raises(pager.PagerError, match="hop limit"):
        clusters.page_cluster(tmp_path, "crew", "a", "to all", thread=first["thread"])
    assert _escalations(tmp_path) == 1


def test_retarget_does_not_move_a_page_through_a_silo_wall(hive: Path):
    """R107: a moved page keeps its sender, and a reply to it crosses any wall, so the move must not."""
    first = pager.page(hive, "solo", "solo", "first")
    held = pager.page(hive, "solo", "solo", "later", after=first["id"])
    assert held["status"] == "queued"
    with pytest.raises(pager.PagerError, match=f"cannot retarget {held['id']} to dev: .*sealed in silo backend"):
        pager.retarget(hive, held["id"], "dev")
    inside_first = pager.page(hive, "dev", "qa", "first")
    inside = pager.page(hive, "dev", "qa", "later", after=inside_first["id"])
    assert pager.retarget(hive, inside["id"], "qa")["to"] == "qa"  # inside one silo it still moves


def test_a_chat_cannot_join_a_sealed_cluster_by_itself(hive: Path):
    """R107, R115: a seal any agent could step through would seal nothing; the user permits each change."""
    from hive_planner import pager_onboard

    pager_onboard.join(hive, "solo", "s-solo")
    with pytest.raises(pager.PagerError, match="permission needed.*sealed cluster 'backend'"):
        clusters.join(hive, "backend", "s-solo")
    clusters.create(hive, "inner", members=["web"], operator_confirm=True)  # web is already sealed
    clusters.create(hive, "outer", members=["inner"], silo=True)
    with pytest.raises(pager.PagerError, match="permission needed.*sealed cluster 'outer'"):  # nested inside a silo is sealed too
        clusters.join(hive, "inner", "s-solo")
    assert clusters.join(hive, "open-room", "s-solo")["members"] == ["solo"]  # an open cluster still takes it
    clusters.add(hive, "backend", ["solo"], operator_confirm=True)  # with the user's permission (R115)
    assert "solo" in pager.load_config(hive)["clusters"]["backend"]["expanded"]


def test_a_create_refused_for_its_gateway_leaves_no_cluster_behind(hive: Path):
    before = (hive / pager.CONFIG_NAME).read_bytes()
    with pytest.raises(pager.PagerError, match="not a slot inside cluster 'team'"):
        clusters.create(hive, "team", members=["solo"], gateway="web")
    assert (hive / pager.CONFIG_NAME).read_bytes() == before
    assert clusters.create(hive, "team", members=["solo"], gateway="solo")["gateway"] == "solo"


# --- R115: opening or entering a seal needs the user's permission ---

@pytest.fixture
def sealed(root: Path) -> Path:
    clusters.create(root, "core", members=["lead", "qa"], silo=True)
    return root


SEAL_BREAKERS = {
    "unseal": lambda root, **ok: clusters.configure(root, "core", silo=False, **ok),
    "delete": lambda root, **ok: clusters.delete(root, "core", **ok),
    "add": lambda root, **ok: clusters.add(root, "core", ["dev"], **ok),
    "remove": lambda root, **ok: clusters.remove(root, "core", ["qa"], **ok),
    "open cluster around a sealed agent": lambda root, **ok: clusters.create(root, "door", members=["qa"], **ok),
    "second seal around a sealed agent": lambda root, **ok: clusters.create(
        root, "side", members=["qa", "dev"], silo=True, **ok),
}


@pytest.mark.parametrize("how", sorted(SEAL_BREAKERS))
def test_loosening_a_seal_is_refused_until_the_user_permits(sealed: Path, how: str):
    before = _text(sealed)
    with pytest.raises(pager.PagerError, match="permission needed"):
        SEAL_BREAKERS[how](sealed)
    assert _text(sealed) == before
    SEAL_BREAKERS[how](sealed, operator_confirm=True)
    assert _text(sealed) != before
    assert '"event": "seal_change_permitted"' in pager.store_paths(sealed)["pager_log"].read_text(encoding="utf-8")


def test_changes_that_leave_seals_alone_need_no_permission(sealed: Path):
    clusters.create(sealed, "pair", members=["dev", "ops"])
    clusters.configure(sealed, "core", mode="any", gateway="lead")
    clusters.create(sealed, "other", members=["dev"], silo=True)
    clusters.configure(sealed, "pair", mode="any")
    clusters.delete(sealed, "pair")


def test_a_chat_needs_permission_to_join_or_leave_a_sealed_cluster(sealed: Path):
    onboard.join(sealed, "dev", "sess-dev")
    with pytest.raises(pager.PagerError, match="permission needed"):
        clusters.join(sealed, "core", "sess-dev")
    clusters.join(sealed, "core", "sess-dev", operator_confirm=True)
    with pytest.raises(pager.PagerError, match="permission needed"):
        clusters.leave(sealed, "core", "sess-dev")
    clusters.leave(sealed, "core", "sess-dev", operator_confirm=True)
    assert "dev" not in pager.load_config(sealed)["clusters"]["core"]["members"]


def test_the_cli_and_mcp_carry_the_permission(sealed: Path, capsys):
    argv = ["--root", str(sealed), "cluster", "set", "core", "--silo", "off"]
    assert pager.main(argv) != 0
    assert "tell the user" in capsys.readouterr().err
    call = {"action": "add", "name": "core", "slots": ["dev"], "root": str(sealed)}
    refused = mcp_server._tool_pager_cluster({**call, "operator_confirm": "false"})
    assert "permission needed" in json.dumps(refused)
    assert "dev" not in pager.load_config(sealed)["clusters"]["core"]["members"]
    mcp_server._tool_pager_cluster({**call, "operator_confirm": True})
    assert "dev" in pager.load_config(sealed)["clusters"]["core"]["members"]
    assert pager.main([*argv, "--operator-confirm"]) == 0
    assert pager.load_config(sealed)["clusters"]["core"]["silo"] is False


def test_an_outside_agent_cannot_make_its_own_door_into_a_seal(sealed: Path):
    """R115: paging a cluster is always allowed, so a new cluster around a sealed agent would skip the seal."""
    clusters.create(sealed, "room", members=["dev"])
    with pytest.raises(pager.PagerError, match="reach 'qa' through cluster 'room'"):
        clusters.add(sealed, "room", ["qa"])
    clusters.create(sealed, "wrapper", members=["core"])  # the whole sealed cluster is still reached its own way


def test_a_sealed_agent_as_nest_gateway_needs_permission(sealed: Path):
    """R115: other repos can page a Nest gateway directly, past the seal."""
    from hive_planner import pager_nests

    with pytest.raises(pager.PagerError, match="lets other repos page sealed agent 'qa'"):
        pager_nests.configure(sealed, gateway="qa")
    assert pager.load_config(sealed)["nest"]["gateway"] is None
    pager_nests.configure(sealed, gateway="core")  # a whole cluster keeps its seal
    pager_nests.configure(sealed, gateway="dev")  # an agent that is not sealed
    pager_nests.configure(sealed, gateway="qa", operator_confirm=True)
    pager_nests.configure(sealed, gateway="qa")  # unchanged: nothing new is opened


def test_absurdly_deep_nesting_is_refused_not_crashed():
    clusters_table = {f"k{i}": {"members": [f"k{i + 1}"]} for i in range(1500)}
    clusters_table["k1500"] = {"members": ["a"]}
    with pytest.raises(pager.PagerError, match="nested more than"):
        pager.parse_config({"slots": {"a": {}}, "clusters": clusters_table})


# --- R117: a seal is closed outward too, until the user opens a gate ---

def test_a_sealed_agent_cannot_get_out_through_a_new_cluster(sealed: Path):
    clusters.create(sealed, "out", members=["dev"])  # making clusters still needs nobody's approval
    with pytest.raises(pager.PagerError, match="ask the user to open a gate"):
        clusters.page_cluster(sealed, "out", "qa", "x")
    clusters.create(sealed, "walled", members=["ops"], silo=True)  # sealing the outsider is not a way out either
    with pytest.raises(pager.PagerError, match="ask the user to open a gate"):
        clusters.page_cluster(sealed, "walled", "qa", "x")


def test_opening_a_gate_needs_permission_and_closing_does_not(sealed: Path):
    clusters.create(sealed, "out", members=["dev"])
    with pytest.raises(pager.PagerError, match="permission needed: this opens a gate from sealed cluster 'core'"):
        clusters.open_gate(sealed, "core", "out")
    clusters.open_gate(sealed, "core", "out", operator_confirm=True)
    for body in ("one", "two"):  # open means open: no approval per message
        assert [r["to"] for r in clusters.page_cluster(sealed, "out", "qa", body)["records"]] == ["dev"]
    with pytest.raises(pager.PagerError, match="adds agents to 'out'"):
        clusters.add(sealed, "out", ["ops"])
    clusters.remove(sealed, "out", ["dev"])
    clusters.close_gate(sealed, "core", "out")
    clusters.add(sealed, "out", ["ops"])  # no gate leads there now
    with pytest.raises(pager.PagerError, match="ask the user to open a gate"):
        clusters.page_cluster(sealed, "out", "qa", "x")


def test_a_sealed_agent_may_answer_whoever_paged_it_and_page_its_own(sealed: Path):
    clusters.create(sealed, "out", members=["dev"])
    clusters.page_cluster(sealed, "core", "lead", "inside is always fine")
    asked = clusters.page_cluster(sealed, "core", "dev", "question", as_cluster="out")
    to_qa = next(r for r in asked["records"] if r["to"] == "qa")
    assert clusters.page_cluster(sealed, "out", "qa", "answer", as_cluster="core",
                                 reply_to=to_qa["id"])["records"][0]["to"] == "dev"
    with pytest.raises(pager.PagerError, match="ask the user to open a gate"):
        clusters.page_cluster(sealed, "out", "qa", "a new message")


def test_the_gate_commands_work_from_the_cli_and_mcp(sealed: Path, capsys):
    clusters.create(sealed, "out", members=["dev"])
    base = ["--root", str(sealed), "cluster"]
    assert pager.main([*base, "open", "core", "out"]) != 0
    assert pager.main([*base, "open", "core", "out", "--operator-confirm"]) == 0
    capsys.readouterr()
    assert pager.main([*base, "list"]) == 0
    assert "gates open to: out" in capsys.readouterr().out
    closed = mcp_server._tool_pager_cluster({"action": "close", "name": "core", "target": "out", "root": str(sealed)})
    assert closed["ok"] and closed["opens"] == []


def test_a_page_from_another_repo_opens_no_way_to_a_same_named_local_agent(tmp_path: Path):
    from hive_planner import pager_nests

    for name, slots in (("alpha", "[slots.qa]\n[slots.dev]\n"), ("beta", '[nest]\ngateway = "dev"\n[slots.dev]\n')):
        (tmp_path / name).mkdir()
        text = slots if name == "beta" else "[nest]\n" + slots
        (tmp_path / name / pager.CONFIG_NAME).write_text(
            text.replace("[nest]\n", "[nest]\nenabled = true\n"), encoding="utf-8")
    alpha, beta = tmp_path / "alpha", tmp_path / "beta"
    pager_nests.link(alpha, "beta", beta, both=True)
    clusters.create(alpha, "core", members=["qa"], silo=True, gateway="qa")
    clusters.create(alpha, "out", members=["dev"])
    got = pager_nests.send(beta, "alpha:core", "dev", "hi")["records"][0]
    with pytest.raises(pager.PagerError, match="ask the user to open a gate"):
        clusters.page_cluster(alpha, "out", "qa", "x", reply_to=got["id"])
