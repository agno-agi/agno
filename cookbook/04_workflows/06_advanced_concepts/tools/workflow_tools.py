"""Give an agent a workflow tool and inspect the outline it produces."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools.workflow import WorkflowTools
from agno.workflow import Step, StepInput, StepOutput, Workflow


def outline(step_input: StepInput) -> StepOutput:
    audience = (step_input.additional_data or {}).get("audience", "readers")
    topic = str(step_input.input)
    return StepOutput(
        content=f"{topic} for {audience}\n1. First example\n2. Common mistakes\n3. Practice"
    )


workflow = Workflow(
    name="Lesson outline", steps=[Step(name="Outline", executor=outline)]
)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    options = parser.parse_args()
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WorkflowTools(workflow=workflow, async_mode=options.use_async)],
        instructions="""\
Use run_workflow to prepare the outline.
Set input_data to the topic and include the audience in additional_data.
Return the outline unchanged.
""",
    )
    topic = "Prepare an outline on Python lists for beginners."
    response = asyncio.run(agent.arun(topic)) if options.use_async else agent.run(topic)
    response.raise_for_status()
    for call in response.tools or []:
        print("Tool:", call.tool_name, call.tool_args)
    print(response.content)
