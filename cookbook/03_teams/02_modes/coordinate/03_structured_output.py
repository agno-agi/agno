"""Combine two analysts’ findings in a typed company brief."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from pydantic import BaseModel


class CompanyBrief(BaseModel):
    company: str
    industry: str
    strengths: list[str]
    risks: list[str]
    outlook: str


market = Agent(
    name="Market analyst",
    id="market",
    model="openai:gpt-6.1-terra",
    role="Identify one strength supported by the customer data.",
)
risk = Agent(
    name="Risk analyst",
    id="risk",
    model="openai:gpt-6.1-terra",
    role="Explain one risk that follows from the figures.",
)

team = Team(
    mode=TeamMode.coordinate,
    model="openai:gpt-6.1-terra",
    members=[market, risk],
    output_schema=CompanyBrief,
    instructions="""\
Give both analysts the company profile and request their assessments.
Use only the supplied facts. Include both findings in the brief.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    response = team.run(
        "Brief us on Paper Trail, a fictional invoice software company. "
        "It renewed 95 of 100 accounts. One client supplies half its revenue."
    )
    if not isinstance(response.content, CompanyBrief):
        raise RuntimeError(f"Expected a CompanyBrief, received {response.content}")
    print(response.content.model_dump_json(indent=2))
