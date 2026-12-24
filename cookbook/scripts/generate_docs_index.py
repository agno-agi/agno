#!/usr/bin/env python3
"""Build the cookbook's documentation index from a committed agno-docs tree."""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import tarfile
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from typing import Iterator
from urllib.parse import quote

import yaml

COOKBOOK = Path(__file__).resolve().parents[1]
INDEX = COOKBOOK / "99_docs/INDEX.md"
DOCS_REF = "d523a641af575dcff4f785085b50a51c4e4aa2ac"

# Remove each one-way mapping when the pinned docs use the new paths.
MOVED_FILES = {
    "cookbook/90_models/openai/chat/reasoning_o3_mini.py": "cookbook/90_models/openai/chat/reasoning_with_constraints.py",
    "cookbook/10_reasoning/models/azure_openai/o3_mini_with_tools.py": "cookbook/16_reasoning/models/azure_openai/reasoning_with_tools.py",
    "cookbook/10_reasoning/models/groq/deepseek_plus_claude.py": "cookbook/16_reasoning/models/groq/gpt_oss_plus_claude.py",
    "cookbook/10_reasoning/tools/cerebras_llama_reasoning_tools.py": "cookbook/16_reasoning/tools/cerebras_reasoning_tools.py",
    "cookbook/10_reasoning/tools/groq_llama_finance_agent.py": "cookbook/16_reasoning/tools/groq_finance_agent.py",
    "cookbook/05_agent_os/07_security/test_scopes.py": "cookbook/05_agent_os/07_security/workflow_scopes.py",
    "cookbook/90_models/openai/chat/metrics.py": "cookbook/90_models/openai/responses/metrics.py",
    "cookbook/90_models/openai/chat/basic_stream_metrics.py": "cookbook/90_models/openai/responses/basic_stream_metrics.py",
}
# List nested folder moves before their parent.
MOVED_PREFIXES = {
    "cookbook/02_agents/16_skills/": "cookbook/17_skills/",
    "cookbook/06_storage/": "cookbook/10_storage/",
    "cookbook/07_knowledge/": "cookbook/11_knowledge/",
    "cookbook/08_learning/06_quick_tests/": "cookbook/15_learning/06_variations/",
    "cookbook/08_learning/": "cookbook/15_learning/",
    "cookbook/09_evals/": "cookbook/20_evals/",
    "cookbook/10_reasoning/": "cookbook/16_reasoning/",
    "cookbook/11_memory/": "cookbook/14_memory/",
    "cookbook/93_components/": "cookbook/05_agent_os/34_components/",
    "cookbook/data_labeling/": "cookbook/23_data_labeling/",
    "cookbook/frameworks/00_quickstart/": "cookbook/93_frameworks/00_quickstart/",
    "cookbook/frameworks/dspy/": "cookbook/93_frameworks/dspy/",
    "cookbook/frameworks/langgraph/": "cookbook/93_frameworks/langgraph/",
    "cookbook/frameworks/antigravity/": "cookbook/06_coding_agents/antigravity/",
    "cookbook/frameworks/claude-agent-sdk/": "cookbook/06_coding_agents/claude-agent-sdk/",
    "cookbook/frameworks/codex/": "cookbook/06_coding_agents/codex/",
    "cookbook/integrations/": "cookbook/92_integrations/",
    "cookbook/observability/": "cookbook/24_observability/",
}

