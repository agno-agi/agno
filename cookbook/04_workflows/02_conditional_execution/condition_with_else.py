"""Route a support request to technical or general support, then follow up."""

import re

from agno.agent import Agent
from agno.workflow import Condition, Step, StepInput, StepOutput, Workflow


def is_technical_issue(step_input: StepInput) -> bool:
    return bool(
        re.search(r"\b(error|timeout|crash|bug)\b", step_input.input, re.IGNORECASE)
    )


def follow_up(step_input: StepInput) -> StepOutput:
    answer = step_input.get_last_step_content()
    return StepOutput(content=f"{answer}\n\nDid that answer your question?")


diagnostician = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Identify two possible causes of this technical issue.
Include the original symptom and label each explanation as a hypothesis.
""",
)
engineer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Turn the diagnosis into two troubleshooting steps a customer can try.
Use only reversible actions and never ask for credentials.
""",
)
support = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Answer the customer's general question in plain language.
Suggest a next step without claiming you changed their account or order.
""",
)

workflow = Workflow(
    name="Respond to a support request",
    steps=[
        Condition(
            name="Technical issue",
            evaluator=is_technical_issue,
            steps=[
                Step(name="Diagnose", agent=diagnostician),
                Step(name="Troubleshoot", agent=engineer),
            ],
            else_steps=[Step(name="General support", agent=support)],
        ),
        Step(name="Follow up", executor=follow_up),
    ],
)

if __name__ == "__main__":
    workflow.print_response(
        "Uploads fail with a timeout error after the update.", stream=True
    )
    workflow.print_response(
        "How do I change the shipping address for my order?", stream=True
    )
