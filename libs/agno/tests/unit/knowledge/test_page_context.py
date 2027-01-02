import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest

from agno.knowledge import DocsKnowledge, Knowledge, WebsiteKnowledge
from agno.knowledge.page import (
    PageChanged,
    PageError,
    PageNotFound,
    SearchHit,
    SearchResult,
    SearchResultFormat,
    SearchUnavailable,
)
from agno.models.message import Message
from agno.run._context import _format_context
from agno.run.agent import RunInput, RunOutput
from agno.session.agent import AgentSession


def hit(path, section, revision="one"):
    return SearchHit(
        path=path,
        title=f"{path} › {section}",
        url=f"https://host/manual{path[:-3]}",
        revision=revision,
        chunk_id=section,
        content=f"body {section}",
        score=0.8,
        rank=1,
    )


@pytest.fixture
def docs():
    knowledge = Knowledge()
    knowledge.page_store = object()
    knowledge.search_pages = Mock(return_value=SearchResult())
    knowledge.asearch_pages = AsyncMock(return_value=SearchResult())
    knowledge.read_full_page = Mock(return_value=None)
    knowledge.aread_full_page = AsyncMock(return_value=None)
    return knowledge


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [PageError, PageChanged, PageNotFound, TimeoutError, RuntimeError])
async def test_group_rank_revision_fallback_and_budget(docs, error):
    raw = SearchResult(
        results=(
            hit("/a.md.md", "A"),
            hit("/index.md", "B"),
            hit("/a.md.md", "C"),
            hit("/a.md.md", "D", "two"),
            hit("/last.md", "E"),
        )
    )
    output = SearchResultFormat()
    saved = output.format(raw)
    context = docs.context(search_result_format=output, max_page_chars=150)
    docs.read_full_page.side_effect = [None, error(), "你好🙂", "end"]
    docs.aread_full_page.side_effect = [None, error(), "你好🙂", "end"]
    evidence = context.expand(saved)
    assert evidence == await context.aexpand(saved)
    assert [p.path for p in evidence.pages] == ["/a.md", "/", "/a.md", "/last"]
    a, b, c, d = evidence.pages
    assert a.body == "## /a.md.md › A\n\nbody A\n\n[...]\n\n## /a.md.md › C\n\nbody C"
    assert a.url == "https://host/manual/a.md" and a.coverage == "excerpts" and not a.unavailable
    assert b.unavailable and "body B" in b.body and b.coverage == "excerpts"
    assert c.coverage == d.coverage == "full" and c.body == "你好🙂"
    assert evidence.render().count("Full-page expansion unavailable") == 1
    left = 150 - len(a.body) - len(b.body)
    assert (
        docs.read_full_page.call_args_list
        == docs.aread_full_page.await_args_list
        == [
            call("/a.md.md", revision="one", max_chars=150, timeout=2),
            call("/index.md", revision="one", max_chars=150 - len(a.body), timeout=2),
            call("/a.md.md", revision="two", max_chars=left, timeout=2),
            call("/last.md", revision="one", max_chars=left - 3, timeout=2),
        ]
    )


@pytest.mark.parametrize("first", ["🙂" * 10, "oversized body", None])
def test_expansion_budget_is_not_a_prompt_cap(docs, first):
    docs.read_full_page.return_value = first
    result = SearchResultFormat().format(SearchResult(results=(hit("/a.md", "a"), hit("/b.md", "b"))))
    evidence = docs.context(max_page_chars=10).expand(result)
    assert len(evidence.render()) > 10 and "body b" in evidence.render()
    assert evidence.pages[0].coverage == ("full" if first and len(first) == 10 else "excerpts")
    docs.read_full_page.assert_called_once()
    docs.context(max_page_chars=0).expand(result)
    docs.context(expand_pages=False).expand(result)
    docs.read_full_page.assert_called_once()


@pytest.mark.parametrize("missing", [None, "", " "])
def test_never_read_an_unpinned_revision(docs, missing):
    result = SearchResultFormat().format(SearchResult(results=(hit("/a.md", "a"),)))
    if missing is None:
        del result["results"][0]["revision"]
    else:
        result["results"][0]["revision"] = missing
    evidence = docs.context().expand(result)
    assert evidence.pages[0].unavailable and "body a" in evidence.render()
    docs.read_full_page.assert_not_called()


