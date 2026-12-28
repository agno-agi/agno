"""Stream a writer's events through a custom workflow step on a local AgentOS server."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS
from agno.run.agent import RunCompletedEvent, RunErrorEvent
from agno.workflow import Step, StepInput, StepOutput, Workflow


def notes(step_input: StepInput) -> StepOutput:
    return StepOutput(
        content="Use a sample library catalog with title and author columns."
    )


writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="Write a three-step exercise for a beginner using the supplied sample data.",
)


async def stream_plan(step_input: StepInput):
    prompt = f"Topic: {step_input.input}\nNotes: {step_input.previous_step_content}"
    async for event in writer.arun(prompt, stream=True, stream_events=True):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        yield event
        if isinstance(event, RunCompletedEvent):
            yield StepOutput(content=event.content)


workflow = Workflow(
    id="lesson-plan",
    name="Lesson plan",
    db=InMemoryDb(),
    steps=[notes, Step(name="Plan", executor=stream_plan, max_retries=0)],
    stream_executor_events=True,
)
agent_os = AgentOS(workflows=[workflow], telemetry=False)
app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1", port=7777)
