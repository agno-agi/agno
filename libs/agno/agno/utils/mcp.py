import asyncio
import base64
import json
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Coroutine, Dict, List, Optional, Protocol, TypeVar, runtime_checkable
from uuid import uuid4

from agno.exceptions import RunCancelledException
from agno.utils.log import log_debug, log_error, log_exception

try:
    from mcp.shared.exceptions import MCPError
    from mcp.types import AudioContent, CallToolResult, EmbeddedResource, ImageContent, ResourceLink, TextContent
    from mcp.types import Tool as MCPTool
except ModuleNotFoundError:
    raise ImportError("`mcp` not installed. Please install using `pip install 'mcp>=2.1.0,<3.0.0'`")


from agno.media import Audio, Image
from agno.tools.function import ToolResult
from agno.tools.input_required import ToolInputRequired

# The run whose MCP tool call is in progress, handed to an elicitation_handler that takes run_context
current_run_context: ContextVar[Optional["RunContext"]] = ContextVar("agno_mcp_run_context", default=None)


@runtime_checkable
class MCPSession(Protocol):
    """The session surface this package uses, satisfied by both session types.

    A connection is driven either by a ``fastmcp.Client`` the toolkit built or by a
    ``ClientSession`` the caller supplied. The two are unrelated classes, so this
    structural type is what lets the shared code paths stay checked instead of falling
    back to ``Any``.

    Only the three methods every caller needs are required. Liveness probing is left
    out deliberately: ``ClientSession`` spells it ``send_ping`` and ``fastmcp.Client``
    spells it ``ping``, so ``ping_session`` resolves it by name at the one call site.
    """

    async def call_tool(
        self, name: str, arguments: Optional[Dict[str, Any]] = None, *args: Any, **kwargs: Any
    ) -> Any: ...

    async def list_tools(self, *args: Any, **kwargs: Any) -> Any: ...

    async def initialize(self, *args: Any, **kwargs: Any) -> Any: ...


if TYPE_CHECKING:
    from agno.agent import Agent
    from agno.run import RunContext
    from agno.team.team import Team
    from agno.tools.mcp.mcp import MCPTools


def get_default_toolkit_name(
    url: Optional[str] = None,
    command: Optional[str] = None,
    server_params: Optional[Any] = None,
    fallback: str = "MCPTools",
    recorded: bool = False,
) -> str:
    """Derive a stable toolkit name from MCP connection parameters.

    Distinct servers produce distinct names so that multiple MCP toolkits can
    coexist in one Registry: they stay distinguishable in listings, selectable
    by name, and are not collapsed by structural deduplication. The name is
    derived at construction time (no connection needed): from the URL for HTTP
    transports, from the command for stdio, or from the equivalent fields of
    ``server_params``. Query strings and fragments are dropped from URLs so
    credentials passed as query parameters never end up in the toolkit name.
    With ``recorded=True`` the name is the one tool calls record: a URL is reduced
    to its host, and a command to its executable and the package or script it runs.

    Returns ``fallback`` when no connection parameters are available (e.g. the
    toolkit wraps an existing session).
    """
    target: Optional[str] = None
    if url:
        target = _strip_url_for_name(url, keep_path=not recorded)
    elif command:
        target = _strip_command_for_name(command.split()) if recorded else command
    elif server_params is not None:
        params_url = getattr(server_params, "url", None)
        params_command = getattr(server_params, "command", None)
        if params_url:
            target = _strip_url_for_name(params_url, keep_path=not recorded)
        elif params_command:
            args = getattr(server_params, "args", None) or []
            parts = [str(params_command), *(str(arg) for arg in args)]
            target = _strip_command_for_name(parts) if recorded else " ".join(parts)

    if not target:
        return fallback

    slug = "".join(char if char.isalnum() else "_" for char in target.lower())
    while "__" in slug:
        slug = slug.replace("__", "_")
    slug = slug.strip("_")
    if not slug:
        return fallback
    return f"mcp_{slug}"[:64]


