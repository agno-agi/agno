"""
Setup helper functions for configuring Agno tracing.
"""

from os import getenv
from typing import Any, Optional, Union

from agno.db.base import AsyncBaseDb, BaseDb
from agno.remote.base import RemoteDb
from agno.tracing.exporter import DatabaseSpanExporter
from agno.utils.log import log_debug, log_error, log_info

try:
    from openinference.instrumentation.agno import AgnoInstrumentor  # type: ignore
    from opentelemetry import trace as trace_api  # type: ignore
    from opentelemetry.sdk.trace import SpanLimits, TracerProvider  # type: ignore
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanProcessor  # type: ignore

    from agno.tracing.processor import AgnoSpanFilterProcessor

    OPENTELEMETRY_AVAILABLE = True
except ImportError:
    OPENTELEMETRY_AVAILABLE = False

# The tracer provider setup_tracing installed, if any
_agno_tracer_provider: Optional[Any] = None


def is_agno_tracing_active() -> bool:
    """Whether the global tracer provider is the one setup_tracing installed.

    False when tracing was never set up, or when setup_tracing found a provider the
    application had already configured and left it in place.
    """
    if not OPENTELEMETRY_AVAILABLE or _agno_tracer_provider is None:
        return False
    return trace_api.get_tracer_provider() is _agno_tracer_provider


def setup_tracing(
    db: Union[BaseDb, AsyncBaseDb, RemoteDb],
    batch_processing: bool = False,
    max_queue_size: int = 2048,
    max_export_batch_size: int = 512,
    schedule_delay_millis: int = 5000,
    compact_tool_results: bool = True,
) -> None:
    """
    Set up OpenTelemetry tracing with database export for Agno agents.

    This function configures automatic tracing for all Agno agents, teams, and workflows.
    Uses OpenInference's span attribute limits for message and tool metadata,
    while respecting explicit OpenTelemetry attribute limit settings.
    Traces are automatically captured for:
    - Agent runs (agent.run, agent.arun)
    - Model calls (model.response)
    - Tool executions
    - Team coordination
    - Workflow steps

    Args:
        db: Database instance to store traces (sync or async)
        compact_tool_results: Store same-trace references to repeated tool results of at least 1024 characters.
            Agno resolves these on read. Keep source tool spans for the lifetime of their trace.
            Set False for older readers or direct database access. Stores with per-record expiry or
            without reference support retain full inputs.
        batch_processing: If True, use BatchSpanProcessor for better performance
                            If False, use SimpleSpanProcessor (immediate export)
        max_queue_size: Maximum queue size for batch processor
        max_export_batch_size: Maximum batch size for export
        schedule_delay_millis: Delay in milliseconds between batch exports

    Raises:
        ImportError: If OpenTelemetry packages are not installed

    Example:
        ```python
        from agno.db.sqlite import SqliteDb
        from agno.tracing import setup_tracing

        db = SqliteDb(db_file="tmp/traces.db")
        setup_tracing(db=db)

        # Now all agents will be automatically traced
        agent = Agent(...)
        agent.run("Hello")  # This will be traced automatically
        ```
    """
    if not OPENTELEMETRY_AVAILABLE:
        raise ImportError(
            "OpenTelemetry packages are required for tracing. "
            "Install with: pip install opentelemetry-api opentelemetry-sdk openinference-instrumentation-agno"
        )

    # Check if tracing is already set up (handles reload scenarios)
    current_provider = trace_api.get_tracer_provider()
    if isinstance(current_provider, TracerProvider):
        # Already configured with a real TracerProvider, skip
        return

    try:
        # Match OpenInference's default for flattened message and tool attributes.
        # Explicit operator limits still use OpenTelemetry's normal precedence.
        span_limits = None
        if not getenv("OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT") and not getenv("OTEL_ATTRIBUTE_COUNT_LIMIT"):
            span_limits = SpanLimits(max_span_attributes=1024)
        tracer_provider = TracerProvider(span_limits=span_limits)

        # Create database exporter
        exporter = DatabaseSpanExporter(db=db, compact_tool_results=compact_tool_results)

        # Configure span processor
        processor: SpanProcessor
        if batch_processing:
            processor = BatchSpanProcessor(
                exporter,
                max_queue_size=max_queue_size,
                max_export_batch_size=max_export_batch_size,
                schedule_delay_millis=schedule_delay_millis,
            )
            log_debug(
                f"Tracing configured with BatchSpanProcessor "
                f"(queue_size={max_queue_size}, batch_size={max_export_batch_size})"
            )
        else:
            processor = SimpleSpanProcessor(exporter)
            log_debug("Tracing configured with SimpleSpanProcessor")

        # Store only Agno runs, even when other libraries emit spans into this provider
        tracer_provider.add_span_processor(AgnoSpanFilterProcessor(processor))

        # Set the global tracer provider
        trace_api.set_tracer_provider(tracer_provider)
        global _agno_tracer_provider
        _agno_tracer_provider = tracer_provider

        # Instrument Agno with OpenInference
        AgnoInstrumentor().instrument(tracer_provider=tracer_provider)

        log_info("Agno tracing successfully set up with database storage")
    except Exception as e:
        log_error(f"Failed to set up tracing: {str(e)}")
        raise
