"""Normalize one embedding request, irrespective of how many documents it contains."""

from typing import Any, Dict, Optional

from agno.metrics import MessageMetrics, RunMetrics, _accumulate_usage
from agno.models._tool_metrics import _active
from agno.pricing import _price_usage, _trace_cost, _uses_custom_openai_endpoint, _uses_vertex


def _embedding_usage(
    provider: str, model_id: str, raw: Optional[Dict[str, Any]], *, embedder: Any = None
) -> Optional[Dict[str, Any]]:
    data = dict(raw or {})
    tokens = (
        data.get("prompt_tokens")
        or data.get("total_tokens")
        or data.get("prompt_token_count")
        or data.get("total_token_count")
        or 0
    )
    metrics = MessageMetrics(input_tokens=tokens, total_tokens=tokens, cost=data.get("cost"))
    tier = data.get("service_tier")
    if provider == "OpenAI" and embedder is not None and _uses_custom_openai_endpoint(embedder):
        tier = "nonstandard"
    _price_usage(metrics, provider, model_id, tier)
    _trace_cost(metrics, embedding=model_id)
    collector = _active.get()
    if collector is not None:
        # Parallel tools can run in separate threads. Merge their collectors back on the owner.
        request = RunMetrics()
        _accumulate_usage(request, metrics, provider, model_id, "embedding")
        collector.embeddings.append(request)
    if metrics.cost is not None:
        data.update(cost=metrics.cost, cost_source=metrics.cost_source)
    return data or None


def _openai_usage(response: Any, model_id: str, provider: str, embedder: Any = None) -> Optional[Dict[str, Any]]:
    usage = getattr(response, "usage", None)
    return _embedding_usage(provider, model_id, usage.model_dump() if usage else None, embedder=embedder)


def _google_usage(response: Any, model_id: str, embedder: Any = None) -> Optional[Dict[str, Any]]:
    usage = getattr(response, "usage_metadata", None)
    data = usage.model_dump(exclude_none=True) if usage else {}
    metadata = getattr(response, "metadata", None)
    if metadata and hasattr(metadata, "billable_character_count"):
        data["billable_character_count"] = metadata.billable_character_count
    # Character counts alone do not determine a billable token count.
    return _embedding_usage("VertexAI" if _uses_vertex(embedder) else "Google", model_id, data)
