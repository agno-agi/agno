"""Answer or decline a paused trip planner’s current question."""

from agno.run.requirement import RunRequirement


def answer_trip_form(requirement: RunRequirement) -> None:
    """Return this round's answers or decline the whole form."""
    if not requirement.user_input_schema:
        raise RuntimeError("Expected a trip form.")
    answers = {}
    for field in requirement.user_input_schema:
        value = input(f"{field.description}\n  {field.name} (or 'decline'): ").strip()
        if value.lower() == "decline":
            requirement.reject()
            return
        answers[field.name] = value
    # Agno validates the answers against the form when the run continues.
    requirement.provide_user_input(answers)
