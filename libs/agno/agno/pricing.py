"""Offline standard-tier model token prices in USD per million tokens."""

from dataclasses import dataclass
from math import isfinite
from os import getenv
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

if TYPE_CHECKING:
    from agno.metrics import MessageMetrics


@dataclass(frozen=True)
class ModelPricing:
    """Rates per million tokens. An omitted category is unknown, except reasoning defaults to output."""

    input: float
    output: float
    cached_input: Optional[float] = None
    cache_write: Optional[float] = None
    long_cache_write: Optional[float] = None
    reasoning: Optional[float] = None

    def __post_init__(self) -> None:
        if any(v is not None and (not isfinite(v) or v < 0) for v in vars(self).values()):
            raise ValueError("Expected finite, non-negative USD rates")


# Review against provider rate cards on each update. Only map documented snapshots and aliases.
CATALOG_VERSION = "2027-01-02"
# https://developers.openai.com/api/docs/pricing
# https://developers.openai.com/api/docs/guides/prompt-caching
_OPENAI = {
    "gpt-6.3-astra": ModelPricing(8, 40, 0.4, 10, 20),
    "gpt-6.2-sol": ModelPricing(2, 10, 0.1, 2.5, 5),
    "gpt-6.1-terra": ModelPricing(1, 5, 0.05, 1.25, 2.5),
    "gpt-6-luna": ModelPricing(0.1, 0.5, 0.01, 0.125, 0.25),
    "gpt-5.6-sol": ModelPricing(5, 30, 0.5, 6.25, 12.5),
    "gpt-5.6-luna": ModelPricing(0.2, 1.2, 0.02, 0.25, 0.5),
    "gpt-5.4": ModelPricing(2.5, 15, 0.25),
    "gpt-5.4-mini": ModelPricing(0.75, 4.5, 0.075),
    "gpt-5.4-nano": ModelPricing(0.2, 1.25, 0.02),
    "gpt-5.2": ModelPricing(1.75, 14, 0.175),
    "gpt-5": ModelPricing(1.25, 10, 0.125),
    "gpt-5-mini": ModelPricing(0.25, 2, 0.025),
    "gpt-5-nano": ModelPricing(0.05, 0.4, 0.005),
    "gpt-4.1": ModelPricing(2, 8, 0.5),
    "gpt-4.1-mini": ModelPricing(0.4, 1.6, 0.1),
    "gpt-4o": ModelPricing(2.5, 10, 1.25),
    "gpt-4o-mini": ModelPricing(0.15, 0.6, 0.075),
    "text-embedding-ada-002": ModelPricing(0.10, 0),
    "text-embedding-3-small": ModelPricing(0.02, 0),
    "text-embedding-3-large": ModelPricing(0.13, 0),
}
# https://platform.claude.com/docs/en/about-claude/pricing
_ANTHROPIC = {
    "claude-opus-5-6": ModelPricing(4, 20, 0.2, 5, 8),
    "claude-sonnet-5-6": ModelPricing(2, 10, 0.1, 2.5, 4),
    "claude-haiku-5-5": ModelPricing(0.1, 0.5, 0.01, 0.125, 0.2),
    "claude-fable-5-2": ModelPricing(8, 40, 0.2, 10, 16),
    "claude-opus-5-5": ModelPricing(4, 20, 0.2, 5, 8),
    "claude-opus-5": ModelPricing(5, 25, 0.5, 6.25, 10),
    "claude-opus-4-6": ModelPricing(5, 25, 0.5, 6.25, 10),
    "claude-opus-4-5": ModelPricing(5, 25, 0.5, 6.25, 10),
    "claude-sonnet-5-5": ModelPricing(2, 10, 0.1, 2.5, 4),
    "claude-sonnet-5": ModelPricing(2, 10, 0.2, 2.5, 4),
    "claude-sonnet-4-6": ModelPricing(3, 15, 0.3, 3.75, 6),
    "claude-sonnet-4-5": ModelPricing(3, 15, 0.3, 3.75, 6),
    "claude-haiku-4-5": ModelPricing(1, 5, 0.1, 1.25, 2),
}
# https://ai.google.dev/gemini-api/docs/pricing
_GOOGLE = {
    "gemini-3.8-flash": ModelPricing(1.5, 7.5, 0.15),
    "gemini-3.1-flash-lite": ModelPricing(0.25, 1.5, 0.025),
    "gemini-3-flash-preview": ModelPricing(0.5, 3, 0.05),
    "gemini-2.5-flash": ModelPricing(0.3, 2.5, 0.03),
    "gemini-2.5-flash-lite": ModelPricing(0.1, 0.4, 0.01),
    "gemini-2.5-pro": ModelPricing(1.25, 10, 0.125),
    "gemini-embedding-001": ModelPricing(0.15, 0),
    "gemini-embedding-2": ModelPricing(0.2, 0),
}
_CATALOG = {"openai": _OPENAI, "anthropic": _ANTHROPIC, "google": _GOOGLE}
_ALIASES = {
    # https://aistudio.google.com/docs/models/gemini-3.7-flash
    "gemini-3.7-flash": "gemini-3.8-flash",
    "gpt-5.6": "gpt-5.6-sol",
    "gpt-6-luna-2026-09-29": "gpt-6-luna",
    "gpt-5.4-2026-03-05": "gpt-5.4",
    "gpt-5.4-mini-2026-03-17": "gpt-5.4-mini",
    "gpt-4o-mini-2024-07-18": "gpt-4o-mini",
    "gpt-4o-2024-08-06": "gpt-4o",
    "gpt-4.1-2025-04-14": "gpt-4.1",
    "claude-sonnet-4-5-20250929": "claude-sonnet-4-5",
    "claude-haiku-4-5-20251001": "claude-haiku-4-5",
    "claude-opus-4-5-20251101": "claude-opus-4-5",
}
_overrides: Dict[Tuple[str, str], ModelPricing] = {}


