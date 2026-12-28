# Read Slack and prepare an engineering briefing

Install `slack-sdk` and `openai` in the [demo environment](../README.md). Set
`SLACK_BOT_TOKEN` and invite the bot to a test channel. Set `SLACK_READ_CHANNEL`
to its name (default `#agents`). Except for the Gemini example, set `OPENAI_API_KEY`.
Use messages, screenshots and code you can share with the configured providers.
Model and web searches can incur charges.

## Read a channel

```bash
.venvs/demo/bin/python cookbook/12_context/03_slack/channel_summary.py
.venvs/demo/bin/python cookbook/12_context/03_slack/search_media.py
```

[Channel summary](channel_summary.py) asks for the three latest messages,
their authors and a short quote. [Search media](search_media.py) uses
Gemini to inspect a deployment discussion. Install `google-genai` and set
`GOOGLE_API_KEY`. Set `SLACK_USER_TOKEN` for search and grant the bot
`files:read` to download screenshots. Without search it can use channel history.

## Add web or project context

Install `parallel-web` and set `PARALLEL_API_KEY`. Topics from Slack can
become public search terms. Use a test workspace with public sample discussions.

```bash
.venvs/demo/bin/python cookbook/12_context/03_slack/web_research.py
.venvs/demo/bin/python cookbook/12_context/03_slack/engineering_briefing.py
```

[Web research](web_research.py) pairs two topics with public references.
[Engineering briefing](engineering_briefing.py) searches this checkout
first and asks for a source path. Look for a discussion question per topic.

## Post to a test channel

All four examples start read-only. To enable a real post, give the bot
permission to post, set `SLACK_WRITE_CHANNEL` to a test channel and pass
`--post` to `channel_summary.py` or `engineering_briefing.py`. The first
asks the agent to post a greeting. The second asks it to share the briefing.
The channel name is part of the prompt. Limit the bot's access accordingly.
