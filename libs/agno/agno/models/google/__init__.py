from typing import TYPE_CHECKING

from agno.models.google.gemini import Gemini

if TYPE_CHECKING:
    from agno.models.google.decisions import GeminiDecisions
    from agno.models.google.gemini_interactions import GeminiInteractions

__all__ = [
    "Gemini",
    "GeminiDecisions",
    "GeminiInteractions",
]


def __getattr__(name: str):
    """Lazy import of GeminiInteractions to avoid requiring google-genai>=2.0.0 for standard Gemini usage."""
    if name == "GeminiInteractions":
        from agno.models.google.gemini_interactions import GeminiInteractions

        return GeminiInteractions
    if name == "GeminiDecisions":
        from agno.models.google.decisions import GeminiDecisions

        return GeminiDecisions
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