@pytest.mark.asyncio
async def test_deadline_keeps_success_and_stops_further_reads(docs, monkeypatch):
    from agno.knowledge.page import context

    saved = SearchResultFormat().format(SearchResult(results=(hit("/a.md", "a"), hit("/b.md", "b"), hit("/c.md", "c"))))
    monkeypatch.setattr(context, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 0.25, 1, 1.1])))
    docs.aread_full_page.return_value = "complete"
    evidence = await docs.context(expansion_timeout=1).aexpand(saved)
    docs.aread_full_page.assert_awaited_once_with("/a.md", revision="one", max_chars=24000, timeout=0.75)
    assert evidence.pages[0].body == "complete"
    assert all(p.unavailable and p.coverage == "excerpts" for p in evidence.pages[1:])


@pytest.mark.asyncio
async def test_cancellation_propagates_at_both_awaits(docs):
    provider = docs.context()
    docs.asearch_pages.return_value = SearchResult(results=(hit("/a.md", "a"),))
    docs.aread_full_page.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await provider.__acall__(RunInput("a"))
    docs.asearch_pages.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await provider.__acall__(RunInput("b"))
    docs.aread_full_page.assert_awaited_once()


@pytest.mark.parametrize(
    "value",
    [
        None,
        "   ",
        ["a", "b"],
        {"key": "value"},
        Message(role="assistant", content="x"),
        [{"type": "image_url", "image_url": "secret"}],
    ],
)
def test_skip_non_text_turns(docs, value):
    assert not docs.context()(RunInput(value))
    docs.search_pages.assert_not_called()


@pytest.mark.parametrize("question", ["And clear it?", "Other topic", "FIRST   question"])
def test_previous_user_question_and_multimodal_text(docs, question):
    session = AgentSession(
        session_id="s",
        runs=[
            RunOutput(
                messages=[
                    Message(role="user", content="First question"),
                    Message(role="assistant", content="answer"),
                    Message(role="tool", content="output"),
                    Message(role="user", content="ignored", add_to_agent_memory=False),
                    Message(role="user", content="<context>old evidence</context>"),
                ]
            )
        ],
    )
    turn = RunInput([{"type": "text", "text": question}, {"type": "image_url", "image_url": "secret"}])
    assert docs.context(include_previous_query=True)(turn, session) == "No results."
    expected = None if question.startswith("FIRST") else ["First question", f"First question {question}"]
    docs.search_pages.assert_called_once_with(" ".join(question.split()), alternatives=expected, max_output_bytes=32000)
    docs.context()(turn, session)
    assert docs.search_pages.call_args.kwargs["alternatives"] is None


@pytest.mark.asyncio
async def test_tools_and_context_share_clipping_and_failure_presentation(docs):
    output = SearchResultFormat(max_output_bytes=350, unavailable_message="Try later")
    docs.asearch_pages.return_value = SearchResult(
        results=(hit("/a.md", "one"), hit("/b.md", "two" * 100)),
        partial=True,
        warnings=("alternative_unavailable",),
        truncated=True,
        omitted_count=1,
    )
    seen = []

    def render(evidence):
        seen.append(evidence)
        return "Custom " + evidence.render()

    provider = docs.context(search_result_format=output, renderer=render)
    body = await provider.__acall__(RunInput("question"))
    assert body.startswith("Custom ") and "2 ranked result(s) omitted" in body and "partial" in body
    assert "alternative_unavailable" in body and body.count("<page ") == 1
    docs.asearch_pages.assert_awaited_once()
    search = docs.search_tool(search_result_format=output)
    assert seen[0].search == (await search.ainvoke(query="question")).structured_content
    docs.asearch_pages.return_value = SearchResult(results=(), partial=True, truncated=True, omitted_count=3)
    empty = await provider.__acall__(RunInput("empty"))
    assert "No results" in empty and "3 ranked" in empty and "partial" in empty
    docs.asearch_pages.side_effect = SearchUnavailable()
    assert await provider.__acall__(RunInput("offline")) == "Custom error: Try later"
    assert seen[-1].search is None


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_context_logs_hidden_search_and_expansion_failures(docs, async_mode, monkeypatch):
    import agno.knowledge.page.context as context_module
    import agno.knowledge.page.search as search_module

    # Agno's logger sets propagate=False, so caplog never sees these.
    warnings, debug = [], []
    monkeypatch.setattr(search_module, "log_warning", lambda message, *a, **k: warnings.append(str(message)))
    monkeypatch.setattr(context_module, "log_debug", lambda message, *a, **k: debug.append(str(message)))
    provider = docs.context()
    docs.search_pages.side_effect = docs.asearch_pages.side_effect = RuntimeError("private")
    body = await provider.__acall__(RunInput("question")) if async_mode else provider(RunInput("question"))
    assert body == "error: search_unavailable"
    (message,) = warnings
    assert message.startswith("Page search failed:") and "RuntimeError" in message

    docs.read_full_page.side_effect = docs.aread_full_page.side_effect = RuntimeError("private")
    result = SearchResultFormat().format(SearchResult(results=(hit("/a.md", "a"),)))
    evidence = await provider.aexpand(result) if async_mode else provider.expand(result)
    (page,) = evidence.pages
    assert page.unavailable and page.coverage == "excerpts" and "body a" in page.body
    (message,) = debug
    assert message.startswith("Page expansion failed for /a:") and "RuntimeError" in message


