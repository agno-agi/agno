# Learning stores

Compare the automatic and agentic versions of the same task. A profile holds structured fields such as a preferred name. Memory keeps less structured details such as a preference for examples. Session context tracks one conversation. Only `4_learned_knowledge.py` needs [PostgreSQL with pgvector](../README.md#shared-knowledge).

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [1a_user_profile_always.py](1a_user_profile_always.py)

Introduce yourself and inspect the preferred name extracted automatically. Look for Alice Chen and Ali in the saved profile after the first message. The next session uses the same user ID.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/1a_user_profile_always.py
```

### [1b_user_profile_agentic.py](1b_user_profile_agentic.py)

Ask the agent to save a preferred name and inspect its tool choices. Look for `update_profile` on the first turn and Bob in the saved profile. A model can skip a tool call.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/1b_user_profile_agentic.py
```

### [2a_user_memory_always.py](2a_user_memory_always.py)

Use a saved preference to shape an answer in a second session. Check the stored preference after the first reply. Compare it with the example in the second answer.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/2a_user_memory_always.py
```

### [2b_user_memory_agentic.py](2b_user_memory_agentic.py)

Ask the agent to remember a language preference and apply it later. Check for `update_user_memory` on the first turn and the language preference on the second.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/2b_user_memory_agentic.py
```

### [3a_session_context_summary.py](3a_session_context_summary.py)

Follow the running summary of an API design discussion. Compare the saved summary before and after choosing PATCH. Both turns and the final question share one session.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/3a_session_context_summary.py
```

### [3b_session_context_planning.py](3b_session_context_planning.py)

Check off deployment steps and inspect how the saved plan changes. Check which steps the agent marks complete after each message. The agent has no deployment tools.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/3b_session_context_planning.py
```

### [4_learned_knowledge.py](4_learned_knowledge.py)

Save an engineering lesson that another user can retrieve with PgVector. Use only public, reusable material. The global namespace shares lessons across users. Check that the transfer cost lesson appears before the second user asks a question.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/4_learned_knowledge.py
```

### [5_entity_memory.py](5_entity_memory.py)

Track a company and its CTO, then recall them in a fresh session. Inspect the tools and recalled facts, then compare the second answer with the original note. Both sessions use a fresh namespace for this command.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/5_entity_memory.py
```

### [6_extraction_limits.py](6_extraction_limits.py)

Compare a global limit of five extraction calls with a three-call memory limit.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/6_extraction_limits.py
```