def _provider_key(provider: str) -> str:
    key = provider.lower()
    return "openai" if key in ("openai chat", "openai responses") else key


def register_pricing(provider: str, model_id: str, pricing: Optional[ModelPricing]) -> None:
    """Set a process-wide exact deployment override at startup. Pass None to remove it."""
    key = (_provider_key(provider), model_id)
    if pricing is None:
        _overrides.pop(key, None)
    else:
        _overrides[key] = pricing


def _estimate(provider: str, model_id: str, usage: "MessageMetrics", tier: Optional[str]) -> Optional[float]:
    # A malformed optional SDK field should never turn a successful answer into an error.
    long_writes = (usage.provider_metrics or {}).get("long_cache_write_tokens", 0)
    long_writes = long_writes or 0
    counts = (
        usage.input_tokens,
        usage.output_tokens,
        usage.total_tokens,
        usage.cache_read_tokens,
        usage.cache_write_tokens,
        usage.reasoning_tokens,
        long_writes,
    )
    if any(value is not None and (type(value) is not int or value < 0) for value in counts):
        return None
    provider = _provider_key(provider)
    rates = _overrides.get((provider, model_id))
    if not rates:
        if tier not in (None, "auto", "standard", "default", "unspecified"):
            return None
        if provider == "google":
            model_id = model_id.removeprefix("models/")
        model_id = _ALIASES.get(model_id, model_id)
        rates = _CATALOG.get(provider, {}).get(model_id)
        if rates is None:
            return None
        if model_id == "claude-haiku-5-5" and (
            (usage.input_tokens or 0) + (usage.cache_read_tokens or 0) + (usage.cache_write_tokens or 0) > 100_000
        ):
            rates = ModelPricing(0.5, 2.5, 0.05, 0.625, 1)
        if model_id == "gemini-2.5-pro" and (usage.input_tokens or 0) > 200_000:
            rates = ModelPricing(2.5, 15, 0.25)
        if (
            provider == "openai"
            and (usage.input_tokens or 0) > 272_000
            and (model_id.startswith("gpt-6") or model_id in ("gpt-5.4", "gpt-5.6-sol", "gpt-5.6-luna"))
        ):
            rates = ModelPricing(
                rates.input * 2,
                rates.output * 1.5,
                (rates.cached_input or 0) * 2,
                rates.cache_write * 2 if rates.cache_write else None,
                rates.long_cache_write * 2 if rates.long_cache_write else None,
            )

    if usage.audio_input_tokens or usage.audio_output_tokens or usage.audio_total_tokens:
        return None
    reads, writes = usage.cache_read_tokens or 0, usage.cache_write_tokens or 0
    # A total larger than the accounted categories signals missing usage.
    accounted = (usage.input_tokens or 0) + (usage.output_tokens or 0)
    if provider == "google":
        accounted += usage.reasoning_tokens or 0
    elif provider == "anthropic":
        accounted += reads + writes
    if (usage.total_tokens or 0) > accounted:
        return None
    # Claude reports ordinary input separately. OpenAI and Gemini include cache hits in input.
    ordinary = (usage.input_tokens or 0) - (0 if provider == "anthropic" else reads + writes)
    thoughts = usage.reasoning_tokens or 0
    # Gemini candidates exclude thoughts. OpenAI reasoning is a breakdown of output.
    output = (usage.output_tokens or 0) - (0 if provider == "google" else thoughts)
    parts = (
        (ordinary, rates.input),
        (reads, rates.cached_input),
        (writes - long_writes, rates.cache_write),
        (long_writes, rates.long_cache_write),
        (output, rates.output),
        (thoughts, rates.reasoning if rates.reasoning is not None else rates.output),
    )
    if not any(count for count, _ in parts) or any(count < 0 or (count and rate is None) for count, rate in parts):
        return None
    return sum(count * rate for count, rate in parts if rate is not None) / 1_000_000


