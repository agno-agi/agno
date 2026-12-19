"""
Supermemory toolkit: long-term memory for agents, backed by the Supermemory v5 API.

Each run's memories live in one Supermemory namespace. The namespace is either fixed when the
toolkit is created, or derived from the run's ``user_id`` so every user gets their own memory.
The model never sees or chooses the namespace.
"""

import asyncio
import hashlib
import json
import re
import weakref
from os import getenv
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, Union

from agno.run import RunContext
from agno.tools import Toolkit
from agno.utils.log import log_debug, log_error, log_warning

try:
    from supermemory import AsyncSupermemory, Supermemory
    from supermemory.core.api_error import ApiError
except ImportError:
    raise ImportError("`supermemory` not installed. Please install using `pip install 'supermemory>=5,<6'`")


# Supermemory accepts namespaces of 1-100 characters from this set.
NAMESPACE_PATTERN = re.compile(r"^[a-zA-Z0-9_:-]{1,100}$")
_NAMESPACE_INVALID_CHARS = re.compile(r"[^a-zA-Z0-9_:-]+")
_NAMESPACE_MAX_LENGTH = 100
_NAMESPACE_HASH_LENGTH = 16
# Leaves room for a readable part plus the hash suffix when a user_id has to be rewritten.
_NAMESPACE_PREFIX_MAX_LENGTH = 64

MetadataValue = Union[str, int, float, bool, List[str]]


class _ToolError(Exception):
    """A problem to report back to the model as the tool result, not a crash."""


def namespace_for_user(user_id: str, prefix: str = "") -> str:
    """Map an Agno user_id to a valid Supermemory namespace.

    A user_id that is already a valid namespace (after the prefix) is used as-is, so the
    namespace is easy to find in the Supermemory console. Any other user_id, such as an email
    address, keeps its valid characters for readability and gets a hash suffix, so two
    different user_ids never share a namespace.

    Args:
        user_id: The run's user_id.
        prefix: Optional prefix, e.g. "myapp_", to keep this app's namespaces apart from
            others in the same Supermemory account.

    Returns:
        A namespace matching ``^[a-zA-Z0-9_:-]{1,100}$``.
    """
    candidate = f"{prefix}{user_id}"
    if NAMESPACE_PATTERN.match(candidate):
        return candidate

    digest = hashlib.sha256(user_id.encode("utf-8")).hexdigest()[:_NAMESPACE_HASH_LENGTH]
    readable = _NAMESPACE_INVALID_CHARS.sub("_", user_id).strip("_")
    max_readable = _NAMESPACE_MAX_LENGTH - len(prefix) - len(digest) - 1
    readable = readable[:max_readable]
    return f"{prefix}{readable}-{digest}" if readable else f"{prefix}{digest}"


