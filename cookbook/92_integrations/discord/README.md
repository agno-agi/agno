# Answer Discord messages

[Run a Discord bot](basic.py) that sends incoming text and attachments to
an agent and posts replies in the originating thread. Use a test server
and messages you can share with the model. Model calls can incur charges.

## Setup

Use the [demo environment](../../../scripts/demo_setup.sh). Set
`OPENAI_API_KEY` and `DISCORD_BOT_TOKEN` outside the script.
Enable the privileged Message Content Intent for the bot. Presence and
Server Members intents can stay off.

In the Discord Developer Portal, give the bot View Channels, Send Messages,
Read Message History, Create Public Threads and Send Messages in Threads
permissions in the test channels.

## Run

From the repository root, install the Discord client and start the bot.

```bash
uv pip install --python .venvs/demo/bin/python discord.py
.venvs/demo/bin/python cookbook/92_integrations/discord/basic.py
```

Send the bot a direct message or mention it in a test channel. Try a
follow-up in the same thread, then start a new thread. The client uses
the thread ID as its agent session ID. Stop the bot with Ctrl+C.

The sample has no database, so a session ID alone does not retain previous
turns. To keep the last three runs available during this process, import
`InMemoryDb` from `agno.db.in_memory` and pass `db=InMemoryDb()` to the
`Agent` inside the main guard. Stop the bot to discard the in-memory data.
