# Test Log: Discord Integration

## 28 December 2026 · Thread, memory and media replay

**PASS** Both interpreters ran all three scripts with intercepted Discord delivery and simulated model responses. Checked thread history, user preferences and media dispatch. No live bot login or messages.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. Both used a temporary copy of discord.py 2.7.1 with login and delivery intercepted. Discord permissions, live delivery and model behavior remain unverified.

### basic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/92_integrations/discord/basic.py` from the repository root.

**Result:** A simulated text channel created a thread. The next request replayed the first conversation in that thread. Another thread started without it. No bot logged in.

---

### agent_with_user_memory.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/92_integrations/discord/agent_with_user_memory.py` from the repository root.

**Result:** The memory tools saved a sample preference and included it in the same reader’s new thread. A different reader received no preference. The client used InMemoryDb.

---

### agent_with_media.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/92_integrations/discord/agent_with_media.py` from the repository root.

**Result:** The adapter passed the first image and audio URLs and the first video bytes to a substitute agent run. No attachment was downloaded and Gemini was not called.

---

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** With discord.py 2.7.1, the example registered a client with Message Content
enabled and Server Members disabled. Replacing `Client.run` verified the
placeholder token handoff without connecting to Discord. No message was sent.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
```

**Result:** Imported `basic.py` in a temporary directory without creating files or changing
the environment. Ran the entry point using a real Agent and substitute
Discord clients. The script reached `serve()`. No real bot connected, and
permissions, delivery and thread handling remain unverified.

## Earlier checks

Paths below reflect the new folder names.

### basic.py

**Status:** PASS (2026-07-24)

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Imported the example, constructed the
`OpenAIResponses(id="gpt-5.5")` agent, a minimally scoped `discord.Client`,
and `DiscordClient`. Verified that only the default intents plus Message
Content were enabled and that the message handler was registered. Replaced
only the local `discord.Client.run` call with a test double and confirmed
`DiscordClient.serve()` passed it the `DISCORD_BOT_TOKEN` value.

**Result:** Construction and token plumbing passed. The recursive cookbook
pattern checker inspected one Python file with zero violations. A live Discord
connection and model response were not attempted; those require
`DISCORD_BOT_TOKEN`, `OPENAI_API_KEY`, and an invited Discord bot.

---
