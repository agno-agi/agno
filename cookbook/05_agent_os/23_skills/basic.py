"""Count sample tickets with a local skill. Use --demo to call the server."""

import argparse
import os
from pathlib import Path

import httpx
import uvicorn
from agno.agent import Agent
from agno.os import AgentOS
from agno.skills import LocalSkills, Skills
from fastapi import FastAPI

SKILL = Path(__file__).parent / "sample_skills" / "ticket-summary"
PORT = int(os.getenv("AGENT_OS_PORT", "7777"))


def app() -> FastAPI:
    agent = Agent(
        id="skills-agent",
        name="Skills Agent",
        model="openai:gpt-6.1-terra",
        skills=Skills(loaders=[LocalSkills(str(SKILL))]),
        instructions="""\
For ticket counts, load the ticket-summary instructions and follow them.
Report the counts from the script output. If it fails, explain the error.""",
    )
    return AgentOS(id="skills-agent-os", agents=[agent]).get_app()


def run_demo() -> None:
    url = os.getenv("AGENT_OS_BASE_URL", f"http://127.0.0.1:{PORT}")
    response = httpx.post(
        f"{url}/agents/skills-agent/runs",
        data={
            "message": "How many sample tickets are open and how many are closed?",
            "stream": "false",
        },
        timeout=180,
    )
    response.raise_for_status()
    run = response.json()
    for tool in run.get("tools") or []:
        print(tool["tool_name"], tool.get("tool_args"))
        if tool["tool_name"] == "get_skill_script":
            print(tool["result"])
    if run["status"] != "COMPLETED":
        raise SystemExit(
            f"Ticket summary ended with {run['status']}: {run.get('content')}"
        )
    print(run["status"], run.get("content"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Ask the running agent to summarize tickets.",
    )
    if parser.parse_args().demo:
        run_demo()
    else:
        uvicorn.run(app(), host="127.0.0.1", port=PORT)
