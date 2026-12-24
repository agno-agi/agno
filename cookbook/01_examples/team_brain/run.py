"""Record a decision as Alice and ask the librarian to explain it."""

import asyncio

from team_brain import DECISION_LOG, fs, librarian, remember

if __name__ == "__main__":
    # In the CLI we supply the author. AgentOS supplies it from the token over MCP.
    decision = "Use Postgres for the queue because we already operate it."
    print(asyncio.run(remember(decision, user_id="alice")))

    librarian.print_response(
        "Which database did we choose for the queue and why?", stream=True
    )
    print(fs.read(DECISION_LOG))