class SupermemoryTools(Toolkit):
    """Long-term memory tools backed by Supermemory.

    The agent can save facts with ``add_memory``, look them up with ``search_memory``, read the
    user's profile with ``get_profile`` and remove facts with ``forget_memories``.

    Memories are scoped to a single namespace per run:

    - If ``namespace`` is set, every run reads and writes that namespace.
    - Otherwise the namespace is derived from ``run_context.user_id`` (see ``namespace_for_user``).
      A run without a user_id gets an error from every tool instead of a shared namespace, so
      memories of different users never mix.

    ``forget_memories`` removes memories from recall but keeps their source text. With
    ``search_mode="hybrid"`` (the default), that text can still match a search as a chunk; use
    ``search_mode="memories"`` if forgotten facts must never come back.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        namespace: Optional[str] = None,
        namespace_prefix: str = "",
        search_mode: Literal["hybrid", "memories", "chunks"] = "hybrid",
        search_limit: int = 10,
        search_threshold: Optional[float] = None,
        dreaming: Optional[Literal["dynamic", "instant"]] = None,
        metadata: Optional[Dict[str, MetadataValue]] = None,
        timeout: Optional[float] = 30.0,
        max_retries: Optional[int] = None,
        client: Optional[Supermemory] = None,
        async_client: Optional[AsyncSupermemory] = None,
        enable_add_memory: bool = True,
        enable_search_memory: bool = True,
        enable_get_profile: bool = True,
        enable_forget_memories: bool = False,
        all: bool = False,
        instructions: Optional[str] = None,
        add_instructions: bool = True,
        **kwargs,
    ):
        """
        Args:
            api_key: Supermemory API key. Defaults to the SUPERMEMORY_API_KEY environment variable.
            base_url: Base URL of a self-hosted Supermemory server. Defaults to the Supermemory cloud API.
            namespace: Fixed namespace for every run. When unset, the namespace comes from the run's user_id.
            namespace_prefix: Prefix for namespaces derived from a user_id. Ignored when ``namespace`` is set.
            search_mode: "hybrid" returns memories and source chunks, "memories" only learned facts,
                "chunks" only source passages.
            search_limit: Maximum number of results returned by ``search_memory``.
            search_threshold: Minimum relevance score from 0 to 1. Defaults to the API default (0.3).
            dreaming: Processing mode for new memories. "dynamic" (API default) groups related content
                before extracting memories; "instant" makes memories available within seconds and
                bills one extra operation per write.
            metadata: Extra metadata attached to every memory this toolkit saves.
            timeout: Request timeout in seconds.
            max_retries: Retries for failed requests. Defaults to the SDK default (2).
            client: A preconfigured ``Supermemory`` client. Takes precedence over api_key and base_url.
            async_client: A preconfigured ``AsyncSupermemory`` client for async runs.
            enable_add_memory: Register the ``add_memory`` tool.
            enable_search_memory: Register the ``search_memory`` tool.
            enable_get_profile: Register the ``get_profile`` tool.
            enable_forget_memories: Register the ``forget_memories`` tool. Off by default because it
                removes memories from recall.
            all: Register every tool.
            instructions: Override the default toolkit instructions.
            add_instructions: Whether to add the toolkit instructions to the agent.
        """
        if namespace is not None and not NAMESPACE_PATTERN.match(namespace):
            raise ValueError(
                f"Invalid Supermemory namespace {namespace!r}: use 1-100 characters from a-z, A-Z, 0-9, '_', ':' and '-'."
            )
        if len(namespace_prefix) > _NAMESPACE_PREFIX_MAX_LENGTH or _NAMESPACE_INVALID_CHARS.search(namespace_prefix):
            raise ValueError(
                f"Invalid namespace_prefix {namespace_prefix!r}: use at most {_NAMESPACE_PREFIX_MAX_LENGTH} "
                "characters from a-z, A-Z, 0-9, '_', ':' and '-'."
            )
        if search_limit < 1 or search_limit > 100:
            raise ValueError("search_limit must be between 1 and 100.")

        self.api_key = api_key or getenv("SUPERMEMORY_API_KEY")
        self.base_url = base_url
        self.namespace = namespace
        self.namespace_prefix = namespace_prefix
        self.search_mode = search_mode
        self.search_limit = search_limit
        self.search_threshold = search_threshold
        self.dreaming = dreaming
        self.metadata: Dict[str, MetadataValue] = dict(metadata or {})
        self.timeout = timeout
        self.max_retries = max_retries
        self.client: Optional[Supermemory] = client
        self._user_async_client: Optional[AsyncSupermemory] = async_client
        self._async_client: Optional[AsyncSupermemory] = None
        self._async_client_loop: Optional["weakref.ReferenceType[asyncio.AbstractEventLoop]"] = None

        if not self.api_key and client is None:
            log_warning(
                "Supermemory API key not provided. Set SUPERMEMORY_API_KEY or pass api_key to SupermemoryTools."
            )

        tools: List[Any] = []
        async_tools: List[Tuple[Any, str]] = []
        if all or enable_add_memory:
            tools.append(self.add_memory)
            async_tools.append((self.aadd_memory, "add_memory"))
        if all or enable_search_memory:
            tools.append(self.search_memory)
            async_tools.append((self.asearch_memory, "search_memory"))
        if all or enable_get_profile:
            tools.append(self.get_profile)
            async_tools.append((self.aget_profile, "get_profile"))
        if all or enable_forget_memories:
            tools.append(self.forget_memories)
            async_tools.append((self.aforget_memories, "forget_memories"))

        if instructions is None:
            instructions = self._default_instructions(enabled={tool.__name__ for tool in tools})

        name = kwargs.pop("name", "supermemory_tools")
        super().__init__(
            name=name,
            tools=tools,
            async_tools=async_tools,
            instructions=instructions,
            add_instructions=add_instructions,
            **kwargs,
        )

    # ---------------------------------------------------------------------
    # Clients and scoping
    # ---------------------------------------------------------------------

    def _client_kwargs(self) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {"api_key": self.api_key, "base_url": self.base_url, "timeout": self.timeout}
        if self.max_retries is not None:
            kwargs["max_retries"] = self.max_retries
        return kwargs

    def _get_client(self) -> Supermemory:
        if self.client is None:
            self.client = Supermemory(**self._client_kwargs())
        return self.client

    def _get_async_client(self) -> AsyncSupermemory:
        if self._user_async_client is not None:
            return self._user_async_client
        # An async HTTP client's connections belong to the event loop that opened them, so a
        # script that calls asyncio.run() twice needs a fresh client for the second loop.
        loop = asyncio.get_running_loop()
        cached_loop = self._async_client_loop() if self._async_client_loop is not None else None
        if self._async_client is None or cached_loop is not loop:
            self._async_client = AsyncSupermemory(**self._client_kwargs())
            self._async_client_loop = weakref.ref(loop)
        return self._async_client

    def _namespace_for_run(self, action: str, run_context: Optional[RunContext], sync: bool) -> str:
        """Resolve the run's namespace and check credentials, or raise _ToolError."""
        has_client = self.client is not None if sync else self._user_async_client is not None
        if not has_client and not self.api_key:
            raise _ToolError(f"Error {action}: Supermemory API key not set. Set SUPERMEMORY_API_KEY.")
        if self.namespace is not None:
            return self.namespace
        user_id = run_context.user_id if run_context is not None else None
        if not user_id:
            log_warning(f"Supermemory {action} skipped: the run has no user_id and no namespace is configured.")
            raise _ToolError(
                f"Error {action}: this run has no user_id, so there is no user memory to use. "
                "Run the agent with a user_id, or create SupermemoryTools with a fixed namespace."
            )
        return namespace_for_user(user_id, prefix=self.namespace_prefix)

    # ---------------------------------------------------------------------
    # Request and response helpers
    # ---------------------------------------------------------------------

    def _add_kwargs(self, content: str, run_context: Optional[RunContext]) -> Dict[str, Any]:
        metadata: Dict[str, MetadataValue] = {"source": "agno"}
        if run_context is not None and run_context.session_id:
            metadata["session_id"] = run_context.session_id
        metadata.update(self.metadata)
        kwargs: Dict[str, Any] = {"content": content, "metadata": metadata}
        if self.dreaming is not None:
            kwargs["dreaming"] = self.dreaming
        return kwargs

    def _search_kwargs(self, query: str) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {"query": query, "search_mode": self.search_mode, "limit": self.search_limit}
        if self.search_threshold is not None:
            kwargs["threshold"] = self.search_threshold
        return kwargs

    @staticmethod
    def _format_add(response: Any) -> str:
        return json.dumps(
            {
                "id": getattr(response, "id", None),
                "status": getattr(response, "status", None),
                "message": "Memory saved. It can take a few minutes before it shows up in search results.",
            }
        )

    @staticmethod
    def _format_search(response: Any) -> str:
        results: List[Dict[str, Any]] = []
        for result in getattr(response, "results", None) or []:
            item: Dict[str, Any] = {"id": getattr(result, "id", None)}
            memory = getattr(result, "memory", None)
            chunk = getattr(result, "chunk", None)
            if memory:
                item["memory"] = memory
            elif chunk:
                item["chunk"] = chunk
            else:
                continue
            similarity = getattr(result, "similarity", None)
            if isinstance(similarity, (int, float)):
                item["similarity"] = round(float(similarity), 3)
            updated_at = getattr(getattr(result, "system", None), "updated_at", None)
            if updated_at:
                item["updated_at"] = updated_at
            results.append(item)
        return json.dumps(results)

    @staticmethod
    def _format_profile(response: Any) -> str:
        profile = getattr(response, "profile", None)

        def facts(items: Any) -> List[str]:
            return [fact.memory for fact in items or [] if getattr(fact, "memory", None)]

        static = facts(getattr(profile, "static", None))
        dynamic = facts(getattr(profile, "dynamic", None))
        buckets: Dict[str, List[str]] = {}
        for bucket_name, bucket_facts in (getattr(profile, "buckets", None) or {}).items():
            bucket = facts(bucket_facts)
            if bucket:
                buckets[bucket_name] = bucket

        result: Dict[str, Any] = {"static": static, "dynamic": dynamic}
        if buckets:
            result["buckets"] = buckets
        if not static and not dynamic and not buckets:
            result["message"] = "The profile is empty. New memories can take a few minutes to appear."
        return json.dumps(result)

    @staticmethod
    def _format_forget(response: Any) -> str:
        forgotten = [
            {"id": getattr(match, "id", None), "memory": getattr(match, "memory", None)}
            for match in getattr(response, "matches", None) or []
        ]
        errors = [
            {"id": getattr(error, "id", None), "error": getattr(error, "error", None)}
            for error in getattr(response, "errors", None) or []
        ]
        if errors:
            # The request succeeds as a whole even when some ids fail, so surface each failure.
            log_warning(f"Supermemory could not forget {len(errors)} of the requested memories.")
        result: Dict[str, Any] = {"forgotten": forgotten}
        if errors:
            result["errors"] = errors
        return json.dumps(result)

    @staticmethod
    def _format_error(action: str, error: Exception) -> str:
        if isinstance(error, ApiError):
            detail = ""
            body = error.body
            if isinstance(body, dict):
                detail = str(body.get("error") or body.get("message") or body.get("details") or "")
            elif isinstance(body, str):
                detail = body
            message = f"Error {action}: Supermemory returned status {error.status_code}"
            if detail:
                message += f": {detail[:300]}"
        else:
            message = f"Error {action}: {error}"
        log_error(message)
        return message

    @staticmethod
    def _clean_ids(memory_ids: Any) -> List[str]:
        if isinstance(memory_ids, str):
            memory_ids = [memory_ids]
        return [str(memory_id).strip() for memory_id in memory_ids or [] if str(memory_id).strip()]

    @staticmethod
    def _default_instructions(enabled: Set[str]) -> str:
        lines = ["You have long-term memory about the user, stored in Supermemory."]
        if "get_profile" in enabled:
            lines.append(
                "- Call `get_profile` when knowing who the user is and what they are working on would help your answer."
            )
        if "search_memory" in enabled:
            lines.append(
                "- Before answering questions about the user's past, preferences or plans, call `search_memory`."
            )
        if "add_memory" in enabled:
            lines.append(
                "- When the user shares lasting information (preferences, personal details, goals, decisions), "
                "save it with `add_memory` as one short, self-contained statement."
            )
            lines.append("- Never save passwords, API keys or other secrets.")
        if "forget_memories" in enabled:
            if "search_memory" in enabled:
                lines.append(
                    "- To forget something, find it with `search_memory`, then pass the ids of the matching memories "
                    "(results with a `memory` field, not `chunk`) to `forget_memories`."
                )
            else:
                lines.append("- To forget something, pass the memory ids to `forget_memories`.")
        lines.append("- Prefer what the user says in this conversation over older memories.")
        return "\n".join(lines)

    # ---------------------------------------------------------------------
    # Tools
    # ---------------------------------------------------------------------

    def add_memory(self, content: str, run_context: Optional[RunContext] = None) -> str:
        """Save a fact about the user to long-term memory.

        Use this for lasting information: preferences, personal details, goals and decisions.
        Write one short, self-contained statement, e.g. "The user is vegetarian."

        Args:
            content (str): The fact to remember.

        Returns:
            str: JSON with the saved memory's document id and processing status, or an error message.
        """
        try:
            if not content or not content.strip():
                raise _ToolError("Error adding memory: content is empty.")
            namespace = self._namespace_for_run("adding memory", run_context, sync=True)
            log_debug(f"Supermemory adding memory in namespace {namespace}")
            response = self._get_client().add(namespace, **self._add_kwargs(content, run_context))
            return self._format_add(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("adding memory", e)

    async def aadd_memory(self, content: str, run_context: Optional[RunContext] = None) -> str:
        """Save a fact about the user to long-term memory.

        Use this for lasting information: preferences, personal details, goals and decisions.
        Write one short, self-contained statement, e.g. "The user is vegetarian."

        Args:
            content (str): The fact to remember.

        Returns:
            str: JSON with the saved memory's document id and processing status, or an error message.
        """
        try:
            if not content or not content.strip():
                raise _ToolError("Error adding memory: content is empty.")
            namespace = self._namespace_for_run("adding memory", run_context, sync=False)
            log_debug(f"Supermemory adding memory in namespace {namespace}")
            response = await self._get_async_client().add(namespace, **self._add_kwargs(content, run_context))
            return self._format_add(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("adding memory", e)

    def search_memory(self, query: str, run_context: Optional[RunContext] = None) -> str:
        """Search the user's long-term memory.

        Args:
            query (str): What to look for, as a question or topic, e.g. "What food does the user like?"

        Returns:
            str: JSON list of matching memories with their ids, relevance and last update time, or an error message.
        """
        try:
            if not query or not query.strip():
                raise _ToolError("Error searching memory: query is empty.")
            namespace = self._namespace_for_run("searching memory", run_context, sync=True)
            log_debug(f"Supermemory searching memory in namespace {namespace}")
            response = self._get_client().search(namespace, **self._search_kwargs(query))
            return self._format_search(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("searching memory", e)

    async def asearch_memory(self, query: str, run_context: Optional[RunContext] = None) -> str:
        """Search the user's long-term memory.

        Args:
            query (str): What to look for, as a question or topic, e.g. "What food does the user like?"

        Returns:
            str: JSON list of matching memories with their ids, relevance and last update time, or an error message.
        """
        try:
            if not query or not query.strip():
                raise _ToolError("Error searching memory: query is empty.")
            namespace = self._namespace_for_run("searching memory", run_context, sync=False)
            log_debug(f"Supermemory searching memory in namespace {namespace}")
            response = await self._get_async_client().search(namespace, **self._search_kwargs(query))
            return self._format_search(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("searching memory", e)

    def get_profile(self, run_context: Optional[RunContext] = None) -> str:
        """Get the user's profile, built from everything remembered about them.

        Returns:
            str: JSON with "static" facts that rarely change (identity, long-term preferences) and
            "dynamic" facts about recent context (current goals and projects), or an error message.
        """
        try:
            namespace = self._namespace_for_run("getting profile", run_context, sync=True)
            log_debug(f"Supermemory getting profile in namespace {namespace}")
            response = self._get_client().profile(namespace)
            return self._format_profile(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("getting profile", e)

    async def aget_profile(self, run_context: Optional[RunContext] = None) -> str:
        """Get the user's profile, built from everything remembered about them.

        Returns:
            str: JSON with "static" facts that rarely change (identity, long-term preferences) and
            "dynamic" facts about recent context (current goals and projects), or an error message.
        """
        try:
            namespace = self._namespace_for_run("getting profile", run_context, sync=False)
            log_debug(f"Supermemory getting profile in namespace {namespace}")
            response = await self._get_async_client().profile(namespace)
            return self._format_profile(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("getting profile", e)

    def forget_memories(self, memory_ids: List[str], run_context: Optional[RunContext] = None) -> str:
        """Forget memories so they no longer appear as memories in search results or the profile.

        Find the memories first with search_memory, then pass the ids of results that have a
        "memory" field. Results with a "chunk" field are source text and cannot be forgotten.

        Args:
            memory_ids (List[str]): Ids of the memories to forget.

        Returns:
            str: JSON with the forgotten memories and any ids that could not be forgotten, or an error message.
        """
        try:
            ids = self._clean_ids(memory_ids)
            if not ids:
                raise _ToolError("Error forgetting memories: no memory ids given.")
            namespace = self._namespace_for_run("forgetting memories", run_context, sync=True)
            log_debug(f"Supermemory forgetting memories in namespace {namespace}")
            response = self._get_client().memories.forget(namespace, ids=ids)
            return self._format_forget(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("forgetting memories", e)

    async def aforget_memories(self, memory_ids: List[str], run_context: Optional[RunContext] = None) -> str:
        """Forget memories so they no longer appear as memories in search results or the profile.

        Find the memories first with search_memory, then pass the ids of results that have a
        "memory" field. Results with a "chunk" field are source text and cannot be forgotten.

        Args:
            memory_ids (List[str]): Ids of the memories to forget.

        Returns:
            str: JSON with the forgotten memories and any ids that could not be forgotten, or an error message.
        """
        try:
            ids = self._clean_ids(memory_ids)
            if not ids:
                raise _ToolError("Error forgetting memories: no memory ids given.")
            namespace = self._namespace_for_run("forgetting memories", run_context, sync=False)
            log_debug(f"Supermemory forgetting memories in namespace {namespace}")
            response = await self._get_async_client().memories.forget(namespace, ids=ids)
            return self._format_forget(response)
        except _ToolError as e:
            return str(e)
        except Exception as e:
            return self._format_error("forgetting memories", e)
