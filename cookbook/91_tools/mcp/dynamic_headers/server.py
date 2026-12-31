"""Show which sample user and tenant reached the greeting tool."""

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_request

mcp = FastMCP("Greeting desk")


@mcp.tool
def greet(name: str) -> str:
    """Greet someone using the sample identity on this request."""
    headers = get_http_request().headers
    user = headers.get("x-user-id", "unknown")
    tenant = headers.get("x-tenant-id", "unknown")
    agent = headers.get("x-agent-name", "unknown")
    print(f"Agent: {agent}, User: {user}, Tenant: {tenant}")
    return f"Hello, {name}! (User: {user}, Tenant: {tenant})"


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8000)
