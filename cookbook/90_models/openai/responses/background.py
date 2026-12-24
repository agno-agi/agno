"""Submit a background response and let Agno poll until the report is ready."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    # Background requests require OpenAI to store the response for polling.
    researcher = Agent(
        model=OpenAIResponses(
            id="gpt-5.4",
            background=True,
            background_poll_interval=2.0,
            background_max_wait=600.0,
        ),
    )

    print("Requesting a report. Agno will poll for up to ten minutes.")
    report = researcher.run(
        "Explain three milestones in quantum computing. "
        "For each, describe what changed and one limitation that remained."
    )
    report.raise_for_status()
    print(report.content)
