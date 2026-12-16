from typing import TYPE_CHECKING

from agno.models.perplexity.decisions import PerplexityDecisions

if TYPE_CHECKING:
    from agno.models.perplexity.perplexity import Perplexity

__all__ = [
    "Perplexity",
    "PerplexityDecisions",
]


def __getattr__(name: str):
    """Lazy import of Perplexity, so PerplexityDecisions does not need the openai package."""
    if name == "Perplexity":
        from agno.models.perplexity.perplexity import Perplexity

        return Perplexity
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
