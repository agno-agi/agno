"""Tests for the offline documentation index."""

from __future__ import annotations

import io
import os
import re
import sys
import tarfile
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import pytest

from cookbook.scripts import generate_docs_index as index


@pytest.mark.parametrize(
    ("route", "source"),
    [
        (
            "dependencies/agent/access-dependencies-in-tool",
            "cookbook/02_agents/14_dependencies/dependencies_in_tools.py",
        ),
        (
            "multimodal/team/usage/image-to-text",
            "cookbook/03_teams/19_multimodal/image_to_text.py",
        ),
        (
            "workflows/usage/examples/router-choices/dynamic-selector",
            "cookbook/04_workflows/05_conditional_branching/step_choices_parameter.py",
        ),
        ("tools/mcp/usage/notion", "cookbook/91_tools/mcp/notion_mcp_agent.py"),
        ("tools/mcp/usage/supabase", "cookbook/99_docs/tools/supabase_schema.py"),
        (
            "knowledge/vector-stores/azure_cosmos_mongodb/overview",
            "cookbook/11_knowledge/05_integrations/vector_dbs/cosmos_mongodb_search.py",
        ),
        (
            "observability/atla",
            "cookbook/24_observability/00_quickstart/trace_to_database.py",
        ),
        ("other/v3-changelog", "cookbook/91_tools/workspace_tools/allow_one_file.py"),
    ],
)
def test_inline_guides_link_existing_scripts(route: str, source: str) -> None:
    assert index.references(route, {}, "") == ([source], "related")
    declared = "cookbook/99_docs/custom.py"
    assert index.references(route, {"source": declared}, "") == ([declared], "")


@pytest.mark.parametrize(
    ("route", "script", "companion"),
    [
        (
            "evals/suite/overview",
            "cookbook/20_evals/06_suites/suite_metrics.py",
            "cookbook/20_evals/06_suites/math_tutor.py",
        ),
        (
            "tutorials/data-agents/querying-your-data",
            "cookbook/99_docs/tutorials/data_agents/query_warehouse.py",
            "cookbook/91_tools/data_analysis/sql_tools.py",
        ),
        (
            "tutorials/document-processing/batch-and-durability",
            "cookbook/99_docs/tutorials/document_processing/invoice_intake.py",
            "cookbook/99_docs/tutorials/document_processing/invoice_batch.py",
        ),
        (
            "observability/traceloop",
            "cookbook/24_observability/01_agent_sdks/traceloop_async.py",
            "cookbook/24_observability/05_workflows/traceloop_workflow.py",
        ),
        (
            "agent-os/multi-framework/structured-output",
            "cookbook/99_docs/agent_os/multi_framework/claude_shipping.py",
            "cookbook/06_coding_agents/01_claude/structured_output_tools.py",
        ),
        (
            "background-execution/overview",
            "cookbook/03_teams/13_run_control/background_execution.py",
            "cookbook/02_agents/13_advanced/background/background_execution.py",
        ),
        (
            "context/agent/overview",
            "cookbook/02_agents/02_context_management/additional_context.py",
            "cookbook/02_agents/14_dependencies/dependencies_on_run.py",
        ),
        (
            "agent-os/security/authorization/managed-roles",
            "cookbook/99_docs/agent_os/access/managed_access.py",
            "cookbook/05_agent_os/26_authorization/managed_roles.py",
        ),
        (
            "agent-os/security/authorization/user-management",
            "cookbook/99_docs/agent_os/access/managed_access.py",
            "cookbook/05_agent_os/26_authorization/managed_users.py",
        ),
    ],
)
def test_guide_preserves_complementary_examples(
    route: str, script: str, companion: str
) -> None:
    page = f"[Example](https://github.com/agno-agi/agno/blob/main/{companion})"
    paths, label = index.references(route, {}, page)
    assert script in index.references(route, {}, "")[0]
    assert label == "related"
    assert paths.count(script) == paths.count(companion) == 1
    assert index.references(route, {"source": script}, page) == ([script], "")


