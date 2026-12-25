"""List names of custom Antigravity agents without changing their definitions."""

import json
from os import getenv

from agno.tools.antigravity import AntigravityTools

if __name__ == "__main__":
    if not getenv("GEMINI_API_KEY"):
        raise SystemExit("Set GEMINI_API_KEY for a project with Managed Agents access.")

    catalog = AntigravityTools(include_tools=["list_antigravity_agents"])
    page = json.loads(catalog.list_antigravity_agents())
    if page.get("status") == "error":
        raise RuntimeError("Could not list agents. Check Managed Agents access.")
    agents = page.get("agents", [])
    print("Agents on this page:", len(agents))
    for agent in agents:
        print(agent["name"])
    if page.get("nextPageToken") or page.get("next_page_token"):
        print("More agents are available.")
