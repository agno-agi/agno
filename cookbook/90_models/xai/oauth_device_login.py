"""Approve a SuperGrok device code in your browser and ask Grok for a story."""

import os
import time
from contextlib import closing

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.xai import xAIResponses
from agno.models.xai.oauth import XAITokenManager
from cryptography.fernet import Fernet

if __name__ == "__main__":
    if os.getenv("XAI_API_KEY"):
        raise SystemExit("Unset XAI_API_KEY to rule out fallback to API billing.")
    key = os.getenv("XAI_TOKEN_ENCRYPTION_KEY")
    if not key:
        raise SystemExit("Set XAI_TOKEN_ENCRYPTION_KEY as shown in the README.")
    Fernet(key.encode())  # Validate the key before requesting a login.

    with closing(SqliteDb(db_file="tmp/xai_device_login.db")) as db:
        manager = XAITokenManager(db=db)
        info = manager.start_device_login()
        print("Open", info.verification_uri_complete)
        print("Check that the code matches before approving", info.user_code)
        manager.poll_for_token(
            info.device_code, info.interval, time.time() + info.expires_in
        )

        grok = Agent(model=xAIResponses(id="grok-4.3", token_manager=manager))
        story = grok.run("Tell me a two-sentence ghost story.")
        story.raise_for_status()
        print(story.content)