def test_gemini_interactions_preserves_all_examples_when_one_is_linked() -> None:
    route = "models/providers/native/google/gemini-interactions"
    folder = "cookbook/90_models/google/gemini_interactions"
    turns = f"{folder}/multi_turn.py"
    expected = [
        f"{folder}/{lesson}.py"
        for lesson in (
            "antigravity",
            "basic",
            "deep_research_visualization",
            "multi_turn",
            "search",
            "structured_output",
            "thinking",
            "tool_use",
        )
    ]
    page = f"[Multi-turn](https://github.com/agno-agi/agno/blob/main/{turns})"
    assert index.references(route, {}, "") == (expected, "related")
    assert index.references(route, {}, page) == (expected, "related")
    assert index.references(route, {"source": turns}, page) == ([turns], "")


def test_attaching_tools_links_both_agent_and_team_scripts() -> None:
    assert index.references("tools/attaching-tools", {}, "") == (
        [
            "cookbook/91_tools/tool_configuration/add_tool_after_initialization.py",
            "cookbook/99_docs/tools/replace_team_tools.py",
        ],
        "related",
    )


@pytest.mark.parametrize("lesson", ["basic", "structured-output", "tool-use"])
def test_llmman_guide_uses_related_file_until_source_is_declared(lesson: str) -> None:
    route = f"models/providers/local/llmman/usage/{lesson}"
    path = f"cookbook/90_models/llmman/{lesson.replace('-', '_')}.py"
    assert index.references(route, {}, "") == ([path], "related")
    assert index.references(route, {"source": path}, "") == ([path], "")


@pytest.mark.parametrize(
    "route", ["examples/tools/docling-tools", "tools/toolkits/others/docling"]
)
def test_docling_keeps_both_conversion_and_ocr_examples(route: str) -> None:
    root = "cookbook/91_tools/docling_tools"
    page = f'```python title="{root}/ocr_example.py"\n```'
    assert index.references(route, {}, page) == (
        [f"{root}/basic_examples.py", f"{root}/ocr_example.py"],
        "related",
    )


def test_published_pages_guide_points_to_the_matching_examples() -> None:
    paths, label = index.references("knowledge/published-pages", {}, "")
    assert label == "related"
    assert [Path(path).stem for path in paths] == [
        "index_pages",
        "page_context",
        "read_full_page",
        "refresh_pages",
        "shared_tools",
    ]


def test_elasticsearch_overview_links_to_each_active_usage_example() -> None:
    root = "knowledge/vector-stores/elasticsearch"
    folder = "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch"
    lessons = {
        "elasticsearch-db": "vector_search.py",
        "async-elasticsearch-db": "async_search.py",
        "elasticsearch-db-hybrid-search": "hybrid_search.py",
    }
    overview, label = index.references(f"{root}/overview", {}, "")
    assert label == "related"
    assert overview == sorted(f"{folder}/{name}" for name in lessons.values())
    for route, name in lessons.items():
        paths, _ = index.references(f"{root}/usage/{route}", {}, "")
        assert paths == [f"{folder}/{name}"]


def test_related_guides_link_active_cookbooks() -> None:
    lines = index.INDEX.read_text(encoding="utf-8").splitlines()
    for route, sources in index.RELATED.items():
        matching = [
            line for line in lines if f"](https://docs.agno.com/{quote(route)})" in line
        ]
        assert len(matching) == 1, route
        assert sources and len(set(sources)) == len(sources), route
        for source in sources:
            assert source.startswith("cookbook/") and ".." not in Path(source).parts
            path = index.COOKBOOK.parent / source
            assert path.is_file(), source
            target = Path(os.path.relpath(path, index.INDEX.parent)).as_posix()
            assert f"]({target})" in matching[0], source


def test_documentation_moves_point_to_current_cookbook_paths() -> None:
    for mapping, suffix in ((index.MOVED_FILES, ".py"), (index.MOVED_PREFIXES, "/")):
        for old, new in mapping.items():
            for path in (old, new):
                assert path.startswith("cookbook/") and path.endswith(suffix), path
                assert ".." not in Path(path).parts
            target = (index.COOKBOOK.parent / new).resolve()
            assert target.is_relative_to(index.COOKBOOK)
            assert target.is_file() if suffix == ".py" else target.is_dir(), new