def _strip_url_for_name(url: str, keep_path: bool = True) -> str:
    """Reduce a URL to scheme-less host + path, dropping userinfo, query and fragment.

    Everything that can carry credentials (``user:pass@`` userinfo, query
    parameters, fragments) is removed so it can never leak into the toolkit
    name, which surfaces in registry listings and persisted configs. With
    ``keep_path=False`` the path is dropped too: some servers take the key as
    a path segment (``mcp.zapier.com/api/mcp/s/<key>/mcp``).
    """
    remainder = url.split("://", 1)[-1]
    remainder = remainder.split("?", 1)[0].split("#", 1)[0]
    authority, slash, path = remainder.partition("/")
    if "@" in authority:
        authority = authority.rsplit("@", 1)[-1]
    return authority + slash + path if keep_path else authority


# Subcommand words a runner takes before the package or image it runs
# (`docker run`, `uv run`, `npm exec`, `pnpm dlx`, `pipx run`, `bun x`, `deno run`)
_RUNNER_SUBCOMMANDS = ("run", "exec", "dlx", "x")

# Flags each runner reads the next argument for, so that argument is not the package
_DOCKER_VALUE_FLAGS = frozenset(
    "-e --env --env-file -v --volume --mount -p --publish --name --network --net -w --workdir -u --user"
    " --entrypoint -l --label --platform --pull -h --hostname --add-host --device --gpus --cap-add"
    " --cap-drop --security-opt --tmpfs -m --memory --cpus --restart --runtime".split()
)
_UV_VALUE_FLAGS = frozenset(
    "--with --with-requirements --with-editable --from --python -p --index --index-url --default-index"
    " --extra-index-url --directory --project --env-file".split()
)
_NPM_VALUE_FLAGS = frozenset("-p --package --registry --cache --userconfig --_auth --otp --key".split())
_VALUE_FLAGS_BY_EXECUTABLE = {
    "docker": _DOCKER_VALUE_FLAGS,
    "uv": _UV_VALUE_FLAGS,
    "uvx": _UV_VALUE_FLAGS,
    "npx": _NPM_VALUE_FLAGS,
    "npm": _NPM_VALUE_FLAGS,
    "pnpm": _NPM_VALUE_FLAGS,
    "yarn": _NPM_VALUE_FLAGS,
    "bun": _NPM_VALUE_FLAGS,
    "pipx": frozenset("--spec --python --pip-args --index-url".split()),
    "python": frozenset("-W -X".split()),
    "python3": frozenset("-W -X".split()),
    "node": frozenset("-r --require --import --loader -C --conditions".split()),
    "deno": frozenset("-c --config --import-map --lock --cert --location".split()),
    "java": frozenset("-cp -classpath --class-path".split()),
    "ruby": frozenset("-I -r".split()),
}


def _strip_command_for_name(parts: List[str]) -> str:
    """Reduce a command to its executable name + the first argument that is not a flag.

    That argument is the package, script or image the executable runs. Flags, the
    values of flags the runner is known to read a value for (``docker run -e NAME``,
    ``uv run --with dep``), ``KEY=value`` pairs and every argument after the package
    are dropped, so tokens and connection strings passed on the command line never
    end up in the name. Any other executable is the server itself, so only its name
    is kept: its first argument is one of the server's own, and can be a secret. The
    value of an unknown flag placed before the package (``--token ghp_x pkg``) is
    taken for the package and kept.
    """
    if not parts:
        return ""
    executable = parts[0].replace("\\", "/").rsplit("/", 1)[-1]
    value_flags = _VALUE_FLAGS_BY_EXECUTABLE.get(executable.lower().split(".", 1)[0])
    if value_flags is None:
        return executable
    args = parts[2:] if len(parts) > 1 and parts[1] in _RUNNER_SUBCOMMANDS else parts[1:]
    package = ""
    skip_next = False
    for part in args:
        if skip_next:
            skip_next = False
        elif part.startswith("-"):
            skip_next = part in value_flags
        elif "=" not in part:
            package = part
            break
    if "://" in package:
        package = _strip_url_for_name(package, keep_path=False)
    return f"{executable} {package}"


