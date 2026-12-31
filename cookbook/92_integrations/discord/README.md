# Answer Discord messages

Run one bot at a time in a private, single-user test server. Restrict it to a dedicated channel with no other bots. The client can answer messages **without a mention** and can also receive direct messages. It sends the message, username, user ID, message URL and supported attachments to the configured model. Messages and URLs can appear in logs. Responses are visible to other people with access to the thread. Use fictional details and media you can share. Requests can incur charges.

## Set up the bot

Enable the privileged Message Content Intent in the Discord Developer Portal. Give the bot View Channels, Send Messages, Read Message History, Create Public Threads and Send Messages in Threads permissions in the test channel. Presence and Server Members intents can stay off.

Set `DISCORD_BOT_TOKEN` privately and use the provider key for the script you choose. Run from the repository root in an activated virtual environment. Stop the bot with Ctrl+C. Stopping clears the local session data. Discord messages, provider records and logs can remain.

## Continue a workshop plan

Set `OPENAI_API_KEY` and start [the workshop assistant](basic.py).

```bash
uv pip install -e libs/agno discord.py openai sqlalchemy
python cookbook/92_integrations/discord/basic.py
```

Post “Our workshop starts at 10 on Friday” in the test channel. Ask “When do we start?” in the new thread. Then try the question in a new thread. Agno uses the thread ID to load up to three earlier runs from in-memory SQLite. The agent sets `store=False` to replay the local history.

## Describe a picture

Set `GOOGLE_API_KEY` and start [the Gemini example](agent_with_media.py).

```bash
uv pip install -e libs/agno discord.py google-genai
python cookbook/92_integrations/discord/agent_with_media.py
```

Send one small image and ask what it shows. Try a different image in another message. The adapter checks only the first attachment and needs a content type. It passes image and audio URLs and reads video bytes. The provider must support the format and be able to access the media. This script has no chat history.

## Remember a reading preference

Set `OPENAI_API_KEY` and start [the reading assistant](agent_with_user_memory.py).

```bash
uv pip install -e libs/agno discord.py openai
python cookbook/92_integrations/discord/agent_with_user_memory.py
```

Ask “Remember that I like mysteries.” From the same account, start a different thread and ask for a recommendation based on your saved taste. The model chooses when to save information and can make additional paid calls. The in-memory store groups memories by Discord user ID across threads and servers. Restart the bot and try again without sharing the preference.
