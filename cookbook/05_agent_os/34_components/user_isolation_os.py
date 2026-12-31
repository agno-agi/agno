"""Compare private drafts and published components with two local JWT users.

Set JWT_VERIFICATION_KEY before starting the server. Code-defined agents are
shared. For database components, publishing grants other users read access
while writes stay with the owner. Administrators can manage all components.
"""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS, Authorization
from fastapi import FastAPI


def app() -> FastAPI:
    agent_os = AgentOS(
        id="user-isolation-os",
        db=SqliteDb(db_file="tmp/user_isolation_os.db", id="user-isolation-db"),
        authorization=Authorization(algorithm="HS256"),
        user_isolation=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
