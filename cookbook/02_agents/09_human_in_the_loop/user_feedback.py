"""Plan a day trip from a set of reader selections."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools.function import UserFeedbackQuestion
from agno.tools.user_feedback import UserFeedbackTools


def choose(question: UserFeedbackQuestion) -> list[str]:
    options = question.options or []
    if not options:
        raise ValueError("The question needs at least one option.")
    print(question.question)
    labels = {str(i): option.label for i, option in enumerate(options, 1)}
    for number, option in enumerate(options, 1):
        print(number, option.label, option.description or "")
    prompt = (
        "Choose numbers separated by commas: "
        if question.multi_select
        else "Choose one number: "
    )
    while True:
        choices = [item.strip() for item in input(prompt).split(",")]
        if (question.multi_select or len(choices) == 1) and all(
            item in labels for item in choices
        ):
            return [labels[item] for item in dict.fromkeys(choices)]
        print("Choose from the numbered options above.")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[UserFeedbackTools()],
        instructions="""\
Use ask_user to offer one choice of destination and several activities.
Plan a day trip based on the selections.
""",
    )
    run = agent.run("Help me plan a day trip.")
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_user_feedback:
                selections = {
                    question.question: choose(question)
                    for question in request.user_feedback_schema or []
                }
                request.provide_user_feedback(selections)

        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )

    run.raise_for_status()
    print(run.content)
