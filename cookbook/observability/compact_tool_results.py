"""
Compact Tool Results
====================

Store large tool outputs once per trace by default. This offline
example sends the same OpenTelemetry spans to Agno and an in-memory exporter
and checks that reading the model span restores its original inputs.

For an instrumented agent, use setup_tracing(db=db). Set compact_tool_results=False
when older readers need self-contained model spans.
Keep the tool spans for as long as you retain the model spans that reference them.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.tracing import DatabaseSpanExporter
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

# ---------------------------------------------------------------------------
# Run Example
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "traces.db"))
        provider = TracerProvider()
        storage = DatabaseSpanExporter(db=db)
        external = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(storage))
        provider.add_span_processor(SimpleSpanProcessor(external))
        tracer = provider.get_tracer("example")

        result = "Inventory report\n" * 256
        messages = [{"role": "tool", "content": result}]
        with tracer.start_as_current_span("agent"):
            with tracer.start_as_current_span("inventory") as tool:
                tool.set_attribute("openinference.span.kind", "TOOL")
                tool.set_attribute("output.value", result)
            with tracer.start_as_current_span("model") as model:
                model.set_attribute("openinference.span.kind", "LLM")
                model.set_attribute("input.value", json.dumps({"messages": messages}))
                model.set_attribute("llm.input_messages.0.message.content", result)
                model_id = format(model.get_span_context().span_id, "016x")

        original = next(s for s in external.get_finished_spans() if s.name == "model")
        restored = db.get_span(model_id)
        assert restored.attributes == dict(original.attributes)
        print("Restored model inputs match the full external span.")
        provider.shutdown()
