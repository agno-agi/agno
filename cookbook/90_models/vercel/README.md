# Vercel v0 Model API archive

The [Vercel provider guide](https://docs.agno.com/models/providers/native/vercel/overview) marks the v0 Model API endpoint used by Agno's `V0` adapter as retired. The [v0 Platform API](https://v0.app/docs/api) has a different interface. Configuring a model ID or API key will not restore these examples.

The [historical scripts](../../99_docs/INDEX.md#historical-scripts) preserve the original basic, image, knowledge, retry, tool use and reasoning examples. Read them as reference material. The old knowledge example writes to a database on import.

To run an agent, start with [agent instructions](../../02_agents/00_quickstart/agent_with_instructions.py) or [reasoning tools](../../16_reasoning/00_quickstart/river_crossing.py). Both use OpenAI and can incur charges.
