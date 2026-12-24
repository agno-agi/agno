"""Use a local review skill to find a bug and a naming issue in a cart total."""

from pathlib import Path

from agno.agent import Agent
from agno.skills import LocalSkills, Skills

CODE = """\
def calculate_total(items):
    orderTotal = 0
    for item in items:
        orderTotal += item["price"]
    return orderTotal
"""

if __name__ == "__main__":
    skills_dir = Path(__file__).resolve().parent / "sample_skills"
    agent = Agent(
        name="Code Reviewer",
        model="openai:gpt-6.1-terra",
        skills=Skills(loaders=[LocalSkills(str(skills_dir))]),
        instructions="""\
Use the code-review skill to review the supplied Python.
Report the calculation bug first, then explain the style checker's finding.
""",
    )
    agent.print_response(
        "A cart contains one line with price 15 and quantity 2. "
        f"Why does the total come out to 15 instead of 30?\n\n{CODE}",
        stream=True,
    )
