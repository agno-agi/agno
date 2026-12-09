from typing import Any, AsyncIterator, Dict, Optional, Union, cast
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from agno.agent import Agent, RemoteAgent
from agno.os.interfaces._resume import find_resume_target_run_id, resume_paused_run
from agno.os.interfaces.vercel.input import ChatRequest, extract_tool_results, extract_user_input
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
            tool_results = extract_tool_results(run_input.messages)
            if tool_results:
                response = await resume_paused_run(
                    entity=entity,  # type: ignore[arg-type]
                    session_id=run_input.id,
                    tool_messages=tool_results,
                    run_context=RunContext(
                        run_id=run_id,
                        session_id=run_input.id,
                        user_id=user_id,
                        session_state=run_input.session_state,
                        dependencies=run_input.dependencies,
                    ),
                    run_kwargs=run_kwargs,
                    require_all_resolved=True,
                )
                async for event in response:
                    yield event
                return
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

    # A tool follow-up continues the existing assistant message in useChat.
    message_id = run_input.messages[-1].id if run_input.messages[-1].role == "assistant" else run_id
    async for part in async_stream_agno_response_as_ui_message_parts(response_stream(), message_id=message_id):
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

        try:
            tool_results = extract_tool_results(run_input.messages)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if tool_results:
            from agno.os.auth import run_continuation_blocked_reason

            run_id = await find_resume_target_run_id(entity, run_input.id, tool_results)
            reason = await run_continuation_blocked_reason(
                getattr(entity, "db", None),
                run_id,
                authorization_enabled=bool(getattr(request.state, "authorization_enabled", False)),
                user_scopes=list(getattr(request.state, "scopes", None) or []),
                request=request,
            )
            if reason:
                raise HTTPException(status_code=403, detail=reason)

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
