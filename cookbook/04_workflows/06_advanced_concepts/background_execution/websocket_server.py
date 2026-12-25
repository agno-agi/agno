"""Stream a background workflow to one authenticated local WebSocket client."""

import asyncio
import os
from inspect import isawaitable
from secrets import compare_digest

import uvicorn
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()
TIMEOUT = 15


def server_key() -> str:
    key = os.getenv("WORKFLOW_DEMO_KEY", "")
    if len(key.strip()) < 24:
        raise ValueError(
            "Set WORKFLOW_DEMO_KEY to a random value of at least 24 characters."
        )
    return key


async def prepare(step_input: StepInput) -> StepOutput:
    await asyncio.sleep(0.2)
    title = " ".join(str(step_input.input).split())
    return StepOutput(content=title)


def announce(step_input: StepInput) -> StepOutput:
    return StepOutput(content=f"Book club pick: {step_input.previous_step_content}")


async def receive(socket: WebSocket) -> dict:
    frame = await asyncio.wait_for(socket.receive_json(), timeout=TIMEOUT)
    if not isinstance(frame, dict):
        raise ValueError("Expected a JSON object.")
    return frame


@app.websocket("/ws")
async def stream_report(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        key = server_key()
        auth = await receive(websocket)
        token = auth.get("token")
        if (
            auth.get("action") != "authenticate"
            or not isinstance(token, str)
            or not compare_digest(key.encode(), token.encode())
        ):
            await websocket.close(code=1008)
            return
        await websocket.send_json({"event": "authenticated"})

        request = await receive(websocket)
        title = request.get("message")
        if (
            request.get("action") != "start-workflow"
            or not isinstance(title, str)
            or not 1 <= len(title.strip()) <= 120
        ):
            await websocket.close(code=1008)
            return

        # Each connection owns one run and one private session.
        workflow = Workflow(
            name="Book club",
            db=InMemoryDb(),
            steps=[
                Step(name="Prepare", executor=prepare),
                Step(name="Announce", executor=announce),
            ],
        )
        pending = workflow.arun(
            title.strip(),
            background=True,
            stream=True,
            stream_events=True,
            websocket=websocket,
            enable_websocket=True,
        )
        # In WebSocket mode, await the run handle. Agno streams directly to the client.
        if not isawaitable(pending):
            raise RuntimeError("Expected WebSocket delivery.")
        run = await pending
        await websocket.send_json({"event": "workflow_initiated", "run_id": run.run_id})

        # Keep the socket open until the client disconnects or the deadline expires.
        await asyncio.wait_for(websocket.receive_text(), timeout=TIMEOUT)
        await websocket.close(code=1008)
    except WebSocketDisconnect:
        return
    except (asyncio.TimeoutError, KeyError, ValueError):
        await websocket.close(code=1008)


if __name__ == "__main__":
    try:
        server_key()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    uvicorn.run(app, host="127.0.0.1", port=8000, ws_max_size=4096, access_log=False)
