"""hive-pager R101: one-command onboarding (src/hive_planner/pager_onboard.py)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from hive_planner import pager
from hive_planner import pager_onboard as onboard
from hive_planner.pager_listen import listen

REPO = Path(__file__).resolve().parents[1]
CONFIG = "# team pager\n[timing]\nack_within_s = 90\n\n[slots.lead]\ndisplay = \"Lead\"  # keep me\naliases = [\"boss\"]\n"


@pytest.fixture(autouse=True)
def _no_session_env(monkeypatch):
    for key in ("CLAUDE_CODE_SESSION_ID", "HIVE_PAGER_SESSION", "HIVE_PAGER_SLOT"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / pager.CONFIG_NAME).write_text(CONFIG, encoding="utf-8")
    return tmp_path


def _session(root: Path, slot: str):
    return pager.load_config(root)["slots"].get(slot, {}).get("session")


# --- text edit ---

def test_a_new_slot_is_appended_and_every_other_line_is_kept(root: Path):
    onboard.join(root, "qa", "s-qa")
    text = (root / pager.CONFIG_NAME).read_text(encoding="utf-8")
    assert text.startswith(CONFIG.rstrip("\n"))  # comments, layout and the other table untouched
    assert text.endswith('[slots.qa]\nsession = "s-qa"\n')
    assert _session(root, "qa") == "s-qa"


def test_an_existing_slot_gets_its_session_line_and_keeps_the_rest(root: Path):
    onboard.join(root, "lead", "s-lead")
    text = (root / pager.CONFIG_NAME).read_text(encoding="utf-8")
    assert 'display = "Lead"  # keep me' in text and _session(root, "lead") == "s-lead"
    assert pager.load_config(root)["slots"]["lead"]["aliases"] == ["boss"]


def test_crlf_files_stay_crlf():
    text = "[slots.a]\r\ndisplay = \"A\"\r\n"
    out = onboard.set_session_text(text, "a", "s1")
    assert out == "[slots.a]\r\nsession = \"s1\"\r\ndisplay = \"A\"\r\n"
    assert onboard.set_session_text(out, "a", None) == text


def test_a_missing_config_is_created(tmp_path: Path):
    onboard.join(tmp_path, "solo", "s1")
    assert (tmp_path / pager.CONFIG_NAME).read_text(encoding="utf-8") == '[slots.solo]\nsession = "s1"\n'


# --- join rules ---

def test_join_twice_is_a_no_op(root: Path):
    onboard.join(root, "qa", "s1")
    before = (root / pager.CONFIG_NAME).read_bytes()
    assert onboard.join(root, "qa", "s1")["unchanged"] is True
    assert (root / pager.CONFIG_NAME).read_bytes() == before


def test_another_chats_slot_is_refused_without_force_and_taken_with_it(root: Path):
    onboard.join(root, "qa", "s1")
    with pytest.raises(pager.PagerError, match="bound to another chat"):
        onboard.join(root, "qa", "s2")
    onboard.join(root, "qa", "s2", force=True)
    assert _session(root, "qa") == "s2"


def test_a_chat_holds_one_slot_and_force_moves_it(root: Path):
    onboard.join(root, "qa", "s1")
    with pytest.raises(pager.PagerError, match="already slot 'qa'"):
        onboard.join(root, "dev", "s1")
    result = onboard.join(root, "dev", "s1", force=True)
    assert result["moved_from"] == ["qa"] and _session(root, "qa") is None and _session(root, "dev") == "s1"


@pytest.mark.parametrize("name, match", [("boss", "alias of slot 'lead'"), ("operator", "reserved"),
                                         ("Bad Name", "must match")])
def test_aliases_reserved_and_bad_names_are_refused(root: Path, name: str, match: str):
    with pytest.raises(pager.PagerError, match=match):
        onboard.join(root, name, "s1")


def test_leave_removes_the_binding_and_keeps_the_slot(root: Path):
    onboard.join(root, "qa", "s1")
    assert onboard.leave(root, "s1") == ["qa"]
    assert "qa" in pager.load_config(root)["slots"] and _session(root, "qa") is None
    assert onboard.leave(root, "s1") == []


def test_the_session_comes_from_claude_code_and_unsafe_ids_are_refused(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "7db3c14d-5186-4af4-aca0-0d6302dd8f71")
    assert onboard.current_session() == "7db3c14d-5186-4af4-aca0-0d6302dd8f71"
    assert onboard.current_session("given-1") == "given-1"
    with pytest.raises(pager.PagerError, match="characters"):
        onboard.current_session('x" injected')
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    with pytest.raises(pager.PagerError, match="no session id"):
        onboard.current_session()


def test_a_joined_chat_is_woken_by_the_listener(root: Path):
    onboard.join(root, "qa", "s-qa")
    rec = pager.page(root, "qa", "lead", "hello")
    out = io.StringIO()
    assert listen(root, "qa", "s-qa", seconds=2, out=out, poll=0.05) == 2
    assert f"id={rec['id']}" in out.getvalue()


# --- hooks ---

def test_install_hooks_adds_three_once_and_keeps_other_settings(tmp_path: Path):
    path = onboard.settings_path(tmp_path)
    path.parent.mkdir()
    path.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
    first = onboard.install_hooks(tmp_path)
    assert first["added"] == ["Stop", "SessionStart", "UserPromptSubmit"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["permissions"] == {"allow": ["Bash(ls)"]}
    stop = data["hooks"]["Stop"][0]["hooks"][0]
    assert stop["asyncRewake"] is True and stop["args"][-1] == onboard.HOOK_HINT
    assert onboard.install_hooks(tmp_path)["added"] == []
    assert onboard.hooks_installed(tmp_path)


def test_install_hooks_keeps_hooks_registered_by_hand(tmp_path: Path):
    """The hand-made form (slot agent06) counts as installed: nothing is duplicated."""
    path = onboard.settings_path(tmp_path)
    path.parent.mkdir()
    hand = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "py",
                                           "args": ["-3.11", "x/scripts/pager_listen_hook.py", "agent06"]}]}],
                      "SessionStart": [{"hooks": [{"type": "command", "command": "py",
                                                   "args": ["x/scripts/pager_session_hook.py", "session-start", "a"]}]}]}}
    path.write_text(json.dumps(hand), encoding="utf-8")
    result = onboard.install_hooks(tmp_path)
    assert result["kept"] == ["Stop", "SessionStart"] and result["added"] == ["UserPromptSubmit"]


def test_install_hooks_refuses_a_broken_settings_file(tmp_path: Path):
    path = onboard.settings_path(tmp_path)
    path.parent.mkdir()
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(pager.PagerError, match="fix it by hand"):
        onboard.install_hooks(tmp_path)
    assert path.read_text(encoding="utf-8") == "{not json"


def test_the_auto_hint_hook_stays_silent_for_a_chat_that_has_not_joined(root: Path):
    """The installed hooks name slot `auto`; an unbound chat gets exit 0 and no output from both scripts."""
    env = {"HIVE_PAGER_ROOT": str(root), "PATH": "", "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")}
    stdin = json.dumps({"session_id": "never-joined"})
    for script, args in (("pager_listen_hook.py", ["auto", "0.2"]), ("pager_session_hook.py", ["turn", "auto"])):
        done = subprocess.run([sys.executable, str(REPO / "scripts" / script), *args], input=stdin, env=env,
                              capture_output=True, text=True, timeout=30)
        assert (done.returncode, done.stdout, done.stderr) == (0, "", ""), script


# --- CLI ---

def test_cli_join_prints_the_binding_the_hook_state_and_the_brief(root: Path, capsys, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-cli")
    assert pager.main(["--root", str(root), "join", "qa"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("joined: slot qa is this chat") and "hooks are not installed" in out
    assert "hive-pager runtime brief for slot qa" in out
    assert pager.main(["--root", str(root), "--json", "join", "qa"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["unchanged"] is True and got["hooks"] is False
    assert pager.main(["--root", str(root), "--json", "leave"]) == 0
    assert json.loads(capsys.readouterr().out)["left"] == ["qa"]


def test_module_entry_point_refuses_cleanly_without_a_traceback(root: Path):
    """`python -m hive_planner.pager` must map an onboarding refusal to exit 1, not a traceback (one PagerError)."""
    import os
    onboard.join(root, "qa", "s1")
    env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "s2", "PYTHONPATH": str(REPO / "src")}
    env.pop("HIVE_PAGER_SLOT", None)
    done = subprocess.run([sys.executable, "-m", "hive_planner.pager", "--root", str(root), "join", "qa"],
                          env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 1 and "Traceback" not in done.stderr
    assert "bound to another chat" in done.stdout + done.stderr


def test_join_itself_refuses_a_session_id_that_could_add_config_lines(tmp_path):
    """Review: the check sits where the id is written, so a caller that skips current_session cannot inject."""
    (tmp_path / pager.CONFIG_NAME).write_text("[slots.a]\n", encoding="utf-8")
    before = (tmp_path / pager.CONFIG_NAME).read_bytes()
    evil = 'x"\n[slots.evil]\nwake = "calc.exe'
    with pytest.raises(pager.PagerError, match="cannot hold"):
        onboard.join(tmp_path, "a", evil)
    assert (tmp_path / pager.CONFIG_NAME).read_bytes() == before


def test_a_config_write_waits_out_a_reader_holding_the_file(tmp_path, monkeypatch):
    """Review: Windows refuses os.replace while a reader holds the config; the panel, listeners and the daemon
    read it all the time, so a Settings save failed now and then. It now waits briefly, and if the file stays
    held it refuses cleanly with nothing changed and no temp file left."""
    import os as os_mod

    (tmp_path / pager.CONFIG_NAME).write_text("[slots.a]\n", encoding="utf-8")
    real = os_mod.replace
    calls = {"n": 0}

    def busy_twice(src, dst):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(5, "Access is denied")
        return real(src, dst)

    monkeypatch.setattr(onboard.os, "replace", busy_twice)
    onboard.set_options(tmp_path, "onboard", {"self_join": "auto"})
    assert pager.load_config(tmp_path)["onboard"]["self_join"] == "auto" and calls["n"] == 3

    before = (tmp_path / pager.CONFIG_NAME).read_bytes()
    monkeypatch.setattr(onboard.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError(5, "denied")))
    monkeypatch.setattr(onboard.time, "sleep", lambda s: None)
    with pytest.raises(pager.PagerError, match="held open"):
        onboard.set_options(tmp_path, "onboard", {"self_join": "off"})
    assert (tmp_path / pager.CONFIG_NAME).read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


def test_join_without_a_session_id_says_so(root: Path):
    """An MCP server or shell with no chat id: the refusal names the missing id, not odd characters."""
    for missing in ("", "   "):
        with pytest.raises(pager.PagerError, match="no chat session id"):
            onboard.join(root, "dev", missing)


def test_editing_a_hand_written_config_keeps_the_next_sections_comment_and_reads_quoted_names(tmp_path: Path):
    """A removed table takes only itself: the comment above the next header stays. [slots."b"] is slot b."""
    text = '[slots.a]\ndisplay = "A"\n\n# note about b\n[slots."b"]\n\n# note about timing\n[timing]\nhop_limit = 9\n'
    assert onboard.remove_table_text(text, "b") == (
        '[slots.a]\ndisplay = "A"\n\n# note about b\n\n# note about timing\n[timing]\nhop_limit = 9\n')
    assert "# note about b" in onboard.remove_table_text(text, "a")
    (tmp_path / pager.CONFIG_NAME).write_text(text, encoding="utf-8")
    assert onboard.join(tmp_path, "b", "sess-b")["created"] is False
    assert pager.load_config(tmp_path)["slots"]["b"]["session"] == "sess-b"


def test_a_config_saved_with_a_byte_order_mark_loads_and_edits(tmp_path: Path):
    """Notepad adds one. Other encodings are refused with what to do, never a traceback."""
    path = tmp_path / pager.CONFIG_NAME
    path.write_text("# café\n[slots.a]\n", encoding="utf-8-sig")
    assert "a" in pager.load_config(tmp_path)["slots"]
    onboard.join(tmp_path, "a", "sess-a")
    assert pager.load_config(tmp_path)["slots"]["a"]["session"] == "sess-a"
    assert "# café" in path.read_text(encoding="utf-8")
    path.write_text("# café\n[slots.a]\n", encoding="utf-16")
    with pytest.raises(pager.PagerError, match="save it as UTF-8"):
        pager.load_config(tmp_path)


@pytest.mark.parametrize("from_project_var", [False, True])
def test_the_installed_hooks_serve_the_repo_the_chat_is_in(root: Path, tmp_path_factory, from_project_var: bool):
    """`join` installs this checkout's scripts into other repos: they must use that repo's store, found from the
    project folder or the working folder, never the folder the script sits in."""
    import os

    onboard.join(root, "worker", "s-elsewhere")
    pager.page(root, "worker", "operator", "wake up")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HIVE_PAGER", "CLAUDE_"))}
    cwd = root
    if from_project_var:  # the chat has changed folder: only the project folder still names the repo
        env["CLAUDE_PROJECT_DIR"], cwd = str(root), tmp_path_factory.mktemp("elsewhere")
    env_file = tmp_path_factory.mktemp("env") / "env.sh"
    env["CLAUDE_ENV_FILE"] = str(env_file)
    payload = json.dumps({"session_id": "s-elsewhere", "source": "startup"})

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(onboard.scripts_dir() / args[0]), *args[1:]], input=payload,
                              cwd=cwd, env=env, capture_output=True, text=True, timeout=60)

    assert run("pager_session_hook.py", "session-start", "auto").returncode == 0
    assert "export HIVE_PAGER_SLOT=worker" in env_file.read_text(encoding="utf-8")
    woke = run("pager_listen_hook.py", "auto", "5")
    assert woke.returncode == 2 and "PAGE worker" in woke.stderr


def test_a_bracket_or_hash_inside_a_value_does_not_swallow_the_lines_after_it():
    text = '[nests.other]\nroot = "D:/work[#1"\n# keep me\n\n[slots.dev]\n'
    out = onboard.set_key_text(text, "nests", "other", "root", onboard.toml_str("D:/new"))
    assert "# keep me" in out and 'root = "D:/new"' in out


def test_prune_refuses_an_idle_limit_below_one(tmp_path: Path):
    from hive_planner import pager_prune

    (tmp_path / pager.CONFIG_NAME).write_text("[slots.dev]\n", encoding="utf-8")
    for days in (-1, 0):
        with pytest.raises(pager.PagerError, match="positive"):
            pager_prune.plan(tmp_path, idle_days=days)


def test_install_hooks_refuses_when_the_scripts_are_not_there(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(onboard, "scripts_dir", lambda: tmp_path / "nowhere")
    with pytest.raises(pager.PagerError, match="hook scripts not found"):
        onboard.install_hooks(tmp_path)
    assert not onboard.settings_path(tmp_path).exists()
