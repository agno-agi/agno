# Learning stores

Compare the automatic and agentic versions of the same task. A profile holds structured fields such as a preferred name. Memory keeps less structured details such as a preference for examples. Session context tracks one conversation. Only `4_learned_knowledge.py` needs [PostgreSQL with pgvector](../README.md#shared-knowledge).

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [1a_user_profile_always.py](1a_user_profile_always.py)

Introduce yourself and inspect the name saved by automatic profile extraction.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/1a_user_profile_always.py
```

### [1b_user_profile_agentic.py](1b_user_profile_agentic.py)

Let the agent decide when to save a preferred name.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/1b_user_profile_agentic.py
```

### [2a_user_memory_always.py](2a_user_memory_always.py)

Use a saved preference to shape an answer in a second session.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/2a_user_memory_always.py
```

### [2b_user_memory_agentic.py](2b_user_memory_agentic.py)

Ask the agent to remember a language preference and apply it later.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/2b_user_memory_agentic.py
```

### [3a_session_context_summary.py](3a_session_context_summary.py)

Follow the running summary of an API design discussion.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/3a_session_context_summary.py
```

### [3b_session_context_planning.py](3b_session_context_planning.py)

Check off deployment steps and inspect how the saved plan changes.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/3b_session_context_planning.py
```

### [4_learned_knowledge.py](4_learned_knowledge.py)

Save an engineering lesson that another user can retrieve with PgVector.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/4_learned_knowledge.py
```

### [5_entity_memory.py](5_entity_memory.py)

Track a company and its CTO, then recall them in a fresh session.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/5_entity_memory.py
```

### [6_extraction_limits.py](6_extraction_limits.py)

Compare a global limit of five extraction calls with a three-call memory limit.

```bash
.venvs/demo/bin/python cookbook/15_learning/01_basics/6_extraction_limits.py
```
