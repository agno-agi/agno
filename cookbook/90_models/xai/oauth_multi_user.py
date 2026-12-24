"""Keep Alice's and Bob's SuperGrok subscriptions separate on the same deployment."""

import json
import os
from argparse import ArgumentParser
from contextlib import closing

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.xai import xAIResponses
from agno.models.xai.oauth import XAITokenManager
from agno.tools.xai_auth import XAIAuth
from cryptography.fernet import Fernet

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("user", choices=["alice", "bob"])
    # In an application, use the authenticated user's ID.
    user_id = parser.parse_args().user

    if os.getenv("XAI_API_KEY"):
        raise SystemExit("Unset XAI_API_KEY to rule out fallback to API billing.")
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY for the sign-in agent.")
    key = os.getenv("XAI_TOKEN_ENCRYPTION_KEY")
    if not key:
        raise SystemExit("Set XAI_TOKEN_ENCRYPTION_KEY as shown in the README.")
    Fernet(key.encode())  # Validate the key before requesting a login.

    with closing(SqliteDb(db_file="tmp/xai_multi_user.db")) as db:
        manager = XAITokenManager(db=db)
        # Stop after each tool call so the model need not see the approval URL.
        auth = XAIAuth(
            token_manager=manager,
            stop_after_tool_call_tools=[
                "sign_in_with_supergrok",
                "check_supergrok_login",
            ],
        )
        signin = Agent(
            model="openai:gpt-6.1-terra",
            tools=[auth],
            instructions="""Call only the requested tool.
Use the existing account if available. Leave force set to false.""",
        )
        print("Signing in as", user_id)
        for action in ("sign_in_with_supergrok", "check_supergrok_login"):
            turn = signin.run(
                f"Call {action}.", user_id=user_id, session_id=f"{user_id}-signin"
            )
            turn.raise_for_status()
            if not turn.tools or turn.tools[-1].tool_name != action:
                raise RuntimeError(f"The sign-in agent did not call {action}.")
            tool = turn.tools[-1]
            if tool.tool_call_error or not tool.result:
                raise RuntimeError(f"No usable result from {action}.")
            result = json.loads(tool.result)
            if "error" in result:
                raise RuntimeError(result["error"])
            print(result["message"])
            if "url" not in result:
                break
            print(result["url"])
            input("Check the code, approve in your browser, then press Enter...")

        # A pending or unsuccessful approval must stop before the story request.
        manager.get_access_token(user_id=user_id)

        grok = Agent(
            model=xAIResponses(
                id="grok-4.3", token_manager=manager, require_user_token=True
            )
        )
        story = grok.run(
            "Tell me a two-sentence ghost story.",
            user_id=user_id,
            session_id=f"{user_id}-story",
        )
        story.raise_for_status()
        print(story.content)
