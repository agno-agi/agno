"""Rewrite rough meeting notes into one question before the planning agent runs."""

from agno.agent import Agent
from agno.exceptions import InputCheckError
from agno.run import RunStatus
from agno.run.agent import RunInput

if __name__ == "__main__":
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Turn the notes into one concise question for a workshop planner.
Keep the audience, time limit and materials. Return only the question.""",
    )

    def focus_question(run_input: RunInput) -> None:
        try:
            result = editor.run(run_input.input_content_string())
            result.raise_for_status()
        except Exception as exc:
            raise InputCheckError("Could not rewrite the notes.") from exc

        if not isinstance(result.content, str) or not result.content.strip():
            raise InputCheckError("The editor returned an empty question.")
        run_input.input_content = result.content.strip()
        print("Question:", run_input.input_content)

    planner = Agent(
        model="openai:gpt-6.1-terra",
        pre_hooks=[focus_question],
        instructions="""\
Plan a hands-on workshop using the materials available.
Give each activity a duration and keep the plan within the time limit.""",
    )

    notes = "20 mins. six new teammates. need icebreaker. only pens + paper."
    print("Notes:", notes)
    answer = planner.run(notes)
    if answer.status != RunStatus.completed:
        raise SystemExit("The editor or planner could not complete the request.")
    print(answer.content)
