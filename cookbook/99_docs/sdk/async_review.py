"""Run both API reviewers concurrently and print the combined response."""

import asyncio

from review_team import review_team


async def main() -> None:
    result = await review_team.arun("GET /items now returns a paginated response.")
    result.raise_for_status()
    print(result.content)


if __name__ == "__main__":
    asyncio.run(main())