def test_renamed_lesson_wins_over_folder_move(cookbook: Path) -> None:
    old = "cookbook/03_teams/01_quickstart/05_team_history.py"
    expected = cookbook / "03_teams/06_session/team_history.py"
    other = cookbook / "03_teams/00_quickstart/05_team_history.py"
    for path in (expected, other):
        path.parent.mkdir(parents=True)
        path.touch()

    counts: Counter[str] = Counter()
    source, link, archived = index.resolve_script("teams/history", old, counts)
    assert source == expected
    assert link == "../03_teams/06_session/team_history.py"
    assert not archived
    assert counts == {old: 1}


@pytest.mark.parametrize(
    "folder",
    [
        "data_labeling/image_search",
        "23_data_labeling/image_search",
        "23_data_labeling/28_image_search",
    ],
)
@pytest.mark.parametrize(
    "helper", ["db.py", "settings.py", "schemas.py", "workflows/ingest.py"]
)
def test_image_search_helpers_resolve_after_move(folder: str, helper: str) -> None:
    old = f"cookbook/{folder}/{helper}"
    current = index.COOKBOOK / "23_data_labeling/28_image_search" / helper
    source, _, archived = index.resolve_script(
        "data-labeling/image-search", old, Counter()
    )
    assert source == current.with_name(f"_{current.name}")
    assert not archived


def test_checked_in_index_links_resolve_locally() -> None:
    """Catch moved scripts in CI without needing the companion docs checkout."""
    content = index.INDEX.read_text(encoding="utf-8")
    targets = re.findall(r"\]\((?!https?://)([^)#]+\.py)\)", content)
    assert targets, "No local scripts found in the documentation index"
    missing = []
    for target in sorted(set(targets)):
        source = (index.INDEX.parent / target).resolve()
        if not source.is_relative_to(index.COOKBOOK) or not source.is_file():
            missing.append(target)
    assert not missing, f"Update the cookbook index for {missing}"


@pytest.fixture
def cookbook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "cookbook"
    (folder / "99_docs").mkdir(parents=True)
    (folder / "02_agents").mkdir()
    (folder / "02_agents/example.py").touch()
    monkeypatch.setattr(index, "COOKBOOK", folder)
    monkeypatch.setattr(index, "INDEX", folder / "99_docs/INDEX.md")
    monkeypatch.setattr(sys, "argv", ["generate_docs_index.py", "--docs-repo", "docs"])
    return folder


def stub_archive(monkeypatch: pytest.MonkeyPatch, pages: dict[str, str]) -> None:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tree:
        for path, text in pages.items():
            member = tarfile.TarInfo(f"content/docs/{path}.mdx")
            member.size = len(text.encode())
            tree.addfile(member, io.BytesIO(text.encode()))

    def archive(command: list[str]) -> bytes:
        assert command == [
            "git",
            "-C",
            "docs",
            "archive",
            index.DOCS_REF,
            "--",
            "content/docs",
        ]
        return data.getvalue()

    monkeypatch.setattr(index.subprocess, "check_output", archive)


