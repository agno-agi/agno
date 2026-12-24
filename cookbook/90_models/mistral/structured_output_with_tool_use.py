"""Search the web with Mistral and return the result as a typed profile."""

from agno.agent import Agent
from agno.models.mistral import MistralChat
from agno.tools.websearch import WebSearchTools
from pydantic import BaseModel


class Person(BaseModel):
    name: str
    description: str


if __name__ == "__main__":
    researcher = Agent(
        name="Researcher",
        model=MistralChat(id="mistral-medium-latest", temperature=0.0),
        instructions="""\
Search the web for the person who holds the requested role.
Describe their current responsibilities in one sentence.
""",
        tools=[WebSearchTools()],
        output_schema=Person,
        add_datetime_to_context=True,
    )
    researcher.print_response("Who is the CEO of Tesla?")
