"""Inspect the skills an agent can use before making a model request."""

from pathlib import Path

from agno.skills import LocalSkills, Skills

if __name__ == "__main__":
    skills_dir = Path(__file__).resolve().parents[1] / "assets"
    skills = Skills(loaders=[LocalSkills(str(skills_dir))])

    for skill in skills.get_all_skills():
        print(f"{skill.name}: {skill.description}")
        print("References:", skill.references)
        print("Scripts:", skill.scripts)

    review = skills.get_skill("code-review")
    if review is None:
        raise SystemExit(
            "The code-review skill is missing. Check the assets directory."
        )

    print("\nInstructions for a code review")
    print(review.instructions)
