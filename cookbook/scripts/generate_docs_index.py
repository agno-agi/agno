#!/usr/bin/env python3
"""Build the cookbook's documentation index from a committed agno-docs tree."""

from __future__ import annotations

import argparse
import io
import json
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
    "cookbook/02_agents/04_tools/01_callable_tools.py": "cookbook/02_agents/03_tools/callable_tools.py",
    "cookbook/02_agents/04_tools/02_session_state_tools.py": "cookbook/02_agents/03_tools/session_state_tools.py",
    "cookbook/02_agents/04_tools/03_team_callable_members.py": "cookbook/02_agents/03_tools/team_callable_members.py",
    "cookbook/02_agents/04_tools/04_tools_with_literal_type_param.py": "cookbook/02_agents/03_tools/tools_with_literal_type_param.py",
    "cookbook/02_agents/17_fallback_models/01_basic_fallback.py": "cookbook/02_agents/15_fallback_models/basic_fallback.py",
    "cookbook/02_agents/17_fallback_models/02_error_specific_fallbacks.py": "cookbook/02_agents/15_fallback_models/error_specific_fallbacks.py",
    "cookbook/02_agents/17_fallback_models/03_mid_run_fallback.py": "cookbook/02_agents/15_fallback_models/mid_run_fallback.py",
    "cookbook/02_agents/17_fallback_models/04_fallback_callback.py": "cookbook/02_agents/15_fallback_models/fallback_callback.py",
    "cookbook/02_agents/18_checkpointing/01_crash_recovery.py": "cookbook/02_agents/16_checkpointing/crash_recovery.py",
    "cookbook/02_agents/18_checkpointing/02_tool_error_persistence.py": "cookbook/02_agents/16_checkpointing/tool_error_persistence.py",
    "cookbook/02_agents/18_checkpointing/03_checkpoint_endpoints.py": "cookbook/02_agents/16_checkpointing/checkpoint_endpoints.py",
    "cookbook/02_agents/19_regenerate/01_regenerate.py": "cookbook/02_agents/17_regenerate/regenerate.py",
    "cookbook/02_agents/20_time_travel/01_continue_from.py": "cookbook/02_agents/18_time_travel/continue_from.py",
    "cookbook/02_agents/20_time_travel/02_fork_run.py": "cookbook/02_agents/18_time_travel/fork_run.py",
    "cookbook/02_agents/21_fork_session/01_fork_session.py": "cookbook/02_agents/19_fork_session/fork_session.py",
    "cookbook/02_agents/22_result_offloading/01_offload_tool_results.py": "cookbook/02_agents/20_result_offloading/offload_tool_results.py",
    "cookbook/02_agents/22_result_offloading/02_result_store.py": "cookbook/02_agents/20_result_offloading/result_store.py",
    "cookbook/02_agents/22_result_offloading/03_where_results_live.py": "cookbook/02_agents/20_result_offloading/where_results_live.py",
    "cookbook/02_agents/22_result_offloading/04_custom_store_settings.py": "cookbook/02_agents/20_result_offloading/custom_store_settings.py",
    "cookbook/02_agents/22_result_offloading/05_payloads_on_disk.py": "cookbook/02_agents/20_result_offloading/payloads_on_disk.py",
    "cookbook/02_agents/22_result_offloading/06_postgres_layout.py": "cookbook/02_agents/20_result_offloading/postgres_layout.py",
    "cookbook/02_agents/22_result_offloading/07_delete_session_cascade.py": "cookbook/02_agents/20_result_offloading/delete_session_cascade.py",
    "cookbook/02_agents/22_result_offloading/08_focused_readback.py": "cookbook/02_agents/20_result_offloading/focused_readback.py",
    "cookbook/03_teams/01_quickstart/01_basic_coordination.py": "cookbook/03_teams/00_quickstart/basic_coordination.py",
    "cookbook/03_teams/01_quickstart/02_respond_directly_router_team.py": "cookbook/03_teams/00_quickstart/route_to_specialist.py",
    "cookbook/03_teams/01_quickstart/03_delegate_to_all_members.py": "cookbook/03_teams/00_quickstart/delegate_to_all_members.py",
    "cookbook/03_teams/01_quickstart/04_respond_directly_with_history.py": "cookbook/03_teams/06_session/route_with_history.py",
    "cookbook/03_teams/01_quickstart/05_team_history.py": "cookbook/03_teams/06_session/team_history.py",
    "cookbook/03_teams/01_quickstart/06_history_of_members.py": "cookbook/03_teams/06_session/member_history.py",
    "cookbook/03_teams/01_quickstart/07_share_member_interactions.py": "cookbook/03_teams/08_context_management/share_member_interactions.py",
    "cookbook/03_teams/01_quickstart/08_concurrent_member_agents.py": "cookbook/03_teams/01_modes/broadcast/concurrent_member_agents.py",
    "cookbook/03_teams/01_quickstart/09_caching.py": "cookbook/03_teams/13_run_control/response_caching.py",
    "cookbook/03_teams/01_quickstart/broadcast_mode.py": "cookbook/03_teams/01_modes/broadcast/review_undo_send.py",
    "cookbook/03_teams/01_quickstart/nested_teams.py": "cookbook/03_teams/01_modes/coordinate/nested_teams.py",
    "cookbook/03_teams/01_quickstart/task_mode.py": "cookbook/03_teams/01_modes/tasks/plan_and_test.py",
    "cookbook/03_teams/02_modes/broadcast/01_basic.py": "cookbook/03_teams/01_modes/broadcast/customer_feedback.py",
    "cookbook/03_teams/02_modes/broadcast/02_debate.py": "cookbook/03_teams/01_modes/broadcast/debate.py",
    "cookbook/03_teams/02_modes/broadcast/03_research_sweep.py": "cookbook/03_teams/01_modes/broadcast/research_sweep.py",
    "cookbook/03_teams/02_modes/broadcast/04_structured_debate.py": "cookbook/03_teams/01_modes/broadcast/structured_debate.py",
    "cookbook/03_teams/02_modes/coordinate/01_basic.py": "cookbook/03_teams/01_modes/coordinate/research_and_write.py",
    "cookbook/03_teams/02_modes/coordinate/02_with_tools.py": "cookbook/03_teams/01_modes/coordinate/with_tools.py",
    "cookbook/03_teams/02_modes/coordinate/03_structured_output.py": "cookbook/03_teams/01_modes/coordinate/structured_output.py",
    "cookbook/03_teams/02_modes/route/01_basic.py": "cookbook/03_teams/01_modes/route/language_router.py",
    "cookbook/03_teams/02_modes/route/02_specialist_router.py": "cookbook/03_teams/01_modes/route/specialist_router.py",
    "cookbook/03_teams/02_modes/route/03_with_fallback.py": "cookbook/03_teams/01_modes/route/with_fallback.py",
    "cookbook/03_teams/02_modes/tasks/01_basic.py": "cookbook/03_teams/01_modes/tasks/edit_an_article.py",
    "cookbook/03_teams/02_modes/tasks/02_parallel.py": "cookbook/03_teams/01_modes/tasks/parallel_reviews.py",
    "cookbook/03_teams/02_modes/tasks/03_dependencies.py": "cookbook/03_teams/01_modes/tasks/energy_report.py",
    "cookbook/03_teams/02_modes/tasks/04_basic_task_mode.py": "cookbook/03_teams/01_modes/tasks/revise_a_briefing.py",
    "cookbook/03_teams/02_modes/tasks/05_parallel_tasks.py": "cookbook/03_teams/01_modes/tasks/pilot_decision.py",
    "cookbook/03_teams/02_modes/tasks/06_task_mode_with_tools.py": "cookbook/03_teams/01_modes/tasks/task_mode_with_tools.py",
    "cookbook/03_teams/02_modes/tasks/07_async_task_mode.py": "cookbook/03_teams/01_modes/tasks/async_task_mode.py",
    "cookbook/03_teams/02_modes/tasks/08_dependency_chain.py": "cookbook/03_teams/01_modes/tasks/dependency_chain.py",
    "cookbook/03_teams/02_modes/tasks/09_custom_tools.py": "cookbook/03_teams/01_modes/tasks/custom_tools.py",
    "cookbook/03_teams/02_modes/tasks/10_multi_run_session.py": "cookbook/03_teams/01_modes/tasks/multi_run_session.py",
    "cookbook/03_teams/02_modes/tasks/11_streaming_events.py": "cookbook/03_teams/01_modes/tasks/streaming_events.py",
    "cookbook/03_teams/02_modes/tasks_stream.py": "cookbook/03_teams/01_modes/tasks/live_task_list.py",
    "cookbook/03_teams/05_knowledge/01_team_with_knowledge.py": "cookbook/03_teams/04_knowledge/team_with_knowledge.py",
    "cookbook/03_teams/05_knowledge/02_team_with_knowledge_filters.py": "cookbook/03_teams/04_knowledge/team_with_knowledge_filters.py",
    "cookbook/03_teams/05_knowledge/03_team_with_agentic_knowledge_filters.py": "cookbook/03_teams/04_knowledge/team_with_agentic_knowledge_filters.py",
    "cookbook/03_teams/05_knowledge/04_team_with_custom_retriever.py": "cookbook/03_teams/04_knowledge/team_with_custom_retriever.py",
    "cookbook/03_teams/05_knowledge/05_team_update_knowledge.py": "cookbook/03_teams/04_knowledge/team_update_knowledge.py",
    "cookbook/03_teams/06_memory/01_team_with_memory_manager.py": "cookbook/03_teams/05_memory/team_with_memory_manager.py",
    "cookbook/03_teams/06_memory/02_team_with_agentic_memory.py": "cookbook/03_teams/05_memory/team_with_agentic_memory.py",
    "cookbook/03_teams/06_memory/03_memories_in_context.py": "cookbook/03_teams/05_memory/memories_in_context.py",
    "cookbook/03_teams/12_learning/01_team_always_learn.py": "cookbook/03_teams/11_learning/team_always_learn.py",
    "cookbook/03_teams/12_learning/02_team_configured_learning.py": "cookbook/03_teams/11_learning/team_configured_learning.py",
    "cookbook/03_teams/12_learning/03_team_entity_memory.py": "cookbook/03_teams/11_learning/team_entity_memory.py",
    "cookbook/03_teams/12_learning/04_team_session_planning.py": "cookbook/03_teams/11_learning/team_session_planning.py",
    "cookbook/03_teams/12_learning/05_team_learned_knowledge.py": "cookbook/03_teams/11_learning/team_learned_knowledge.py",
    "cookbook/03_teams/12_learning/06_team_decision_log.py": "cookbook/03_teams/11_learning/team_decision_log.py",
    "cookbook/03_teams/12_learning/07_team_user_profile.py": "cookbook/03_teams/11_learning/team_user_profile.py",
    "cookbook/03_teams/12_learning/08_team_user_memory.py": "cookbook/03_teams/11_learning/team_user_memory.py",
    "cookbook/03_teams/12_learning/09_team_async_learning.py": "cookbook/03_teams/11_learning/team_async_learning.py",
    "cookbook/03_teams/12_learning/10_team_agentic_learning.py": "cookbook/03_teams/11_learning/team_agentic_learning.py",
    "cookbook/03_teams/15_distributed_rag/01_distributed_rag_pgvector.py": "cookbook/03_teams/14_distributed_rag/distributed_rag_pgvector.py",
    "cookbook/03_teams/15_distributed_rag/02_distributed_rag_lancedb.py": "cookbook/03_teams/14_distributed_rag/distributed_rag_lancedb.py",
    "cookbook/03_teams/15_distributed_rag/03_distributed_rag_with_reranking.py": "cookbook/03_teams/14_distributed_rag/distributed_rag_with_reranking.py",
    "cookbook/03_teams/16_search_coordination/01_coordinated_agentic_rag.py": "cookbook/03_teams/15_search_coordination/coordinated_agentic_rag.py",
    "cookbook/03_teams/16_search_coordination/02_coordinated_reasoning_rag.py": "cookbook/03_teams/15_search_coordination/coordinated_reasoning_rag.py",
    "cookbook/03_teams/16_search_coordination/03_distributed_infinity_search.py": "cookbook/03_teams/15_search_coordination/distributed_infinity_search.py",
    "cookbook/03_teams/17_fallback_models/01_basic_fallback.py": "cookbook/03_teams/17_fallback_models/basic_fallback.py",
    "cookbook/03_teams/17_fallback_models/02_error_specific_fallbacks.py": "cookbook/03_teams/17_fallback_models/error_specific_fallbacks.py",
    "cookbook/03_teams/22_metrics/01_team_metrics.py": "cookbook/03_teams/22_metrics/team_metrics.py",
    "cookbook/03_teams/22_metrics/02_team_streaming_metrics.py": "cookbook/03_teams/22_metrics/team_streaming_metrics.py",
    "cookbook/03_teams/22_metrics/03_team_session_metrics.py": "cookbook/03_teams/22_metrics/team_session_metrics.py",
    "cookbook/03_teams/22_metrics/04_team_tool_metrics.py": "cookbook/03_teams/22_metrics/team_tool_metrics.py",
    "cookbook/03_teams/22_metrics/05_team_eval_metrics.py": "cookbook/03_teams/22_metrics/team_eval_metrics.py",
    "cookbook/03_teams/22_metrics/06_loop_team_and_member_metrics.py": "cookbook/03_teams/22_metrics/loop_team_and_member_metrics.py",
    "cookbook/03_teams/23_checkpointing/01_crash_recovery.py": "cookbook/03_teams/23_checkpointing/crash_recovery.py",
    "cookbook/03_teams/23_checkpointing/02_tool_error_persistence.py": "cookbook/03_teams/23_checkpointing/tool_error_persistence.py",
    "cookbook/03_teams/23_checkpointing/03_checkpoint_endpoints.py": "cookbook/03_teams/23_checkpointing/checkpoint_endpoints.py",
    "cookbook/03_teams/23_remote_agents/01_basic_remote_member.py": "cookbook/03_teams/24_remote_agents/basic_remote_member.py",
    "cookbook/03_teams/24_regenerate/01_regenerate.py": "cookbook/03_teams/25_regenerate/regenerate.py",
    "cookbook/03_teams/25_time_travel/01_continue_from.py": "cookbook/03_teams/26_time_travel/continue_from.py",
    "cookbook/03_teams/25_time_travel/02_fork_run.py": "cookbook/03_teams/26_time_travel/fork_run.py",
    "cookbook/03_teams/26_fork_session/01_fork_session.py": "cookbook/03_teams/27_fork_session/fork_session.py",
    "cookbook/00_quickstart/agent_with_structured_output.py": "cookbook/02_agents/01_input_output/structured_quote.py",
    "cookbook/00_quickstart/agent_with_typed_input_output.py": "cookbook/02_agents/01_input_output/typed_research_request.py",
    "cookbook/00_quickstart/agent_with_storage.py": "cookbook/02_agents/04_state_and_session/research_session.py",
    "cookbook/00_quickstart/agent_with_state_management.py": "cookbook/02_agents/04_state_and_session/watchlist.py",
    "cookbook/00_quickstart/agent_with_guardrails.py": "cookbook/02_agents/07_guardrails/research_guardrails.py",
    "cookbook/00_quickstart/human_in_the_loop.py": "cookbook/02_agents/09_human_in_the_loop/approve_research_brief.py",
    "cookbook/00_quickstart/agent_search_over_knowledge.py": "cookbook/00_quickstart/agent_with_knowledge.py",
    "cookbook/00_quickstart/multi_agent_team.py": "cookbook/00_quickstart/team.py",
    "cookbook/00_quickstart/sequential_workflow.py": "cookbook/00_quickstart/workflow.py",
    "cookbook/00_quickstart/run.py": "cookbook/00_quickstart/agent_os.py",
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
    "cookbook/02_agents/01_quickstart/": "cookbook/02_agents/00_quickstart/",
    "cookbook/02_agents/02_input_output/": "cookbook/02_agents/01_input_output/",
    "cookbook/02_agents/03_context_management/": "cookbook/02_agents/02_context_management/",
    "cookbook/02_agents/04_tools/": "cookbook/02_agents/03_tools/",
    "cookbook/02_agents/05_state_and_session/": "cookbook/02_agents/04_state_and_session/",
    "cookbook/02_agents/06_memory_and_learning/": "cookbook/02_agents/05_memory_and_learning/",
    "cookbook/02_agents/07_knowledge/": "cookbook/02_agents/06_knowledge/",
    "cookbook/02_agents/08_guardrails/": "cookbook/02_agents/07_guardrails/",
    "cookbook/02_agents/09_hooks/": "cookbook/02_agents/08_hooks/",
    "cookbook/02_agents/10_human_in_the_loop/": "cookbook/02_agents/09_human_in_the_loop/",
    "cookbook/02_agents/11_approvals/": "cookbook/02_agents/10_approvals/",
    "cookbook/02_agents/12_multimodal/": "cookbook/02_agents/11_multimodal/",
    "cookbook/02_agents/13_reasoning/": "cookbook/02_agents/12_reasoning/",
    "cookbook/02_agents/14_advanced/": "cookbook/02_agents/13_advanced/",
    "cookbook/02_agents/15_dependencies/": "cookbook/02_agents/14_dependencies/",
    "cookbook/02_agents/17_fallback_models/": "cookbook/02_agents/15_fallback_models/",
    "cookbook/02_agents/18_checkpointing/": "cookbook/02_agents/16_checkpointing/",
    "cookbook/02_agents/19_regenerate/": "cookbook/02_agents/17_regenerate/",
    "cookbook/02_agents/20_time_travel/": "cookbook/02_agents/18_time_travel/",
    "cookbook/02_agents/21_fork_session/": "cookbook/02_agents/19_fork_session/",
    "cookbook/02_agents/22_result_offloading/": "cookbook/02_agents/20_result_offloading/",
    "cookbook/02_agents/16_skills/": "cookbook/17_skills/",
    "cookbook/03_teams/01_quickstart/": "cookbook/03_teams/00_quickstart/",
    "cookbook/03_teams/02_modes/": "cookbook/03_teams/01_modes/",
    "cookbook/03_teams/03_tools/": "cookbook/03_teams/02_tools/",
    "cookbook/03_teams/04_structured_input_output/": "cookbook/03_teams/03_structured_input_output/",
    "cookbook/03_teams/05_knowledge/": "cookbook/03_teams/04_knowledge/",
    "cookbook/03_teams/06_memory/": "cookbook/03_teams/05_memory/",
    "cookbook/03_teams/07_session/": "cookbook/03_teams/06_session/",
    "cookbook/03_teams/08_streaming/": "cookbook/03_teams/07_streaming/",
    "cookbook/03_teams/09_context_management/": "cookbook/03_teams/08_context_management/",
    "cookbook/03_teams/10_context_compression/": "cookbook/03_teams/09_context_compression/",
    "cookbook/03_teams/11_reasoning/": "cookbook/03_teams/10_reasoning/",
    "cookbook/03_teams/12_learning/": "cookbook/03_teams/11_learning/",
    "cookbook/03_teams/13_hooks/": "cookbook/03_teams/12_hooks/",
    "cookbook/03_teams/14_run_control/": "cookbook/03_teams/13_run_control/",
    "cookbook/03_teams/15_distributed_rag/": "cookbook/03_teams/14_distributed_rag/",
    "cookbook/03_teams/16_search_coordination/": "cookbook/03_teams/15_search_coordination/",
    "cookbook/03_teams/17_dependencies/": "cookbook/03_teams/16_dependencies/",
    "cookbook/03_teams/23_remote_agents/": "cookbook/03_teams/24_remote_agents/",
    "cookbook/03_teams/24_regenerate/": "cookbook/03_teams/25_regenerate/",
    "cookbook/03_teams/25_time_travel/": "cookbook/03_teams/26_time_travel/",
    "cookbook/03_teams/26_fork_session/": "cookbook/03_teams/27_fork_session/",
    "cookbook/03_teams/27_result_offloading/": "cookbook/03_teams/28_result_offloading/",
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
RELATED: dict[str, list[str]] = json.loads(
    INDEX.with_name("related.json").read_text(encoding="utf-8")
)

