"""Search the web with Mistral and return the result as a typed profile."""

from agno.agent import Agent
from pydantic import BaseModel


class Person(BaseModel):
    name: str
    description: str


if __name__ == "__main__":
    from agno.models.mistral import MistralChat
    from agno.tools.websearch import WebSearchTools

    researcher = Agent(
        name="Researcher",
        model=MistralChat(id="mistral-medium-latest", temperature=0.0),
        instructions="""\
Search the web for the person who holds the requested role.
Describe their current responsibilities in one sentence.
""",
        tools=[WebSearchTools(include_tools=["web_search"])],
        output_schema=Person,
        add_datetime_to_context=True,
    )
    response = researcher.run("Who is the CEO of Tesla?")
    response.raise_for_status()
    if not isinstance(response.content, Person):
        raise ValueError("The response did not match Person.")
    print(response.content.model_dump_json(indent=2))
