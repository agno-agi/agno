"""Send one user’s questions to a remote team and a remote workflow."""

import asyncio
from uuid import uuid4

from agno.team import RemoteTeam
from agno.workflow import RemoteWorkflow


async def main() -> None:
    url = "http://127.0.0.1:7780"
    team = RemoteTeam(base_url=url, team_id="research-team")
    workflow = RemoteWorkflow(base_url=url, workflow_id="qa-workflow")
    user_id = f"reader-{uuid4()}"

    comparison = await team.arun(
        "In two bullets, explain how an agent differs from a workflow.", user_id=user_id
    )
    comparison.raise_for_status()
    print("Team run", comparison.run_id, "session", comparison.session_id)
    print(comparison.content)

    answer = await workflow.arun(
        "Use the calculator to divide 144 by 12.", user_id=user_id
    )
    answer.raise_for_status()
    print("Workflow run", answer.run_id, "session", answer.session_id)
    print(answer.content)


if __name__ == "__main__":
    asyncio.run(main())
