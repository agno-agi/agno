"""Search the six sessions in server.py by owner, source, name and date."""

import asyncio

from agno.client import AgentOSClient

BASE_URL = "http://127.0.0.1:7779"


def eq(key: str, value: str) -> dict:
    return {"op": "EQ", "key": key, "value": value}


def show(title: str, result) -> None:
    names = [session.session_name for session in result.data]
    print(f"{title}: {result.meta.total_count} match(es) -> {names}")


async def search_sessions(client: AgentOSClient) -> None:
    # One agent for one user
    result = await client.asearch_sessions(
        filter_expr={
            "op": "AND",
            "conditions": [eq("agent_id", "support"), eq("user_id", "alice")],
        }
    )
    show("Support sessions for alice", result)

    # Keep Alice's user filter outside the OR so it applies to both sources.
    result = await client.asearch_sessions(
        filter_expr={
            "op": "AND",
            "conditions": [
                eq("user_id", "alice"),
                {
                    "op": "OR",
                    "conditions": [
                        eq("agent_id", "support"),
                        eq("team_id", "support-team"),
                    ],
                },
            ],
        }
    )
    show("Alice support including teams", result)

    # Case-insensitive substring match on the session name
    result = await client.asearch_sessions(
        filter_expr={"op": "CONTAINS", "key": "session_name", "value": "billing"}
    )
    show("Sessions named like 'billing'", result)

    # Date range on creation time (ISO strings or epoch seconds)
    result = await client.asearch_sessions(
        filter_expr={
            "op": "AND",
            "conditions": [
                {"op": "GTE", "key": "created_at", "value": "2026-01-02T00:00:00Z"},
                {"op": "LT", "key": "created_at", "value": "2026-01-05T00:00:00Z"},
            ],
        },
        sort_order="asc",
    )
    show("Created Jan 2-4", result)

    # Negation, and scoping every condition to one user
    result = await client.asearch_sessions(
        filter_expr={
            "op": "NOT",
            "condition": {"op": "IN", "key": "agent_id", "values": ["sales"]},
        },
        user_id="bob",
    )
    show("Bob's sessions outside the sales agent", result)

    # Pagination: total_count covers every match, data holds one page
    result = await client.asearch_sessions(
        filter_expr=eq("user_id", "alice"), page=2, limit=2
    )
    show(f"Alice, page 2 of {result.meta.total_pages}", result)


if __name__ == "__main__":
    client = AgentOSClient(base_url=BASE_URL)
    asyncio.run(search_sessions(client))

    # The sync client exposes the same search
    result = client.search_sessions(filter_expr=eq("team_id", "support-team"))
    show("Support team sessions (sync)", result)
