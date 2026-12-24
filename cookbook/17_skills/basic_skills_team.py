"""Give the team leader review skills and delegate the fix to an implementer."""

from pathlib import Path

from agno.agent import Agent
from agno.skills import LocalSkills, Skills
from agno.team import Team

CODE = """\
def calculate_total(items):
    orderTotal = 0
    for item in items:
        orderTotal += item["price"]
    return orderTotal
"""

if __name__ == "__main__":
    implementer = Agent(
        name="Implementer",
        role="Apply review feedback and write a regression test.",
        model="openai:gpt-6.1-terra",
    )

    # Only the leader needs access to the local skills.
    skills_dir = Path(__file__).resolve().parent / "sample_skills"
    review_team = Team(
        name="Code Review Team",
        model="openai:gpt-6.1-terra",
        members=[implementer],
        skills=Skills(loaders=[LocalSkills(str(skills_dir))]),
        instructions="""\
Review the Python with the code-review skill.
Send the original code and your findings to the Implementer for a fix and a test.
Use the git-workflow skill to draft a commit message for the proposed fix.
Return the corrected code, test and commit message.
""",
        show_members_responses=True,
    )
    review_team.print_response(
        "A cart contains one line with price 15 and quantity 2. "
        f"Review and fix this function so it returns 30.\n\n{CODE}",
        stream=True,
    )