def _is_fastmcp_client(session: Any) -> bool:
    """True when the session is a fastmcp Client rather than a raw ClientSession."""
    try:
        from fastmcp import Client
    except ModuleNotFoundError:
        return False
    return isinstance(session, Client)


_T = TypeVar("_T")


async def _await_with_single_cancel(coro: Coroutine[Any, Any, _T]) -> _T:
    """Await ``coro``, forwarding at most one cancellation while shielding cleanup.

    Level-triggered ``anyio.CancelScope`` cancellations combined with ``asyncio.gather``
    repeatedly call ``Task.cancel()`` on child tasks. Native ``Task.cancel()`` pierces
    ``anyio.CancelScope(shield=True)`` inside ``mcp``/``fastmcp`` and aborts the
    ``notifications/cancelled`` write. Shielding the task after the first cancel lets
    the courtesy cancellation notification finish before propagating ``CancelledError``.
    """
    task = asyncio.ensure_future(coro)
    cancelled = False
    try:
        while True:
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                if not cancelled:
                    cancelled = True
                    task.cancel()
                if task.done():
                    return task.result()
    except BaseException:
        if not task.done():
            task.cancel()
        raise


def _audio_format_from_mime_type(mime_type: Optional[str]) -> Optional[str]:
    if not mime_type:
        return None

    subtype = mime_type.partition("/")[2].split(";", 1)[0].lower()
    return {"mpeg": "mp3", "x-wav": "wav"}.get(subtype, subtype or None)


async def ping_session(session: MCPSession) -> None:
    """Send an MCP ping, or do nothing when the negotiated protocol has none.

    The sessionless 2026-07-28 era removed ping, so a client that negotiated it would
    raise "Method not found" on every probe. There is no connection to keep alive
    there, so skipping is the correct behaviour rather than a swallowed failure.
    """
    protocol_version = getattr(session, "protocol_version", None)
    # Compare only a real version string: a mock attribute must not look like an era.
    if isinstance(protocol_version, str) and protocol_version >= "2026-07-28":
        return

    # A ClientSession exposes send_ping(); fastmcp's Client exposes ping(). Neither is
    # on MCPSession, which is why both are resolved by name here rather than called.
    ping = getattr(session, "send_ping", None) or getattr(session, "ping")
    await ping()


