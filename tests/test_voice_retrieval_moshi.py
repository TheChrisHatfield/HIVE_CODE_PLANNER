"""R40 Moshi-turn injection: env handoff, bounded fetch, and the wrapped reference path (fixture, no moshi import)."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from hive_planner.voice_moshi_retrieval import (
    BLOCK_LABEL,
    TIMEOUT_LINE,
    RetrievalInjector,
    install,
    install_from_env,
    last_user_query,
)
from hive_planner.voice_moshi_server import moshi_child_env
from hive_planner.voice_retrieval import SOURCES_ENV, RetrievalError, collect_lines


def _docs_source(folder, name="kb"):
    return {"name": name, "kind": "docs", "target": str(folder)}


def make_fake_generator():
    """Fresh stand-in for upstream LLMReferenceGenerator (same method names, no LLM).

    A new class per test: `install` mutates the class it is given.
    """

    class FakeGenerator:
        last_prompt: str | None = None

        def process_reference_text(self, context, history):
            return f"PROMPT[{context}]Reference:", 1

        async def generate_reference_text(
            self, context, history, active_profile_id=None, llm_call_timeout=None, max_tokens=512
        ):
            # Same parameters and 4-tuple return as upstream LLMReferenceGenerator.generate_reference_text.
            processed, turns = self.process_reference_text(context, history)
            FakeGenerator.last_prompt = processed
            FakeGenerator.last_max_tokens = max_tokens
            return processed, "reference text", turns, ""

    return FakeGenerator


def _run(coro):
    return asyncio.run(coro)


def test_child_env_carries_validated_sources(tmp_path):
    cfg = SimpleNamespace(retrieval_sources=[_docs_source(tmp_path)], moshi_rag_env=None)
    env = moshi_child_env({"KEEP": "1"}, cfg)
    assert env["KEEP"] == "1"
    assert json.loads(env[SOURCES_ENV]) == [
        {"name": "kb", "kind": "docs", "target": str(tmp_path), "enabled": True}
    ]


def test_child_env_drops_inherited_sources_when_config_is_empty():
    cfg = SimpleNamespace(retrieval_sources=[], moshi_rag_env=None)
    env = moshi_child_env({SOURCES_ENV: '[{"stale": true}]'}, cfg)
    assert SOURCES_ENV not in env


def test_last_user_query_takes_last_nonblank_user_turn():
    context = "user: first question\nmoshi: answer\nuser: latest one\nuser:   \n"
    assert last_user_query(context) == "latest one"
    assert last_user_query("moshi: only\n") == ""


def test_last_user_query_strips_nonprintable_like_upstream():
    assert last_user_query("user: hello\x00world\n") == "helloworld"


def test_injector_times_out_within_budget(tmp_path):
    def slow(_raw, _query):
        time.sleep(2.0)
        return ["- late"]

    injector = RetrievalInjector([_docs_source(tmp_path)], budget_s=0.05, collect=slow)
    started = time.monotonic()
    lines = _run(injector.lines_for("user: anything\n"))
    assert lines == [TIMEOUT_LINE]
    assert time.monotonic() - started < 1.5


def test_wrapped_reference_prompt_gets_snippets(tmp_path):
    (tmp_path / "note.md").write_text("Moshi latency budget is 1.0 s.\nunrelated line\n", encoding="utf-8")
    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector([_docs_source(tmp_path)], collect=collect_lines))

    _run(gen_cls().generate_reference_text("user: moshi latency budget\nmoshi: ok\n", []))

    prompt = gen_cls.last_prompt
    assert prompt is not None
    assert prompt.startswith(BLOCK_LABEL)
    assert "- [kb] note.md: Moshi latency budget is 1.0 s." in prompt
    assert "PROMPT[user: moshi latency budget" in prompt
    assert prompt.endswith("Reference:")


def test_wrapped_prompt_unchanged_when_nothing_matches(tmp_path):
    (tmp_path / "note.md").write_text("nothing relevant here\n", encoding="utf-8")
    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector([_docs_source(tmp_path)], collect=collect_lines))

    _run(gen_cls().generate_reference_text("user: moshi latency\n", []))

    assert gen_cls.last_prompt == "PROMPT[user: moshi latency\n]Reference:"


def test_failed_source_is_visible_in_prompt(tmp_path):
    missing_db = tmp_path / "absent.db"
    sources = [
        {"name": "db", "kind": "sqlite", "target": str(missing_db), "sql": "SELECT 1 AS x WHERE :query = :query"}
    ]
    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector(sources, collect=collect_lines))

    _run(gen_cls().generate_reference_text("user: anything\n", []))

    assert "- [db] retrieval failed:" in gen_cls.last_prompt


def test_no_user_turn_skips_retrieval(tmp_path):
    calls = []

    def spy(_raw, query):
        calls.append(query)
        return ["- x"]

    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector([_docs_source(tmp_path)], collect=spy))
    _run(gen_cls().generate_reference_text("moshi: only\n", []))
    assert calls == []
    assert gen_cls.last_prompt == "PROMPT[moshi: only\n]Reference:"


def test_timeout_line_is_prepended_on_the_wrapped_path(tmp_path):
    def slow(_raw, _query):
        time.sleep(2.0)
        return ["- late"]

    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector([_docs_source(tmp_path)], budget_s=0.05, collect=slow))
    _run(gen_cls().generate_reference_text("user: anything\n", []))
    assert gen_cls.last_prompt.startswith(BLOCK_LABEL)
    assert TIMEOUT_LINE in gen_cls.last_prompt
    assert gen_cls.last_prompt.endswith("Reference:")


def test_install_refuses_a_second_wrap(tmp_path):
    gen_cls = make_fake_generator()
    install(gen_cls, RetrievalInjector([_docs_source(tmp_path)]))
    with pytest.raises(RuntimeError, match="already installed"):
        install(gen_cls, RetrievalInjector([_docs_source(tmp_path)]))


def test_install_from_env_is_noop_when_unset():
    gen_cls = make_fake_generator()
    original = gen_cls.process_reference_text
    assert install_from_env(gen_cls, {}) is False
    assert install_from_env(gen_cls, {SOURCES_ENV: "   "}) is False
    assert gen_cls.process_reference_text is original


def test_install_from_env_refuses_bad_json():
    with pytest.raises(ValueError, match="not valid JSON"):
        install_from_env(make_fake_generator(), {SOURCES_ENV: "{not json"})


def test_install_from_env_refuses_invalid_entry(tmp_path):
    bad = json.dumps([{"name": "bad name!", "kind": "docs", "target": str(tmp_path)}])
    with pytest.raises(RetrievalError):
        install_from_env(make_fake_generator(), {SOURCES_ENV: bad})


def test_install_from_env_installs_wrapper_and_injects(tmp_path):
    (tmp_path / "note.md").write_text("reference fact about moshi\n", encoding="utf-8")
    gen_cls = make_fake_generator()
    env = {SOURCES_ENV: json.dumps([_docs_source(tmp_path)])}

    assert install_from_env(gen_cls, env) is True
    _run(gen_cls().generate_reference_text("user: moshi fact\n", []))

    assert gen_cls.last_prompt.startswith(BLOCK_LABEL)
    assert "reference fact about moshi" in gen_cls.last_prompt
