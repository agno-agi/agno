from typing import Any, AsyncIterator, Dict, Optional, Union, cast
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from agno.agent import Agent, RemoteAgent
from agno.os.interfaces.vercel.input import ChatRequest, extract_user_input
from agno.os.interfaces.vercel.stream import async_stream_agno_response_as_ui_message_parts, sse_encode
from agno.os.middleware.user_scope import assert_session_writable, caller_is_admin, resolve_run_user_id
from agno.run.agent import RunErrorEvent, RunOutputEvent
from agno.run.base import RunContext
from agno.run.team import TeamRunOutputEvent
from agno.team import RemoteTeam, Team
from agno.utils.log import log_error


async def run_entity(
    entity: Union[Agent, RemoteAgent, Team, RemoteTeam],
    run_input: ChatRequest,
    user_id: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """Run the latest user turn, using the server-resolved user identity."""
    run_id = str(uuid4())

    async def response_stream() -> AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent]]:
        try:
            user_input, images, files = extract_user_input(run_input.messages)
            run_kwargs: dict = {}
            if run_input.dependencies:
                run_kwargs["add_dependencies_to_context"] = True
            if isinstance(entity, (RemoteAgent, RemoteTeam)):
                # RunContext is in-process only; remote proxies require wire fields.
                run_kwargs["session_state"] = run_input.session_state
                run_kwargs["dependencies"] = run_input.dependencies
            else:
                run_kwargs["run_context"] = RunContext(
                    run_id=run_id,
                    session_id=run_input.id,
                    user_id=user_id,
                    session_state=run_input.session_state,
                    dependencies=run_input.dependencies,
                )
            response = entity.arun(
                input=user_input,
                stream=True,
                stream_events=True,
                session_id=run_input.id,
                user_id=user_id,
                run_id=run_id,
                images=images or None,
                files=files or None,
                **run_kwargs,
            )
            async for event in cast(AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent]], response):
                yield event
        except Exception as exc:
            log_error(f"Error running entity: {exc}")
            # Translate failures through the same state so open parts close before finish.
            yield RunErrorEvent(run_id=run_id, content=str(exc))

    async for part in async_stream_agno_response_as_ui_message_parts(response_stream(), message_id=run_id):
        yield part


def attach_routes(
    router: APIRouter, agent: Optional[Union[Agent, RemoteAgent]] = None, team: Optional[Union[Team, RemoteTeam]] = None
) -> APIRouter:
    if agent is None and team is None:
        raise ValueError("Either agent or team must be provided.")
    entity = agent or team

    @router.post("/chat", name="run_agent")
    async def chat(request: Request, run_input: ChatRequest):
        user_id = resolve_run_user_id(request, run_input.user_id)
        # The client chooses the session id. Check ownership before opening the stream.
        await assert_session_writable(
            getattr(entity, "db", None),
            run_input.id,
            user_id or getattr(entity, "user_id", None),
            is_admin=caller_is_admin(request),
        )

        async def event_generator():
            async for part in run_entity(entity, run_input, user_id=user_id):  # type: ignore[arg-type]
                yield sse_encode(part)
            yield sse_encode()

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "x-vercel-ai-ui-message-stream": "v1",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )

    @router.get("/status")
    async def get_status():
        return {"status": "available"}

    return router
