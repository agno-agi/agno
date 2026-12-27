"""Share a decision log through two MCP tools with per-caller attribution."""

import time
from secrets import token_urlsafe
from typing import Optional
from uuid import uuid4

from agno.agent import Agent
from agno.db.schemas.service_accounts import ServiceAccount
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.os import AgentOS, MCPConfig
from agno.os.service_accounts import DEFAULT_SERVICE_ACCOUNT_SCOPES, generate_token
from agno.os.settings import AgnoAPISettings
from agno.run import RunStatus

DECISION_LOG = "decisions.md"

db = SqliteDb(db_file="tmp/team_brain.db")
fs = FileSystem(db, namespace="team-brain")

librarian = Agent(
    id="librarian",
    model="openai:gpt-6.1-terra",
    db=db,
    tools=[fs.tools(read_only=True)],
    instructions=f"""\
Read {DECISION_LOG} before you answer.
Quote the relevant line, including who made the decision.
Say when the log does not cover a question.

{fs.instructions(read_only=True)}
""",
)


async def remember(decision: str, user_id: Optional[str] = None) -> str:
    """Record a decision in the team log."""
    if user_id is None:
        return "Refused: this tool needs an authenticated caller."
    # The log is one decision per line and the name is the end of the line, so the
    # decision itself is collapsed to a single line: text a caller sends cannot
    # become a second line wearing someone else's name.
    text = " ".join(decision.split())
    if not text:
        return "Refused: a decision cannot be empty."
    line = f"- {text} (decided by {user_id})"
    fs.append(DECISION_LOG, line, unique=True)
    return f"Logged: {line}"


async def recall(question: str) -> str:
    """Answer a question from the team decision log."""
    run = await librarian.arun(question)
    if run.status != RunStatus.completed:
        return "The librarian could not answer that question."
    return run.content or ""


def issue_token(name: str) -> str:
    """Mint a token for one teammate, replacing the token issued on the previous run."""
    existing = db.get_service_account_by_name(name)
    if existing is not None:
        db.update_service_account(
            existing["id"], revoked_at=int(time.time()), return_record=False
        )
    plaintext, token_hash, token_prefix = generate_token()
    account = ServiceAccount(
        id=str(uuid4()),
        name=name,
        token_hash=token_hash,
        token_prefix=token_prefix,
        scopes=list(DEFAULT_SERVICE_ACCOUNT_SCOPES),
    )
    db.create_service_account(account.to_dict())
    return plaintext


agent_os = AgentOS(
    id="team-brain",
    db=db,
    agents=[librarian],
    # Tokens are only verified when the OS has authentication on; the security key turns it on.
    settings=AgnoAPISettings(os_security_key=token_urlsafe(32)),
    # user_id is dropped from the schema the client sees and filled from the caller's token.
    mcp=MCPConfig(tools=[remember, recall], default_tools=False),
)
app = agent_os.get_app()

if __name__ == "__main__":
    for teammate in ["alice", "bob"]:
        print(f"{teammate} token: {issue_token(teammate)}")

    agent_os.serve(app=app, host="127.0.0.1")
