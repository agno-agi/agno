"""
Mnemoverse Integration
======================

Demonstrates using Mnemoverse as an external memory service for an Agno agent.

Running the script writes three sample notes to your Mnemoverse account under
the "agno" domain, and they stay there. It then sends the 10 newest memories in
that domain to the model, which can include memories other apps wrote there.

After the run, it lists those memories and sends feedback only for the ones you
mark as helpful. Feedback changes how memories rank in later reads.

Setup: create a key at https://console.mnemoverse.com/dashboard/keys and
export it as MNEMOVERSE_API_KEY.
"""

from agno.agent import Agent, RunOutput
from agno.models.openai import OpenAIChat
from agno.utils.pprint import pprint_run_response

try:
    from mnemoverse import MnemoClient
except ImportError:
    raise ImportError(
        "mnemoverse is not installed. Please install it using `uv pip install mnemoverse`."
    )


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
domain = "agno"
notes = [
    "My name is John Billings.",
    "I live in NYC.",
    "I'm going to a concert tomorrow.",
]


# ---------------------------------------------------------------------------
# Create Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIChat(),
    add_dependencies_to_context=True,
)


# ---------------------------------------------------------------------------
# Run Example
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    with MnemoClient() as client:
        # Comment out the following lines after running the script once
        for note in notes:
            client.write(note, domain=domain)

        recalled = client.recent(domain=domain, limit=10)
        run: RunOutput = agent.run(
            "What do you know about me?",
            dependencies={"memory": [item.content for item in recalled.items]},
        )
        pprint_run_response(run)

        # Feedback changes how memories rank in later reads, so rate only
        # the ones you checked: 1.0 helped, -1.0 misled.
        if recalled.items:
            for i, item in enumerate(recalled.items, 1):
                print(f"{i}. {item.content}")
            raw = input(
                "Numbers of memories that helped (comma-separated, blank to skip): "
            )
            picked = {int(x) - 1 for x in raw.split(",") if x.strip().isdigit()}
            helpful = [
                recalled.items[i].atom_id
                for i in sorted(picked)
                if 0 <= i < len(recalled.items)
            ]
            if helpful:
                client.feedback(atom_ids=helpful, outcome=1.0, domain=domain)