def _price_usage(usage: "MessageMetrics", provider: str, model_id: str, tier: Optional[str] = None) -> None:
    """Finalize a single request before merging it into any aggregates."""
    if usage.priced_calls or usage.unpriced_calls:
        return
    if usage.cost is not None and (type(usage.cost) not in (float, int) or not isfinite(usage.cost) or usage.cost < 0):
        usage.cost = None
    if usage.cost is not None:
        usage.cost = float(usage.cost)
        usage.cost_source = "provider"
    else:
        usage.cost = _estimate(provider, model_id, usage, tier)
        if usage.cost is not None:
            usage.cost_source = "estimated"
    if usage.cost is None:
        usage.unpriced_calls = 1
    else:
        usage.priced_calls = 1


_STANDARD_ENDPOINTS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_BASE_URL"),
    "anthropic": ("https://api.anthropic.com", "ANTHROPIC_BASE_URL"),
    "google": ("https://generativelanguage.googleapis.com", "GOOGLE_GEMINI_BASE_URL"),
}


def _uses_custom_endpoint(model: Any, provider: str) -> bool:
    """A compatible API can use catalog IDs at different rates."""
    key = _provider_key(provider)
    if key not in _STANDARD_ENDPOINTS:
        return False
    standard, env = _STANDARD_ENDPOINTS[key]
    params = getattr(model, "client_params", None) or {}
    # Inspect configured clients without constructing an embedder's lazy client.
    fields = getattr(model, "__dict__", {})
    if key == "google":
        options = params.get("http_options")
        endpoint = options.get("base_url") if isinstance(options, dict) else getattr(options, "base_url", None)
        client = fields.get("gemini_client") or fields.get("client")
        # The Google SDK keeps the resolved HTTP options on its API client.
        resolved = getattr(getattr(client, "_api_client", None), "_http_options", None)
        urls = [getattr(resolved, "base_url", None)]
    else:
        endpoint = params.get("base_url") or getattr(model, "base_url", None)
        urls = [getattr(fields.get(name), "base_url", None) for name in ("client", "openai_client", "async_client")]
    # SDK releases use different URL classes, including httpx.URL and httpx2.URL.
    urls = [url for url in urls if isinstance(url, str) or isinstance(getattr(url, "host", None), str)]
    if endpoint or not urls:
        urls.append(endpoint or getenv(env))
    return any(url and str(url).rstrip("/") != standard for url in urls)


def _uses_vertex(model: Any) -> bool:
    params = getattr(model, "client_params", None) or {}
    client = (
        getattr(model, "gemini_client", None) if hasattr(model, "gemini_client") else getattr(model, "client", None)
    )
    return bool(
        params.get(
            "vertexai", getattr(model, "vertexai", False) or getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"
        )
        or getattr(client, "vertexai", False) is True
    )


def _price_model_usage(model: Any, usage: "MessageMetrics", service_tier: Optional[str] = None) -> "MessageMetrics":
    if not (usage.priced_calls or usage.unpriced_calls):
        provider = model.get_provider()
        params = getattr(model, "request_params", None)
        params = params if isinstance(params, dict) else {}
        body = params.get("extra_body")
        body = body if isinstance(body, dict) else {}
        tier = service_tier or (usage.provider_metrics or {}).get("service_tier")
        if not isinstance(tier, str):
            tier = body.get("service_tier", params.get("service_tier", getattr(model, "service_tier", None)))
        if (
            (provider == "Google" and _uses_vertex(model))
            or _uses_custom_endpoint(model, provider)
            or params.get("background", getattr(model, "background", False))
            or params.get("inference_geo") == "us"
            or params.get("speed") == "fast"
        ):
            tier = "nonstandard"
        # A request can explicitly select the longer lifetime, even on SDKs that
        # do not return a breakdown of writes by TTL.
        options = body.get("prompt_cache_options") or params.get("prompt_cache_options")
        if usage.cache_write_tokens and isinstance(options, dict) and options.get("ttl") == "12h":
            usage.provider_metrics = usage.provider_metrics or {}
            usage.provider_metrics.setdefault("long_cache_write_tokens", usage.cache_write_tokens)
        if isinstance(tier, str):
            usage.provider_metrics = usage.provider_metrics or {}
            usage.provider_metrics["service_tier"] = tier
        _price_usage(usage, provider, model.id, tier)
        _trace_cost(usage)
    return usage


def _trace_cost(usage: "MessageMetrics", embedding: Optional[str] = None) -> None:
    """Add the finalized amount while the provider's OpenInference span is still open."""
    import sys

    trace = sys.modules.get("opentelemetry.trace")
    if trace is None or not hasattr(trace, "get_current_span"):
        return
    span = trace.get_current_span()
    if not span.is_recording():
        return
    attributes = {}
    if usage.cost is not None:
        attributes = {"llm.cost.total": usage.cost, "agno.cost.source": usage.cost_source}
    if embedding:
        with trace.get_tracer("agno.knowledge").start_as_current_span("embedding.usage") as child:
            child.set_attributes(
                {
                    "openinference.span.kind": "EMBEDDING",
                    "embedding.model_name": embedding,
                    "llm.token_count.prompt": usage.input_tokens,
                    **attributes,
                }
            )
    elif (getattr(span, "attributes", None) or {}).get("openinference.span.kind") == "LLM":
        span.set_attributes(attributes)
