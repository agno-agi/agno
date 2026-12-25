"""Expose one read-only Dog CEO endpoint through a custom tool."""

import json
from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--breed", default="terrier", help="A breed name such as terrier or hound"
    )
    args = parser.parse_args()
    if not getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY before running this example.")

    from agno.tools.api import CustomApiTools

    api = CustomApiTools(base_url="https://dog.ceo/api", timeout=10)

    def list_sub_breeds() -> list[str]:
        """Read the sub-breeds of the selected breed from the Dog CEO directory."""
        response = json.loads(
            api.make_request(endpoint="/breeds/list/all", method="GET")
        )
        if (
            response.get("status_code") != 200
            or response["data"].get("status") != "success"
        ):
            raise RuntimeError("The breed directory is unavailable.")
        breeds = response["data"]["message"]
        breed = args.breed.strip().lower()
        if breed not in breeds:
            raise ValueError("Choose a breed listed in the directory.")
        return breeds[breed]

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[list_sub_breeds],
        tool_call_limit=1,
        instructions="""\
Call the directory once and sort the returned sub-breeds alphabetically.
If the list is empty, say that the directory lists no sub-breeds for this breed.
""",
    )
    result = agent.run(f"Which sub-breeds are listed under {args.breed}?")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped Dog CEO.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError("Check the breed name and directory access.")
    print(result.content)
