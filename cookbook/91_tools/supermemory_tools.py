"""
Supermemory Tools
=================

Gives an agent long-term memory with Supermemory. The agent saves facts with
`add_memory`, looks them up with `search_memory`, reads the user's profile with
`get_profile` and removes facts with `forget_memories`.

Key concepts:
- Memories are scoped per user. Each run's user_id maps to its own Supermemory
  namespace, so one user never sees another user's memories.
- Pass `namespace="..."` to SupermemoryTools to share one namespace across
  every run instead, e.g. for team or project knowledge.
- Async runs (`arun`, `aprint_response`) use the async variant of every tool.

Setup:
    pip install "agno[supermemory]" openai
    export SUPERMEMORY_API_KEY=<your-supermemory-api-key>  # https://console.supermemory.ai
    export OPENAI_API_KEY=<your-openai-api-key>

Prompts to try:
- "I'm vegetarian and I'm training for a marathon in April."
- "What do you know about me?"
- "Forget that I'm training for a marathon."
"""

import asyncio
import time

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.supermemory import SupermemoryTools

# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
# dreaming="instant" makes new memories searchable within seconds, which keeps
# this demo short. Leave it unset in production: the default groups related
# content before extracting memories and bills one less operation per write.
supermemory_tools = SupermemoryTools(dreaming="instant", all=True)

# Seconds to wait for Supermemory to process new memories between sessions.
PROCESSING_WAIT_SECONDS = 20

# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna"),
    tools=[supermemory_tools],
    markdown=True,
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=== Session 1: Jane shares a few facts ===")
    agent.print_response(
        "Hi! I'm Jane. I'm vegetarian and I'm training for a marathon in April.",
        user_id="jane_doe",
        session_id="jane_session_1",
        stream=True,
    )

    print("Waiting for Supermemory to process the new memories...")
    time.sleep(PROCESSING_WAIT_SECONDS)

    # A new session has no chat history, so anything the agent knows about
    # Jane here comes from Supermemory.
    print("\n=== Session 2: a new session recalls Jane ===")
    agent.print_response(
        "Suggest a dinner for tonight that fits my goals.",
        user_id="jane_doe",
        session_id="jane_session_2",
        stream=True,
    )

    # A different user_id gets a different namespace and starts empty.
    print("\n=== Another user starts with no memories ===")
    agent.print_response(
        "What do you know about me?",
        user_id="john_smith",
        session_id="john_session_1",
        stream=True,
    )

    print("\n=== Async run: Jane asks the agent to forget something ===")
    asyncio.run(
        agent.aprint_response(
            "I finished the marathon! Forget that I'm training for it.",
            user_id="jane_doe",
            session_id="jane_session_3",
            stream=True,
        )
    )