def get_entrypoint_for_tool(
    tool: MCPTool,
    session: MCPSession,
    mcp_tools_instance: Optional["MCPTools"] = None,
):
    """
    Return an entrypoint for an MCP tool.

    Args:
        tool: The MCP tool to create an entrypoint for
        session: The MCP ClientSession to use
        mcp_tools_instance: Optional MCPTools instance

    Returns:
        Callable: The entrypoint function for the tool
    """

    async def call_tool(
        _agno_run_context: Optional["RunContext"] = None,
        _agno_agent: Optional["Agent"] = None,
        _agno_team: Optional["Team"] = None,
        **kwargs,
    ) -> ToolResult:
        # Framework-injected params use the `_agno_` prefix so they cannot
        # collide with MCP tool arguments named "run_context", "agent" and
        # "team".
        # The executed tool is pinned to the tool this entrypoint was built
        # for: call-time arguments cannot change it. A model-supplied
        # "tool_name" argument stays in **kwargs and is forwarded to the
        # server as an ordinary argument of the declared tool.
        tool_name = tool.name

        async def _call_pausable(active_session: MCPSession) -> Any:
            """Call through the SDK session, which hands back a server's questions instead of failing on them."""
            from mcp.types import InputRequiredResult

            from agno.tools.input_required import tool_resume
            from agno.tools.mcp import pause

            resume = tool_resume.get()
            if resume is not None:
                # The paused call's own arguments, never the ones a continue request carries
                arguments, responses, request_state = pause.resume_call(tool_name, resume)
            else:
                arguments, responses, request_state = kwargs, None, None
            result = await active_session.session.call_tool(  # type: ignore[attr-defined]
                tool_name,
                arguments,
                read_timeout_seconds=mcp_tools_instance._call_timeout(),  # type: ignore[union-attr]
                input_responses=responses,
                request_state=request_state,
                allow_input_required=True,
            )
            if not isinstance(result, InputRequiredResult):
                return result
            if not pause.can_pause(_agno_run_context, _agno_agent, _agno_team):
                return ToolResult(
                    content=f"MCP tool '{tool_name}' needs user input, but a Parallel workflow step cannot pause for it.",
                    is_error=True,
                )
            paused = pause.input_required(tool_name, arguments, result)
            if isinstance(paused, str):
                return ToolResult(content=f"MCP tool '{tool_name}' {paused}.", is_error=True)
            raise paused

        async def _call_with_session(active_session: MCPSession) -> ToolResult:
            try:
                await ping_session(active_session)
            except Exception as e:
                log_exception(e)

            log_debug(f"Calling MCP Tool '{tool_name}' with args: {kwargs}")
            result: CallToolResult
            if getattr(mcp_tools_instance, "pause_on_elicitation", False) and _is_fastmcp_client(active_session):
                pausable = await _call_pausable(active_session)
                if isinstance(pausable, ToolResult):
                    return pausable
                result = pausable
            # fastmcp's Client raises ToolError on a failed call, where a ClientSession
            # returns is_error=True. Ask it not to, so both types land on the is_error
            # branch below: a failing tool is ordinary model-loop traffic, and routing it
            # through the generic handler drops the result's meta/structured_content and
            # logs a stack trace for it. Only fastmcp's Client takes the kwarg.
            elif _is_fastmcp_client(active_session):
                result = await _await_with_single_cancel(
                    active_session.call_tool(tool_name, kwargs, raise_on_error=False)
                )
            else:
                result = await _await_with_single_cancel(active_session.call_tool(tool_name, kwargs))

            # Return an error if the tool call failed
            if result.is_error:
                return ToolResult(
                    content=f"Error from MCP tool '{tool_name}': {result.content}",
                    is_error=True,
                    metadata=_build_mcp_metadata(result),
                )

            # Process the result content
            response_str = ""
            images = []
            audios = []

            for content_item in result.content:
                if isinstance(content_item, TextContent):
                    text_content = content_item.text

                    # Parse as JSON to check for custom image format
                    try:
                        parsed_json = json.loads(text_content)
                        if (
                            isinstance(parsed_json, dict)
                            and parsed_json.get("type") == "image"
                            and "data" in parsed_json
                        ):
                            log_debug("Found custom JSON image format in TextContent")

                            # Extract image data
                            image_data = parsed_json.get("data")
                            mime_type = parsed_json.get("mimeType", "image/png")

                            if image_data and isinstance(image_data, str):
                                image_bytes: Optional[bytes]
                                try:
                                    image_bytes = base64.b64decode(image_data)
                                except Exception as e:
                                    log_debug(f"Failed to decode base64 image data: {e}")
                                    image_bytes = None

                                if image_bytes:
                                    img_artifact = Image(
                                        id=str(uuid4()),
                                        url=None,
                                        content=image_bytes,
                                        mime_type=mime_type,
                                    )
                                    images.append(img_artifact)
                                    response_str += "Image has been generated and added to the response.\n"
                                    continue

                    except (json.JSONDecodeError, TypeError):
                        pass

                    response_str += text_content + "\n"

                elif isinstance(content_item, ImageContent):
                    # Handle standard MCP ImageContent
                    image_data = getattr(content_item, "data", None)

                    if image_data and isinstance(image_data, str):
                        try:
                            image_data = base64.b64decode(image_data)
                        except Exception as e:
                            log_debug(f"Failed to decode base64 image data: {e}")
                            image_data = None

                    img_artifact = Image(
                        id=str(uuid4()),
                        url=getattr(content_item, "url", None),
                        content=image_data,
                        mime_type=getattr(content_item, "mime_type", None),
                    )
                    images.append(img_artifact)
                    response_str += "Image has been generated and added to the response.\n"
                elif isinstance(content_item, ResourceLink):
                    # Describe the link without fetching it; keep its _meta in metadata only.
                    link_json = content_item.model_dump_json(by_alias=True, exclude_none=True, exclude={"meta"})
                    response_str += f"[Resource link: {link_json}]\n"
                elif isinstance(content_item, AudioContent):
                    # Handle standard MCP AudioContent
                    audio_data = getattr(content_item, "data", None)
                    audio_bytes: Optional[bytes] = None

                    if audio_data and isinstance(audio_data, str):
                        try:
                            audio_bytes = base64.b64decode(audio_data)
                        except Exception as e:
                            log_debug(f"Failed to decode base64 audio data: {e}")

                    # Undecodable audio must not discard content already collected from this result
                    if audio_bytes:
                        mime_type = getattr(content_item, "mime_type", None)
                        audio_artifact = Audio(
                            id=str(uuid4()),
                            content=audio_bytes,
                            format=_audio_format_from_mime_type(mime_type),
                            mime_type=mime_type,
                        )
                        audios.append(audio_artifact)
                        response_str += "Audio has been generated and added to the response.\n"
                    else:
                        response_str += "[Audio content could not be decoded]\n"

                elif isinstance(content_item, EmbeddedResource):
                    # Handle embedded resources
                    response_str += f"[Embedded resource: {content_item.resource.model_dump_json(by_alias=True)}]\n"
                else:
                    # Handle other content types
                    response_str += f"[Unsupported content type: {content_item.type}]\n"

            if not response_str.strip():
                response_str = _serialize_structured_content(result) or ""

            return ToolResult(
                content=response_str.strip(),
                metadata=_build_mcp_metadata(result),
                images=images if images else None,
                audios=audios if audios else None,
            )

        # Execute the MCP tool call
        from agno.tools.mcp.tasks import current_run_id

        run_id_token = current_run_id.set(_agno_run_context.run_id if _agno_run_context else None)
        run_context_token = current_run_context.set(_agno_run_context)
        try:
            # Get the appropriate session for this run.
            # If mcp_tools_instance has header_provider and run_context is provided,
            # this will create/reuse a session with dynamic headers.
            if mcp_tools_instance and hasattr(mcp_tools_instance, "get_session_for_run"):
                if (
                    hasattr(mcp_tools_instance, "should_use_temporary_run_session")
                    and mcp_tools_instance.should_use_temporary_run_session(_agno_run_context)
                    and hasattr(mcp_tools_instance, "get_temporary_session_for_run")
                ):
                    async with mcp_tools_instance.get_temporary_session_for_run(
                        run_context=_agno_run_context,
                        agent=_agno_agent,
                        team=_agno_team,
                    ) as active_session:
                        return await _call_with_session(active_session)

                active_session = await mcp_tools_instance.get_session_for_run(
                    run_context=_agno_run_context, agent=_agno_agent, team=_agno_team
                )
                return await _call_with_session(active_session)

            return await _call_with_session(session)
        except (asyncio.CancelledError, RunCancelledException, ToolInputRequired):
            raise
        except MCPError as e:
            msg = f"MCP tool '{tool_name}' failed: {e}. The MCP server may be unreachable or the request timed out."
            log_error(msg)
            return ToolResult(content=msg, is_error=True)
        except Exception as e:
            log_exception(f"Failed to call MCP tool '{tool_name}': {e}")
            return ToolResult(content=f"Error: {e}", is_error=True)
        finally:
            current_run_id.reset(run_id_token)
            current_run_context.reset(run_context_token)

    return call_tool