# Guides can name a file without linking its cookbook counterpart.
RELATED = {
    # These guides include the example inline, sometimes inside a setup step.
    "context/agent/datetime-instructions": [
        "cookbook/02_agents/03_context_management/instructions.py"
    ],
    "context/team/filter-tool-calls-from-history": [
        "cookbook/03_teams/09_context_management/filter_tool_calls_from_history.py"
    ],
    "dependencies/agent/access-dependencies-in-tool": [
        "cookbook/02_agents/15_dependencies/dependencies_in_tools.py"
    ],
    "dependencies/agent/add-dependencies-to-context": [
        "cookbook/02_agents/15_dependencies/dependencies_in_context.py"
    ],
    "history/team/history-of-members": [
        "cookbook/03_teams/01_quickstart/06_history_of_members.py"
    ],
    "models/providers/gateways/cerebras-openai/usage/basic": [
        "cookbook/90_models/cerebras_openai/basic.py"
    ],
    "models/providers/gateways/cerebras/usage/basic": [
        "cookbook/90_models/cerebras/basic.py"
    ],
    "models/providers/gateways/cloudflare/usage/basic": [
        "cookbook/90_models/cloudflare/basic.py"
    ],
    "models/providers/gateways/cloudflare/usage/switch-model": [
        "cookbook/90_models/cloudflare/switch_model.py"
    ],
    "models/providers/gateways/cloudflare/usage/tool-use": [
        "cookbook/90_models/cloudflare/tool_use.py"
    ],
    "models/providers/gateways/cometapi/usage/tool-use": [
        "cookbook/90_models/cometapi/tool_use.py"
    ],
    "models/providers/gateways/huggingface/usage/tool-use": [
        "cookbook/90_models/huggingface/tool_use.py"
    ],
    "models/providers/gateways/langdb/usage/basic": [
        "cookbook/90_models/langdb/basic.py"
    ],
    "models/providers/native/deepseek/usage/reasoning-effort": [
        "cookbook/90_models/deepseek/reasoning_effort.py"
    ],
    "models/providers/native/deepseek/usage/thinking-mode": [
        "cookbook/90_models/deepseek/thinking_mode.py"
    ],
    "models/providers/native/google/gemini-interactions": [
        "cookbook/90_models/google/gemini_interactions/multi_turn.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research": [
        "cookbook/90_models/google/gemini_interactions/deep_research.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-collaborative-planning": [
        "cookbook/90_models/google/gemini_interactions/deep_research_collaborative_planning.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-mcp": [
        "cookbook/90_models/google/gemini_interactions/deep_research_mcp.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-multi-turn": [
        "cookbook/90_models/google/gemini_interactions/deep_research_multi_turn.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-multimodal": [
        "cookbook/90_models/google/gemini_interactions/deep_research_multimodal.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-streaming": [
        "cookbook/90_models/google/gemini_interactions/deep_research_streaming.py"
    ],
    "models/providers/native/google/usage/interactions-deep-research-visualization": [
        "cookbook/90_models/google/gemini_interactions/deep_research_visualization.py"
    ],
    "models/providers/native/inception/usage/basic": [
        "cookbook/90_models/inception/basic.py"
    ],
    "models/providers/native/inception/usage/tool-use": [
        "cookbook/90_models/inception/tool_use.py"
    ],
    "models/providers/native/meta/usage/basic": [
        "cookbook/90_models/meta/llama/basic.py"
    ],
    "models/providers/native/minimax/usage/basic": [
        "cookbook/90_models/minimax/basic.py"
    ],
    "models/providers/native/mistral/usage/basic": [
        "cookbook/90_models/mistral/basic.py"
    ],
    "models/providers/native/mistral/usage/tool-use": [
        "cookbook/90_models/mistral/tool_use.py"
    ],
    "models/providers/native/xiaomi/usage/basic": [
        "cookbook/90_models/xiaomi/basic.py"
    ],
    "models/providers/native/xiaomi/usage/reasoning-agent": [
        "cookbook/90_models/xiaomi/reasoning_agent.py"
    ],
    "models/providers/native/xiaomi/usage/string-model": [
        "cookbook/90_models/xiaomi/string_model.py"
    ],
    "models/providers/native/xiaomi/usage/thinking-mode": [
        "cookbook/90_models/xiaomi/thinking_mode.py"
    ],
    "models/providers/native/xiaomi/usage/tool-use": [
        "cookbook/90_models/xiaomi/tool_use.py"
    ],
    "multimodal/agent/usage/audio-streaming": [
        "cookbook/02_agents/12_multimodal/audio_streaming.py"
    ],
    "multimodal/agent/usage/image-to-structured-output": [
        "cookbook/02_agents/12_multimodal/image_to_structured_output.py"
    ],
    "multimodal/agent/usage/image-to-text": [
        "cookbook/02_agents/12_multimodal/image_to_text.py"
    ],
    "multimodal/team/usage/audio-to-text": [
        "cookbook/03_teams/19_multimodal/audio_to_text.py"
    ],
    "multimodal/team/usage/image-to-structured-output": [
        "cookbook/03_teams/19_multimodal/image_to_structured_output.py"
    ],
    "multimodal/team/usage/image-to-text": [
        "cookbook/03_teams/19_multimodal/image_to_text.py"
    ],
    "state/team/change-state-on-run": [
        "cookbook/03_teams/21_state/change_state_on_run.py"
    ],
    "state/team/overview": [
        "cookbook/03_teams/21_state/overwrite_stored_session_state.py"
    ],
    "tools/mcp/usage/notion": ["cookbook/91_tools/mcp/notion_mcp_agent.py"],
    "tools/toolkits/others/google-slides": ["cookbook/91_tools/google/slides/basic.py"],
    "tools/usage/team-with-custom-tools": [
        "cookbook/03_teams/03_tools/custom_tools.py"
    ],
    "knowledge/published-pages": [
        "cookbook/11_knowledge/06_docs_knowledge/01_index.py",
        "cookbook/11_knowledge/06_docs_knowledge/04_refresh.py",
        "cookbook/11_knowledge/06_docs_knowledge/07_full_page.py",
        "cookbook/11_knowledge/06_docs_knowledge/10_page_context.py",
        "cookbook/11_knowledge/06_docs_knowledge/11_shared_tools.py",
    ],
    "knowledge/vector-stores/elasticsearch/overview": [
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/01_vector_search.py",
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/02_async_search.py",
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/03_hybrid_search.py",
    ],
    "knowledge/vector-stores/elasticsearch/usage/elasticsearch-db": [
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/01_vector_search.py"
    ],
    "knowledge/vector-stores/elasticsearch/usage/async-elasticsearch-db": [
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/02_async_search.py"
    ],
    "knowledge/vector-stores/elasticsearch/usage/elasticsearch-db-hybrid-search": [
        "cookbook/11_knowledge/05_integrations/vector_dbs/elasticsearch/03_hybrid_search.py"
    ],
    "models/providers/local/llmman/usage/basic": ["cookbook/90_models/llmman/basic.py"],
    "models/providers/local/llmman/usage/structured-output": [
        "cookbook/90_models/llmman/structured_output.py"
    ],
    "models/providers/local/llmman/usage/tool-use": [
        "cookbook/90_models/llmman/tool_use.py"
    ],
    "examples/agent-os/factories/input-schema-factory": [
        "cookbook/05_agent_os/21_factories/02_with_input_schema.py"
    ],
    "agent-os/run-your-os": ["cookbook/99_docs/agno_assist.py"],
    "sdk/setup": ["cookbook/99_docs/sorting_hat.py", "cookbook/99_docs/workbench.py"],
    "examples/storage/mongo/mongodb-for-agent": [
        "cookbook/10_storage/mongo/mongodb_for_agent.py"
    ],
    "examples/tools/docling-tools": [
        "cookbook/91_tools/docling_tools/basic_examples.py"
    ],
    "tools/toolkits/others/docling": [
        "cookbook/91_tools/docling_tools/basic_examples.py"
    ],
    "examples/tools/mcp/parallel": ["cookbook/91_tools/mcp/parallel.py"],
}

# Only these exact pages can link to a retired script at its last verified revision.
ARCHIVE_REF = "8f36eaf2d18e91afa7b327eec66a3cd3685dcb87"
RETIRED = {
    "examples/integrations/observability/atla-op": "cookbook/observability/atla_op.py",
    "examples/memory/integrations/dakera-integration": "cookbook/11_memory/integrations/dakera_integration.py",
    "examples/models/aimlapi/image-agent-bytes": "cookbook/90_models/aimlapi/image_agent_bytes.py",
    "examples/models/openai/responses/reasoning-o3-mini": "cookbook/90_models/openai/responses/reasoning_o3_mini.py",
    "examples/reasoning/models/azure-ai-foundry/reasoning-model-deepseek": "cookbook/10_reasoning/models/azure_ai_foundry/reasoning_model_deepseek.py",
    "examples/reasoning/models/azure-ai-foundry/reasoning-model-stream-deepseek": "cookbook/10_reasoning/models/azure_ai_foundry/reasoning_model_stream_deepseek.py",
    "examples/reasoning/models/openai/o3-mini": "cookbook/10_reasoning/models/openai/o3_mini.py",
    "examples/reasoning/models/openai/o3-mini-with-tools": "cookbook/10_reasoning/models/openai/o3_mini_with_tools.py",
    "examples/tools/dalle-tools": "cookbook/91_tools/dalle_tools.py",
    "tools/toolkits/others/dalle": "cookbook/91_tools/dalle_tools.py",
}

SOURCE_PATH = r"cookbook/[-\w./]+\.py\b"
GITHUB_LINK = re.compile(r"github\.com/agno-agi/agno/blob/[^/]+/(" + SOURCE_PATH + ")")
FENCE_TITLE = re.compile(
    r"""(?m)^```(?:python|py)\b.*?\btitle=["'](""" + SOURCE_PATH + r""")["']"""
)
EXAMPLE_PATH = re.compile(r"(?<![\w./])" + SOURCE_PATH)
PYTHON_FENCE = re.compile(r"(?m)^\s*(?:`{3,}|~{3,})(?:python|py)\b")


def read_pages(repo: Path, revision: str) -> Iterator[tuple[str, dict, str]]:
    """Read only tracked pages from Git, including in a dirty checkout."""
    archive = subprocess.check_output(
        ["git", "-C", str(repo), "archive", revision, "--", "content/docs"]
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
        for member in tree:
            if not member.isfile() or not member.name.endswith(".mdx"):
                continue
            parts = Path(member.name).relative_to("content/docs").with_suffix("").parts
            if "_snippets" in parts:
                continue
            route = "/".join(
                part for part in parts if not part.startswith("(")
            ).removesuffix("/index")
            page = tree.extractfile(member)
            assert page is not None
            text = page.read().decode()
            header = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
            metadata = yaml.safe_load(header[1]) if header else {}
            yield route, metadata or {}, text


def references(route: str, metadata: dict, text: str) -> tuple[list[str], str]:
    """Keep explicit source metadata distinct from illustrative code."""
    for key, label in [("source", ""), ("curated_source", "curated")]:
        if key in metadata:
            return [metadata[key]], label
    paths = set(GITHUB_LINK.findall(text)) | set(FENCE_TITLE.findall(text))
    if route.startswith("examples/"):
        paths.update(EXAMPLE_PATH.findall(text))
    paths.update(RELATED.get(route, []))
    return sorted(paths), "related"


def script_link(route: str, path: str, moves: Counter[str]) -> tuple[str, bool]:
    if (
        not isinstance(path, str)
        or not re.fullmatch(SOURCE_PATH, path)
        or ".." in Path(path).parts
    ):
        raise ValueError(f"{route} has an invalid cookbook path {path!r}")
    source = COOKBOOK.parent / path
    if not source.exists() and not source.is_symlink():
        if path in MOVED_FILES:
            source = COOKBOOK.parent / MOVED_FILES[path]
            if source.is_file():
                moves[path] += 1
        else:
            for old, new in MOVED_PREFIXES.items():
                if path.startswith(old):
                    source = COOKBOOK.parent / (new + path.removeprefix(old))
                    if source.is_file():
                        moves[old] += 1
                    break
    if source.is_file() and source.resolve().is_relative_to(COOKBOOK):
        target = os.path.relpath(source, INDEX.parent).replace(os.sep, "/")
        archived = False
    elif RETIRED.get(route) == path:
        archived = True
        target = f"https://github.com/agno-agi/agno/blob/{ARCHIVE_REF}/{path}"
    else:
        raise ValueError(f"{route} points to a missing script {path}")
    return f"[`{source.name}`]({target})", archived


def render(repo: Path, revision: str) -> str:
    moves: Counter[str] = Counter()
    groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for route, metadata, text in sorted(
        read_pages(repo, revision), key=lambda page: page[0]
    ):
        example = route.startswith("examples/")
        paths, label = references(route, metadata, text)
        if not paths and not (example and PYTHON_FENCE.search(text)):
            continue
        title = metadata.get("title") or route
        row = f"- [{title}](https://docs.agno.com/{quote(route)})"
        if not paths:
            groups["Standalone examples"].append((route, row))
            continue
        links, archived = zip(*(script_link(route, path, moves) for path in paths))
        if any(archived):
            group = "Historical scripts"
        elif example:
            topic = route.split("/")[1]
            group = {"agent-os": "AgentOS"}.get(topic, topic.capitalize())
        else:
            group = "Related guides"
        row += " · " + ", ".join(links)
        if label and example:
            row += f" ({label})"
        groups[group].append((route, row))

    for old, count in sorted(moves.items()):
        new = MOVED_FILES.get(old) or MOVED_PREFIXES[old]
        print(
            f"Resolved {count} docs links from {old} to {new}",
            file=sys.stderr,
        )
    if not groups:
        raise ValueError("No cookbook examples found under content/docs")
    tail = ["Related guides", "Standalone examples", "Historical scripts"]
    sections = sorted(groups.keys() - set(tail)) + [
        key for key in tail if key in groups
    ]
    lines = [
        "# Documentation examples",
        "",
        "Open a page on docs.agno.com or follow the filename to its cookbook script.",
        "The docs declare a source for each example unless marked *related*.",
        "*Curated* pages adapt a source by hand. [How to update this index](README.md#update-the-index)",
        "",
    ]
    for section in sections:
        slug = section.lower().replace(" ", "-")
        lines.append(f"- [{section}](#{slug}) ({len(groups[section])})")
    descriptions = {
        "Related guides": "These guides refer to scripts or illustrate the same task. Their snippets can differ.",
        "Standalone examples": "These pages include Python code without an identified cookbook script.",
        "Historical scripts": "These pages reference retired scripts. File links open an earlier version on GitHub.",
    }
    for section in sections:
        lines.extend(["", f"## {section}", ""])
        if section in descriptions:
            lines.extend([descriptions[section], ""])
        if section == "Models":
            providers = {
                name: [row for _, row in rows]
                for name, rows in groupby(
                    groups[section],
                    key=lambda page: (
                        page[0].split("/")[2] if page[0].count("/") > 2 else "overview"
                    ),
                )
            }
            lines.append(" · ".join(f"[{name}](#{name})" for name in providers))
            for name, rows in providers.items():
                lines.extend(["", f"### {name}", "", *rows])
        else:
            lines.extend(row for _, row in groups[section])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--docs-repo", type=Path, required=True, help="Local agno-docs Git checkout"
    )
    parser.add_argument(
        "--docs-ref",
        default=DOCS_REF,
        help="Full docs commit ID (defaults to the pinned commit)",
    )
    parser.add_argument(
        "--check", action="store_true", help="Fail if INDEX.md needs to be regenerated"
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.docs_ref):
        parser.error("--docs-ref must be a full Git commit ID")
    try:
        content = render(args.docs_repo, args.docs_ref)
        if args.check:
            if not INDEX.exists() or INDEX.read_text(encoding="utf-8") != content:
                print(
                    "99_docs/INDEX.md is stale. Regenerate it without --check.",
                    file=sys.stderr,
                )
                return 1
        else:
            INDEX.write_text(content, encoding="utf-8")
    except (
        ValueError,
        OSError,
        subprocess.CalledProcessError,
        yaml.YAMLError,
    ) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
