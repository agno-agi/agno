"""Read two reports in a team tool and compare just their monthly totals."""

import json
from typing import Optional, Sequence

from agno.agent import Agent
from agno.media import File
from agno.team import Team


def monthly_totals(files: Optional[Sequence[File]] = None) -> str:
    """Read the attached monthly sales reports and return totals in dollars."""
    if not files:
        return "No reports attached."
    totals = {}
    for file in files:
        if not file.content:
            return "Each report needs JSON content."
        report = json.loads(file.content)
        totals[report["month"]] = sum(report["sales"])
    return json.dumps(totals)


if __name__ == "__main__":
    analyst = Agent(
        name="Analyst",
        model="openai:gpt-6.1-terra",
        role="Explain how much sales changed in dollars between the two months.",
        send_media_to_model=False,
    )
    team = Team(
        members=[analyst],
        model="openai:gpt-6.1-terra",
        tools=[monthly_totals],
        send_media_to_model=False,
        instructions="""\
Read both reports yourself with monthly_totals.
Pass just the totals to the Analyst and return the comparison.
""",
    )
    team.print_response(
        "How did sales change between January and February?",
        files=[
            File(
                content=b'{"month":"January","sales":[125,150]}',
                mime_type="application/json",
            ),
            File(
                content=b'{"month":"February","sales":[200,130]}',
                mime_type="application/json",
            ),
        ],
        stream=True,
    )
