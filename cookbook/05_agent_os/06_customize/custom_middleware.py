"""Give each request a log ID, including those rejected by a local rate limit."""

import logging
from collections import defaultdict, deque
from time import monotonic
from uuid import uuid4

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.types import ASGIApp


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, limit: int) -> None:
        super().__init__(app)
        self.limit = limit
        self.history: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        client = request.client.host if request.client else "unknown"
        window = self.history[client]
        now = monotonic()
        while window and window[0] <= now - 60:
            window.popleft()
        if len(window) >= self.limit:
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)

        window.append(now)
        remaining = self.limit - len(window)
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        self.count = 0

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        self.count += 1
        number = self.count
        request_id = uuid4().hex
        request.state.request_id = request_id
        start = monotonic()
        try:
            response = await call_next(request)
        except Exception:
            logging.getLogger("uvicorn.error").exception(
                "Request %s failed", request_id
            )
            raise
        elapsed_ms = (monotonic() - start) * 1000
        print(
            f"{request_id} {request.method} {response.status_code} {elapsed_ms:.1f} ms"
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Request-Count"] = str(number)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def app() -> FastAPI:
    agent = Agent(
        id="custom-middleware-agent",
        name="Custom Middleware Agent",
        model="openai:gpt-6.1-terra",
    )
    api = AgentOS(
        id="custom-middleware-os",
        db=SqliteDb(
            id="custom-middleware-db", db_file="tmp/agent_os_custom_middleware.db"
        ),
        agents=[agent],
        telemetry=False,
    ).get_app()
    api.add_middleware(RateLimitMiddleware, limit=10)
    # The last layer added runs first, so even a rejected request gets an ID.
    api.add_middleware(RequestLoggingMiddleware)
    return api


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
