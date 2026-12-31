"""Validate both the hotel search request and the returned matches."""

import asyncio
import os
from typing import Literal

from agno.agent import Agent
from pydantic import BaseModel, Field

Tier = Literal["Luxury", "Economy", "Boutique", "Extended-Stay"]


class HotelSearch(BaseModel):
    location: str = Field(min_length=1, max_length=100)
    tier: Tier


class Hotel(BaseModel):
    id: int
    name: str
    location: str
    price_tier: Tier


class SearchResult(BaseModel):
    hotels: list[Hotel]


async def main(request: HotelSearch) -> None:
    from agno.tools.mcp_toolbox import MCPToolbox

    name = "find-hotels-by-tier-and-location"
    search = MCPToolbox(
        url="http://127.0.0.1:5001", tool_name=name, include_tools=[name]
    )
    try:
        await search.connect()
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[search],
            input_schema=HotelSearch,
            output_schema=SearchResult,
            use_json_mode=True,
            tool_call_limit=1,
            instructions="""\
Search once using the supplied location and tier.
Return only matching records. Use an empty list if there are none.""",
        )
        response = await agent.arun(request)
        response.raise_for_status()
        if not response.tools or any(call.tool_call_error for call in response.tools):
            raise SystemExit("The hotel search failed or was skipped.")
        if not isinstance(response.content, SearchResult):
            raise SystemExit("Expected a list of hotel records.")
        print("Matches:", len(response.content.hotels))
        for hotel in response.content.hotels:
            print(hotel.id, hotel.name, hotel.location, hotel.price_tier)
    finally:
        await search.close()


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY first.")
    asyncio.run(main(HotelSearch(location="Zurich", tier="Boutique")))