def test_only_repeated_filenames_show_their_paths(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (cookbook / "99_docs/example.py").touch()
    (cookbook / "99_docs/intro.py").touch()
    stub_archive(
        monkeypatch,
        {
            "guide/check": """
```python title="cookbook/02_agents/example.py"
```
```python title="cookbook/99_docs/example.py"
```
```python title="cookbook/99_docs/intro.py"
```
""",
        },
    )
    result = index.render(Path("docs"), index.DOCS_REF)
    assert "[`02_agents/example.py`](../02_agents/example.py)" in result
    assert "[`99_docs/example.py`](example.py)" in result
    assert "[`intro.py`](intro.py)" in result


def test_source_precedence_and_guide_links(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    quickstart = cookbook / "05_agent_os/00_quickstart"
    quickstart.mkdir(parents=True)
    (quickstart / "agno_assist.py").touch()
    stub_archive(
        monkeypatch,
        {
            "examples/models/test/model": "---\ntitle: Model\ncurated_source: cookbook/02_agents/example.py\n---\n",
            "examples/agents/index": "---\ntitle: Agent\nsource: cookbook/02_agents/example.py\n---\ncookbook/old.py",
            "examples/tools/custom": "---\ntitle: Custom\n---\n```python\nprint(1)\n```",
            "examples/tools/link": "https://github.com/agno-agi/agno/blob/main/cookbook/02_agents/example.py",
            "(sdk)/agent-os/run-your-os": '---\ntitle: Guide\n---\n```python title="agno_assist.py"',
            "how-to/test": '```python title="cookbook/02_agents/example.py"',
            "how-to/inline": "```python\nprint(1)\n```",
            "_snippets/ignore": "---\nsource: cookbook/missing.py\n---\n",
        },
    )
    assert index.main() == 0
    result = index.INDEX.read_text()
    assert "[Agent](https://docs.agno.com/examples/agents)" in result
    assert result.count("](../02_agents/example.py)") == 4
    assert result.count("(curated)") == result.count("(related)") == 1
    assert (
        result.index("## Agents")
        < result.index("### test")
        < result.index("## Related guides")
    )
    assert (
        "[Guide](https://docs.agno.com/agent-os/run-your-os) · [`agno_assist.py`](../05_agent_os/00_quickstart/agno_assist.py)"
        in result
    )
    assert "how-to/inline" not in result
    assert result.index("## Standalone examples") < result.index("[Custom]")


def test_check_detects_stale_index_and_missing_files(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub_archive(
        monkeypatch,
        {"examples/agents/a": "---\nsource: cookbook/02_agents/example.py\n---\n"},
    )
    assert index.main() == 0
    original = index.INDEX.read_bytes()
    sys.argv.append("--check")
    assert index.main() == 0
    index.INDEX.write_text("stale")
    assert index.main() == 1
    assert index.INDEX.read_text() == "stale"
    index.INDEX.write_bytes(original)
    (cookbook / "02_agents/example.py").unlink()
    assert index.main() == 1
    assert index.INDEX.read_bytes() == original


@pytest.mark.parametrize(
    ("folder", "slug"),
    [
        ("openai", "o3-mini"),
        ("openai", "o3-mini-with-tools"),
        ("azure-ai-foundry", "reasoning-model-deepseek"),
        ("azure-ai-foundry", "reasoning-model-stream-deepseek"),
    ],
)
def test_history_is_limited_to_known_pages(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch, folder: str, slug: str
) -> None:
    source = f"cookbook/10_reasoning/models/{folder.replace('-', '_')}/{slug.replace('-', '_')}.py"
    page = f"---\nsource: {source}\n---\n"
    stub_archive(monkeypatch, {f"examples/reasoning/models/{folder}/{slug}": page})
    assert index.main() == 0
    original = index.INDEX.read_text()
    assert "## Historical scripts" in original
    assert f"/blob/{index.ARCHIVE_REF}/{source}" in original
    stub_archive(monkeypatch, {"examples/reasoning/new": page})
    assert index.main() == 1
    assert index.INDEX.read_text() == original


@pytest.mark.parametrize(
    "path", ["cookbook/../outside.py", "/tmp/example.py", "cookbook/02_agents", "null"]
)
def test_reject_invalid_source(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    stub_archive(monkeypatch, {"examples/agents/a": f"---\nsource: {path}\n---\n"})
    assert index.main() == 1
    assert not index.INDEX.exists()


@pytest.mark.parametrize(
    "old,new",
    [
        ("02_agents/01_quickstart", "02_agents/00_quickstart"),
        ("02_agents/16_skills", "17_skills"),
        ("02_agents/16_skills/sample_skills", "17_skills/assets"),
        ("17_skills/sample_skills", "17_skills/assets"),
        ("03_teams/07_session", "03_teams/06_session"),
        ("05_agent_os/27_filesystem", "05_agent_os/29_filesystem"),
        ("05_agent_os/background_tasks", "05_agent_os/30_background_tasks"),
        ("05_agent_os/chart_responses", "05_agent_os/35_chart_responses"),
        ("06_storage", "10_storage"),
        ("06_storage/mongo/async_mongo", "10_storage/03_databases/mongo"),
        ("10_storage/postgres/async_postgres", "10_storage/03_databases/postgres"),
        ("10_storage/examples", "10_storage/01_sessions"),
        ("07_knowledge", "11_knowledge"),
        ("08_learning/06_quick_tests", "15_learning/06_variations"),
        ("08_learning", "15_learning"),
        ("09_evals", "20_evals"),
        ("10_reasoning", "16_reasoning"),
        ("10_reasoning/models", "16_reasoning/02_models"),
        ("16_reasoning/teams", "16_reasoning/04_teams"),
        ("11_memory", "14_memory"),
        ("11_memory/integrations", "14_memory/05_integrations"),
        ("14_memory/integrations", "14_memory/05_integrations"),
        ("93_components", "05_agent_os/34_components"),
        ("data_labeling", "23_data_labeling"),
        ("data_labeling/image_search", "23_data_labeling/28_image_search"),
        (
            "23_data_labeling/_08_image_bounding_boxes",
            "23_data_labeling/08_image_bounding_boxes",
        ),
        ("frameworks/00_quickstart", "93_frameworks/agent_os"),
        ("frameworks/dspy", "93_frameworks/dspy"),
        ("frameworks/langgraph", "93_frameworks/langgraph"),
        ("frameworks/antigravity", "06_coding_agents/03_antigravity"),
        ("frameworks/claude-agent-sdk", "06_coding_agents/01_claude"),
        ("frameworks/codex", "06_coding_agents/02_codex"),
        ("integrations", "92_integrations"),
        ("observability", "24_observability"),
    ],
)
def test_index_uses_new_folder_only_after_move(
    cookbook: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    old: str,
    new: str,
) -> None:
    path = f"cookbook/{old}/team/example.py"
    stub_archive(
        monkeypatch, {"examples/integrations/demo": f"---\nsource: {path}\n---\n"}
    )
    original = cookbook.parent / path
    replacement = cookbook / new / "team/example.py"
    for source in (original, replacement):
        source.parent.mkdir(parents=True)
        source.touch()

    assert index.main() == 0
    assert f"](../{old}/team/example.py)" in index.INDEX.read_text()
    assert capsys.readouterr().err == ""

    original.unlink()
    sys.argv.append("--check")
    assert index.main() == 1
    sys.argv.pop()
    assert index.main() == 0
    assert f"](../{new}/team/example.py)" in index.INDEX.read_text()
    assert f"from cookbook/{old}/ to cookbook/{new}/" in capsys.readouterr().err
    sys.argv.append("--check")
    assert index.main() == 0

    replacement.unlink()
    assert index.main() == 1


def test_prefix_moves_do_not_match_siblings_or_escape_cookbook(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replacement = cookbook / "92_integrations"
    replacement.mkdir()
    sibling = cookbook / "92_integrations_extra"
    sibling.mkdir()
    (sibling / "example.py").touch()
    stub_archive(
        monkeypatch,
        {"examples/demo": "---\nsource: cookbook/integrations_extra/example.py\n---\n"},
    )
    assert index.main() == 1

    outside = cookbook.parent / "outside.py"
    outside.touch()
    (replacement / "escape.py").symlink_to(outside)
    stub_archive(
        monkeypatch,
        {"examples/demo": "---\nsource: cookbook/integrations/escape.py\n---\n"},
    )
    assert index.main() == 1
    assert not index.INDEX.exists()


@pytest.mark.parametrize(
    "route,path",
    [
        ("examples/models/vercel/basic", "cookbook/90_models/vercel/basic.py"),
        (
            "examples/models/vercel/image-agent",
            "cookbook/90_models/vercel/image_agent.py",
        ),
        ("examples/models/vercel/knowledge", "cookbook/90_models/vercel/knowledge.py"),
        ("examples/models/vercel/retry", "cookbook/90_models/vercel/retry.py"),
        ("examples/models/vercel/tool-use", "cookbook/90_models/vercel/tool_use.py"),
        (
            "examples/reasoning/tools/vercel-reasoning-tools",
            "cookbook/10_reasoning/tools/vercel_reasoning_tools.py",
        ),
        (
            "examples/integrations/observability/atla-op",
            "cookbook/observability/atla_op.py",
        ),
        (
            "examples/memory/integrations/dakera-integration",
            "cookbook/11_memory/integrations/dakera_integration.py",
        ),
    ],
)
def test_retired_integration_is_not_reported_as_a_folder_move(
    route: str,
    path: str,
    cookbook: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    stub_archive(monkeypatch, {route: f"---\nsource: {path}\n---\n"})
    assert index.main() == 0
    assert f"/blob/{index.ARCHIVE_REF}/{path}" in index.INDEX.read_text()
    assert "Resolved" not in capsys.readouterr().err

    stub_archive(monkeypatch, {"examples/other": f"---\nsource: {path}\n---\n"})
    assert index.main() == 1


@pytest.mark.parametrize(
    "name", ["metrics.py", "basic_stream_metrics.py", "basic.py", "agent_flex_tier.py"]
)
def test_openai_responses_moves_only_match_explicit_files(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    old = f"90_models/openai/chat/{name}"
    new = f"90_models/openai/responses/{name}"
    target = cookbook / new
    target.parent.mkdir(parents=True)
    target.touch()
    stub_archive(monkeypatch, {"examples/demo": f"---\nsource: cookbook/{old}\n---\n"})
    assert index.main() == 0
    assert f"](../{new})" in index.INDEX.read_text()

    original = cookbook / old
    original.parent.mkdir(parents=True)
    original.touch()
    assert index.main() == 0
    assert f"](../{old})" in index.INDEX.read_text()

    target.with_name("other.py").touch()
    stub_archive(
        monkeypatch,
        {
            "examples/demo": "---\nsource: cookbook/90_models/openai/chat/other.py\n---\n"
        },
    )
    assert index.main() == 1


def test_legacy_reasoning_link_points_to_constraints_example(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = cookbook / "90_models/openai/agents/reasoning_with_constraints.py"
    target.parent.mkdir(parents=True)
    target.touch()
    stub_archive(
        monkeypatch,
        {
            "examples/demo": "---\nsource: cookbook/90_models/openai/chat/reasoning_o3_mini.py\n---\n"
        },
    )
    assert index.main() == 0
    assert (
        "](../90_models/openai/agents/reasoning_with_constraints.py)"
        in index.INDEX.read_text()
    )


def test_scope_matrix_points_to_runnable_workflow(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = cookbook / "05_agent_os/07_security"
    directory.mkdir(parents=True)
    (directory / "workflow_scopes.py").touch()
    stub_archive(
        monkeypatch,
        {
            "examples/agent-os/security/test-scopes": "---\nsource: cookbook/05_agent_os/07_security/test_scopes.py\n---\n"
        },
    )
    assert index.main() == 0
    assert "](../05_agent_os/07_security/workflow_scopes.py)" in index.INDEX.read_text()


@pytest.mark.parametrize(
    ("original", "target"),
    [
        (
            "models/azure_openai/o3_mini_with_tools.py",
            "02_models/azure_openai/reasoning_with_tools.py",
        ),
        (
            "models/groq/deepseek_plus_claude.py",
            "02_models/groq/gpt_oss_plus_claude.py",
        ),
        (
            "tools/cerebras_llama_reasoning_tools.py",
            "01_tools/cerebras_reasoning_tools.py",
        ),
        ("tools/groq_llama_finance_agent.py", "01_tools/groq_finance_agent.py"),
        ("tools/reasoning_tools.py", "00_quickstart/river_crossing.py"),
        ("models/groq/9_11_or_9_9.py", "02_models/groq/compare_decimals.py"),
    ],
)
def test_reasoning_file_moves_precede_directory_move(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch, original: str, target: str
) -> None:
    folder = cookbook / "16_reasoning"
    path = folder / target
    path.parent.mkdir(parents=True)
    path.touch()
    stub_archive(
        monkeypatch,
        {"examples/demo": f"---\nsource: cookbook/10_reasoning/{original}\n---\n"},
    )
    assert index.main() == 0
    assert f"](../16_reasoning/{target})" in index.INDEX.read_text()


def test_mongo_related_example_uses_moved_storage(
    cookbook: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = cookbook / "10_storage/03_databases/mongo/mongodb_for_agent.py"
    path.parent.mkdir(parents=True)
    path.touch()
    stub_archive(
        monkeypatch,
        {"examples/storage/mongo/mongodb-for-agent": "An illustrative MongoDB guide."},
    )
    assert index.main() == 0
    assert (
        "](../10_storage/03_databases/mongo/mongodb_for_agent.py) (related)"
        in index.INDEX.read_text()
    )
