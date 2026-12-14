"""
Link Server
=============================

A local MCP server whose tool asks the user to finish a step on a web page.

On the 2026-07-28 protocol a tool can ask for a link to be opened instead of a
form (URL elicitation): sign-in, payment, or anything the client must not see.
The client replies accept or decline and calls the tool again.

The server, not the client, decides whether the step is done. This one serves
its own sign-in page on http://127.0.0.1:8765 (LINK_SERVER_PORT to change it)
and reports the calendar connected only once that page was submitted. A reply
of accept before then asks the user again.
"""

import html
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from fastmcp import Context, FastMCP
from mcp_types import ElicitRequest, ElicitRequestURLParams, InputRequiredResult

PORT = int(os.getenv("LINK_SERVER_PORT", "8765"))

# Sign-in tokens this server issued, and those whose page was submitted
issued: set = set()
completed: set = set()

mcp = FastMCP("calendar")

# ---------------------------------------------------------------------------
# Sign-in Page
# ---------------------------------------------------------------------------


class SignInPage(BaseHTTPRequestHandler):
    """GET shows the sign-in page; POST completes the sign-in for its token."""

    def _token(self) -> str:
        """The request's sign-in token, or "" when the path or token is not one this server issued."""
        url = urlparse(self.path)
        token = parse_qs(url.query).get("token", [""])[0]
        return token if url.path == "/connect" and token in issued else ""

    def _reply(self, body: str, status: int = 200) -> None:
        data = f"<html><body>{body}</body></html>".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        token = self._token()
        if not token:
            self._reply("<h3>Unknown sign-in link.</h3>", status=404)
            return
        # URL-encoded for the query, then escaped for the attribute
        action = html.escape(f"/connect?token={quote(token, safe='')}", quote=True)
        self._reply(
            "<h3>Connect your calendar</h3>"
            f'<form method="post" action="{action}">'
            '<button type="submit">Connect</button></form>'
        )

    def do_POST(self) -> None:
        token = self._token()
        if not token:
            self._reply("<h3>Unknown sign-in link.</h3>", status=404)
            return
        completed.add(token)
        self._reply(
            "<h3>Calendar connected.</h3><p>Go back to the agent and continue.</p>"
        )

    def log_message(self, format: str, *args) -> None:
        # stdout carries the MCP protocol: keep the page quiet
        pass


def serve_sign_in_page() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), SignInPage)
    threading.Thread(target=server.serve_forever, daemon=True).start()


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def ask_to_sign_in(token: str, message: str) -> InputRequiredResult:
    sign_in = ElicitRequestURLParams(
        message=message,
        url=f"http://127.0.0.1:{PORT}/connect?token={quote(token, safe='')}",
    )
    return InputRequiredResult(
        input_requests={"sign_in": ElicitRequest(params=sign_in)}, request_state=token
    )


@mcp.tool
async def connect_calendar(ctx: Context):
    """Connect the user's calendar. The user signs in on the calendar's own page."""
    token = ctx.request_state
    if not token:
        token = secrets.token_urlsafe(16)
        issued.add(token)
        return ask_to_sign_in(
            token, "Sign in to your calendar to let the agent read your events."
        )
    if token not in issued:
        return "This sign-in was not started by this server. Ask to connect the calendar again."
    if ctx.input_responses["sign_in"].action != "accept":
        return "The user declined to connect the calendar."
    if token not in completed:
        return ask_to_sign_in(
            token, "The sign-in is not finished yet. Open the link and press Connect."
        )
    return "Calendar connected."


# ---------------------------------------------------------------------------
# Run Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    serve_sign_in_page()
    # The banner goes to stderr, which the agent's terminal shares
    mcp.run(show_banner=False)