# Only these exact pages can link to a retired script at its last verified revision.
ARCHIVE_REF = "8f36eaf2d18e91afa7b327eec66a3cd3685dcb87"
RETIRED = {
    "examples/integrations/observability/atla-op": "cookbook/observability/atla_op.py",
    "examples/memory/integrations/dakera-integration": "cookbook/11_memory/integrations/dakera_integration.py",
    "examples/models/aimlapi/image-agent-bytes": "cookbook/90_models/aimlapi/image_agent_bytes.py",
    "examples/models/openai/responses/reasoning-o3-mini": "cookbook/90_models/openai/responses/reasoning_o3_mini.py",
    "examples/models/vercel/basic": "cookbook/90_models/vercel/basic.py",
    "examples/models/vercel/image-agent": "cookbook/90_models/vercel/image_agent.py",
    "examples/models/vercel/knowledge": "cookbook/90_models/vercel/knowledge.py",
    "examples/models/vercel/retry": "cookbook/90_models/vercel/retry.py",
    "examples/models/vercel/tool-use": "cookbook/90_models/vercel/tool_use.py",
    "examples/reasoning/tools/vercel-reasoning-tools": "cookbook/10_reasoning/tools/vercel_reasoning_tools.py",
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


def resolve_script(
    route: str, path: str, moves: Counter[str]
) -> tuple[Path, str, bool]:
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
    return source, target, archived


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
        sources, targets, archived = zip(
            *(resolve_script(route, path, moves) for path in paths)
        )
        filenames = Counter(source.name for source in sources)
        links = []
        for source, target in zip(sources, targets):
            name = source.name
            if filenames[name] > 1:
                name = source.relative_to(COOKBOOK).as_posix()
            links.append(f"[`{name}`]({target})")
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
