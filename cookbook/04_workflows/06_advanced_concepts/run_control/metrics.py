"""Compare duration and token use across two steps in a publishing workflow."""

from agno.agent import Agent
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
List three questions a beginner might ask about the topic.
For each, give a one-sentence answer.
""",
    )
    editor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="Turn these questions and answers into a short newsletter.",
    )
    workflow = Workflow(
        name="Weekly newsletter",
        steps=[
            Step(name="Research", agent=researcher),
            Step(name="Edit", agent=editor),
        ],
    )

    result = workflow.run("Python list comprehensions")
    print(result.content)
    if result.metrics:
        print(f"Total duration: {result.metrics.duration:.3f}s")
        for name, step in result.metrics.steps.items():
            if step.metrics:
                print(
                    f"{name}: {step.metrics.duration:.3f}s, {step.metrics.total_tokens} tokens"
                )
