"""Identify a public landmark from an image, then search for related news."""

from agno.agent import Agent
from agno.media import Image
from agno.tools.websearch import WebSearchTools
from agno.workflow import Step, Workflow

if __name__ == "__main__":
    analyst = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Identify the landmark and describe two visible clues.
Say when you are unsure.
""",
    )
    researcher = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(enable_search=False)],
        instructions="""\
Use search_news to find a recent story about the identified landmark.
Include a source link, or say that you could not confirm a relevant story.
""",
    )
    workflow = Workflow(
        name="Landmark news",
        steps=[
            Step(name="Identify", agent=analyst),
            Step(name="News", agent=researcher),
        ],
    )

    photo = Image(
        url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
    )
    workflow.print_response(
        input="What is in this photo? Find a related news story.",
        images=[photo],
        stream=True,
    )
