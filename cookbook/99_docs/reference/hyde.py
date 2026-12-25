"""Inspect the hypothetical passage that HyDE adds to a search query."""

from agno.knowledge.query_transformer.hyde import HyDE
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    query = "Why does my bread collapse when I take it out of the oven?"
    transformer = HyDE(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        include_query=True,
        max_characters=400,
    )
    search_text = transformer.transform(query)
    if search_text == query:
        print("No passage generated. Only the original question remains.")
    print("Text for retrieval:")
    print(search_text)
