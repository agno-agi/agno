"""The Source types read from a remote service, behind one interface and looked up by type.

Each remote provider lives in one module that defines ``READER``, an instance of ``RemoteReader``.
The shared Source code asks ``remote_reader(type)`` for it instead of testing the type. A new
provider is its module, a member of ``SourceType`` and an entry in ``_READERS``.

This is internal structure, not a plugin API: ``SourceType`` stays a closed Literal.
"""

from abc import ABC, abstractmethod
from importlib import import_module
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Optional, Tuple, get_args

if TYPE_CHECKING:
    from agno.knowledge.document import Document

SourceType = Literal["git", "github", "markdown", "website", "slack"]
SOURCE_TYPES: Tuple[str, ...] = get_args(SourceType)

# Modules are imported on first use: a provider's module imports agno.company.sources.
_READERS = {
    "github": "agno.company.github_source",
    "slack": "agno.company.slack_source",
}


class RemoteReader(ABC):
    """What the shared Source code needs from one remote provider."""

    # The Source type this reader serves.
    type: str
    # The provider's name, as a person reads it: "GitHub".
    provider_name: str
    # One Source of this type, as a refusal names it: "a GitHub repository".
    noun: str
    # Whether anyone can write what it reads. A Routine's auto-accept then takes this Source's
    # proposals only when its policy names the Source in source_ids.
    is_open: bool
    # Whether an identified agent or team may add a Source of this type.
    agent_addable: bool = True
    # Shown with a Source of this type when one is added.
    added_note: Optional[str] = None
    # Put before a Routine's auto-accept note when its Goal reads a Source of this type.
    wait_note: Optional[str] = None
    # Whether two references that differ only in case name the same destination.
    case_insensitive_reference: bool = False

    @abstractmethod
    def validate(self, fields: Dict[str, Any]) -> None:
        """Check a Source's reference, credential_ref and config; raise ValueError when they are invalid."""

    @abstractmethod
    def describe(self, source: Dict[str, Any]) -> str:
        """One sentence that says what the Source's index lists."""

    @abstractmethod
    def list_items(
        self, source: Dict[str, Any], run_id: str, pattern: Optional[str], access: Any = None
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """The Source's index entries, each with a path and a link, and notes for the page."""

    @abstractmethod
    def read_items(
        self, source: Dict[str, Any], paths: Optional[List[str]], run_id: Optional[str], access: Any = None
    ) -> List["Document"]:
        """Read the selected index paths as documents whose meta_data carries the evidence url.

        A run_id lets the reader keep what the run already fetched; None reads from the provider again.
        """

    @abstractmethod
    def paths_for_links(self, source: Dict[str, Any], links: List[str]) -> List[str]:
        """The index paths of evidence links, which must belong to this Source."""

    @abstractmethod
    def proposal_identity(self, source: Dict[str, Any], links: List[str], access: Any = None) -> List[Any]:
        """What makes two proposals the same one, whatever key the model chose."""

    @abstractmethod
    def could_contain(self, path: str) -> bool:
        """Whether an index path could belong to a Source of this type."""

    def normalize_filters(self, config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """A config with its defaults filled in, so the same filters written two ways compare equal."""
        return dict(config or {})

    def same_reference(self, left: str, right: str) -> bool:
        """Whether two references name the same destination."""
        return left.lower() == right.lower() if self.case_insensitive_reference else left == right


def remote_reader(type: Optional[str]) -> Optional[RemoteReader]:
    """The reader for a remote Source type, or None for a local or website Source."""
    module = _READERS.get(type or "")
    return None if module is None else import_module(module).READER


def remote_readers() -> List[RemoteReader]:
    """Every remote reader, in registry order."""
    return [import_module(module).READER for module in _READERS.values()]