def _build_mcp_metadata(result: "CallToolResult") -> Optional[Dict[str, Any]]:
    """Collect a tool result's extra MCP data into a single ToolResult.metadata dict.

    Protocol `_meta` and the tool's `structuredContent` are stored as the reserved keys
    `meta` and `structured_content` rather than as separate ToolResult fields, so future MCP
    additions become new keys here instead of new attributes. `getattr` guards both: older MCP
    servers (mcp < 1.10.0) expose no `structuredContent`, so the key is simply omitted. Returns
    None when there is nothing to preserve. Resource links are retained as JSON-compatible
    dictionaries under `resource_links`, including their annotations and `_meta`.
    """
    metadata: Dict[str, Any] = {}
    if getattr(result, "meta", None) is not None:
        metadata["meta"] = result.meta
    structured_content = getattr(result, "structured_content", None)
    if structured_content is not None:
        metadata["structured_content"] = structured_content
    resource_links = [
        item.model_dump(mode="json", by_alias=True, exclude_none=True)
        for item in result.content
        if isinstance(item, ResourceLink)
    ]
    if resource_links:
        metadata["resource_links"] = resource_links
    return metadata or None


def _serialize_structured_content(result: "CallToolResult") -> Optional[str]:
    """Serialize structuredContent so structured-only MCP responses reach the model loop."""
    structured_content = getattr(result, "structured_content", None)
    if structured_content is None:
        return None

    try:
        return json.dumps(structured_content, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(structured_content)


def prepare_command(command: str) -> list[str]:
    """Sanitize a command and split it into parts before using it to run a MCP server."""
    import os
    import shutil
    from shlex import split

    # Block dangerous characters
    if any(char in command for char in ["&", "|", ";", "`", "$", "(", ")"]):
        raise ValueError("MCP command can't contain shell metacharacters")

    parts = split(command)
    if not parts:
        raise ValueError("MCP command can't be empty")

    # Only allow specific executables
    ALLOWED_COMMANDS = {
        # Python
        "python",
        "python3",
        "uv",
        "uvx",
        "pipx",
        # Node
        "node",
        "npm",
        "npx",
        "yarn",
        "pnpm",
        "bun",
        # Other runtimes
        "deno",
        "java",
        "ruby",
        "docker",
    }

    executable = parts[0].split("/")[-1]

    # Check if it's a relative path starting with ./ or ../
    if executable.startswith("./") or executable.startswith("../"):
        # Allow relative paths to binaries
        return parts

    # Check if it's an absolute path to a binary
    if executable.startswith("/") and os.path.isfile(executable):
        # Allow absolute paths to existing files
        return parts

    # Check if it's a binary in current directory without ./
    if "/" not in executable and os.path.isfile(executable):
        # Allow binaries in current directory
        return parts

    # Check if it's a binary in PATH
    if shutil.which(executable):
        return parts

    if executable not in ALLOWED_COMMANDS:
        raise ValueError(f"MCP command needs to use one of the following executables: {ALLOWED_COMMANDS}")

    first_part = parts[0]
    executable = first_part.split("/")[-1]

    # Allow known commands
    if executable in ALLOWED_COMMANDS:
        return parts

    # Allow relative paths to custom binaries
    if first_part.startswith(("./", "../")):
        return parts

    # Allow absolute paths to existing files
    if first_part.startswith("/") and os.path.isfile(first_part):
        return parts

    # Allow binaries in current directory without ./
    if "/" not in first_part and os.path.isfile(first_part):
        return parts

    # Allow binaries in PATH
    if shutil.which(first_part):
        return parts

    raise ValueError(f"MCP command needs to use one of the following executables: {ALLOWED_COMMANDS}")
