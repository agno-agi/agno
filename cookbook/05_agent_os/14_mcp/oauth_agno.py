"""
Sign in to the MCP endpoint with Agno
=====================================

Make AgentOS its own OAuth 2.1 authorization server for MCP connector clients,
with sign-in on os.agno.com. A person who connects Claude or ChatGPT signs in
with their Agno account, approves the client, and connects as their verified
email. There is no connect secret to share. The synchronous OS-level SQLite
database stores clients, codes, signing keys, and refresh tokens for local
development; use synchronous PostgresDb for a restart-safe, multi-replica
production deployment.

Who can sign in follows the AgentOS's JWT auth. With JWT_VERIFICATION_KEY set
to this AgentOS's key from os.agno.com, only members of the organization that
registered it can connect. Without JWT auth, anyone whose Agno organization
registers this address can connect, as their own verified email.

Prerequisites: OPENAI_API_KEY, AGENTOS_URL (the public origin), and the AgentOS registered on os.agno.com at that address
Optional: JWT_VERIFICATION_KEY or JWT_JWKS_FILE, AGENTOS_MCP_SIGNING_KEY (32+ high-entropy chars), AGNO_SIGN_IN_URL, AGNO_OS_API_URL
Run: .venvs/demo/bin/python cookbook/05_agent_os/14_mcp/oauth_agno.py
Try: Inspect GET /.well-known/oauth-protected-resource/mcp
"""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, AgentOSAuth

# ---------------------------------------------------------------------------
# Create an AgentOS that signs MCP connections in through Agno
# ---------------------------------------------------------------------------

db = SqliteDb(
    id="mcp-oauth-agno-db",
    db_file="tmp/mcp_oauth_agno.db",
)

signed_in_agent = Agent(
    id="signed-in-assistant",
    name="Signed-in Assistant",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    db=db,
    instructions="Answer signed-in connector users concisely.",
)

agent_os = AgentOS(
    id="mcp-oauth-agno-os",
    description="AgentOS whose MCP connections sign in with Agno.",
    db=db,
    agents=[signed_in_agent],
    mcp=True,
    mcp_auth=AgentOSAuth.from_env(),
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
