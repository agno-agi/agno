from typing import Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


def _trailing_slashes_to_strip(path: str, raw_path: Optional[bytes]) -> int:
    """How many slashes to remove from the end of the decoded ``path``.

    ``raw_path`` is the path as the client sent it. A slash sent as ``%2F`` is part of the last
    segment's value (a user id that ends in a slash, say), so only the slashes sent as ``/`` count.
    Without a ``raw_path`` every trailing slash counts. A query string on ``raw_path`` is ignored.
    """
    decoded = len(path) - len(path.rstrip("/"))
    if raw_path is None:
        return decoded
    sent = raw_path.partition(b"?")[0]
    literal = len(sent) - len(sent.rstrip(b"/"))
    return min(decoded, literal)


class TrailingSlashMiddleware(BaseHTTPMiddleware):
    """
    Middleware that strips trailing slashes from request paths.

    This ensures that both /agents and /agents/ are handled identically
    without requiring a redirect. Updates both 'path' and 'raw_path'.

    A trailing slash sent percent-encoded (%2F) stays: it belongs to the value of the
    last path segment, so /users/a%2F addresses the id "a/", not "a".
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # Get the path from the request scope
        path = request.scope.get("path", "")

        # Strip trailing slash if path is not root "/"
        if path != "/" and path.endswith("/"):
            raw_path = request.scope.get("raw_path")
            strip = _trailing_slashes_to_strip(path, raw_path)
            normalized_path = path[: len(path) - strip]
            if strip and normalized_path:  # Ensure we don't end up with empty path
                # Modify the scope to remove trailing slash
                request.scope["path"] = normalized_path
                # Update raw_path for ASGI spec compliance
                if raw_path is None:
                    request.scope["raw_path"] = normalized_path.encode("utf-8")
                else:
                    sent, mark, query = raw_path.partition(b"?")
                    request.scope["raw_path"] = sent[: len(sent) - strip] + mark + query

        return await call_next(request)