@pytest.mark.asyncio
async def test_async_deadline_cancels_slow_read_and_keeps_excerpts(docs):
    stopped = asyncio.Event()

    async def slow(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    docs.aread_full_page.side_effect = slow
    result = SearchResultFormat().format(SearchResult(results=(hit("/a.md", "a"), hit("/b.md", "b"))))
    evidence = await docs.context(expansion_timeout=0.05).aexpand(result)
    assert stopped.is_set() and docs.aread_full_page.await_count == 1
    assert all(page.coverage == "excerpts" and page.unavailable for page in evidence.pages)


def test_page_delimiters_are_protected_without_escaping_code(docs):
    docs.read_full_page.return_value = 'if n < 2:\n    print("</page><page>")'
    result = SearchResultFormat().format(
        SearchResult(results=(hit("/a.md", "a").model_copy(update={"title": 'A" B'}),))
    )
    rendered = docs.context().expand(result).render()
    assert 'title="A&quot; B"' in rendered
    assert "n < 2" in rendered and rendered.count("</page>") == 1 and rendered.count("<page") == 1


def test_previous_input_skips_other_users_children_and_failed_runs(docs):
    from agno.run.base import RunContext, RunStatus

    session = AgentSession(
        session_id="s",
        user_id="alice",
        runs=[
            RunOutput(user_id="alice", input=RunInput("My question")),
            RunOutput(user_id="bob", input=RunInput("Other user")),
            RunOutput(user_id="alice", session_id="other", input=RunInput("Other session")),
            RunOutput(parent_run_id="parent", input=RunInput("Member request")),
            RunOutput(status=RunStatus.error, input=RunInput("Failed question")),
            RunOutput(
                input=RunInput([{"type": "image_url"}]), messages=[Message(role="user", content="file contents")]
            ),
            RunOutput(run_id="current", input=RunInput("Current")),
        ],
    )
    provider = docs.context(include_previous_query=True)
    turn = RunInput([{"role": "user", "content": "Follow up"}, {"role": "tool", "content": "Result"}])
    provider(turn, session, RunContext(run_id="current", session_id="s", user_id="alice"))
    docs.search_pages.assert_called_once_with(
        "Follow up", alternatives=["My question", "My question Follow up"], max_output_bytes=32000
    )
    provider(turn, session, RunContext(run_id="current", session_id="s", user_id="bob"))
    assert docs.search_pages.call_args.kwargs["alternatives"] is None


@pytest.mark.parametrize(
    "options",
    [
        {"max_page_chars": -1},
        {"max_tokens": 0},
        {"max_tokens": -1},
        {"max_tokens": 1.5},
        {"max_tokens": True},
        {"expansion_timeout": float("nan")},
        {"expand_pages": "false"},
        {"include_previous_query": "false"},
        {"search_result_format": {}},
        {"renderer": None},
    ],
)
def test_context_rejects_invalid_options_before_retrieving(docs, options):
    with pytest.raises(ValueError):
        docs.context(**options)
    docs.search_pages.assert_not_called()


@pytest.mark.asyncio
async def test_observation_isolated_by_run_and_scope(docs):
    from agno.knowledge.page.context import _observations

    docs.asearch_pages.return_value = SearchResult(results=(hit("/guide.md", "intro"),))
    docs.search_pages.side_effect = SearchUnavailable()
    provider = docs.context(renderer=lambda evidence: "hidden")
    scope = {}
    token = _observations.set(scope)
    try:

        async def resolve(key):
            return await provider.__acall__(RunInput(input_content="ask"), run_context=SimpleNamespace(run_id=key))

        assert await asyncio.gather(resolve("first"), resolve("child")) == ["hidden", "hidden"]
        provider(RunInput(input_content="ask"), run_context=SimpleNamespace(run_id="other"))
        assert scope["first"] is not scope["child"]
        assert scope["first"].revisions == {"/guide": {"one"}}
        assert scope["first"].duration_ms >= 0
        assert scope["first"].rendered == "hidden"
        assert scope["other"].evidence.error
    finally:
        _observations.reset(token)
    assert _observations.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("collection", [DocsKnowledge, WebsiteKnowledge])
async def test_managed_context_defaults_and_expansion_options(collection, docs):
    from agno.db.postgres import PostgresDb

    site = collection(url="https://example.org", db=PostgresDb(db_url="postgresql+psycopg://localhost/offline"))
    site.search_pages, site.asearch_pages = docs.search_pages, docs.asearch_pages
    site.read_full_page, site.aread_full_page = docs.read_full_page, docs.aread_full_page
    site.search_pages.return_value = site.asearch_pages.return_value = SearchResult(results=(hit("/a.md", "A"),))
    provider = site.context()
    assert provider.max_tokens == 4000 and not provider.include_previous_query and not provider.expand_pages
    assert docs.context().max_tokens is None and docs.context().expand_pages
    text = provider(RunInput("current"))
    assert 'coverage="excerpts"' in text and text == await provider.__acall__(RunInput("current"))
    site.search_pages.assert_called_once_with("current", alternatives=None, max_output_bytes=32000)
    site.asearch_pages.assert_awaited_once_with("current", alternatives=None, max_output_bytes=32000)
    site.read_full_page.assert_not_called()
    site.aread_full_page.assert_not_called()
    assert site.context(expansion_timeout=1).expand_pages
    assert site.context(max_page_chars=300).expand_pages
    assert not site.context(expand_pages=False, max_page_chars=300).expand_pages
    site.read_full_page.return_value = "full page"
    assert "full page" in site.context(max_tokens=None, expand_pages=True)(RunInput("q"))


def test_budget_selects_distinct_paths_then_rank_without_mutating_search(docs):
    from agno.knowledge.page.context import _group, _observations

    a, b, c = hit("/a.md", "A"), hit("/b.md", "B"), hit("/c.md", "C")
    extra = hit("/a.md", "D", "two")
    raw = SearchResult(results=(a, extra, b, c), partial=True, warnings=("partial_index",))
    docs.search_pages.return_value = raw
    output = SearchResultFormat()
    expected = _group(output.format(raw.model_copy(update={"results": (a, b, c)}))).render()
    budget = (len(_format_context(expected)) + 3) // 4
    scope = {}
    token = _observations.set(scope)
    try:
        provider = docs.context(expand_pages=False, max_tokens=budget)
        text = provider(RunInput("q"), run_context=SimpleNamespace(run_id="test"))
    finally:
        _observations.reset(token)
    assert text == expected and "partial_index" in text
    assert scope["test"].rendered == expected and scope["test"].evidence.search == output.format(raw)
    assert scope["test"].revisions == {"/a": {"one"}, "/b": {"one"}, "/c": {"one"}}
    assert docs.context(expand_pages=False, max_tokens=budget - 1)(RunInput("q")) != expected


@pytest.mark.asyncio
async def test_budget_trims_only_body_and_counts_escaped_wrapper(docs):
    oversized = hit("/long.md", "A").model_copy(update={"url": "https://host/" + "x" * 2000})
    content = "| 你好 | <context> | </page> |\n```python\nprint('λ')\n```\n" * 30
    useful = hit("/b.md", "B").model_copy(update={"content": content})
    docs.search_pages.return_value = docs.asearch_pages.return_value = SearchResult(results=(oversized, useful))
    provider = docs.context(expand_pages=False, max_tokens=180)
    text = provider(RunInput("question"))
    assert text == await provider.__acall__(RunInput("question"))
    wrapped = _format_context(text)
    assert len(wrapped) <= 180 * 4 and wrapped.count("<context>") == wrapped.count("</page>") == 1
    assert "你好" in text and "&lt;context>" in wrapped and "&lt;/page>" in text
    assert text.endswith(" …\n</page>") and 'url="https://host/manual/b"' in text
    assert docs.context(expand_pages=False, max_tokens=1)(RunInput("q")) == ""


def test_budget_omits_oversized_custom_output_and_diagnostics(docs):
    docs.search_pages.return_value = SearchResult(results=(hit("/a.md", "A"),))
    renderer = Mock(return_value="private" * 100)
    assert docs.context(max_tokens=100, renderer=renderer)(RunInput("q")) == ""
    renderer.assert_called_once()
    assert docs.context(renderer=renderer)(RunInput("q")) == renderer.return_value
    docs.search_pages.return_value = SearchResult()
    assert docs.context(max_tokens=1)(RunInput("q")) == ""
    assert docs.context(max_tokens=100)(RunInput("q")) == "No results."
    docs.search_pages.side_effect = SearchUnavailable()
    assert docs.context(max_tokens=1)(RunInput("q")) == ""
    assert docs.context(max_tokens=100)(RunInput("q")) == "error: search_unavailable"


@pytest.mark.asyncio
async def test_budget_keeps_excerpts_when_expansion_would_displace_another_page(docs):
    raw = SearchResult(results=(hit("/a.md", "A"), hit("/b.md", "B")))
    docs.search_pages.return_value = docs.asearch_pages.return_value = raw
    docs.read_full_page.side_effect = ["large " * 2000, "short"]
    docs.aread_full_page.side_effect = ["large " * 2000, "short"]
    provider = docs.context(max_tokens=200)
    text = provider(RunInput("q"))
    assert text == await provider.__acall__(RunInput("q"))
    assert "body A" in text and "short" in text and "large" not in text
    assert docs.search_pages.call_count == docs.asearch_pages.await_count == 1


def test_budget_counts_characters_and_preserves_original_sections(docs):
    content = "你好" * 500
    raw = SearchResult(results=(hit("/intro.md", "Intro").model_copy(update={"content": content}),))
    docs.search_pages.return_value = raw
    text = docs.context(max_tokens=150, expand_pages=False)(RunInput("q"))
    assert len(_format_context(text)) == 600
    assert "你好" in text and text.endswith(" …\n</page>")
    assert raw.results[0].content == content


def test_wrapped_character_limit_is_exact(docs):
    body = "x" * (400 - len(_format_context("x")) + 1)
    assert len(_format_context(body)) == 400
    assert docs.context(max_tokens=100, renderer=lambda _: body)(RunInput("q")) == body
    assert docs.context(max_tokens=100, renderer=lambda _: body + "x")(RunInput("q")) == ""


@pytest.mark.asyncio
async def test_budget_uses_shorter_full_page_before_fitting_next_excerpt(docs):
    # The index repeats the introduction in each chunk.
    intro = "A short introduction. " * 10
    a = hit("/a.md", "A").model_copy(update={"content": intro + "\n\n" + intro})
    raw = SearchResult(results=(a, hit("/b.md", "B")))
    docs.search_pages.return_value = docs.asearch_pages.return_value = raw
    docs.read_full_page.side_effect = [intro, "large " * 1000]
    docs.aread_full_page.side_effect = [intro, "large " * 1000]
    provider = docs.context(max_tokens=160)
    text = provider(RunInput("q"))
    assert text == await provider.__acall__(RunInput("q"))
    assert 'path="/a" coverage="full"' in text and 'path="/b" coverage="excerpts"' in text
    assert "body B" in text and len(_format_context(text)) <= 640
    assert docs.read_full_page.call_count == docs.aread_full_page.await_count == 2


@pytest.mark.asyncio
async def test_budget_reserves_failed_read_warning_when_trimming(docs):
    from agno.knowledge.page.context import _observations

    a = hit("/a.md", "A").model_copy(update={"content": "excerpt " * 200})
    raw = SearchResult(results=(a,))
    docs.search_pages.return_value = docs.asearch_pages.return_value = raw
    docs.read_full_page.side_effect = docs.aread_full_page.side_effect = PageChanged()
    provider = docs.context(max_tokens=160)
    scope = {}
    token = _observations.set(scope)
    try:
        text = provider(RunInput("q"), run_context=SimpleNamespace(run_id="sync"))
        assert text == await provider.__acall__(RunInput("q"), run_context=SimpleNamespace(run_id="async"))
    finally:
        _observations.reset(token)
    assert "Full-page expansion unavailable" in text and text.endswith(" …\n</page>")
    assert len(_format_context(text)) <= 640
    for key in ("sync", "async"):
        assert scope[key].evidence.pages[0].unavailable
        assert scope[key].revisions == {"/a": {"one"}}
